# Deploying FirstLaunch

Nothing here has been deployed yet. This is the checklist for the first deployment.

```
Browser ──► Vercel (React build, frontend/)  ──/api/*──►  Backend container (backend/Dockerfile)  ──►  Aiven PostgreSQL
                                                          FastAPI + agents, one process                (DATABASE_URL)
```

- **Frontend on Vercel.** Static Vite build. `frontend/vercel.json` forwards `/api/*` to the backend, so the browser only talks to the Vercel domain. Session cookies stay first-party and no CORS setup is needed.
- **Backend on one always-on container** (Render, Railway, Fly.io or similar). Research runs take minutes and run in the background inside the API process, so the backend cannot run as Vercel serverless functions.
- **Aiven PostgreSQL** holds all business data and LangGraph checkpoints.

## 1. Backend

1. Create a web service from `backend/Dockerfile` (root directory `backend`). Use **one instance** with autoscaling off, on a plan that does not sleep.
2. Set the environment variables below in the host's dashboard, never in the repository.
3. Use `/api/config` as the health check path.
4. On the first start, the tables are created in Aiven (`pg-0001_schema`, `pg-0002_accounts`, `pg-0003_usage`) and the checkpoint tables are set up.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Aiven service URI, `postgresql://…?sslmode=require` |
| `RESEARCH_MODE` | `live` |
| `OPENAI_API_KEY` | Production key |
| `CODEX_API_KEY`, `CODEX_MODEL` | For MVP website builds |
| `PUBLIC_APP_URL` | The public **Vercel** URL, `https://…`. Mollie redirects there, and it also makes session cookies Secure. |
| `MOLLIE_API_KEY` | `test_…` until live payments are reviewed; leave `MOLLIE_LOCAL_TEST_MODE` unset |
| `GEOCODER_URL`, `GEOCODER_USER_AGENT` | Optional map lookups (Nominatim policy: identify the app and a contact) |
| `RESEARCH_RUNS_PER_DAY`, `WEBSITE_BUILDS_PER_DAY`, `CHAT_MESSAGES_PER_HOUR`, `AUTH_ATTEMPTS_PER_15_MINUTES`, `MAX_ACTIVE_RUNS` | Optional; defaults 5, 3, 30, 10, 3 |

## 2. Frontend

1. In `frontend/vercel.json`, replace `REPLACE-WITH-BACKEND-HOST` with the backend's host name, then commit.
2. Import the repository in Vercel with root directory `frontend`. The framework, build command and output directory come from `vercel.json`. No environment variables are needed.

## 3. After the first deploy

- Create your account in the app.
- To move old local projects, export them separately. A fresh Aiven database starts empty: SQLite projects are not copied, and `claim-projects` only assigns projects that are already in the database.
- In the Mollie dashboard, check that a test checkout returns to the Vercel URL and that the webhook (`https://<vercel-url>/api/billing/webhook`, forwarded to the backend) reaches the server.
- Run one live research, one chat question and one MVP build, then check the per-account limits.

## Known limits

- **One backend process.** Running more instances would break the in-memory chat lock and cancellation, and would run the scheduler twice.
- **Address-based throttling trusts `X-Forwarded-For`.** The Dockerfile starts uvicorn with `--forwarded-allow-ips '*'`. A client that reaches the backend host directly can forge its address. The per-email sign-in limit still applies. If the host supports it, accept traffic only from Vercel, or narrow `--forwarded-allow-ips`.
- **Accounts are basic.** There is no email verification and no password reset yet.
- **Plan limits are not enforced.** Quotas are the same for every account, whatever its Mollie plan.
