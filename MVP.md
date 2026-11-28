# FirstLaunch

FirstLaunch takes a business idea and location through a Scout, up to five competitor Researchers, and one Analyst. The report keeps a source and evidence note with each finding, shows sourced map pins when available, and labels suggested market gaps and next steps as analysis.

## Run the demo

Use Python 3.11+, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Node 20.19+ or 22.12+. From the repository root:

```sh
./run-demo
```

Open http://127.0.0.1:8000, pick the **Try** example, and select **Run agents**. You can use `PORT=8001 ./run-demo` to pick another port. Coffee-shop and SaaS ideas use fictional fixtures; other ideas use the New York museum fixture. The app and report show Demo. The fixture coordinates come from the linked place pages, and fixtures have no live retrieval timestamp. This mode runs without OpenAI or the geocoder. The geographic basemap still loads from OpenStreetMap over the network.

`backend/.data/research.sqlite3` is shared by the API and local MCP. Reports and activity survive browser refresh and server restart. Set `RESEARCH_DB` to an absolute path to keep demo and live data in different files, or to use a temporary workspace.

## Run live research

```sh
cp backend/.env.example backend/.env
# Set OPENAI_API_KEY in backend/.env locally.
npm --prefix frontend ci
npm --prefix frontend run build
uv run --directory backend --locked uvicorn launchday.main:app --host 127.0.0.1 --port 8000
```

The app defaults to live. A missing key disables the form and returns HTTP 503 on a research request. The backend uses the official OpenAI Python SDK and Responses API. The default `gpt-5.4-mini` supports Responses, hosted `web_search`, and structured outputs. Override the model for each stage through `OPENAI_SCOUT_MODEL`, `OPENAI_RESEARCH_MODEL`, or `OPENAI_ANALYST_MODEL`. Stage calls use low reasoning effort. Live credentials are needed to verify the hosted integration end to end. [Model capabilities](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Web search](https://developers.openai.com/api/docs/guides/tools-web-search) · [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

Only one run can be active at a time. Each run makes at most ten Responses calls, with at most three active researchers and at most three hosted tool calls per search response. SDK retries are off. The idea and location are sent to OpenAI in live mode. Use public market descriptions that you are comfortable sharing with the service.

A finding's source URL must match a URL reported by OpenAI for that research response. The app records whether OpenAI reported opening the page or surfaced the URL in search, and the time that evidence reached the app. It stores a source-provided date only when reported. Evidence notes are model paraphrases. Read the linked page to check each claim, especially prices and ratings that can change. Analysis links back to stored findings and can be missing when evidence is sparse.

### Live map coordinates

Live pins require optional geocoding. Configure `GEOCODER_URL` with the absolute search URL of a Nominatim-compatible endpoint and set `GEOCODER_USER_AGENT` to identify the app and operator contact. Only an address with an eligible location finding is queried, and only an exact house number, street, locality, country, and supplied postcode match yields a pin. Each pin links to its OpenStreetMap object. Unmatched, ambiguous, online-only, and ungeocoded competitors remain in the report.

Operators choosing the public OpenStreetMap Foundation geocoder must read its [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/). The integration is for occasional founder-initiated research with public business addresses. It sends at most one geocoding request per second across the running app, identifies the app, caches returned results in SQLite, and allows changing the endpoint. Use a compatible private endpoint if public service terms or traffic limits do not fit your use. The default Leaflet basemap displays attribution and uses browser tile caching. Change `MAP_TILE_URL` and `MAP_TILE_ATTRIBUTION` together if switching providers, and follow the provider's tile policy. [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/)

## Build a website from a report

Opening a finished report with saved findings starts a website build. FirstLaunch shows its progress and saves the resulting preview beside the report. Demo projects build locally.

For live reports, set `CODEX_API_KEY` in the ignored `backend/.env` or the server environment, then restart FirstLaunch in live mode. Use a Platform application key with `api.agents.read`, `api.agents.write`, and `api.responses.write` access. `CODEX_MODEL` selects the model for this step. `OPENAI_API_KEY` powers Scout, Researchers and Analyst independently. [Agents API quickstart](https://developers.openai.com/api/docs/guides/agents-api/quickstart)

FirstLaunch sends the business idea, location, findings and analysis to a managed Codex session. New builds include a hero, project overview, benefits, pilot offer, steps, FAQ and signup section. FirstLaunch validates the structured copy and renders it in a built-in React layout. Previously saved previews still open. The preview signup is simulated.

## Connect a local MCP client

Start FirstLaunch at least once to initialize its database. Configure a **stdio** MCP server with command `uv` on PATH and these arguments:

```json
["run", "--directory", "/absolute/path/to/fieldwork/backend", "--locked", "python", "-m", "launchday.mcp_server"]
```

Pass the same absolute `RESEARCH_DB` to your MCP client if the web app uses a custom database. Tools are `list_projects(limit, offset)` and `get_project(project_id)`; both query the same repository as the API. The MCP connection opens SQLite read-only and has no HTTP listener. Launch the web app on loopback for local use. The review preview should use its own demo database.

## Verify and develop

```sh
uv sync --directory backend --locked
uv run --directory backend --locked pytest -q
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

For Vite hot reload, start the FastAPI command above on port 8000 and run `npm --prefix frontend run dev` in another terminal.

## Ask about a project

Open a project from the research library and scroll to **Ask about this project** at the bottom. No extra setup: the chat uses the same SQLite database and, in live mode, the same `OPENAI_API_KEY`. `OPENAI_CHAT_MODEL` (default `gpt-5.4-mini`) and `CHAT_CACHE_TTL_SECONDS` (default 86400) are optional.

Each answer is labelled *From saved project data*, *New web research* or *No evidence found*, plus *Cached answer* when an identical earlier question was reused. A question costs at most two model calls: one over saved data and, only if that cannot answer, one web search limited to two tool calls. Questions about what you entered (for example your budget) or what the plan recommends are answered from the saved brief and plan, cited as *your input* or *plan hypothesis*. Sourced web notes are saved to the project and reused. **Add this answer to plan**, or typing "Add this information to the business plan", appends a new plan revision with the answer as a supplemental research note; earlier revisions stay as they were.

In demo mode the chat is offline: answers come from the fictional fixtures and no web search runs. The live chat calls are covered by mocked tests only and have not been run against the real API.

## Storage and next step

The MVP uses one API process with one SQLite database and a WAL. Progress and findings are committed before the API returns them. The browser polls only while it has an active run to follow. On shutdown or after a restart, unfinished runs are marked interrupted and any saved findings stay available. Starting another run is an explicit user action.

For PostgreSQL, create versioned migrations from the current schema, preserve project and run UUIDs and fact/event IDs, and backfill projects, runs, companies, links, facts and events in foreign-key order. Convert embedded provenance and analysis to JSONB, reset identity sequences, and preserve unique normalized company domains. Port the transaction that admits one active run to a PostgreSQL row or advisory lock, then verify API and MCP behavior against the migrated data before switching both clients.

## Orchestration upgrade (backend)

The backend now runs an explicit LangGraph workflow (Qualifier → Scout → parallel Researchers → Analyst → Strategist → Planner) and saves a detailed launch-plan Markdown as a downloadable revision. Watcher and Upgrader jobs refresh evidence through the API or CLI; scheduling is off by default and opt-in per project.

```sh
curl -s -X POST localhost:8000/api/projects -H 'content-type: application/json' \
  -d '{"idea": "I want to open a coffee shop", "location": "Lyon"}'
curl -s localhost:8000/api/projects/$ID/plan.md -o launch-plan.md
```

See [docs/ORCHESTRATION.md](docs/ORCHESTRATION.md) for the workflow diagram, routes, skill map, change-detection rules, scheduling, the PostgreSQL/Aiven checkpoint setting, and what is and is not tested. The UI submits the full query to the qualifier, supports clarification answers, displays all planning stages, and links to the Markdown plan. Live OpenAI research and PostgreSQL checkpoints are untested without credentials.


## Mollie billing

The offer catalogue is defined in `backend/launchday/billing.py`. Starter is €9/month for up to 3 active projects and includes the full research team, downloadable launch plans, saved-findings chat, one Codex-built MVP landing page per project, and on-demand evidence upgrades. Pro is €20/month with no fixed project-count cap; it adds scheduled competitor monitoring, automatic plan updates with revision history and a change log, and web research in project chat. The first project stays free through research and its generated website preview. Offer cards appear on a project page after research is complete and its prototype is ready.

**Cost note:** Pro's project count is uncapped, but each project still uses external research and landing-page generation resources.

For a local checkout preview, set `MOLLIE_API_KEY` to a Mollie test key and `MOLLIE_LOCAL_TEST_MODE=true` in the ignored `backend/.env`. Leave `PUBLIC_APP_URL` blank for the default local port 8000, or set it to `http://127.0.0.1:<PORT>` when using another port. The app returns to localhost and omits the webhook in this mode; the test checkout does not charge real money or activate a local subscription.

For hosted checkout, set the server's Mollie API key and `PUBLIC_APP_URL` to the public HTTPS app origin. The backend adds `/api/billing/webhook` to the payment and recurring subscription requests. Do not commit API keys. Billing and chat storage use separate migrations `0004_billing.sql` and `0004_chat.sql`.

Paid access, project quota enforcement, and subscription cancellation are not implemented. The new plan limits and feature lists are catalogue/display copy; they are not currently enforced per customer. Keep live payments disabled until those controls and the billing flow are completed and verified.
