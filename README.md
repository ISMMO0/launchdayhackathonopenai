# FirstLaunch · Launch Day Hackathon

A small market research app: describe a business idea and location, research competitors, and review sourced findings before launching.

## What we have so far

- Python/FastAPI backend and React/TypeScript/Vite frontend.
- LangGraph: Qualifier → Scout → parallel Researchers → Analyst → Strategist → Planner.
- OpenAI Responses API with web search and validated structured outputs for live research.
- Saved projects, competitor findings, sources, and activity in SQLite.
- Reports with market-gap hypotheses and suggested first tests linked to findings.
- Interactive Leaflet map linked to competitor cards; pins require sourced locations.
- Local read-only MCP tools: `list_projects` and `get_project`.
- Clearly labeled, key-free coffee/SaaS fixtures and New York museum examples.
- Persisted launch-plan Markdown revisions and downloadable plans.
- A project chat at the bottom of each project page: it answers from that project's saved findings, plan and saved web notes with source links, runs one bounded web search only when they cannot answer, and can add a sourced answer to the plan as a new revision.
- Dark research workspace, project library, and a landing-page prototype preview.
- Design-guided live website generation: bounded reference research → business-specific art direction → Codex source generation using versioned Markdown design skills.
- Standalone landing-page source with an isolated preview and downloadable ZIP containing the website, design brief and skill snapshot. Existing prototypes remain readable; Rebuild website opts into the new workflow.
- Watcher/Upgrader refresh jobs; optional scheduled monitoring is off by default.
- Backend/MCP tests and a production frontend build.
- Mollie Starter (€9/month) and Pro (€20/month) checkout cards with a local test checkout path.

**Current limit:** live OpenAI research and live chat calls have not yet been verified end to end with a real API key. Demo results are fixtures, not fresh research. Mollie checkout has test-mode wiring, but paid access, project quotas, cancellations, and multi-user accounts are not implemented. Live payments, prototype generation, and PostgreSQL checkpoints remain unverified. Business data currently stays in SQLite.

## Run the demo

Requires Python 3.11+, uv, and Node 20.19+ or 22.12+:

```sh
./run-demo
```

Open [localhost:8000](http://127.0.0.1:8000). Use `PORT=8017 ./run-demo` if another app uses port 8000.

## For teammates and coding agents

- **Agents: read [AGENTS.md](AGENTS.md) first** for architecture, file locations, rules, and validation commands.
- Read [MVP.md](MVP.md) for full setup, live API configuration, geocoding, and MCP connection instructions.
- Start from the latest `main`, then use a separate feature branch for your changes.
- Keep API keys in your local `backend/.env`; never commit secrets.

## Event

Built for the [Launch Day Hackathon](https://luma.com/fg1lny5k) in Paris.

## Orchestration upgrade (backend)

The backend now runs an explicit LangGraph workflow (Qualifier → Scout → parallel Researchers → Analyst → Strategist → Planner) and saves a detailed launch-plan Markdown as a downloadable revision. Watcher and Upgrader jobs refresh evidence through the API or CLI; scheduling is off by default and opt-in per project.

```sh
curl -s -X POST localhost:8000/api/projects -H 'content-type: application/json' \
  -d '{"idea": "I want to open a coffee shop", "location": "Lyon"}'
curl -s localhost:8000/api/projects/$ID/plan.md -o launch-plan.md
```

See [docs/ORCHESTRATION.md](docs/ORCHESTRATION.md) for the workflow diagram, routes, skill map, change-detection rules, scheduling, the PostgreSQL/Aiven checkpoint setting, and what is and is not tested. The UI submits the full query to the qualifier, supports clarification answers, displays all planning stages, and links to the Markdown plan. Live OpenAI research and PostgreSQL checkpoints are untested without credentials.
