<div align="center">

<img src="frontend/public/favicon.svg" width="72" alt="FraudNet AI logo" />

# FraudNet AI

### Detect Connections. Uncover Fraud. Explain Every Decision.

**An explainable fraud-ring detection platform built on heterogeneous graph neural networks.**

[![CI](https://github.com/Tanvi-1496/FraudNet-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Tanvi-1496/FraudNet-AI/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.x-EE4C2C?logo=pytorch&logoColor=white)
![PyG](https://img.shields.io/badge/PyTorch%20Geometric-2.8-3C2179)
![FastAPI](https://img.shields.io/badge/FastAPI-0.1xx-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-4-06B6D4?logo=tailwindcss&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

<img src="docs/screenshots/02-dashboard.png" alt="FraudNet AI dashboard" width="100%" />

</div>

> **All data in this project is synthetic.** It comes from a seeded generator, is labelled "SYNTHETIC DEMO DATA" throughout the UI and API, and contains no real people or accounts. Every metric below was produced by an actual training and evaluation run in this repository.

---

## Contents

1. [Overview](#1-overview)
2. [Problem statement](#2-problem-statement)
3. [Why traditional fraud detection falls short](#3-why-traditional-fraud-detection-falls-short)
4. [Proposed solution](#4-proposed-solution)
5. [Key features](#5-key-features)
6. [Architecture](#6-architecture)
7. [Technology stack](#7-technology-stack)
8. [System workflow](#8-system-workflow)
9. [Graph construction methodology](#9-graph-construction-methodology)
10. [Machine-learning models](#10-machine-learning-models)
11. [Fraud-ring detection methodology](#11-fraud-ring-detection-methodology)
12. [Explainable AI methodology](#12-explainable-ai-methodology)
13. [Database schema](#13-database-schema)
14. [Project structure](#14-project-structure)
15. [Installation](#15-installation)
16. [Local setup (without Docker)](#16-local-setup-without-docker)
17. [Environment variables](#17-environment-variables)
18. [Docker setup](#18-docker-setup)
19. [API documentation](#19-api-documentation)
20. [Screenshots](#20-screenshots)
21. [Sample outputs](#21-sample-outputs)
22. [Model evaluation results](#22-model-evaluation-results)
23. [Testing](#23-testing)
24. [Deployment](#24-deployment)
25. [Limitations](#25-limitations)
26. [Future improvements](#26-future-improvements)
27. [Contributing](#27-contributing)
28. [License](#28-license)

---

## 1. Overview

FraudNet AI turns a bank's transactions into a **heterogeneous graph** of customers, accounts, devices, IP addresses and merchants. On that graph it:

- trains **GraphSAGE** and **Graph Attention Network** models alongside tabular baselines;
- groups suspicious accounts into **fraud rings**, backed by explicit typology evidence;
- explains **every** score in plain English for a non-technical analyst.

The platform includes:
- a FastAPI backend with authentication, role-based access, an audit log, alerting and case management;
- a near-real-time micro-batch scoring engine;
- a React investigation workspace with ten views.

## 2. Problem statement

Organised fraud (money-mule networks, account-takeover rings, smurfing and layering) is carried out by **groups** of accounts working together. Each transaction in such a scheme can look ordinary: a modest transfer, a normal-sized cash deposit.

The signal lies in the **relationships**:
- accounts sharing a phone or laptop;
- money circling back to where it started;
- funds forwarded within hours;
- many accounts paying into one collection hub.

An investigator needs to find these groups early, and to understand *why* each account was flagged before acting on it.

## 3. Why traditional fraud detection falls short

| Approach | Blind spot |
|---|---|
| Rule engines (amount > X, velocity > Y) | Rings deliberately stay under thresholds (structuring), and rules are tuned per transaction, not per network. |
| Per-transaction / per-account ML on tabular features | Each row is scored on its own. A clean-looking mule that shares a device with nine other mules looks like everyone else. |
| Manual link analysis | Accurate, but slow and impossible to run over 180k transactions every day. |
| Black-box models | Hard to justify an account freeze or a suspicious-activity report without reasons. |

This repository measures the gap directly. On the same held-out data, adding graph information raises test **PR-AUC from 0.891 (Random Forest) to 0.960–0.965** (graph features or GNNs), and recall from 0.68 to 0.92–0.96. See [§22](#22-model-evaluation-results).

## 4. Proposed solution

1. **Model the bank as a graph.** Five node types, ten relation types, built only from observed data.
2. **Learn from structure.** Heterogeneous GraphSAGE and GAT models propagate risk across shared infrastructure and money flows. They are benchmarked honestly against tabular baselines on a leak-free temporal split.
3. **Find rings, not just accounts.** Community detection runs over an evidence graph, and eight typology detectors then decide whether a group is a **ring** or only a **watchlist** group.
4. **Explain everything.** Feature attributions, graph attention, network evidence and a generated analyst narrative.
5. **Operationalise.** Alerts, cases, analyst feedback, drift monitoring, role-based access and an audit trail.

## 5. Key features

- **Heterogeneous transaction graph:** customers, accounts, devices, IPs and merchants, with nearly 22,000 nodes and over 73,000 edges in the demo dataset.
- **Five models compared side by side:** Logistic Regression with SMOTE, Random Forest, Random Forest with graph features, GraphSAGE and GAT. All metrics come from a real held-out test set.
- **Leak-free evaluation:**
  - temporal inductive split;
  - per-split graph snapshots;
  - labels as known at the cut-off;
  - thresholds and model selection on validation only.
- **Fraud-ring intelligence:**
  - ring risk score, severity, typologies and evidence;
  - time span and suspicious value;
  - links between rings;
  - stated limitations for every ring.
- **Money-flow tracing:** time-respecting paths between any two accounts.
- **Explainable AI:**
  - TreeSHAP, linear contributions and GNN saliency;
  - GAT attention over neighbours;
  - graph evidence and a plain-English narrative.
- **Near-real-time scoring:** score one transaction or upload a CSV. New activity is scored in a micro-batch, and alerts are raised immediately.
- **Investigation workflow:** alerts → cases → notes → resolution, plus analyst feedback ("confirmed fraud" / "false positive") stored for retraining.
- **Model Lab:**
  - PR and ROC curves and confusion matrices;
  - feature importance and GNN training curves;
  - ring-detection evaluation and feature drift (PSI).
- **Security:**
  - bcrypt passwords, JWT tokens and RBAC (viewer / analyst / admin);
  - audit log and security headers;
  - upload validation and CSV formula-injection protection;
  - structured errors.
- **Production packaging:** Docker images, Docker Compose with PostgreSQL, Alembic migrations, health checks and GitHub Actions CI.

## 6. Architecture

```mermaid
flowchart LR
    subgraph Client
        UI["React + TypeScript SPA<br/>Dashboard · Network · Rings · XAI · Model Lab · Alerts"]
    end
    subgraph Edge["nginx (frontend container)"]
        STATIC[Static assets]
        PROXY["/api reverse proxy"]
    end
    subgraph API["FastAPI (backend container)"]
        AUTH["Auth: JWT, bcrypt, RBAC, audit"]
        ROUTERS["Routers: transactions · accounts · graph · rings · models · alerts · cases · system"]
        ENGINE["Scoring engine<br/>in-memory tables + Predictor<br/>micro-batch ingest → rescore → alerts"]
    end
    subgraph ML["fraudnet ML library"]
        GEN[Synthetic generator + validation]
        FEAT[Snapshot features]
        GRAPH[HeteroData graph builder]
        MODELS["LR · RF · RF+graph · GraphSAGE · GAT"]
        RINGS[Ring detector + typologies]
        XAI[Explainer]
    end
    DB[("PostgreSQL<br/>SQLAlchemy + Alembic")]
    ART[("Model artifacts volume")]

    UI --> STATIC
    UI --> PROXY --> ROUTERS
    ROUTERS --> AUTH
    ROUTERS --> ENGINE
    ENGINE --> FEAT --> GRAPH --> MODELS
    ENGINE --> RINGS
    ENGINE --> XAI
    ROUTERS <--> DB
    MODELS <--> ART
    GEN --> DB
```

A detailed component description is in [ARCHITECTURE.md](ARCHITECTURE.md).

## 7. Technology stack

| Layer | Technologies |
|---|---|
| Machine learning | PyTorch 2, PyTorch Geometric 2.8 (`HeteroData`, `SAGEConv`, `GATConv`), scikit-learn, imbalanced-learn (SMOTE), SHAP, NetworkX (Louvain, centrality, paths), pandas, NumPy |
| Backend | FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, PostgreSQL 16 (SQLite for tests and local runs), PyJWT, bcrypt, Uvicorn |
| Frontend | React 19, TypeScript (strict), Vite, Tailwind CSS 4, React Flow (`@xyflow/react`), Recharts, TanStack Query, React Router, Lucide icons |
| DevOps | Docker (multi-stage builds, non-root user, CPU-only PyTorch), Docker Compose, nginx, GitHub Actions, Ruff, Pytest |

## 8. System workflow

```mermaid
sequenceDiagram
    participant A as Analyst
    participant UI as React UI
    participant API as FastAPI
    participant E as Scoring engine
    participant DB as PostgreSQL
    A->>UI: Score transaction / upload CSV
    UI->>API: POST /api/transactions/score (JWT)
    API->>API: Validate (schema, IDs, IPs, limits)
    API->>E: ingest(micro-batch)
    E->>E: append → features → hetero graph → all models
    E->>E: transaction risk = account risk ⊕ rule evidence
    E->>DB: insert transactions, update account scores
    E->>DB: raise alerts (high-risk tx, newly high-risk accounts)
    API-->>UI: scores, reasons, alerts (≈3 s)
    A->>UI: Open alert → case → notes → resolution
    A->>UI: Explain account / investigate ring / trace money
```

**Bootstrap (first start):**
1. Run the Alembic migrations.
2. Generate the seeded synthetic dataset.
3. Train the models, if their weights are absent.
4. Score every account and transaction, then detect rings.
5. Raise the initial alerts and create the demo users.

## 9. Graph construction methodology

| Node type | Count in the demo | Features |
|---|---|---|
| `account` | 5,340 | 23 behavioural + 8 graph features (log-scaled counts, standardised on train) |
| `customer` | 4,629 | KYC score, number of accounts owned |
| `device` | 6,592 | Accounts and transactions seen (log), device type |
| `ip` | 4,727 | Accounts and transactions seen (log), IP type |
| `merchant` | 320 | High-risk-category flag, transactions and accounts seen (log) |

**Relations:** `owns`, `uses_device`, `uses_ip`, `transfers_to` and `pays`, each with a learned reverse relation (`owned_by`, `device_of`, `ip_of`, `received_from`, `paid_by`) so that messages flow both ways.

**Snapshot rule.** A graph snapshot at time *t* contains only transactions with `timestamp < t`. Features, edges and labels are all computed from that snapshot. This is what makes the temporal evaluation honest.

<details>
<summary><b>Account features (31)</b></summary>

- **Behavioural (23):**
  - account age, business flag, KYC score;
  - counts of transfers out and in, payments, deposits and withdrawals;
  - total, mean and largest amounts (log scale);
  - distinct counterparties out and in;
  - night-time share and transactions per active day;
  - high-risk merchant share;
  - pass-through ratio, and the share of incoming transfers moved out within 24 h;
  - cash deposits just under 1,000 (structuring);
  - distinct devices and IPs, and the share of activity from VPN or hosting IPs.
- **Graph (8):**
  - most accounts seen on one of this account's devices, and on one of its IPs;
  - accounts sharing a device, and accounts sharing a non-hub IP;
  - PageRank and degree in the transfer network;
  - share of counterparties opened in the last 30 days;
  - reciprocal counterparties (transfers in both directions).

The full list with descriptions is served at `GET /api/graph/schema`.
</details>

## 10. Machine-learning models

| Model | Input | Imbalance handling | Notes |
|---|---|---|---|
| Logistic Regression | 23 behavioural features | SMOTE inside the pipeline | Interpretable linear baseline; C chosen on validation |
| Random Forest | 23 behavioural features | `class_weight="balanced_subsample"` | 400 trees; depth and leaf size chosen on validation |
| Random Forest + graph features | 23 + 8 graph features | balanced subsample | Shows how far engineered graph features go |
| **GraphSAGE** | Heterogeneous graph (all node types) | Focal loss (α from class ratio, γ = 2) | 2 layers, 64 hidden units, per-relation `SAGEConv`, residual + LayerNorm, early stopping on validation PR-AUC |
| **GAT** | Heterogeneous graph | Focal loss | Same backbone with 4-head `GATConv`; attention weights are captured for explanations |

**Split.** Accounts are assigned to a split by the day of their first activity:

| Split | First activity | Accounts | Fraud accounts |
|---|---|---|---|
| Train | before day 100 | 3,882 | 240 |
| Validation | days 100–129 | 446 | 20 |
| Test | day 130 onwards | 662 | 47 |

This is **inductive**: test accounts never appear in training. Each split is scored on the snapshot at its own cut-off. Fraud accounts that have not yet committed fraud by the cut-off are unlabelled rather than counted as negatives.

**Selection.** Each model's decision threshold maximises F1 on validation. The production model is the one with the highest validation PR-AUC (**GraphSAGE**). The test set is never used for any choice.

## 11. Fraud-ring detection methodology

```mermaid
flowchart LR
    R[Account risk<br/>from production model] --> C[Candidates<br/>risk ≥ 0.35 + shared-device neighbours]
    C --> EG[Evidence graph<br/>device +3 · IP +1 · transfers 1+log n<br/>hubs > 15 accounts ignored]
    EG --> L[Louvain communities<br/>≥ 3 accounts]
    L --> T[8 typology detectors]
    T --> S[Ring score 0–100]
    S --> D{score ≥ 50 AND<br/>≥ 2 typologies?}
    D -- yes --> RING[Fraud ring<br/>evidence · severity · limitations]
    D -- no --> W[Watchlist group]
```

| Typology | Weight | Evidence produced |
|---|---|---|
| Circular money flow | 0.60 | The transfer cycles found (for example A → B → C → A) |
| Shared devices | 0.50 | Devices used by 2 or more members |
| Rapid pass-through | 0.50 | Members forwarding incoming funds within 24 h, with the median delay |
| Fan-out to mules | 0.40 | The distributor and its recipients |
| Collection hub | 0.40 | External senders converging on members |
| Structured cash deposits | 0.40 | Deposits just under the reporting threshold |
| High-risk cash-out | 0.30 | Cash withdrawals or high-risk merchant payments |
| Shared IP addresses | 0.25 | IPs used by 2 or more members (VPN or CGNAT flagged) |

**Ring score** = 100 × (0.4 × mean member risk + 0.5 × min(1, Σ weights ÷ 1.5) + 0.1 × min(1, 3 × internal density)).

A dense group with no typology evidence is **not** called a ring; a unit test enforces this. Every ring lists its limitations, such as Louvain splitting or merging rings, dependence on the candidate pool, and legitimate shared infrastructure (households, office NAT).

## 12. Explainable AI methodology

| Model | Method | Exactness |
|---|---|---|
| Random Forest (+ graph) | TreeSHAP | Exact Shapley values for trees |
| Logistic Regression | coefficient × standardised value | Exact for a linear model |
| GraphSAGE / GAT | Gradient × input on the account's features, after message passing | Local first-order approximation |
| GAT | Last-layer attention weights over neighbours | Shows what the model looked at, not causal proof |
| All models | Model-free graph evidence: shared devices and IPs, flagged neighbours, ring membership | Directly observed facts |

These are combined into an **analyst summary**, a numbered plain-English narrative ([§21](#21-sample-outputs)). It always ends by stating that the output is decision support, not a verdict.

## 13. Database schema

```mermaid
erDiagram
    CUSTOMER ||--o{ ACCOUNT : owns
    ACCOUNT ||--o{ TRANSACTION : sends
    ACCOUNT ||--o{ TRANSACTION : receives
    DEVICE ||--o{ TRANSACTION : used_in
    IP_ADDRESS ||--o{ TRANSACTION : used_in
    MERCHANT ||--o{ TRANSACTION : paid
    FRAUD_RING ||--o{ RING_MEMBER : has
    ACCOUNT ||--o{ RING_MEMBER : member
    ALERT }o--|| ACCOUNT : about
    ALERT }o--o| FRAUD_RING : about
    CASE ||--o{ CASE_NOTE : has
    CASE }o--o| ALERT : from
    USER ||--o{ CASE_NOTE : writes
    USER ||--o{ AUDIT_LOG : performs
    ACCOUNT ||--o{ ANALYST_FEEDBACK : labelled
```

**Tables:**

| Group | Tables |
|---|---|
| Graph entities | `customers`, `accounts` (risk score, tier, per-model scores, split), `devices`, `ip_addresses`, `merchants`, `transactions` (risk score, reason bitmask, data source) |
| Detection output | `fraud_rings` (score, severity, typologies, evidence JSON, review status), `ring_members` |
| Investigation | `alerts`, `cases`, `case_notes`, `analyst_feedback` |
| Platform | `users`, `audit_log`, `model_runs`, `app_settings`, `uploads` |

Columns prefixed `gt_` hold synthetic ground truth. They are used for evaluation only and are never shown as model output. The schema is managed by Alembic (`backend/alembic/versions`).

## 14. Project structure

```
FraudNet-AI/
├── backend/
│   ├── fraudnet/                 # framework-free ML library
│   │   ├── data/                 #   synthetic generator, CSV validation
│   │   ├── graph/                #   HeteroData builder, analytics, path tracing
│   │   ├── models/               #   HeteroGNN (SAGE/GAT), focal loss, preprocessing
│   │   ├── training/             #   temporal split, training, evaluation
│   │   ├── rings/                #   ring detection, typologies, evaluation
│   │   ├── explain/              #   SHAP / saliency / attention / narrative
│   │   ├── features.py  scoring.py  pipeline.py  config.py
│   ├── app/                      # FastAPI service
│   │   ├── routers/              #   auth, dashboard, transactions, accounts, graph, rings, models, alerts, cases, system
│   │   ├── engine.py             #   micro-batch scoring engine
│   │   ├── bootstrap.py cli.py   #   first-run data load, ops CLI
│   │   ├── models.py db.py security.py config.py main.py
│   ├── alembic/                  # migrations
│   ├── artifacts/                # metrics.json + drift reference (weights are gitignored)
│   ├── tests/                    # 33 pytest tests
│   └── Dockerfile
├── frontend/
│   ├── src/pages/                # 12 route components (10 views)
│   ├── src/components/           # UI kit, NetworkGraph (React Flow), charts, layout
│   ├── src/lib/                  # API client, auth, formatting
│   ├── nginx.conf  Dockerfile
├── docs/
│   ├── screenshots/              # genuine screenshots of the running app
│   └── DEPLOYMENT.md
├── .github/workflows/ci.yml
├── docker-compose.yml  .env.example
├── ARCHITECTURE.md  TESTING.md  CHANGELOG.md  PROJECT_PLAN.md  PROGRESS.md
└── LICENSE
```

## 15. Installation

**Prerequisites:**
- **Docker route:** Docker 24+ with Compose v2. Nothing else is needed.
- **Manual route:** Python 3.12+ (3.12–3.14 tested), Node.js 20+ and npm, and optionally PostgreSQL 14+.

```bash
git clone https://github.com/Tanvi-1496/FraudNet-AI.git
cd FraudNet-AI
cp .env.example .env        # then edit the secrets – see §17
```

## 16. Local setup (without Docker)

**Backend** (SQLite by default, so no database server is needed):

```bash
cd backend
python -m venv ../.venv
# Windows: ..\.venv\Scripts\activate    macOS/Linux: source ../.venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch   # or a CUDA build
pip install -r requirements-dev.txt

python -m app.cli bootstrap          # migrate, generate data, train (~4–5 min on CPU), score, rings, users
uvicorn app.main:app --port 8000     # API at http://localhost:8000, docs at /docs
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev                          # http://localhost:5173 (proxies /api to :8000)
```

**Useful commands:**

```bash
python -m app.cli bootstrap --force            # drop and reload all data
python -m app.cli bootstrap --force --retrain  # also retrain every model
python -m fraudnet.pipeline --out artifacts    # train + evaluate only (writes metrics.json)
FRAUDNET_NEW_PASSWORD=... python -m app.cli create-user someone@bank.test --role analyst
```

Sign in with one of the demo users. Their passwords are whatever you set in `.env`; none are hard-coded anywhere.

| Role | Email | Can |
|---|---|---|
| admin | `admin@fraudnet.local` | everything, including settings, ring re-runs, audit log and users |
| analyst | `analyst@fraudnet.local` | triage alerts, cases and notes, feedback, scoring and uploads, exports |
| viewer | `viewer@fraudnet.local` | read-only |

## 17. Environment variables

All variables are documented in [`.env.example`](.env.example). **Never commit `.env`.**

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` refuses to start with the default JWT secret |
| `DATABASE_URL` | SQLite file in `backend/data/` | e.g. `postgresql+psycopg://user:pass@host:5432/fraudnet`. Compose sets this for you. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `fraudnet` / – / `fraudnet` | Used by Docker Compose |
| `JWT_SECRET` | dev-only value | **Required in production.** `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `ACCESS_TOKEN_MINUTES` | `480` | Token lifetime |
| `CORS_ORIGINS` | `http://localhost:5173,…` | Comma-separated allowed origins |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | `admin@fraudnet.local` / empty | Demo admin, created by bootstrap. Skipped if the password is empty. |
| `ANALYST_EMAIL` / `ANALYST_PASSWORD` | … | Demo analyst |
| `VIEWER_EMAIL` / `VIEWER_PASSWORD` | … | Demo viewer |
| `MAX_UPLOAD_MB` / `MAX_UPLOAD_ROWS` | `10` / `50000` | CSV upload limits |
| `LOG_LEVEL` | `INFO` | Logging level |
| `VITE_API_URL` | empty (same origin) | Frontend build-time API base URL, for a separately hosted frontend |
| `API_PORT` / `WEB_PORT` | `8000` / `8080` | Host ports used by Docker Compose |

## 18. Docker setup

```bash
cp .env.example .env    # set POSTGRES_PASSWORD, JWT_SECRET and the demo passwords
docker compose up --build
```

| Service | Image | Port | Notes |
|---|---|---|---|
| `db` | `postgres:16-alpine` | internal | Named volume `pgdata`, `pg_isready` health check |
| `backend` | `./backend` (Python 3.12, CPU PyTorch, non-root) | `8000` | Migrates, bootstraps and trains on first start. Health check on `/api/health`. Volume `artifacts` keeps trained models. |
| `frontend` | `./frontend` (Node build, then nginx) | `8080` | Serves the SPA and proxies `/api` to the backend |

Open **http://localhost:8080**. The first start trains the models inside the container; later starts reuse the `artifacts` volume and the database.

**Verified on this machine** (Docker 29, Windows 11):
- `docker compose build` succeeded (backend image 2.06 GB, frontend 76 MB).
- `docker compose up` brought all three services to *healthy*.
- The backend bootstrapped PostgreSQL (5,340 accounts, 179,290 transactions), trained all five models in the container, and created the three users from `.env`, in 120 s in total.
- `GET http://localhost:8080/api/health` through nginx returned `{"status":"ok","database":true,"engine_ready":true}`, and deep SPA routes returned 200.

Training in the Linux container produced slightly different numbers from the Windows run quoted below; for example, 60 rings detected instead of 66. This is ordinary run-to-run variation in GNN training across platforms. Each environment's Model Lab always shows that environment's own `metrics.json`.

## 19. API documentation

Interactive OpenAPI docs are served at **`/docs`** (Swagger UI) and **`/redoc`**. Every endpoint except `/api/health` and `/api/auth/login` needs `Authorization: Bearer <token>`.

**Errors.** All errors share one shape, `{"error": {"code", "message", "details"}}`, and never leak stack traces.

<details>
<summary><b>Endpoint reference (47 endpoints)</b></summary>

| Method | Path | Role | Description |
|---|---|---|---|
| POST | `/api/auth/login` | public | Email + password → JWT |
| GET | `/api/auth/me` | any | Current user |
| GET / POST | `/api/auth/users` | analyst / admin | List / create users |
| GET | `/api/dashboard/summary?days=` | any | KPIs, trend, tiers, risk distribution, top rings, model summary |
| GET | `/api/transactions` | any | Search, filter, sort, paginate |
| GET | `/api/transactions/{id}` | any | Detail with risk reasons |
| GET | `/api/transactions/stats` | any | Dataset quality and distributions |
| GET | `/api/transactions/export.csv` | analyst | Filtered export (formula-safe) |
| GET | `/api/transactions/template.csv` | any | Upload template |
| POST | `/api/transactions/score` | analyst | Score one transaction (micro-batch) |
| POST | `/api/transactions/upload` | analyst | Validate, ingest and score a CSV |
| GET | `/api/accounts` | any | Ranked accounts with filters |
| GET | `/api/accounts/{id}` | any | Profile, timeline, counterparties, scores per model |
| GET | `/api/accounts/{id}/explanation?model=` | any | Attributions, attention, evidence, narrative |
| GET | `/api/accounts/{id}/network?hops=` | any | Ego network for React Flow |
| GET | `/api/accounts/{id}/trace` | any | Time-respecting downstream money flow |
| POST | `/api/accounts/{id}/feedback` | analyst | Confirmed fraud / false positive |
| GET | `/api/graph/schema` | any | Node and edge types, feature descriptions |
| GET | `/api/graph/stats` | any | Whole-graph statistics, Louvain, centrality |
| GET | `/api/graph/overview?mode=` | any | Ring members or top-risk accounts |
| GET | `/api/graph/subgraph?accounts=` | any | Focused subgraph |
| GET | `/api/graph/paths?source=&target=` | any | Transfer paths between two accounts |
| GET | `/api/rings` | any | Rings and watchlist groups, with filters |
| GET | `/api/rings/{id}` | any | Members, evidence, transactions, network, limitations |
| PATCH | `/api/rings/{id}` | analyst | Review status |
| GET | `/api/rings/links` | any | Rings sharing infrastructure or money flows |
| GET | `/api/rings/export.csv` | analyst | Export |
| POST | `/api/rings/detect` | admin | Re-run ring detection |
| GET | `/api/models`, `/api/models/{name}` | any | Metrics, curves, importance, training history |
| GET | `/api/models/drift` | any | PSI drift per feature |
| GET | `/api/models/feedback-summary` | any | Analyst feedback vs model scores |
| GET / PATCH | `/api/alerts`, `/api/alerts/{id}` | any / analyst | Alert queue and triage |
| GET | `/api/alerts/stats`, `/api/alerts/export.csv` | any / analyst | Statistics and export |
| GET / POST / PATCH | `/api/cases`, `/api/cases/{id}` | any / analyst | Case management |
| POST | `/api/cases/{id}/notes` | analyst | Add a note |
| GET | `/api/health` | public | Liveness and readiness |
| GET | `/api/system/status` | any | Engine, database, counts, versions |
| GET / PUT | `/api/settings` | any / admin | Thresholds and production model |
| GET | `/api/audit` | admin | Audit log |

</details>

Example:

```bash
TOKEN=$(curl -s localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"analyst@fraudnet.local","password":"<your .env password>"}' | jq -r .access_token)

curl -s localhost:8000/api/transactions/score -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"tx_type":"transfer","src_account":"ACC-005237","dst_account":"ACC-000010","amount":4800,"device_id":"DEV-NEW-1","ip_address":"185.220.101.4"}'
```

## 20. Screenshots

All screenshots are genuine captures of the running application with the bundled synthetic data, taken at 1440 × 900.

| | |
|---|---|
| **Landing / sign-in**<br/><img src="docs/screenshots/01-landing-login.png" alt="Landing and sign-in" /> | **Fraud intelligence dashboard**<br/><img src="docs/screenshots/02-dashboard.png" alt="Dashboard" /> |
| **Fraud network explorer**<br/><img src="docs/screenshots/04-network-explorer.png" alt="Network explorer" /> | **Fraud ring investigation**<br/><img src="docs/screenshots/06-ring-investigation.png" alt="Ring investigation" /> |
| **Account risk profile**<br/><img src="docs/screenshots/07-account-profile.png" alt="Account profile" /> | **Explainable AI**<br/><img src="docs/screenshots/08-explainability.png" alt="Explainability" /> |
| **Model comparison laboratory**<br/><img src="docs/screenshots/09-model-lab.png" alt="Model lab" /> | **Alerts and case management**<br/><img src="docs/screenshots/10-alerts-cases.png" alt="Alerts and cases" /> |
| **Transaction explorer**<br/><img src="docs/screenshots/03-transactions.png" alt="Transactions" /> | **Fraud rings**<br/><img src="docs/screenshots/05-fraud-rings.png" alt="Fraud rings" /> |
| **Settings and system**<br/><img src="docs/screenshots/11-settings-system.png" alt="Settings" /> | |

## 21. Sample outputs

**Analyst narrative** for account `ACC-005216`, as generated by `GET /api/accounts/ACC-005216/explanation?model=graphsage` (see the Explainability screenshot):

> 1. ACC-005216 has a CRITICAL fraud risk score of 95% from the GraphSAGE model.
> 2. The biggest drivers of this score are: deposits received (7); share of incoming transfers moved out again within 24 hours (100%); cash withdrawals (0).
> 3. …
> 4. It shares 3 device(s) with 7 other account(s), which is unusual outside a household.
> 5. It is directly connected to 7 other high-risk account(s), e.g. ACC-005213, ACC-005211, ACC-005212.
> 6. It belongs to RING-001 (8 accounts, ring score 97/100) showing: shared devices, shared IP addresses, circular money flow, rapid pass-through of funds, fan-out to mule accounts, collection hub, structured cash deposits.
> 7. The graph attention model focused most on ACC-005210 (received money from this account), ACC-005213 (sent money to this account).
> 8. This is decision support, not a verdict: an analyst should review the evidence before taking action.

**Ring evidence** (`RING-001`, abridged):

- **Score and size:** 97/100, critical; 8 accounts; 58 suspicious transactions worth US$60.2k, from 7 to 14 April 2026.
- **Typologies:** 7 independent typologies detected.
  - **Shared devices:** DEV-06496 (7 members), DEV-06494 (6), DEV-06495 (3).
  - **Circular money flow:** 11 cycles, the longest being 6 accounts.
  - **Rapid pass-through:** 7 members forwarded funds within 24 h (median 6.8 h).
  - **Shared IP addresses:** 2 VPN IPs, used by 8 and 7 members.

**Live scoring.** A US$4,800 transfer from a flagged account, on a new device, scored 0.744 with the reasons *sender risk, amount anomaly, new device*. It raised a *High* alert immediately, about 3 s after submission.

## 22. Model evaluation results

These are the real results from run `run-20261212-005541`, produced by `python -m app.cli bootstrap` on Windows 11 with a CPU (246 s of training). They are stored in [`backend/artifacts/metrics.json`](backend/artifacts/metrics.json).

The test set is **662 held-out accounts whose first activity came after both cut-offs** (47 fraud, 7.1%). A random classifier would score a PR-AUC of 0.071.

| Model | PR-AUC | ROC-AUC | Precision | Recall | F1 | FPR | FNR | Val PR-AUC |
|---|---|---|---|---|---|---|---|---|
| Logistic Regression + SMOTE | 0.772 | 0.959 | 0.771 | 0.574 | 0.659 | 1.3% | 42.6% | 0.599 |
| Random Forest | 0.891 | 0.985 | 0.941 | 0.681 | 0.790 | 0.3% | 31.9% | 0.671 |
| Random Forest + graph features | **0.965** | **0.996** | 0.878 | 0.915 | **0.896** | 1.0% | 8.5% | 0.822 |
| **GraphSAGE** (production) | 0.960 | 0.992 | 0.833 | **0.957** | 0.891 | 1.5% | **4.3%** | **0.857** |
| GAT | 0.960 | 0.995 | **0.950** | 0.809 | 0.874 | 0.3% | 19.1% | 0.845 |

**Confusion matrices (test):**

| Model | TP | FP | FN | TN |
|---|---|---|---|---|
| Logistic Regression | 27 | 8 | 20 | 607 |
| Random Forest | 32 | 2 | 15 | 613 |
| RF + graph | 43 | 6 | 4 | 609 |
| GraphSAGE | 45 | 9 | 2 | 606 |
| GAT | 38 | 2 | 9 | 613 |

**Reading these honestly:**
- **Graph information is the big win.** Recall rises from 0.68 (behavioural Random Forest) to 0.92–0.96 at a similar false-positive rate.
- **RF + graph features and the GNNs are statistically tied on PR-AUC.** With 47 positive cases, a difference of about 0.01 is within noise.
- **GraphSAGE was chosen on validation PR-AUC, not on test.** It misses the fewest fraud accounts (2 of 47).
- **GAT is the most precise model** (2 false positives) but misses more fraud. Its threshold was tuned on a validation set with only 20 positive cases.

**Ring detection** is evaluated against the synthetic ground truth. A detected ring "matches" a true ring when the Jaccard similarity of their member sets is at least 0.5.

| Scope | True rings | Detected rings | Ring precision | Ring recall | Member precision | Member recall |
|---|---|---|---|---|---|---|
| All rings (includes in-sample accounts) | 60 | 66 | 0.803 | 0.883 | 0.809 | 0.982 |
| Test-period rings (out-of-sample) | 6 | 3 | 1.000 | 0.833 | 0.920 | 1.000 |

The two test-period columns are counted differently:
- **Detected rings** counts only detected rings made *mostly* of test-period accounts.
- **Recall** counts a true test-period ring as found if *any* detected ring matches it. Some test rings also contain "sleeper" accounts opened before the cut-off, so they match rings that are not counted as test-period rings.

## 23. Testing

```bash
cd backend && pytest -q       # 33 passed (16 ML + 17 API)
ruff check . && ruff format --check .
cd frontend && npm run build  # strict type-check + production build
```

What is covered:
- **Leakage guards:** future transactions are ignored, and labels hide fraud not yet observable.
- **Rings:** a planted ring is detected, and a dense group with no typology evidence is *not* a ring.
- **Security:** RBAC, auth failures, SQL-injection inputs, CSV formula neutralisation and upload rejection.
- **Workflows:** the end-to-end alert → case → close workflow and live scoring.

CI runs all of this, plus both Docker builds, on every push. Details are in [TESTING.md](TESTING.md).

## 24. Deployment

The project is **ready to deploy but not deployed**. No public URL is claimed.
- **Recommended:** a single VM running `docker compose up -d` behind a TLS reverse proxy.
- **Managed hosting:** step-by-step guides for **Render**, **Railway** and **Vercel** (frontend only), plus a post-deployment security checklist, are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- **Resources:** about 2 GB of RAM for the API (up to about 3 GB during the one-off training), plus PostgreSQL.

## 25. Limitations

- **Synthetic data.** The generator includes deliberate confounders (households, CGNAT/VPN IPs, payroll hubs, gamblers, night owls, account takeover, sleeper and careful rings), but real fraud is more varied. These metrics demonstrate the method, not production performance on bank data.
- **Small test set.** 47 positive accounts means wide confidence intervals; model differences of about 0.01 are not significant.
- **Micro-batch, not streaming.** Each batch rescores the whole graph (about 3 s for 180k transactions). That works at demo scale; production would need incremental or sampled inference and a message broker.
- **Ring detection depends on model risk.** Rings whose members all score low can be missed, and Louvain can split or merge rings that share infrastructure.
- **GNN explanations are approximate.** Gradient × input and attention are local and associative; they are not causal.
- **Single-tenant demo security.** There is no SSO, MFA or field-level encryption, and no data-retention controls.

## 26. Future improvements

- Incremental, mini-batch GNN inference (neighbour sampling) and a Kafka or Redpanda event stream.
- Temporal GNNs (TGN, TGAT) that use edge timestamps directly.
- Retraining from analyst feedback (active learning), with model versioning and A/B comparison.
- GNNExplainer or PGExplainer subgraph explanations, plus counterfactual explanations.
- Evaluation on public benchmarks (Elliptic, IBM AML) alongside the synthetic data.
- Generated SAR / STR reports, SSO with MFA, and a multi-tenant data model.

## 27. Contributing

1. Fork the repository and create a feature branch.
2. Backend: `ruff check . && ruff format . && pytest -q`. Frontend: `npm run build`.
3. Keep metrics honest: anything shown as a result must come from `metrics.json` or a reproducible script.
4. Never commit `.env`, model weights, databases or real customer data.
5. Open a pull request that describes the change and how you tested it. CI must pass.

## 28. License

[MIT](LICENSE) © 2026 FraudNet AI contributors.
