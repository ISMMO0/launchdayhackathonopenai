# FirstLaunch orchestration: architecture and API handoff

Backend only. No frontend file changed; every route and field below is additive, so the current UI keeps working.

## Workflow

```mermaid
flowchart LR
  S([START]) --> Q[qualify]
  Q -- needs input / failed --> E([END])
  Q --> SC[scout]
  SC -- none found / failed --> E
  SC -- one Send per competitor, max 3 at once --> R[research]
  R -- fan-in --> A[analyze]
  A -- no facts / failed --> E
  A --> ST[strategize]
  ST -- failed --> E
  ST --> P[plan]
  P --> E
  W[Watcher job] -. recheck known competitors .-> M[(facts)]
  U[Upgrader job] -. fill gaps, add competitors up to cap .-> M
  M -. eligible evidence only .-> A2[analyze -> strategize -> plan] --> PR[(new plan revision)]
```

- `backend/launchday/pipeline.py` is an explicit LangGraph `StateGraph`. Graph state holds only IDs and a halt flag.
- Facts, stage outputs and plans live in the research database (`run_stages`, `plan_revisions`, ...), written in the same transaction as their progress event. Every node checks its stage record first, so committed results and writes are reused. A call interrupted before its result is committed can be repeated on explicit resume; this does not provide exactly-once external API billing.
- LangGraph checkpoints: SQLite file `<RESEARCH_DB>.checkpoints` by default; `CHECKPOINT_DATABASE_URL=postgresql://...` selects `AsyncPostgresSaver` (tables are created by `setup()`).
- Only Scout, Researcher, Watcher and Upgrader get the hosted web search tool. Analyst, Strategist and Planner receive saved facts with IDs and no tools; this is fixed in code (`skills.SEARCH_AGENTS`), not by page content.

## Skill map

| Stage | Skill file (`backend/launchday/skills/`) | Tools | Output schema | Budget (output tokens / seconds) |
| --- | --- | --- | --- | --- |
| qualify | `qualifier.md` | none | `QualifierOutput` | 1200 / 25 |
| scout | `scout.md` | web search (3 calls) | `ScoutOutput` | 3000 / 40 |
| research | `researcher.md` | web search (3 calls) | `ResearchOutput` | 4000 / 45 |
| analyze | `analyst.md` | none | `MarketAnalysis` | 5000 / 60 |
| strategize | `strategist.md` | none | `Strategy` | 5000 / 60 |
| plan | `planner.md` | none | `PlanDraft` | 12000 / 120 |
| watch job | `watcher.md` | web search (3 calls) | `ResearchOutput` | 4000 / 45 |
| upgrade job | `upgrader.md` | web search (3 calls) | `ResearchOutput` | 4000 / 45 |

`_common.md` is prepended to every skill. Each file has a `version:`; version, SHA-256 and model are stored per stage and printed in the plan's Provenance table. A missing or empty skill file fails the run with a clear message. Budgets are `config.STAGE_BUDGETS`.

A live run makes at most 10 Responses calls (1 qualifier, 1 scout, up to 5 researchers, analyst, strategist, planner). A refresh job makes at most 9.

## Evidence rules enforced in code

- A fact is saved only if its URL was reported by the search tool for that call (`live.sourced_facts`). Structured price/rating details are kept only when complete (`live.clean_details`); otherwise they stay unknown.
- Analysis, strategy and plan items that cite an unknown fact ID, or cite nothing while claiming evidence, are dropped (`plan.py`). Assumptions are labelled and carry no citation.
- A location or go-to-market option without stated conditions is dropped.
- The brief keeps only what the founder wrote (`pipeline.build_brief`). A physical business without a location, or a vague idea, ends in `needs_input` with questions.
- The Markdown is rendered deterministically from the stored structure (`plan.render_markdown`); the model never writes Markdown.
- A plan is `complete` only if every required section still has content after validation. Otherwise the run is `partial`, the plan says which sections are missing and how many items were removed.
- Truncated (`max_output_tokens`), refused, incomplete and schema-invalid responses raise `StageError` with that reason; the run ends `partial` with the reason in `message`, and saved evidence stays visible.

## Change detection (Watcher / Upgrader)

`Store.merge_finding` decides, not the model:

| Observation | Result | New plan revision |
| --- | --- | --- |
| Same identity, same value; or reworded text from the same page; or only a new retrieval time | re-verified (`verified_at` updated) | no |
| Same identity (price: item + unit + currency; rating: platform + scale), different amount/score | `changed`: new fact added, old fact kept and linked via `superseded_by` | yes |
| New identity, including a currency or unit switch | `observed`: stored beside existing facts, labelled "newly observed", not a market change | Watcher: no. Upgrader: yes if it adds a comparable value or a missing kind |
| Competitor unreachable, or a fact not seen again | nothing changes; never treated as withdrawal | no |

The Upgrader targets only competitors with a missing kind (offering, price, rating) or evidence older than `UPGRADER_STALE_DAYS`, and may add competitors up to the cap of five. With no eligible evidence it reports that nothing was improved.

## API

Unchanged: `GET /api/config`, `GET /api/projects`, `GET /api/projects/{id}`, `POST /api/projects`.

`POST /api/projects` still accepts `{idea, location}`. `location` is now optional, and `business_type` (`physical|software|other`), `target_customer`, `budget`, `constraints[]` are optional additions. `GET /api/projects/{id}` adds `outcome`, `clarification`, `request`, `brief`, `plan`; `status` keeps its five values.

| `outcome` | `status` | Meaning |
| --- | --- | --- |
| `complete` | `complete` | Plan saved with all required sections |
| `partial` | `partial` | Gaps: see `message` |
| `needs_input` | `partial` | Answer `clarification[]` via `/clarify` |
| `cancelled` | `interrupted` | Cancelled by request; resumable |
| `interrupted` | `interrupted` | Server stopped; resumable |
| `failed` | `failed` | Qualifier or scout failed; resumable |

| Route | Purpose |
| --- | --- |
| `GET /api/projects/{id}/orchestration` | Brief, outcome, stage records with skill/model, analysis, strategy, plan sections, monitor, recent jobs |
| `GET /api/projects/{id}/plan[?revision=N]` | Plan JSON: `markdown`, `revision`, `trigger`, `change_summary`, `provenance`, `review` |
| `GET /api/projects/{id}/plan.md[?revision=N]` | Markdown download |
| `GET /api/projects/{id}/plans` | Revision list, newest first |
| `GET /api/projects/{id}/changes` | Evidence history with before/after facts |
| `POST /api/projects/{id}/clarify` | Body: any of `idea`, `location`, `business_type`, `target_customer`, `budget`, `constraints` |
| `POST /api/projects/{id}/resume` | Continue a stopped run; saved stages are reused |
| `POST /api/projects/{id}/cancel` | Stop the active run or job |
| `POST /api/projects/{id}/jobs` | Body `{"kind": "watch"}` or `{"kind": "upgrade"}`; returns `{id}` and `Location: /api/jobs/{id}` |
| `GET /api/projects/{id}/jobs`, `GET /api/jobs/{id}` | Job status, summary, events, changes |
| `POST /api/jobs/{id}/resume` | Explicitly resume an unfinished refresh with its saved research and stages; rejects active jobs and jobs that already produced a revision |
| `GET` / `PUT /api/projects/{id}/monitor` | Per-project opt-in: `{"watch": true, "upgrade": false}` |

Job `status`: `running`, `complete` (new revision), `no_change`, `partial`, `failed`, `interrupted`, `cancelled`.

Example:

```sh
curl -s -X POST localhost:8000/api/projects -H 'content-type: application/json' \
  -d '{"idea": "I want to open a coffee shop"}'
# {"id": "..."}  then GET /api/projects/{id}:
# "status": "partial", "outcome": "needs_input",
# "clarification": [{"field": "location", "question": "Which city or neighbourhood will the business be in? ..."}]
curl -s -X POST localhost:8000/api/projects/$ID/clarify -H 'content-type: application/json' -d '{"location": "Lyon"}'
curl -s localhost:8000/api/projects/$ID/plan.md -o launch-plan.md
curl -s -X POST localhost:8000/api/projects/$ID/jobs -H 'content-type: application/json' -d '{"kind": "watch"}'
# {"id": "<job>"}; GET /api/jobs/<job> ->
# {"status": "no_change", "message": "Watcher found no market change. The current plan stands.",
#  "summary": {"checked": 3, "unreachable": 0, "confirmed_changes": 0, "newly_observed": 0, "reverified": 10, "eligible": 0}}
```


CLI, from `backend/`: `uv run --locked python -m launchday.cli migrate | watch <id> | upgrade <id> | tick | plan <id> [--revision N]`.

### Project chat

| Route | Result |
| --- | --- |
| `GET /api/projects/{id}/chat` | `{messages, busy}`: latest 50 messages, oldest first |
| `POST /api/projects/{id}/chat` | Body `{request_id, message}` (`request_id` 8-64 of `A-Za-z0-9_-`, message 1-500 characters). Returns `{messages: [user, assistant], replayed}`. 409 while another chat request, or research, is running for the project; 503 without a live provider |
| `POST /api/projects/{id}/chat/{message_id}/plan` | `{revision, already_added}`. 404 for a message that is missing or belongs to another project; 409 for an answer that cites no finding or web note, or a project without a plan |

A message is `{id, request_id, role, content, origin, cached, citations, plan_revision, added_revision, created_at}` with `origin` one of `saved_data`, `web_research`, `no_evidence`, `error`, `plan_update`. A citation is `{type: fact|knowledge|brief|plan, id, label, url, title, method, statement}`; `brief` (method `user_input`) and `plan` (method `plan_hypothesis`, `id` is the revision) are built by the server and link inside the app. Provider errors, refusals, timeouts and unsourced results are HTTP 200 with origin `error` or `no_evidence`; they are never cached. `GET .../plan` returns `research_notes` and `GET .../orchestration` returns `plan.research_notes`: `{message_id, question, text, basis, citations, added_at}`. Revisions made from the chat report `trigger: "chat"`. The rules are in AGENTS.md under "Project research chat".

## Scheduling

Off by default. A job runs on a schedule only when `SCHEDULER_ENABLED=true` and the project opted in through the monitor route. Intervals are separate (`WATCHER_INTERVAL_SECONDS`, `UPGRADER_INTERVAL_SECONDS`, minimum 600). A due project is claimed and its next due time moved forward from now in one transaction, so missed intervals produce one job and a duplicate tick produces none. A unique index allows one active job per project; a busy project is skipped for that interval. Each job has a time budget (`JOB_TIME_BUDGET_SECONDS`). Scheduled jobs use the API's task registry too: `/cancel` stops the current job while leaving the scheduler available for future work. Interrupted jobs are not automatically resumed.

## Storage and migrations

`backend/launchday/migrations/*.sql` apply once each, in order, recorded in `schema_migrations`. `0001_mvp.sql` is the original schema; `0002_orchestration.sql` only adds columns and tables; `0004_chat.sql` adds the chat tables `knowledge` and `chat_messages`. Existing MVP projects and facts are read unchanged. Plan revisions and superseded facts are never updated or deleted.

The research database is SQLite by default. Set `DATABASE_URL=postgresql://...` (for example the Aiven service URI) to store all business data in PostgreSQL instead; checkpoints then use the same URL unless `CHECKPOINT_DATABASE_URL` overrides it. Set either through the server environment or ignored `backend/.env`. Use the service's TLS instructions and CA certificate; for verified TLS the URI can include `sslmode=verify-full&sslrootcert=/absolute/path/to/ca.pem`. Never commit credentials or log the URI. This configuration has not been exercised against Aiven yet.

How the PostgreSQL store works:

- Store queries are written once in SQLite syntax. `PgConnection` turns `?` into `%s` and `INSERT OR IGNORE` into `ON CONFLICT DO NOTHING`; the remaining SQL is valid in both databases.
- PostgreSQL has its own migrations in `migrations/postgres/`, recorded as `pg-<file>` in `schema_migrations`. `0001_schema.sql` equals SQLite 0001-0004 combined. A future schema change needs one file in each folder.
- Every write transaction takes one advisory lock (`pg_advisory_xact_lock`), the equivalent of SQLite's `BEGIN IMMEDIATE`, so admission checks such as "no other run is active" stay atomic. Connections come from a small pool.
- JSON and timestamps stay TEXT so both databases hold identical values.
- Existing SQLite projects are not copied. A fresh PostgreSQL database starts empty.
- Store calls are synchronous, as with SQLite; against a remote database each one blocks the event loop for one round trip. Keep one API process.

`TEST_DATABASE_URL=postgresql://... uv run --locked pytest -q` runs the whole suite on PostgreSQL, one schema per test; four SQLite-only migration tests are skipped.

## For the UI teammate

- Poll `GET /api/projects/{id}` as today. New event stages `qualify`, `strategy`, `draft`, `plan`, `watcher`, `upgrader` may appear in `events`.
- Show `clarification` questions when `outcome == "needs_input"` and post answers to `/clarify`.
- Render `/plan` `markdown`, link `/plan.md` for download, list `/plans` for history. When `review.missing_sections` is not empty, show the plan as incomplete.
- Location is no longer required by the API; the form may keep requiring it.

A full demo-generated example is in [sample-launch-plan.md](sample-launch-plan.md) (fictional fixture data).

## Tested and untested

Tested (44 automated tests, fakes and the demo provider, no external API calls): graph order and fan-in, concurrency cap, skills loaded and recorded, clarification, provenance validation, unknown prices/reviews, truncated/refused/incomplete/invalid responses, isolated researcher failure, partial and incomplete plans, cancel, restart and resume without duplicate writes, API compatibility, plan download and history, Watcher no-change (rewording, new retrieval time), confirmed change, currency/unit switch, unreachable data, Upgrader gap filling and bounds, job lock and HTTP resume, scheduler opt-in/due/duplicate/overlap and cancellation without stopping the scheduler, settings validation, CLI, migration of an MVP database. The unchanged frontend also passed locked installation, TypeScript checking and the production build during independent review.

The project chat adds `backend/tests/test_chat.py` (mocked provider and the offline demo): saved-data answers, brief-only and plan-only answers without a web call, ranking over all competitors, cache hit and invalidation, follow-ups, web-note persistence and reuse, unsourced or failed answers, idempotent and overlapping requests, project isolation, plan notes and the 0004 upgrade.

Not tested:
- The live chat calls against the real API. Request options and response handling are tested against a mocked client only.
- Live OpenAI research end to end (no key was available). Request shape and response handling are tested against a mock transport only.
- PostgreSQL/Aiven against the real Aiven server. The store and checkpoints were tested against a local PostgreSQL 17 only.

## Limits

- Email and password accounts only: no email verification, password reset or team sharing. Every project route checks the owner.
- One API process; one research run per account at a time (at most `MAX_ACTIVE_RUNS` server-wide), one job per project. Per-account daily and hourly quotas are listed in AGENTS.md.
- Demo mode uses fictional fixtures (coffee shop, SaaS, and the original museum fixture for other ideas) and rule-based templates. It demonstrates the workflow, not research.
- The plan contains no revenue, footfall, rent or market-size figures; these appear as assumptions or open questions.
- Review evidence is limited to pages the hosted search tool can reach. There is no Google Reviews integration.
