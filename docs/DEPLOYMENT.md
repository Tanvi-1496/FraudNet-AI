# Deployment guide

> FraudNet AI has **not** been deployed to any public cloud by the author of this repository. This guide describes how to do it. Everything below except the cloud sign-up steps can be run from this repository as-is.

## Resource profile

| Component | Needs |
|---|---|
| Backend | Python 3.12, about 1.5 GB RAM at steady state; up to about 3 GB during the one-off model training on first start. CPU only. |
| Database | PostgreSQL 14+ (about 200 MB of data for the demo dataset) |
| Frontend | Static files (about 1.2 MB). Any static host or the provided nginx image. |

Training on first start takes several minutes on 2 vCPUs. A persistent volume for `/app/artifacts` means it happens only once.

## Option A — single VM with Docker Compose (recommended)

Any VM with Docker works, for example a 2 vCPU / 4 GB droplet, EC2 `t3.medium` or Azure `B2s`.

1. Install Docker and the Compose plugin.
2. Clone the repository, then create and fill in `.env`:

   ```bash
   git clone https://github.com/Tanvi-1496/FraudNet-AI.git && cd FraudNet-AI
   cp .env.example .env
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as JWT_SECRET
   # set POSTGRES_PASSWORD and ADMIN_/ANALYST_/VIEWER_PASSWORD to strong values
   ```

3. Start the stack:

   ```bash
   docker compose up -d --build
   docker compose logs -f backend    # wait for "Application startup complete"
   ```

4. Put a TLS-terminating reverse proxy (Caddy, Traefik or a cloud load balancer) in front of port `8080`.
5. Set `CORS_ORIGINS` in `docker-compose.yml` to your public origin.

## Option B — Render (managed)

1. **PostgreSQL.** Create a Render PostgreSQL instance and copy its *internal* connection string. Change the scheme to `postgresql+psycopg://`.
2. **Backend.** New **Web Service** → *Docker*:
   - root directory: `backend`
   - instance: at least 2 GB RAM
   - persistent disk mounted at `/app/artifacts`
   - environment variables: `ENVIRONMENT=production`, `DATABASE_URL`, `JWT_SECRET`, `CORS_ORIGINS=https://<frontend-host>`, and the `ADMIN_*`, `ANALYST_*` and `VIEWER_*` variables
   - health-check path: `/api/health`
3. **Frontend.** Either of these works:
   - **Static Site:** root `frontend`, build command `npm ci && npm run build`, publish directory `dist`. Set `VITE_API_URL=https://<backend-host>` at build time. Add a rewrite `/* → /index.html`.
   - **Docker web service** from `frontend/`. Edit `nginx.conf` so `proxy_pass` points at the backend URL.

## Option C — Railway

1. Create a project with a PostgreSQL plugin.
2. Add a service from this repo with root `backend`. Railway detects the Dockerfile.
3. Add a volume at `/app/artifacts` and the same variables as on Render. Use `${{Postgres.DATABASE_URL}}` with the `+psycopg` scheme.
4. Add a second service with root `frontend`, or deploy `frontend/` to Vercel (option D).

## Option D — Vercel for the frontend only

1. Import the repository and set the root directory to `frontend`. The framework is Vite.
2. Set `VITE_API_URL=https://<your-backend>`.
3. Add `vercel.json` with a SPA rewrite: `{ "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }] }`.
4. Add the Vercel origin to the backend's `CORS_ORIGINS`.

Hugging Face Spaces is not a good fit: the app needs PostgreSQL and a persistent volume. It would work only with a Docker Space plus an external database.

## Post-deployment checklist

- [ ] `GET /api/health` returns `{"status":"ok","database":true,"engine_ready":true}`.
- [ ] Sign in with each demo role, then change or remove the demo users (`python -m app.cli create-user …`).
- [ ] `ENVIRONMENT=production`. The app refuses to start with the default JWT secret.
- [ ] HTTPS only. Restrict `CORS_ORIGINS` to the real frontend origin.
- [ ] Back up the PostgreSQL volume.
- [ ] Real data must **not** be loaded into the demo. It ships with synthetic data and has no data-protection controls beyond RBAC and the audit log.
