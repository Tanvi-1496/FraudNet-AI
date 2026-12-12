# Testing

## Automated tests

```bash
cd backend
pytest -q            # 33 tests, about 1 minute on a laptop CPU
ruff check .         # lint
ruff format --check .
```

```bash
cd frontend
npm run build        # strict TypeScript type-check (tsc -b) and production build
```

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request. It has three jobs:

| Job | What it runs |
|---|---|
| backend | ruff, then pytest, on Python 3.12 with CPU PyTorch |
| frontend | `npm ci` and `npm run build` |
| docker | builds both images |

The API tests use a temporary SQLite database and a reduced synthetic dataset:
- 900 customers and 16 rings
- 30 GNN training epochs

The full pipeline (bootstrap, training, scoring, rings, API) therefore runs end-to-end in CI without PostgreSQL.

### ML library (`tests/test_ml.py`, 16 tests)

| Area | What is verified |
|---|---|
| Synthetic data | Same seed gives identical data. Schema, ground-truth labels and ring membership are consistent. |
| Validation | Bad rows are rejected with reasons. IDs and IPs are checked, duplicates removed, defaults filled, mixed timestamp formats parsed. A missing required column is a hard error. |
| Leakage | Snapshot features ignore transactions after the cut-off. Labels hide fraud that is not yet observable. Transaction rules use no look-ahead. |
| Features / graph | Feature columns are present. The hetero graph has the expected node types, relations and reverse edges. |
| Models | GNN forward and backward pass works. Focal loss down-weights confident correct predictions. Metrics and the best-F1 threshold are correct on known inputs. |
| Rings | A planted ring (circular flow on a shared device) is detected. A dense group with no typology evidence is **not** called a ring. Reason bitmasks decode correctly. |

### API (`tests/test_api.py`, 17 tests)

| Area | What is verified |
|---|---|
| Auth | `/api/health` is public. Other endpoints need a token. Bad passwords and bad tokens give 401. |
| RBAC | A viewer cannot change alerts, settings or the audit log. An analyst cannot reach admin endpoints. |
| Security | SQL-injection strings in filters are inert. Validation errors use the structured error format. CSV exports neutralise `=`, `+`, `-` and `@` formulas. Non-CSV uploads are rejected. |
| Consistency | Dashboard totals match the database. |
| Features | Account profile, explanation and network. Rings and model metrics. Graph endpoints. |
| Workflows | Live scoring inserts and scores a transaction. CSV upload validation and ingestion. Alert → case → note → close (closing requires a resolution). Settings and audit trail. Analyst feedback. |

## Manual verification performed

These checks were run on Windows 11 with Python 3.14 and Node 24:

- `python -m app.cli bootstrap` on SQLite: 5,340 accounts, 179,290 transactions, 66 rings, 273 alerts, 3 users, in 57 s.
- Smoke test of every API endpoint against the bootstrapped database. All returned 200.
  - Dashboard: about 0.3 s.
  - Graph statistics: about 6 s on first call, then cached.
  - Explanations: 0.3–1.5 s.
  - A live-scored transaction: about 3 s end to end, including a full rescore.
- `npm run build`: passes with strict TypeScript.
- The frontend was run against the live API in a browser, and the login page was checked.
- Docker Compose: see the "Docker" section of `README.md` for what was verified.

## Model evaluation is not a unit test

Model quality is measured by `python -m fraudnet.pipeline --out artifacts` and by `bootstrap`. Both write `artifacts/metrics.json`, which the Model Lab page and the README read.

The test set has only 47 fraud accounts. Differences of about 0.01 PR-AUC between models are therefore within noise.

All data is **synthetic**. The metrics show that the pipeline works on a realistic, deliberately confounded simulation. They are not a claim about performance on real bank data.
