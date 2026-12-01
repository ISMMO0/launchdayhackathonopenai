# Deploying FirstLaunch

Nothing is deployed yet. The Aiven database is ready: the tables (`pg-0001` to `pg-0003`) and the LangGraph checkpoint tables were created in `fieldwork-pg` (`defaultdb`).

## Recommended: everything on Aiven (one container)

```
Browser ──HTTPS──► Aiven Runtime app (Dockerfile at the repo root)  ──DATABASE_URL──►  Aiven for PostgreSQL (fieldwork-pg)
                   React build + FastAPI + agents, one process, port 8000
```

The root `Dockerfile` builds the React app and serves it from FastAPI together with the API. There is one HTTPS address, so cookies stay first-party and no proxy or CORS setup is needed. Aiven terminates TLS and forwards traffic to port 8000.

Steps in the Aiven console (project `fieldwork`):

1. **Runtime → Deploy application → Deploy from GitHub.**
   - Repository: `ISMMO0/launchdayhackathonopenai`, branch `main`.
   - Manifest: select the root **`Dockerfile`**, not `backend/Dockerfile`.
   - Port: **8000** (read from `EXPOSE`).
   - Choose the app plan. The platform trial has ended, so this is paid; check the price before confirming.
2. **Connected services → Connect service → `fieldwork-pg`**, with the variable name **`DATABASE_URL`**. Aiven then supplies the database address, so there is no password to copy.
3. **Environment variables.** Mark keys as *secret*.

   | Variable | Kind | Value |
   | --- | --- | --- |
   | `OPENAI_API_KEY` | secret | Production OpenAI key |
   | `CODEX_API_KEY` | secret | For MVP website builds |
   | `CODEX_MODEL` | variable | Same value as in your local `.env` |
   | `MOLLIE_API_KEY` | secret | `test_…` until live payments are reviewed |
   | `PUBLIC_APP_URL` | variable | The app's own `https://…` address from *Connection information*. Mollie redirects there, and it makes session cookies Secure. |
   | `GEOCODER_URL`, `GEOCODER_USER_AGENT` | variable | Optional map lookups (Nominatim policy: identify the app and a contact) |
   | `RESEARCH_RUNS_PER_DAY`, `WEBSITE_BUILDS_PER_DAY`, `CHAT_MESSAGES_PER_HOUR`, `AUTH_ATTEMPTS_PER_15_MINUTES`, `MAX_ACTIVE_RUNS` | variable | Optional; defaults 5, 3, 30, 10, 3 |

   `RESEARCH_MODE=live` is already set in the image.
4. Pushing to GitHub does **not** redeploy automatically. Use **Overview → Actions → Deploy latest commit**. Changing ports or variables redeploys the last deployed commit.
5. Open the app's address, create your account, and run one live research, one chat question and one MVP build.
6. In Mollie, a test checkout should return to `PUBLIC_APP_URL`, and the webhook `PUBLIC_APP_URL/api/billing/webhook` should reach the app.

Still to confirm on Aiven, because the Runtime docs don't say:
- whether an app stays always on (research runs take minutes in the background);
- request time limits;
- the CPU and memory of each plan.

Keep a **single replica**: chat locks, cancellation and the scheduler live in one process.

## Alternative: Vercel frontend + separate backend

- `frontend/vercel.json` deploys the static site and forwards `/api/*` to a backend host. Replace `REPLACE-WITH-BACKEND-HOST` with that host.
- `backend/Dockerfile` is an API-only container for Render, Railway or Fly.io. Use one always-on instance and the same variables as above, with `PUBLIC_APP_URL` set to the Vercel address.

## Known limits

- **Accounts are basic.** There is no email verification and no password reset yet.
- **Address-based sign-in throttling trusts `X-Forwarded-For`** (uvicorn runs with `--forwarded-allow-ips '*'`). The per-email limit still applies.
- **Plan limits are not enforced.** Quotas are the same for every account, whatever its Mollie plan.
- **Old local projects don't follow.** SQLite projects are not copied to Aiven. `python -m launchday.cli claim-projects EMAIL` only assigns projects that are already in the database.
