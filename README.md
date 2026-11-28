# Fieldwork · Launch Day Hackathon

A small market research app: describe a business idea and location, research competitors, and review sourced findings before launching.

## What we have so far

- Python/FastAPI backend and React/TypeScript/Vite frontend.
- A bounded Scout → Researchers → Analyst workflow using Python asyncio.
- OpenAI Responses API with web search and validated structured outputs for live research.
- Saved projects, competitor findings, sources, and activity in SQLite.
- Reports with market-gap hypotheses and suggested first tests linked to findings.
- Interactive Leaflet map linked to competitor cards; pins require sourced locations.
- Local read-only MCP tools: `list_projects` and `get_project`.
- Clearly labeled, key-free demo using a fixed New York museum dataset.
- Backend/MCP tests and a production frontend build; 15 backend tests passed for the initial MVP.

**Current limit:** live OpenAI research has not yet been verified end to end with a real API key. Demo results are fixtures, not fresh research. Payments, scheduled monitoring, and multi-user accounts are not implemented.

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
