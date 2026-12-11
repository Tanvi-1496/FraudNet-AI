# Progress

_Last updated: 2026-12-12_

## Completed (verified)
- Repository initialised; plan written ([PROJECT_PLAN.md](PROJECT_PLAN.md)).
- Synthetic data generator with 4 fraud typologies, 48 ground-truth rings and 7 kinds of confounder; seeded and reproducible (run checked: 5,261 accounts, 412 fraud, 167,941 transactions).
- Transaction validation / cleaning module for CSV uploads.
- Snapshot feature engineering (23 behavioural + 8 graph features), checked against generated data.

## In progress
- Heterogeneous graph builder (PyG) and graph analytics (NetworkX).
- Model training: Logistic Regression + SMOTE, Random Forest, RF + graph features, GraphSAGE, GAT. First training run under way.

## Remaining
Ring detection, explainability, FastAPI backend, database + migrations, React frontend, tests, Docker, CI, screenshots, README, ZIP.

## Tests
None yet.

## Known issues
- Docker engine not running on the development machine.

## Deployment status
Not deployed.
