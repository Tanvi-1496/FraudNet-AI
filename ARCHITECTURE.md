# FraudNet AI — Architecture

FraudNet AI is a monorepo with three layers:

1. **`backend/fraudnet/`**: a framework-free ML library covering data, graph, models, rings and explanations.
2. **`backend/app/`**: a FastAPI service that wraps the library with a database, authentication and a scoring engine.
3. **`frontend/`**: a React single-page application for analysts.

```
                    ┌──────────────────────────── frontend (React + Vite, served by nginx) ───────────────────────────┐
                    │ Dashboard · Transactions · Network · Rings · Accounts · Explainability · Model Lab · Alerts · … │
                    └───────────────────────────────────────────────┬─────────────────────────────────────────────────┘
                                                                    │ /api (JSON, Bearer JWT)
┌───────────────────────────────────────────── backend/app (FastAPI) ┴───────────────────────────────────────────────┐
│ routers/  auth · dashboard · transactions · accounts · graph · rings · models · alerts · cases · system             │
│ security  bcrypt + JWT, RBAC (viewer < analyst < admin), audit log, CSV formula-injection guard, security headers   │
│ engine    in-memory Tables + Predictor; micro-batch ingest → rescore → alerts (RLock)                                │
│ db        SQLAlchemy 2 ORM · Alembic migrations · PostgreSQL (Docker) / SQLite (local dev, tests)                   │
└───────────────────────────────────────────────────────┬────────────────────────────────────────────────────────────┘
                                                        │ Python calls
┌────────────────────────────────────── backend/fraudnet (ML library) ┴──────────────────────────────────────────────┐
│ data/synthetic   seeded generator: customers, accounts, devices, IPs, merchants, transactions, 4 ring typologies     │
│ data/validation  schema + rule validation for uploaded CSVs                                                         │
│ features         23 behavioural + 8 graph features, computed only from data before a cut-off                       │
│ graph/build      heterogeneous PyG HeteroData snapshot (5 node types, 10 relations incl. reverses)                 │
│ graph/analytics  evidence graph, Louvain, centrality, React Flow sub-graphs · graph/paths: time-respecting tracing │
│ models/gnn       HeteroGNN (GraphSAGE or GAT per relation, residual + LayerNorm) · focal loss                       │
│ training         temporal inductive split · LR+SMOTE, RF, RF+graph, GraphSAGE, GAT · evaluation                    │
│ rings/detector   candidate selection → Louvain → 8 typology detectors → ring score → ring / watchlist             │
│ scoring          Predictor (loads artifacts) · transaction risk = account risk + rule evidence                     │
│ explain          TreeSHAP / linear contributions / GNN gradient×input / GAT attention / graph evidence / narrative  │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Data model

**Graph nodes:** `account`, `customer`, `device`, `ip`, `merchant`.

**Relations:**

| Relation | Direction | Reverse |
|---|---|---|
| `owns` | customer → account | `owned_by` |
| `uses_device` | account → device | `device_of` |
| `uses_ip` | account → ip | `ip_of` |
| `transfers_to` | account → account | `received_from` |
| `pays` | account → merchant | `paid_by` |

**Relational tables** (`backend/app/models.py`):
- Graph entities: customers, accounts, devices, ip_addresses, merchants, transactions.
- Detection output: fraud_rings, ring_members.
- Investigation: alerts, cases, case_notes, analyst_feedback.
- Platform: users, audit_log, model_runs, app_settings, uploads.

Ground-truth columns (`gt_*`) exist only because the data is synthetic. They are used for evaluation and are never shown as model output.

## Training pipeline (no leakage)

1. **Temporal inductive split by account first-activity day:**
   - train: first activity before day 100
   - validation: day 100 to day 129
   - test: day 130 onwards
2. **Snapshots per split.** Each split is scored on a graph snapshot that contains only transactions before its cut-off. Features, graph structure and labels are all computed "as known at cut-off". A fraud account with no fraud transaction yet has no label.
3. **Preprocessing.** `log1p` on count features, then a `StandardScaler` fitted on the training split only.
4. **Models:**

   | Model | Imbalance handling | Hyper-parameter search |
   |---|---|---|
   | Logistic Regression | SMOTE (inside the pipeline) | grid over C |
   | Random Forest (behavioural features) | `balanced_subsample` | grid |
   | Random Forest + graph features | `balanced_subsample` | grid |
   | GraphSAGE | focal loss | none |
   | GAT | focal loss | none |

   The GNNs use early stopping on validation PR-AUC.
5. **Selection.** The decision threshold is the one that maximises F1 on validation. The production model is the one with the best validation PR-AUC. Test metrics are reported but never used for selection.

## Ring detection

1. **Candidates:** accounts with risk ≥ 0.35, plus shared-device neighbours with risk ≥ ⅓ of the candidate's risk.
2. **Evidence graph:** shared device scores +3, shared IP +1, transfers 1 + log1p(n). Hub devices and IPs used by more than 15 accounts are ignored.
3. **Communities:** Louvain over the evidence graph, keeping groups of at least 3 accounts.
4. **Typologies:** eight detectors, each with a weight:

   | Typology | Weight |
   |---|---|
   | Circular money flow | 0.6 |
   | Shared devices | 0.5 |
   | Rapid pass-through | 0.5 |
   | Fan-out to mules | 0.4 |
   | Collection hub | 0.4 |
   | Structured cash deposits | 0.4 |
   | High-risk cash-out | 0.3 |
   | Shared IPs | 0.25 |
5. **Score:** 100 × (0.4 × mean risk + 0.5 × min(1, Σ typology weights / 1.5) + 0.1 × min(1, 3 × density)).
6. **Ring or watchlist:** a group becomes a **ring** only if its score is ≥ 50 **and** at least 2 typologies fire. Otherwise it is put on the **watchlist**. Not every community is called a ring.
7. **Output:** each ring carries its evidence, its time span, its suspicious value and a list of stated limitations.

## Near-real-time scoring

`POST /api/transactions/score` and `POST /api/transactions/upload` run a **micro-batch**:

1. Validate the input.
2. Create any unseen accounts, devices, IPs or merchants.
3. Append the transactions to the in-memory tables.
4. Recompute features and the graph, then rescore every account with all models (about 3 s for 180k transactions on a laptop CPU).
5. Score the new transactions, persist them, and raise alerts for:
   - transactions at or above the alert threshold
   - accounts that newly cross the high-risk threshold

There is **no streaming broker** (Kafka and similar). The UI and docs call this "near-real-time micro-batch", never streaming. A production system would rescore incrementally and run ring detection asynchronously.

## Explainability

| Model | Method |
|---|---|
| Random Forest | exact TreeSHAP |
| Logistic Regression | exact linear contributions, coefficient × standardised value |
| GraphSAGE / GAT | gradient × input saliency on the account's own features |
| GAT (additionally) | last-layer attention weights, showing which neighbours the model attended to |

Every explanation adds **model-free graph evidence**: shared devices and IPs, links to flagged accounts and ring membership. A template-based **narrative** then turns the top factors into plain English for a non-technical analyst.

## Security

- **Passwords:** bcrypt hashes. Demo users get their passwords from environment variables only, never from code.
- **Tokens:** JWT signed with HS256. Production refuses the default development secret.
- **Roles:** RBAC enforced per endpoint.
  - `viewer`: read-only
  - `analyst`: alert triage, cases, feedback, scoring and uploads
  - `admin`: settings, ring re-run, audit log and users
- **Audit log:** every sensitive action is recorded (logins, failed logins, exports, uploads, setting changes, case changes).
- **Uploads:** size and row limits, MIME and extension checks, schema validation, ID and IP regexes, and deduplication.
- **CSV exports:** neutralise spreadsheet formula injection (`=`, `+`, `-`, `@`).
- **HTTP:** security headers on every response, a strict CORS allow-list, and structured errors (`{"error": {code, message, details}}`) that never leak stack traces.

## Deployment topology (Docker Compose)

```
browser ──► nginx (frontend, :8080) ──/api──► uvicorn FastAPI (backend, :8000) ──► PostgreSQL 16 (db)
                                                     │
                                             volume: artifacts (trained models)
```

On first start the backend:
1. runs the Alembic migrations;
2. generates the seeded synthetic dataset;
3. trains the models if their weights are absent;
4. scores everything and detects rings;
5. creates the demo users from `.env`.

Later starts skip all of these.
