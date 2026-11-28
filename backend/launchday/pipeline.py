"""Research workflow as an explicit LangGraph graph.

    START -> qualify -> scout -> research (one Send per competitor, bounded) -> analyze -> strategize -> plan -> END
               |          |                                                     |           |
               +----------+------------------ END (needs input / nothing to do / failed stage)

Graph state holds only identifiers and routing flags. Facts, stage outputs and plans live in the
research database; every node first checks its stage record there, so a replay after a restart or
an explicit resume reuses committed results without duplicate writes. A call interrupted before
its result is committed may be repeated on explicit resume. LangGraph checkpoints (SQLite
or PostgreSQL) record where the graph stopped.
"""
import asyncio
import operator
from contextlib import asynccontextmanager
from typing import Annotated, Protocol, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from . import plan as plans
from .config import STAGE_BUDGETS, StageError
from .models import (
    BusinessBrief, Candidate, Finding, MarketAnalysis, PlanDraft, ProjectInput, QualifierOutput, Question, Strategy,
)
from .skills import SkillMissing, load_skill
from .store import INTERRUPTED, Store

MAX_COMPETITORS = 5
RESEARCH_CONCURRENCY = 3
# Outer guard per stage: the model-call budget plus a little room for local work (validation, geocoding).
TIMEOUTS = {agent: seconds + 8 for agent, (_, seconds) in STAGE_BUDGETS.items()}
VAGUE_PLACES = {"online", "anywhere", "everywhere", "unknown", "tbd", "n/a", "na", "none", "somewhere", "not sure"}


class Research(Protocol):
    models: dict[str, str]

    async def qualify(self, request: ProjectInput) -> QualifierOutput: ...
    async def scout(self, brief: BusinessBrief) -> list[Candidate]: ...
    async def research(self, brief: BusinessBrief, company: Candidate, *, focus: list[str] | None = None,
                       known: list[dict] | None = None) -> Finding: ...
    async def analyze(self, brief: BusinessBrief, companies: list[dict]) -> MarketAnalysis: ...
    async def strategize(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis) -> Strategy: ...
    async def plan(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis,
                   strategy: Strategy) -> PlanDraft: ...


class RunState(TypedDict, total=False):
    project_id: str
    run_id: str
    link_id: int                                    # set only on the per-competitor Send payload
    links: list[int]
    researched: Annotated[list[int], operator.add]  # fan-in of the parallel researchers
    halt: str


def meta(research: Research, agent: str) -> dict:
    """Load the stage's skill file (fails clearly when missing) and describe it for provenance."""
    return load_skill(agent).meta() | {"model": getattr(research, "models", {}).get(agent)}


def build_brief(request: ProjectInput, output: QualifierOutput) -> tuple[BusinessBrief, list[Question]]:
    """Code decides the brief. Founder values always win and nothing the founder did not write is kept."""
    proposed = output.brief
    location = request.location
    if not location and proposed.location and proposed.location.casefold() in request.idea.casefold():
        location = proposed.location.strip()
    if location and location.casefold().strip(" .?") in VAGUE_PLACES:
        location = None
    brief = BusinessBrief(
        idea=request.idea, business_type=request.business_type or proposed.business_type, location=location,
        target_customer=request.target_customer, constraints=list(request.constraints), budget=request.budget)
    questions = []
    if not output.idea_is_specific:
        questions.append(Question(field="idea", question="What exactly will you sell, and to whom? "
                                                         "One sentence is enough, for example \"a specialty coffee shop for commuters\"."))
    if brief.business_type == "physical" and not location:
        questions.append(Question(field="location", question="Which city or neighbourhood will the business be in? "
                                                             "Competitor research for a physical business needs a place."))
    return brief, questions


def candidate_of(company: dict) -> Candidate:
    return Candidate(name=company["name"], website=company["website"], domain=company["domain"],
                     discovery=company["discovery"])


def provenance(store: Store, *owners: str) -> dict:
    seen, stages = set(), []
    for owner in owners:
        for row in store.stages(owner):
            if row["skill"] and row["skill"] not in seen:
                seen.add(row["skill"])
                stages.append({"stage": row["skill"], "skill_version": row["skill_version"],
                               "skill_sha256": row["skill_sha256"], "model": row["model"] or "unknown"})
    return {"stages": stages}


def problem_of(agent: str, error: Exception) -> dict:
    if isinstance(error, StageError):
        return {"agent": agent, "reason": error.reason, "detail": error.detail}
    if isinstance(error, asyncio.TimeoutError):
        return {"agent": agent, "reason": "timeout", "detail": f"The {agent} stage exceeded its {TIMEOUTS[agent]}-second budget."}
    return {"agent": agent, "reason": "error", "detail": f"The {agent} stage failed."}


async def reasoning_step(store: Store, research: Research, *, owner: str, run_id: str, stage: str, agent: str,
                         call, validate, message: str, job_id: str | None = None) -> tuple[dict | None, dict | None]:
    """Run one tool-free reasoning stage once. Returns (validated output, None) or (None, problem)."""
    done = store.stage(owner, stage)
    if done:
        return done["output"], None
    info = meta(research, agent)
    try:
        raw = await asyncio.wait_for(call(), timeout=TIMEOUTS[agent])
        clean = validate(raw)
        if clean is None:
            raise StageError("rejected", f"The {agent} output was rejected: its required items did not cite stored findings.")
    except Exception as error:
        problem = problem_of(agent, error)
        store.event(run_id, stage, f"{problem['detail']} Saved findings are unaffected.", job_id=job_id)
        return None, problem
    store.save_stage(owner, stage, clean.model_dump(), info, event=(run_id, stage, message), job_id=job_id)
    return clean.model_dump(), None


async def reason(store: Store, research: Research, project: dict, *, owner: str, job_id: str | None = None,
                 only: str | None = None) -> dict:
    """Analyst -> Strategist -> Planner over the facts saved for the project. No stage here may browse.

    Returns {"analysis", "strategy", "plan", "review"}; a missing key means that stage (and the ones
    after it) did not complete, and "problem" then says why. "review" records what validation removed.
    """
    brief = BusinessBrief.model_validate(project["brief"])
    companies, run_id = project["companies"], project["run_id"]
    known = set(plans.fact_index(companies))
    out: dict = {}

    def check_plan(raw: PlanDraft) -> PlanDraft | None:
        clean = plans.validate_plan(raw, known)
        if clean is not None:
            out["review"] = {"rejected_items": plans.count_items(raw) - plans.count_items(clean),
                             "missing_sections": plans.missing_sections(clean, Strategy.model_validate(out["strategy"]), brief)}
        return clean

    steps = (
        ("analysis", "analyst", lambda: research.analyze(brief, companies),
         lambda raw: plans.validate_analysis(raw, known), "Analysis saved from stored findings."),
        ("strategy", "strategist",
         lambda: research.strategize(brief, companies, MarketAnalysis.model_validate(out["analysis"])),
         lambda raw: plans.validate_strategy(raw, known), "Strategy saved with supporting finding IDs."),
        ("draft", "planner",
         lambda: research.plan(brief, companies, MarketAnalysis.model_validate(out["analysis"]),
                               Strategy.model_validate(out["strategy"])),
         check_plan, "Plan structure validated against stored findings."),
    )
    for stage, agent, call, validate, message in steps:
        name = "plan" if stage == "draft" else stage
        if only and stage != only:
            done = store.stage(owner, stage)
            if not done:
                break
            out[name] = done["output"]
            continue
        result, problem = await reasoning_step(store, research, owner=owner, run_id=run_id, stage=stage, agent=agent,
                                               call=call, validate=validate, message=message, job_id=job_id)
        if result is None:
            out["problem"] = problem
            break
        out[name] = result
    if "plan" in out:
        if "review" in out:
            store.save_stage(owner, "review", out["review"])
        else:
            saved = store.stage(owner, "review")
            out["review"] = saved["output"] if saved else {
                "rejected_items": 0, "missing_sections": plans.missing_sections(
                    PlanDraft.model_validate(out["plan"]), Strategy.model_validate(out["strategy"]), brief)}
    return out


def publish_plan(store: Store, research: Research, project: dict, parts: dict, *, source_id: str, trigger: str,
                 change_summary: list[str] | None = None) -> int:
    """Render and append a plan revision. Idempotent per run or job; earlier revisions are never modified."""
    run_id = project["run_id"]
    info = meta(research, "planner")

    def build(revision: int, created: str, notes: list):
        source = provenance(store, run_id, source_id) if source_id != run_id else provenance(store, run_id)
        structure = {
            "brief": project["brief"], "analysis": parts["analysis"], "strategy": parts["strategy"],
            "plan": parts["plan"], "companies": project["companies"], "mode": project["mode"], "revision": revision,
            "trigger": trigger, "created_at": created, "change_summary": change_summary or [], "provenance": source,
            "review": parts["review"], "research_notes": notes,
        }
        return (plans.render_markdown(structure), structure,
                "\n".join(change_summary) if change_summary else None, source)

    return store.save_plan(project["id"], run_id, source_id, trigger, build, info)


def build_graph(store: Store, research: Research) -> StateGraph:
    limit = asyncio.Semaphore(RESEARCH_CONCURRENCY)

    def stop(run_id: str, status: str, message: str, **extra) -> dict:
        store.finish(run_id, status, message, **extra)
        return {"halt": extra.get("outcome") or status}

    async def qualify(state: RunState) -> dict:
        project_id, run_id = state["project_id"], state["run_id"]
        if store.stage(run_id, "qualify"):
            return {}
        info = meta(research, "qualifier")
        request = store.request(project_id)
        try:
            output = await asyncio.wait_for(research.qualify(request), timeout=TIMEOUTS["qualifier"])
        except Exception as error:
            return stop(run_id, "failed", f"The idea could not be qualified. {problem_of('qualifier', error)['detail']}")
        brief, questions = build_brief(request, output)
        if questions:
            return stop(run_id, "partial", "More information is needed before research can start.",
                        outcome="needs_input", clarification=[q.model_dump() for q in questions])
        store.save_brief(project_id, request, brief.model_dump())
        place = f" in {brief.location}" if brief.location else ""
        store.save_stage(run_id, "qualify", brief.model_dump(), info,
                         event=(run_id, "qualify", f"Brief qualified: {brief.business_type} business{place}."))
        return {}

    async def scout(state: RunState) -> dict:
        project_id, run_id = state["project_id"], state["run_id"]
        done = store.stage(run_id, "scout")
        if done:
            links = done["output"]["links"]
        else:
            info = meta(research, "scout")
            brief = BusinessBrief.model_validate(store.get_project(project_id)["brief"])
            try:
                candidates = (await asyncio.wait_for(research.scout(brief), timeout=TIMEOUTS["scout"]))[:MAX_COMPETITORS]
            except Exception as error:
                return stop(run_id, "failed", "The scout could not complete. Check the research configuration and "
                                              f"try again. {problem_of('scout', error)['detail']}")
            links = store.save_candidates(project_id, run_id, candidates, meta=info)
        if not links:
            return stop(run_id, "partial", "No eligible competitors were found for this market.")
        store.event(run_id, "research", "Researchers are checking competitor sources.", dedupe=f"{run_id}:research-start")
        return {"links": links}

    def fan_out(state: RunState):
        if state.get("halt"):
            return END
        return [Send("research", {"project_id": state["project_id"], "run_id": state["run_id"], "link_id": link})
                for link in state["links"]]

    async def research_one(state: RunState) -> dict:
        project_id, run_id, link_id = state["project_id"], state["run_id"], state["link_id"]
        async with limit:
            if store.stage(run_id, "research", str(link_id)):
                return {"researched": [link_id]}
            info = meta(research, "researcher")
            project = store.get_project(project_id)
            company = next(c for c in project["companies"] if c["id"] == link_id)
            failed = False
            try:
                finding = await asyncio.wait_for(
                    research.research(BusinessBrief.model_validate(project["brief"]), candidate_of(company)),
                    timeout=TIMEOUTS["researcher"])
            except Exception:
                finding, failed = Finding(facts=[]), True      # one competitor failing never stops the others
            store.save_finding(run_id, link_id, company["name"], finding, meta=info, failed=failed)
        return {"researched": [link_id]}

    async def analyze(state: RunState) -> dict:
        project_id, run_id = state["project_id"], state["run_id"]
        project = store.get_project(project_id)
        if not any(company["facts"] for company in project["companies"]):
            return stop(run_id, "partial", "Competitors were identified. No eligible facts could be saved.")
        store.event(run_id, "analysis", "The analyst is reviewing the saved findings.", dedupe=f"{run_id}:analysis-start")
        parts = await reason(store, research, project, owner=run_id, only="analysis")
        if "analysis" not in parts:
            return stop(run_id, "partial", f"Saved findings are available. The analysis could not be completed. {parts['problem']['detail']}")
        return {}

    async def strategize(state: RunState) -> dict:
        run_id = state["run_id"]
        project = store.get_project(state["project_id"])
        parts = await reason(store, research, project, owner=run_id, only="strategy")
        if "strategy" not in parts:
            return stop(run_id, "partial", "Saved findings and analysis are available. No evidence-backed strategy "
                                           f"could be produced. {parts['problem']['detail']}")
        return {}

    async def plan(state: RunState) -> dict:
        run_id = state["run_id"]
        project = store.get_project(state["project_id"])
        parts = await reason(store, research, project, owner=run_id, only="draft")
        strategy = Strategy.model_validate(parts["strategy"])
        if "plan" not in parts:
            return stop(run_id, "partial", "Findings and strategy are saved. The launch plan could not be completed. "
                                           f"{parts['problem']['detail']}", analysis=plans.legacy_analysis(strategy, None))
        publish_plan(store, research, project, parts, source_id=run_id, trigger="research")
        legacy = plans.legacy_analysis(strategy, PlanDraft.model_validate(parts["plan"]))
        missing = parts["review"]["missing_sections"]
        if missing:
            # Headings alone do not make a plan complete: required content was missing or rejected.
            return stop(run_id, "partial", "Launch plan saved as incomplete. Required sections have no validated "
                                           f"content: {', '.join(missing)}.", analysis=legacy)
        if all(company["facts"] for company in project["companies"]):
            return stop(run_id, "complete", "Research report and launch plan are ready.", analysis=legacy)
        return stop(run_id, "partial", "Launch plan saved with gaps. Some competitors have no saved findings.", analysis=legacy)

    def proceed(target: str):
        return lambda state: END if state.get("halt") else target

    graph = StateGraph(RunState)
    for name, node in (("qualify", qualify), ("scout", scout), ("research", research_one), ("analyze", analyze),
                       ("strategize", strategize), ("plan", plan)):
        graph.add_node(name, node)
    graph.add_edge(START, "qualify")
    graph.add_conditional_edges("qualify", proceed("scout"), ["scout", END])
    graph.add_conditional_edges("scout", fan_out, ["research", END])
    graph.add_edge("research", "analyze")
    graph.add_conditional_edges("analyze", proceed("strategize"), ["strategize", END])
    graph.add_conditional_edges("strategize", proceed("plan"), ["plan", END])
    graph.add_edge("plan", END)
    return graph


@asynccontextmanager
async def open_checkpointer(target: str | None):
    """None: in-memory (tests). postgresql:// URL: PostgreSQL. Anything else: a SQLite file path."""
    if not target:
        yield InMemorySaver()
    elif target.startswith(("postgres://", "postgresql://")):
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        async with AsyncPostgresSaver.from_conn_string(target) as saver:
            await saver.setup()
            yield saver
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        async with AsyncSqliteSaver.from_conn_string(target) as saver:
            yield saver


async def execute(store: Store, research: Research, project_id: str, run_id: str, checkpoints: str | None = None) -> None:
    async with open_checkpointer(checkpoints) as saver:
        graph = build_graph(store, research).compile(checkpointer=saver)
        config = {"configurable": {"thread_id": run_id}, "max_concurrency": RESEARCH_CONCURRENCY}
        snapshot = await graph.aget_state(config)
        # A checkpoint with pending nodes continues where it stopped; otherwise start at START.
        # Either way finished stages are skipped through their stage records.
        await graph.ainvoke(None if snapshot.next else {"project_id": project_id, "run_id": run_id, "halt": ""}, config)


async def run_project(store: Store, research: Research, project_id: str, run_id: str, request: ProjectInput | None = None,
                      *, checkpoints: str | None = None, cancelled: set[str] | None = None) -> None:
    """Run or resume one research run. `request` is accepted for compatibility; the stored request is used."""
    try:
        await execute(store, research, project_id, run_id, checkpoints)
        store.finish(run_id, "failed", "Research stopped unexpectedly. Any saved findings are available.")  # no-op if finished
    except asyncio.CancelledError:
        if cancelled and run_id in cancelled:
            store.finish(run_id, "interrupted", "Research was cancelled. Saved findings are kept; the run can be resumed.",
                         outcome="cancelled")
        else:
            store.finish(run_id, "interrupted", INTERRUPTED)
        raise
    except SkillMissing as error:
        store.finish(run_id, "failed", str(error))
    except Exception:
        store.finish(run_id, "failed", "Research stopped unexpectedly. Any saved findings are available.")
