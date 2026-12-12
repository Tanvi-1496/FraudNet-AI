# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] — 2026-12-12

### Added

#### Data and features
- Seeded synthetic data generator with:
  - customers, accounts, devices, IPs, merchants and transactions;
  - four ring typologies: circular flow, fan-out mules, pass-through chains, smurfing;
  - realistic confounders: households, CGNAT/VPN IPs, payroll hubs, gamblers, night owls, cash users, account takeover, sleeper accounts and careful rings.
- CSV validation and cleaning with per-row rejection reasons.
- 23 behavioural and 8 graph features, all computed as of a cut-off.
- Heterogeneous graph snapshots (PyTorch Geometric `HeteroData`).

#### Models
- Temporal inductive train / validation / test split, with "label known at cut-off" semantics.
- Five models:
  - Logistic Regression with SMOTE
  - Random Forest
  - Random Forest with graph features
  - GraphSAGE and GAT, trained with focal loss
- Evaluation: precision, recall, F1, PR-AUC, ROC-AUC, confusion matrix, FPR and FNR, plus PR and ROC curves.

#### Fraud rings
- Ring detection: Louvain communities over an evidence graph, eight typology detectors, a ring score and a ring / watchlist decision.
- Ring evaluation against ground truth (synthetic data only), overall and for the test period.
- Ring-to-ring links and time-respecting money-flow tracing.

#### Explainability
- TreeSHAP, linear contributions, GNN gradient×input, GAT attention neighbours, graph evidence and a plain-English narrative.

#### Backend
- FastAPI backend: JWT authentication, bcrypt, RBAC, audit log, structured errors, security headers, CORS, CSV export with formula-injection protection, and secure CSV upload.
- Near-real-time micro-batch scoring engine. Live and uploaded transactions are scored and raise alerts.
- Alerts and case management with notes and resolutions, analyst feedback, settings, drift monitoring (PSI), system status.
- SQLAlchemy models with Alembic migrations, for PostgreSQL (Docker) or SQLite (local).

#### Frontend
- React + TypeScript + Tailwind dashboard with ten views:
  - login
  - dashboard
  - transaction explorer
  - network explorer
  - ring investigation
  - accounts and account profile
  - explainability
  - model lab
  - alerts and cases
  - settings and system

#### Delivery
- Docker images (CPU PyTorch backend, nginx frontend), Docker Compose with PostgreSQL, and a GitHub Actions CI workflow.

### Fixed during development
- Synthetic data was initially too easy (Random Forest test PR-AUC 0.99). Confounders and sleeper accounts were added so the results look realistic.
- Ring-hop timestamps are now exact fractional days, so flows keep their order.
- Bootstrap now retrains when model weights are missing, not only when `metrics.json` is missing. Weights are not committed to git.
- The network overview lays out each connected component separately and packs them in rows, instead of one spread-out layout.
- The explanation narrative counts distinct accounts, with no duplicates.
- Alert and case filter dropdowns have fixed widths; acronyms (IP, KYC, PSI, AUC) are capitalised in labels.
