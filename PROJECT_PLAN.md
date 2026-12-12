# FraudNet AI — Project Plan

> Detect Connections. Uncover Fraud. Explain Every Decision.

## 1. Starting point

| Item | State on 2026-12-12 |
|---|---|
| GitHub repository | `Tanvi-1496/FraudNet-AI`, created empty (no commits) |
| Local folder | Empty |
| Tooling | Python 3.14, Node 24, Docker 29 (engine not running), NVIDIA RTX 5050 |

Everything is built from scratch, so there is no existing work to preserve.

## 2. Scope decisions

| Decision | Choice | Reason |
|---|---|---|
| Prediction target | **Account-level** node classification (is this account part of fraud activity?) | Fraud rings are made of accounts; transaction-level risk is derived from account risk plus transaction rules. |
| Data | Seeded **synthetic** generator with injected fraud typologies and deliberate confounders | No public dataset ships device / IP / ring ground truth; synthetic data lets ring detection be measured. Always labelled "SYNTHETIC" in the UI and API. |
| Split | **Temporal**, inductive: accounts are assigned to train/val/test by first-activity date; each split is scored on a graph snapshot that only contains transactions before its cut-off | Prevents future transactions leaking into past predictions. |
| Graph | Heterogeneous: `customer`, `account`, `device`, `ip`, `merchant` nodes; `owns`, `uses_device`, `uses_ip`, `transfers_to`, `pays` edges (+ reverse edges for message passing) | Matches the real entities; implemented with PyG `HeteroData` and a hand-written heterogeneous layer so GAT attention is inspectable. |
| Models | Logistic Regression (+SMOTE), Random Forest (tabular), Random Forest (tabular + graph features), GraphSAGE, GAT | Shows the progression from tabular → engineered graph features → learned graph representations. |
| Imbalance | Class weights, SMOTE (LR only), focal loss (GNNs), threshold chosen on validation | Standard toolkit; threshold never tuned on test. |
| Ring detection | Evidence graph (shared device/IP + transfers) → Louvain on suspicious accounts → typology detectors → ring risk score → only communities with ≥2 independent typologies and score ≥ threshold are called rings | Avoids "every community is a ring". Measured against ground-truth rings. |
| Explainability | SHAP (tree models), exact linear contributions (LR), gradient×input (GNN), GAT attention over neighbours, typology evidence, template narrative | Analyst-readable output for every flagged account. |
| Near-real-time | Submitted / uploaded transactions are scored in a micro-batch: graph rebuilt in memory, GNN re-run, alerts raised | Honest: no message-broker streaming is claimed. |
| Database | PostgreSQL (Docker) via SQLAlchemy 2 + Alembic; SQLite for tests and quick local runs | Same ORM code path for both. |
| Frontend | React 19 + TypeScript + Vite + Tailwind + Recharts + React Flow + TanStack Query + Lucide | As requested; React Flow for investigation graphs (layouts computed server-side). |
| Auth | JWT bearer tokens, bcrypt hashes, roles `admin` / `analyst` / `viewer` | Simple, testable RBAC. |

## 3. Phases and milestones

| # | Phase | Deliverables | Commit message |
|---|---|---|---|
| 1 | Architecture | Repo skeleton, plan, architecture, tracking docs | `feat: initialize FraudNet AI architecture` |
| 2 | Data engineering | Synthetic generator, validation, cleaning, feature engineering, graph construction, graph analytics | `feat: implement transaction graph construction` |
| 3 | Machine learning | Baselines, GraphSAGE, GAT, focal loss, temporal evaluation, checkpoints, metrics JSON | `feat: add GraphSAGE and GAT fraud detection` |
| 4 | Ring intelligence | Ring detector, ring scoring, path tracing, explainer | `feat: add fraud ring detection engine` / `feat: integrate explainable AI` |
| 5 | Backend | DB models, migrations, auth, all API routers, scoring engine, alerts, cases, audit log | `feat: add FastAPI backend` |
| 6 | Frontend | Design system + 10 pages | `feat: build fraud investigation dashboard` |
| 7 | Testing | Unit, API, ML tests; security checks | `test: add backend and ML evaluation tests` |
| 8 | Delivery | Dockerfiles, Compose, CI, screenshots, README, ZIP | `docs: add architecture and deployment documentation` |

## 4. Extra features chosen (and why)

- **Investigation cases** with notes and status — turns alerts into an analyst workflow.
- **Analyst feedback** (confirm fraud / false positive) stored per account — feeds future retraining.
- **Fund-flow path tracing** between accounts — the question analysts ask first.
- **Ring-to-ring links** via shared infrastructure — exposes larger organised networks.
- **Configurable risk thresholds** and production-model selection.
- **Audit trail** of every state-changing action.
- **Feature drift monitor** (PSI between training snapshot and the latest data).
- **CSV export** of rings / alerts for reporting.

Skipped on purpose: PDF generation (CSV + printable pages cover the need without a heavy dependency), multi-tenant RBAC.

## 5. Risks

| Risk | Mitigation |
|---|---|
| Synthetic data too easy → meaningless 1.0 scores | Confounders: legitimate shared devices (households), carrier-grade NAT IPs, high-volume business accounts, "careful" rings that avoid device reuse, lone account-takeover fraud, camouflage spending. |
| PyG on Python 3.14 | Uses only pure-PyTorch convolution paths (no compiled scatter extensions). Docker uses Python 3.12. |
| Docker engine unavailable locally | Resolved: the engine later became available, and `docker compose up --build` was verified end to end (see README §18). |

## Outcome (2026-12-12)

All eight phases were completed and pushed to `main`. Commits were grouped slightly differently from the plan above; testing was added alongside each phase rather than as a separate commit. Current status is in [PROGRESS.md](PROGRESS.md), and the changes are in [CHANGELOG.md](CHANGELOG.md).
