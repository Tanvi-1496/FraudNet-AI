# Progress

_Last updated: 2026-12-12_

## Completed (verified)

- **Planning:** repository initialised; plan in [PROJECT_PLAN.md](PROJECT_PLAN.md).
- **Synthetic data:** generator with 4 ring typologies, 60 ground-truth rings and realistic confounders. Seeded and reproducible: 5,340 accounts, 488 fraud, 179,290 transactions.
- **Validation:** CSV validation and cleaning; snapshot feature engineering (23 behavioural + 8 graph features); heterogeneous graph builder.
- **Models:** temporal inductive split and five models (LR + SMOTE, RF, RF + graph, GraphSAGE, GAT). Real metrics are in `backend/artifacts/metrics.json`. GraphSAGE is the production model, chosen on validation PR-AUC.
- **Rings and explanations:** ring detection with typologies, scoring, a watchlist, evaluation, links and path tracing. Explainability: SHAP, linear, saliency, attention, graph evidence and narrative.
- **Backend:** FastAPI with JWT, RBAC, audit log, alerts, cases, feedback, settings, drift, uploads and micro-batch scoring. Alembic migrations.
- **Frontend:** React frontend with all ten views. It builds with strict TypeScript and was run against the live API.
- **Tests:** 33 backend tests pass; ruff lint and format are clean.
- **Delivery:** Dockerfiles, Docker Compose (PostgreSQL), and GitHub Actions CI.
- **Docs:** ARCHITECTURE.md, TESTING.md, CHANGELOG.md, docs/DEPLOYMENT.md.

- Docker Compose verified end to end: PostgreSQL, in-container training, nginx proxy, all services healthy.
- 11 genuine screenshots in `docs/screenshots/`, and a full README with real metrics.

- Final audit: tests, lint, a secret scan and a frontend build all pass. GitHub Actions passed on commit `87a97aa`.
- Release ZIP `FraudNet-AI-v1.0.0.zip` built from git (no secrets, venv, node_modules or model weights).

## Remaining

- Nothing required. Optional: deploy to a cloud host (needs your account; see docs/DEPLOYMENT.md).

## Known issues / limitations

- A full rescore per micro-batch (~3 s) is fine for a demo, but production would need incremental scoring.
- The test split has 47 fraud accounts, so small metric differences between models are within noise.

## Deployment status

Not deployed to any cloud. Local Docker Compose instructions are in the README; cloud steps are in docs/DEPLOYMENT.md.
