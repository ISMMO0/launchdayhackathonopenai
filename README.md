<div align="center">

# FirstLaunch

### Research the market. Find your angle. Build your first website.

An OpenAI-powered launch workspace that turns a business idea into sourced research, an actionable launch plan, and a Codex-generated landing page.

**Built by [Ismail](https://github.com/ISMMO0), [Guy](https://github.com/guytcheuffa), and [Yassine](https://github.com/yassinehcm) for the Launch Day Hackathon in Paris.**

[The idea](#the-idea) · [Product tour](#product-tour) · [Architecture](#architecture) · [Run locally](#run-locally) · [Team](#team)

</div>

![FirstLaunch research workspace](docs/images/dashboard.jpg)

## The idea

Starting a business usually means jumping between search results, competitor websites, spreadsheets, planning documents, and website builders. The context gets lost at every step.

**FirstLaunch keeps that work in one place.** Describe what you want to launch—a local coffee shop, an invoice-reminder service, a padel app—and a coordinated team of agents researches the market, compares the evidence, identifies a positioning hypothesis, and writes a detailed launch plan. When you are ready, Codex uses that context to build a landing page for testing the idea.

The goal is to shorten the distance between **“I have an idea”** and **“I have evidence, a plan, and something I can show people.”**

## OpenAI at the centre

We use **OpenAI and Codex throughout the project**. OpenAI Codex helped us build FirstLaunch's React web interface and Python/FastAPI web service. Inside the product, OpenAI powers the live AI workflow, and Codex generates the website source.

| Part of the experience | How OpenAI and Codex are used |
| --- | --- |
| Understand the idea | OpenAI clarifies the business, audience, location, and constraints. |
| Research the market | OpenAI Responses API with web search finds competitors, offerings, published prices, and available review evidence. |
| Analyse and plan | OpenAI compares saved findings, develops a strategy, and produces the launch plan. |
| Answer follow-up questions | OpenAI answers from the project's saved context, with a bounded web-search fallback when needed. |
| Establish a design direction | OpenAI researches relevant public website references and prepares a business-specific creative brief. |
| Build the website | Codex receives the business context, creative brief, and versioned Markdown design skills, then writes standalone HTML, CSS, and JavaScript. |

The broader vision includes generating useful websites and web services from the same research. **The current downloadable output is a landing-page project, not a complete SaaS backend.**

## Product tour

### 1. Describe the business

Start with a simple query such as:

> I want to open a specialty coffee shop in Paris 17e.

The workspace shows the agents, their activity, and the findings saved during the run. The Qualifier can ask for clarification before research begins.

### 2. Keep every project in a research library

Return to previous ideas without repeating the whole research process. Each project keeps its competitors, findings, sources, plan revisions, chat history, and generated website.

![Research library with saved business ideas](docs/images/library.jpg)

### 3. Turn evidence into a launch plan

Explore competitor offerings, prices, ratings, source links, and a map when location evidence is available. The report separates observed findings from strategic hypotheses and assumptions.

The downloadable Markdown plan covers positioning, launch actions, distribution, pricing logic, operations, budget categories, validation experiments, and the first 90 days.

![A saved research project in FirstLaunch](docs/images/project.jpg)

### 4. Ask questions without losing context

The project chat checks saved findings, the founder's brief, the launch plan, and saved web notes first. If that evidence cannot answer the question, it can run a short web search and save the resulting sourced notes.

Answers include citations. Repeated eligible questions can reuse cached answers. Asking to add an answer to the business plan creates a new revision instead of overwriting the previous one.

### 5. Build a website with Codex

Website generation combines the research with a creative brief and Markdown skills adapted from **redesign-existing-projects** and **ui-ux-pro-max**. The instructions cover art direction, typography, composition, accessibility, responsive layout, interactions, and truthful copy.

The result is an isolated website preview and a **downloadable ZIP** containing:

- `index.html` with the generated HTML, CSS, and JavaScript.
- The design brief and generator self-review.
- The exact Markdown skill snapshot used for the build.
- Instructions for opening and serving the website locally.

The source is independent of FirstLaunch's existing layouts. You can rebuild a website explicitly; if the rebuild fails, the previous ready version is preserved. Generated forms currently demonstrate interactions locally and do not send or save submissions.

![A saved Codex-generated landing page and its ZIP download](docs/images/website.jpg)

*Screenshots show the running application and a saved coffee-shop project. Research findings and generated content should be checked before making business decisions or publishing a website.*

## Architecture

FirstLaunch runs as a small Python service serving a React application. LangGraph coordinates the research stages; versioned Markdown files give each agent its instructions.

```mermaid
flowchart TD
    User["Founder · business idea"] --> UI["React + TypeScript workspace"]
    UI --> API["Python · FastAPI"]

    API --> Graph["LangGraph research workflow"]
    Graph --> OpenAI["OpenAI Responses API<br/>reasoning + web search"]
    Graph --> Store[("SQLite<br/>projects · evidence · plans · chat · websites")]
    Graph --> Checkpoints[("LangGraph checkpoints<br/>SQLite or PostgreSQL / Aiven")]

    API --> Chat["Project chat<br/>saved data → bounded web fallback"]
    Chat <--> Store
    Chat --> OpenAI

    API --> Design["Reference research + art direction"]
    Design --> OpenAI
    Design --> Build["Codex + Markdown UI skills"]
    Build --> Output["Isolated preview + website ZIP"]
    Build --> Store

    Store --> MCP["Read-only MCP tools"]
    API --> Mollie["Mollie checkout + webhooks"]

    classDef ai fill:#33216b,color:#fff,stroke:#a38bea;
    classDef output fill:#1d493c,color:#fff,stroke:#86c9b2;
    class OpenAI,Build,Design ai;
    class Output output;
```

### The research team

```mermaid
flowchart LR
    Q["Qualifier"] --> S["Scout"]
    S --> R["Researchers<br/>bounded parallel work"]
    R --> A["Analyst"]
    A --> T["Strategist"]
    T --> P["Planner"]
    P --> L["Versioned launch plan"]
    L -. "optional refresh" .-> W["Watcher / Upgrader"]
    W -. "new evidence and revisions" .-> L
```

| Agent | Responsibility |
| --- | --- |
| Qualifier | Make the idea and constraints clear enough to research. |
| Scout | Identify up to five relevant competitors. |
| Researchers | Collect source-linked offerings, prices, review evidence, and locations when available. |
| Analyst | Compare the saved evidence and identify gaps or uncertainty. |
| Strategist | Propose a positioning hypothesis and ways to compete. |
| Planner | Produce a detailed, actionable launch plan. |
| Watcher / Upgrader | Revisit competitors and fill missing or stale evidence, on demand or through opt-in scheduling. |

**Evidence stays attached to its sources.** Model output is validated by code. Unknown values stay unknown, unsupported finding IDs are rejected, and market strategy remains a hypothesis to test.

## Stack

| Layer | Technology |
| --- | --- |
| Web application | React, TypeScript, Vite, CSS, Leaflet |
| API and orchestration | Python, FastAPI, LangGraph, Pydantic |
| AI research and reasoning | OpenAI Responses API, hosted web search, structured outputs |
| Website generation | OpenAI Codex through the Agents API; portable Markdown design skills |
| Business-data storage | SQLite with versioned migrations |
| Workflow checkpoints | SQLite by default; optional PostgreSQL connection, including Aiven |
| Payments | Mollie checkout and subscription-webhook integration |
| Agent interoperability | Local, read-only MCP server |

## Run locally

Requires **Python 3.11+**, **uv**, and **Node.js 20.19+ or 22.12+**.

### Explore without API keys

```sh
git clone https://github.com/ISMMO0/launchdayhackathonopenai.git
cd launchdayhackathonopenai
./run-demo
```

Open [localhost:8000](http://127.0.0.1:8000). Demo mode uses clearly labelled fictional fixtures and makes no live AI calls. Use `PORT=8017 ./run-demo` to choose a different port.

### Use live research and website generation

```sh
cp backend/.env.example backend/.env
# Add your keys to backend/.env locally.
npm --prefix frontend ci
npm --prefix frontend run build
uv run --directory backend --locked uvicorn launchday.main:app --host 127.0.0.1 --port 8000
```

| Setting | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Live research, reasoning, project chat, and website-reference research. |
| `CODEX_API_KEY` | Codex website-generation sessions. |
| `CODEX_MODEL` | Model used for website generation. |
| `OPENAI_WEBSITE_DESIGN_MODEL` | Model used to prepare the creative brief. |
| `CHECKPOINT_DATABASE_URL` | Optional PostgreSQL/Aiven URL for workflow checkpoints. |
| `MOLLIE_API_KEY` | Optional Mollie integration; use a test key during development. |

Keep credentials in the ignored `backend/.env`; restart the server after changing them. Individual research models, map settings, database paths, and billing options are documented in [MVP.md](MVP.md) and [AGENTS.md](AGENTS.md).

## Current scope

FirstLaunch is a hackathon MVP with real integrations and explicit boundaries:

- **Storage:** business data currently remains in SQLite. The optional Aiven/PostgreSQL connection is for LangGraph checkpoints, not all project storage.
- **Generated output:** a standalone landing page with local demonstration interactions; authentication, real email collection, payments inside generated sites, and full application backends need separate implementation.
- **Payments:** Mollie checkout and webhook handling are integrated. Paid-access enforcement, customer quotas, and cancellation are not implemented; plan cards describe the intended offers.
- **Operations:** the app assumes one API process and has no multi-user authentication. Keep it on loopback for local use until deployment controls are added.
- **Quality:** source validation and automated tests do not guarantee factual accuracy, visual quality, or every live provider configuration. Review the evidence and generated code before publishing.

## Development and documentation

```sh
uv sync --directory backend --locked
uv run --directory backend --locked pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

- [AGENTS.md](AGENTS.md) — context, architecture, and working rules for teammates and coding agents.
- [MVP.md](MVP.md) — setup, configuration, MCP, and integration details.
- [Orchestration guide](docs/ORCHESTRATION.md) — research stages, APIs, budgets, persistence, and refresh jobs.
- [Website-generation skill](backend/launchday/skills/mvp-website/SKILL.md) — the runtime brief for business-specific landing pages.

## Team

Built together by **[Ismail](https://github.com/ISMMO0)**, **[Guy](https://github.com/guytcheuffa)**, and **[Yassine](https://github.com/yassinehcm)**, using OpenAI and Codex across development and the product's AI workflow.

Created for the [Launch Day Hackathon](https://luma.com/fg1lny5k) in Paris.
