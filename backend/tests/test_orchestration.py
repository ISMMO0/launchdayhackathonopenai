"""Workflow, provenance, plan, watcher/upgrader, scheduler and migration tests. No network, no model."""
import asyncio
import json
import sqlite3
import time
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from support import signed_in
from openai import AsyncOpenAI
from pydantic import ValidationError

from launchday import plan as plans
from launchday import skills
from launchday.cli import main as cli_main
from launchday.config import STAGE_BUDGETS, Settings, StageError
from launchday.demo import DemoResearch, source
from launchday.live import LiveResearch
from launchday.main import create_app
from launchday.models import (
    BusinessBrief, Claim, Fact, FactDetails, Finding, MarketAnalysis, PlanDraft, Point, ProjectInput, Strategy,
    fact_slot,
)
from launchday.pipeline import RESEARCH_CONCURRENCY, build_brief, build_graph, run_project
from launchday.refresh import run_job, tick
from launchday.store import JobInProgress, Store, now

COFFEE = {"idea": "I want to open a coffee shop", "location": "Lyon"}
SAAS = {"idea": "Build a SaaS around invoice reminders for freelancers"}
ROASTERS = "Fixture Roasters (fictional)"
PAGE = "https://example.com/fieldwork-demo/coffee/fixture-roasters"


class Fake(DemoResearch):
    """Demo provider with call recording and per-test overrides."""

    def __init__(self):
        super().__init__(delay=0)
        self.calls: list[str] = []
        self.override: dict[str, Finding | Exception] = {}
        self.fail: dict[str, Exception] = {}
        self.active = self.peak = 0
        self.hold = 0.0

    async def _stage(self, name, call):
        self.calls.append(name)
        if name in self.fail:
            call.close()
            raise self.fail[name]
        return await call

    async def qualify(self, request):
        return await self._stage("qualify", super().qualify(request))

    async def scout(self, request):
        return await self._stage("scout", super().scout(request))

    async def research(self, request, company, *, focus=None, known=None):
        self.calls.append(f"research:{company.name}")
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.hold)
            result = self.override.get(company.name)
            if isinstance(result, Exception):
                raise result
            return result or await super().research(request, company)
        finally:
            self.active -= 1

    async def analyze(self, *args):
        return await self._stage("analyze", super().analyze(*args))

    async def strategize(self, *args):
        return await self._stage("strategize", super().strategize(*args))

    async def plan(self, *args):
        return await self._stage("plan", super().plan(*args))


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "research.db")
    store.initialize()
    return store


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db")


async def run(store, research, request=COFFEE, checkpoints=None):
    ids = store.create(ProjectInput(**request), "demo")
    await run_project(store, research, *ids, checkpoints=checkpoints)
    return ids[0], ids[1]


def price(amount, *, text=None, currency="EUR", unit="per cup", item="Flat white", url=PAGE):
    return Fact(kind="price", statement=text or f"A flat white is listed at {currency} {amount}.",
                evidence_note="The price list shows this price.", source=source(url, "page"),
                details=FactDetails(item=item, unit=unit, currency=currency, amount=amount))


def counts(store):
    with store.connect() as db:
        return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("facts", "events", "project_companies", "plan_revisions", "run_stages", "fact_changes")}


def wait_for(client, url, done=lambda body: body["status"] != "running"):
    for _ in range(200):
        body = client.get(url).json()
        if done(body):
            return body
        time.sleep(0.05)
    raise AssertionError(f"timed out: {body}")


# ---- graph ----

def test_graph_has_explicit_order_fan_out_and_fan_in(store):
    graph = build_graph(store, Fake()).compile().get_graph()
    edges = {(edge.source, edge.target) for edge in graph.edges}
    assert {("__start__", "qualify"), ("qualify", "scout"), ("scout", "research"), ("research", "analyze"),
            ("analyze", "strategize"), ("strategize", "plan"), ("plan", "__end__")} <= edges
    assert {("qualify", "__end__"), ("scout", "__end__"), ("analyze", "__end__")} <= edges


async def test_stages_run_in_order_with_bounded_parallel_research(store, monkeypatch):
    research = Fake()
    research.hold = 0.02
    candidates = await DemoResearch(0).scout(ProjectInput(**COFFEE))
    extra = [candidates[0].model_copy(update={"name": f"Extra {i}", "domain": f"extra{i}.example",
                                              "website": f"https://extra{i}.example/"}) for i in range(4)]

    async def many(request):
        research.calls.append("scout")
        return candidates + extra            # seven offered; the cap keeps five

    monkeypatch.setattr(research, "scout", many)
    for i in range(2):
        research.override[f"Extra {i}"] = Finding(facts=[])
    project_id, run_id = await run(store, research)
    stages = [call.split(":")[0] for call in research.calls]
    assert stages == ["qualify", "scout"] + ["research"] * 5 + ["analyze", "strategize", "plan"]
    assert research.peak == RESEARCH_CONCURRENCY
    project = store.get_project(project_id)
    assert len(project["companies"]) == 5
    assert project["status"] == "partial" and project["plan"]["revision"] == 1      # partial plan: gaps are stated
    assert "Extra 0: no eligible findings" in store.get_plan(project_id)["markdown"]


async def test_each_stage_loads_its_skill_and_records_version_hash_and_model(store, tmp_path, monkeypatch):
    project_id, run_id = await run(store, Fake())
    recorded = {row["skill"]: row for row in store.stages(run_id) if row["skill"]}
    assert set(recorded) == {"qualifier", "scout", "researcher", "analyst", "strategist", "planner"}
    for name, row in recorded.items():
        skill = skills.load_skill(name)
        assert (row["skill_version"], row["skill_sha256"]) == (skill.version, skill.sha256)
        assert row["model"] == "demo-fixture (no model)"
    assert {s["stage"] for s in store.get_plan(project_id)["provenance"]["stages"]} == set(recorded)
    for name in skills.AGENTS:
        text = skills.load_skill(name).text
        assert all(heading in text for heading in ("## Purpose", "## Inputs", "## Allowed tools", "## Evidence rules"))
    assert skills.SEARCH_AGENTS == {"scout", "researcher", "watcher", "upgrader"}

    broken = tmp_path / "skills"
    broken.mkdir()
    for path in skills.SKILL_DIR.glob("*.md"):
        if path.name != "analyst.md":
            (broken / path.name).write_text(path.read_text())
    monkeypatch.setattr(skills, "SKILL_DIR", broken)
    project_id, _ = await run(store, Fake())
    project = store.get_project(project_id)
    assert project["status"] == "failed" and "Missing skill file: analyst.md" in project["message"]
    assert sum(len(c["facts"]) for c in project["companies"]) == 10      # evidence saved before the failure stays


# ---- brief and clarification ----

async def test_brief_keeps_founder_values_and_never_invents(store):
    request = ProjectInput(idea="I want to open a coffee shop", location="Lyon", budget="EUR 40k",
                           target_customer="commuters", constraints=["no evening hours"])
    output = await DemoResearch(0).qualify(request)
    invented = output.model_copy(update={"brief": output.brief.model_copy(update={
        "location": "Paris", "budget": "EUR 1m", "target_customer": "tourists", "constraints": ["invented"]})})
    brief, questions = build_brief(request, invented)
    assert (brief.location, brief.budget, brief.target_customer, brief.constraints) == (
        "Lyon", "EUR 40k", "commuters", ["no evening hours"])
    assert not questions
    bare = ProjectInput(idea="I want to open a coffee shop")
    brief, questions = build_brief(bare, invented)
    assert brief.location is None and brief.budget is None and brief.target_customer is None and brief.constraints == []
    assert [q.field for q in questions] == ["location"]
    written = ProjectInput(idea="I want to open a coffee shop in Lyon")
    assert build_brief(written, await DemoResearch(0).qualify(written))[0].location == "Lyon"
    vague = ProjectInput(idea="a business")
    assert "idea" in [q.field for q in build_brief(vague, await DemoResearch(0).qualify(vague))[1]]
    software = ProjectInput(**SAAS)
    assert build_brief(software, await DemoResearch(0).qualify(software))[1] == []      # optional fields never block


def test_clarification_flow_over_http(settings):
    with signed_in(create_app(settings, research=Fake())) as client:
        created = client.post("/api/projects", json={"idea": "I want to open a coffee shop"})
        assert created.status_code == 202
        url = created.headers["Location"]
        body = wait_for(client, url)
        assert body["status"] == "partial" and body["outcome"] == "needs_input"
        assert body["clarification"][0]["field"] == "location" and body["companies"] == []
        assert client.post(f"{url}/resume").status_code == 409
        assert client.get(f"{url}/plan").status_code == 404
        assert client.post(f"{url}/clarify", json={"location": "Lyon"}).status_code == 202
        body = wait_for(client, url)
        assert body["status"] == "complete" and body["location"] == "Lyon" and body["clarification"] is None
        assert body["brief"]["location"] == "Lyon" and body["brief"]["budget"] is None
        assert client.post(f"{url}/clarify", json={"location": "Paris"}).status_code == 409


# ---- evidence and provenance ----

async def test_every_plan_claim_traces_to_stored_facts_and_unknowns_stay_unknown(store):
    project_id, _ = await run(store, Fake())
    plan = store.get_plan(project_id)
    structure, markdown = plan["structure"], plan["markdown"]
    known = set(plans.fact_index(structure["companies"]))

    def cited(node):
        if isinstance(node, dict):
            if "fact_ids" in node:
                assert set(node["fact_ids"]) <= known
                if node.get("basis") != "assumption":
                    assert node["fact_ids"], node
                else:
                    assert node["fact_ids"] == []
            for value in node.values():
                cited(value)
        elif isinstance(node, list):
            for value in node:
                cited(value)

    cited({key: structure[key] for key in ("analysis", "strategy", "plan")})
    assert all(option["conditions"] for option in structure["strategy"]["options"])     # locations are conditional
    assert "Demo fixture" in markdown and f"[F1]({PAGE})" in markdown
    assert "Unknown: The fixture page has no published price list." in markdown
    assert "Assumption (not observed)" in markdown
    for heading in ("Executive summary", "Business brief", "Target users", "Competitors and published pricing",
                    "Opportunity and alternatives", "Location recommendation", "Pricing logic", "Startup budget",
                    "Before launch", "First week", "First 30 days", "Days 31-60", "Days 61-90", "experiments",
                    "Operations", "Risks", "KPIs", "Unanswered questions", "Evidence appendix", "Provenance"):
        assert heading in markdown, heading
    assert plans.render_markdown(structure) == markdown       # deterministic re-render of a stored revision
    software_id, _ = await run(store, Fake(), SAAS)
    software = store.get_plan(software_id)["markdown"]
    assert "Go-to-market and distribution" in software and "Location recommendation" not in software and "USD 12.00" in software
    assert "contact sales; no price is published" in software and "was not accessible" in software


def test_validation_drops_unsupported_claims_and_incomplete_plans_are_not_complete():
    known = {1, 2}
    analysis = MarketAnalysis(comparisons=[Point(text="Supported comparison.", fact_ids=[1]),
                                           Point(text="Cites an unknown fact.", fact_ids=[1, 99]),
                                           Point(text="Cites nothing at all.", fact_ids=[])],
                              segments=[], demand_signals=[], conflicts=[], missing_data=[])
    assert [p.fact_ids for p in plans.validate_analysis(analysis, known).comparisons] == [[1]]
    empty = dict.fromkeys(plans.CLAIM_LISTS, [])
    draft = PlanDraft(**empty | {
        "executive_summary": [Claim(text="Grounded summary.", basis="evidence", fact_ids=[1]),
                              Claim(text="Invented market size of 5 million.", basis="evidence", fact_ids=[]),
                              Claim(text="Recommendation citing a fake fact.", basis="recommendation", fact_ids=[7])],
        "before_launch": [Claim(text="Visit competitors first.", basis="recommendation", fact_ids=[2])],
        "risks": [Claim(text="Rent is unknown.", basis="assumption", fact_ids=[])],
    }, budget=[], experiments=[], open_questions=[])
    clean = plans.validate_plan(draft, known)
    assert [c.text for c in clean.executive_summary] == ["Grounded summary."]
    assert plans.count_items(draft) - plans.count_items(clean) == 2
    assert plans.validate_plan(draft.model_copy(update={"executive_summary": []}), known) is None


async def test_plan_with_rejected_required_content_is_partial_not_complete(store, monkeypatch):
    research = Fake()
    full = research.plan

    async def thin(*args):
        draft = await full(*args)
        bad = [Claim(text="Unsupported KPI with an invented number.", basis="evidence", fact_ids=[999])]
        return draft.model_copy(update={"kpis": bad, "risks": []})

    monkeypatch.setattr(research, "plan", thin)
    project_id, _ = await run(store, research)
    project = store.get_project(project_id)
    assert project["status"] == "partial" and "KPIs" in project["message"] and "Risks" in project["message"]
    plan = store.get_plan(project_id)
    assert plan["structure"]["review"] == {"rejected_items": 1, "missing_sections": ["Risks", "KPIs"]}
    assert "Incomplete plan" in plan["markdown"] and "## 15. KPIs" not in plan["markdown"].replace("Risks, KPIs", "")


# ---- failures, budgets, cancellation, resume ----

@pytest.mark.parametrize("stage, error, expected", [
    ("plan", StageError("truncated", "The planner response was cut off at its 12000-token output budget."), "cut off"),
    ("plan", StageError("refused", "The model declined the planner request."), "declined"),
    ("strategize", StageError("incomplete", "The strategist response was incomplete (content_filter)."), "incomplete"),
    ("analyze", RuntimeError("boom"), "analysis could not be completed"),
])
async def test_failed_reasoning_stage_keeps_evidence_and_never_reports_complete(store, stage, error, expected):
    research = Fake()
    research.fail[stage] = error
    project_id, run_id = await run(store, research)
    project = store.get_project(project_id)
    assert project["status"] == "partial" and expected in project["message"]
    assert project["plan"] is None and store.get_plan(project_id) is None
    assert sum(len(c["facts"]) for c in project["companies"]) == 10
    assert (project["analysis"] is not None) == (stage == "plan")       # legacy analysis only once a strategy exists
    del research.fail[stage]
    before = len(research.calls)
    store.reopen(run_id, "Research resumed. Saved stages are reused.")
    await run_project(store, research, project_id, run_id)
    assert store.get_project(project_id)["status"] == "complete"
    redone = research.calls[before:]
    assert redone == ["analyze", "strategize", "plan"][["analyze", "strategize", "plan"].index(stage):]


async def test_isolated_researcher_failure_does_not_stop_the_run(store):
    research = Fake()
    research.override[ROASTERS] = RuntimeError("source unavailable")
    project_id, _ = await run(store, research)
    project = store.get_project(project_id)
    assert [c["status"] for c in project["companies"]] == ["unverified", "researched", "researched"]
    assert project["status"] == "partial" and project["plan"]["revision"] == 1
    assert f"{ROASTERS}: no eligible findings were saved." in store.get_plan(project_id)["markdown"]


async def test_stage_budgets_and_live_response_handling(tmp_path):
    assert STAGE_BUDGETS["planner"][0] >= 3 * STAGE_BUDGETS["scout"][0]
    assert STAGE_BUDGETS["planner"][1] > STAGE_BUDGETS["researcher"][1]
    seen = []

    def responder(status, content, details=None):
        def handler(request):
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={
                "id": "resp_local", "object": "response", "created_at": 0, "model": "m", "status": status,
                "incomplete_details": details,
                "output": [{"type": "message", "id": "msg", "role": "assistant", "status": status, "content": content}]})
        return handler

    brief = BusinessBrief(idea="Coffee shop", business_type="physical", location="Lyon", target_customer=None,
                          constraints=[], budget="EUR 40k")
    analysis = MarketAnalysis(comparisons=[], segments=[], demand_signals=[], conflicts=[], missing_data=[])
    strategy = Strategy(gap=None, positioning=None, how_to_compete=[], options=[], assumptions=[], counterevidence=[])
    cases = {
        "truncated": responder("incomplete", [{"type": "output_text", "annotations": [], "text": '{"executive_summary": [{"te'}],
                               {"reason": "max_output_tokens"}),
        "incomplete": responder("incomplete", [], {"reason": "content_filter"}),
        "refused": responder("completed", [{"type": "refusal", "refusal": "I cannot help with that."}]),
        "invalid": responder("completed", [{"type": "output_text", "annotations": [], "text": '{"executive_summary": []}'}]),
    }
    for reason, handler in cases.items():
        async with AsyncOpenAI(api_key="mock-transport-only", max_retries=0,
                               http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as client:
            live = LiveResearch(Settings(_env_file=None, research_db=tmp_path / "db"), client, None)
            with pytest.raises(StageError) as raised:
                await live.plan(brief, [], analysis, strategy) if reason != "invalid" else await live.analyze(brief, [])
            assert raised.value.reason == reason
    planner, analyst = seen[0], seen[-1]
    assert planner["max_output_tokens"] == STAGE_BUDGETS["planner"][0]
    assert analyst["max_output_tokens"] == STAGE_BUDGETS["analyst"][0]
    assert "tools" not in planner and "tools" not in analyst         # reasoning stages cannot browse
    assert planner["instructions"] == skills.load_skill("planner").text
    assert planner["text"]["format"]["strict"] is True and planner["store"] is False


async def test_restart_and_resume_reuse_saved_stages_without_duplicate_writes(store, tmp_path):
    checkpoints = str(tmp_path / "checkpoints.db")
    research = Fake()
    started = asyncio.Event()

    async def hang(*args):
        research.calls.append("analyze")
        started.set()
        await asyncio.sleep(60)

    research.analyze = hang
    project_id, run_id = store.create(ProjectInput(**COFFEE), "demo")
    task = asyncio.create_task(run_project(store, research, project_id, run_id, checkpoints=checkpoints))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    project = store.get_project(project_id)
    assert project["status"] == "interrupted" and project["outcome"] == "interrupted"
    saved = counts(store)
    assert saved["facts"] == 10 and saved["plan_revisions"] == 0

    resumed = Fake()                                   # a new process: nothing in memory
    store.reopen(run_id, "Research resumed. Saved stages are reused.")
    await run_project(Store(store.path), resumed, project_id, run_id, checkpoints=checkpoints)
    assert resumed.calls == ["analyze", "strategize", "plan"]          # qualifier, scout and researchers not repeated
    after = counts(store)
    assert after["facts"] == 10 and after["project_companies"] == 3 and after["plan_revisions"] == 1
    assert store.get_project(project_id)["status"] == "complete"

    # Replaying a finished run changes nothing.
    final = counts(store)
    again = Fake()
    await run_project(store, again, project_id, run_id, checkpoints=checkpoints)
    await run_project(store, again, project_id, run_id)
    assert again.calls == [] and counts(store) == final
    messages = [event["message"] for event in store.get_project(project_id)["events"]]
    assert len(messages) == len(set(messages)) + messages.count("Research resumed. Saved stages are reused.") - 1


def test_cancel_and_explicit_resume_over_http(settings):
    research = Fake()
    research.hold = 30
    with signed_in(create_app(settings, research=research)) as client:
        url = client.post("/api/projects", json=COFFEE).headers["Location"]
        wait_for(client, url, lambda body: len(body["companies"]) == 3)
        assert client.post(f"{url}/cancel").status_code == 202
        body = wait_for(client, url)
        assert body["status"] == "interrupted" and body["outcome"] == "cancelled"
        assert client.post(f"{url}/cancel").status_code == 409
        research.hold = 0
        assert client.post(f"{url}/resume").status_code == 202
        body = wait_for(client, url)
        assert body["status"] == "complete" and len(body["companies"]) == 3
        assert research.calls.count("scout") == 1
        assert client.post(f"{url}/resume").status_code == 409


# ---- API compatibility and plan export ----

def test_http_demo_flow_plan_download_reload_and_history(settings):
    with signed_in(create_app(settings, research=Fake())) as client:
        created = client.post("/api/projects", json=COFFEE)          # the MVP request shape is unchanged
        assert created.status_code == 202 and set(created.json()) == {"id"}
        url = created.headers["Location"]
        body = wait_for(client, url)
        legacy = {"id", "idea", "location", "created_at", "run_id", "mode", "status", "started_at", "finished_at",
                  "message", "companies", "events", "analysis"}
        assert legacy <= set(body) and body["status"] == "complete" and body["idea"] == COFFEE["idea"]
        assert set(body["analysis"]) == {"gap", "recommendations"} and body["analysis"]["gap"]["fact_ids"]
        assert {"id", "kind", "statement", "evidence_note", "observed_date", "source"} <= set(body["companies"][0]["facts"][0])
        assert body["plan"]["revision"] == 1
        plan = client.get(f"{url}/plan").json()
        assert plan["markdown"].startswith("# Launch plan: I want to open a coffee shop") and plan["trigger"] == "research"
        download = client.get(f"{url}/plan.md")
        assert download.text == plan["markdown"] and download.headers["content-type"].startswith("text/markdown")
        assert "attachment" in download.headers["content-disposition"] and "-r1.md" in download.headers["content-disposition"]
        result = client.get(f"{url}/orchestration").json()
        assert result["brief"]["business_type"] == "physical" and result["plan"]["review"]["missing_sections"] == []
        assert [s["stage"] for s in result["stages"] if s["stage"] != "research"] == [
            "qualify", "scout", "analysis", "strategy", "draft", "review", "plan"]
        assert result["monitor"]["scheduler_enabled"] is False and result["monitor"]["watch"]["enabled"] is False
        assert client.get(f"{url}/plan?revision=2").status_code == 404
        job = client.post(f"{url}/jobs", json={"kind": "watch"})
        assert job.status_code == 202
        done = wait_for(client, job.headers["Location"])
        assert done["status"] == "no_change" and done["revision"] is None
        assert client.post(f"{url}/jobs", json={"kind": "repair"}).status_code == 422
        assert client.put(f"{url}/monitor", json={"watch": True}).json()["watch"]["enabled"] is True
        body = client.get(url).json()
    with signed_in(create_app(settings, research=Fake())) as client:       # reload: everything is persisted
        assert client.get(url).json() == body
        assert client.get(f"{url}/plan.md").text == plan["markdown"]
        assert [r["revision"] for r in client.get(f"{url}/plans").json()["revisions"]] == [1]
        assert client.get(f"{url}/monitor").json()["watch"]["enabled"] is True
        assert client.get("/api/projects/00000000-0000-0000-0000-000000000000/plan").status_code == 404


# ---- watcher and upgrader ----

async def refresh(store, settings, research, project_id, kind):
    return await run_job(store, research, settings, store.create_job(project_id, kind, "manual"))


async def test_watcher_no_change_ignores_rewording_and_new_retrieval_time(store, settings):
    research = Fake()
    project_id, _ = await run(store, research)
    before, plan = counts(store), store.get_plan(project_id)
    stamp = now() + timedelta(days=3)
    reworded = source(PAGE, "page").model_copy(update={"retrieved_at": stamp})
    research.override[ROASTERS] = Finding(facts=[
        price(4.20, text="Flat whites cost four euros twenty per cup.").model_copy(update={"source": reworded}),
        Fact(kind="offering", statement="An espresso bar focused on single-origin filter and pastries.",
             evidence_note="Reworded paraphrase of the same page.", source=reworded),
        Fact(kind="rating", statement="Customers like the coffee but say seating is scarce.",
             evidence_note="Reworded paraphrase.", source=reworded,
             details=FactDetails(platform="Fixture review listing", signal="theme")),
    ])
    job = await refresh(store, settings, research, project_id, "watch")
    assert job["status"] == "no_change" and job["revision"] is None and job["changes"] == []
    assert job["summary"]["confirmed_changes"] == 0 and job["summary"]["newly_observed"] == 0
    after = counts(store)
    assert (after["facts"], after["plan_revisions"], after["fact_changes"]) == (before["facts"], 1, 0)
    assert store.get_plan(project_id)["markdown"] == plan["markdown"]
    facts = store.get_project(project_id)["companies"][0]["facts"]
    assert facts[1]["statement"] == "A flat white is listed at EUR 4.20." and facts[1]["source"]["retrieved_at"] is None


async def test_watcher_confirmed_price_change_keeps_old_evidence_and_adds_revision(store, settings):
    research = Fake()
    project_id, _ = await run(store, research)
    first = store.get_plan(project_id)
    old = store.get_project(project_id)["companies"][0]["facts"][1]
    research.override[ROASTERS] = Finding(facts=[price(4.60)])
    job = await refresh(store, settings, research, project_id, "watch")
    assert job["status"] == "complete" and job["revision"] == 2
    change, = job["changes"]
    assert change["change"] == "changed" and change["before"]["id"] == old["id"]
    assert (change["before"]["details"]["amount"], change["after"]["details"]["amount"]) == (4.2, 4.6)
    current = store.get_project(project_id)["companies"][0]["facts"]
    assert old["id"] not in [f["id"] for f in current] and len(current) == 5         # superseded, not deleted
    with store.connect() as db:
        row = db.execute("SELECT statement, superseded_by FROM facts WHERE id = ?", (old["id"],)).fetchone()
        assert row["statement"] == old["statement"] and row["superseded_by"] == change["after"]["id"]
    second = store.get_plan(project_id)
    assert second["revision"] == 2 and second["trigger"] == "watch" and "confirmed change" in second["change_summary"]
    assert "What changed in this revision" in second["markdown"] and "EUR 4.60" in second["markdown"]
    assert store.get_plan(project_id, 1)["markdown"] == first["markdown"]           # history is immutable
    assert "EUR 4.20" in first["markdown"] and [p["revision"] for p in store.list_plans(project_id)] == [2, 1]
    assert store.evidence_changes(project_id) == job["changes"]


async def test_currency_or_unit_switch_is_newly_observed_not_a_change(store, settings):
    research = Fake()
    project_id, _ = await run(store, research)
    research.override[ROASTERS] = Finding(facts=[price(4.60, currency="USD"), price(21.0, unit="per 250g bag")])
    job = await refresh(store, settings, research, project_id, "watch")
    assert job["status"] == "no_change" and job["revision"] is None
    assert [c["change"] for c in job["changes"]] == ["observed", "observed"] and all(c["before"] is None for c in job["changes"])
    assert "not regenerated" in job["message"] and job["summary"]["confirmed_changes"] == 0
    assert len(store.list_plans(project_id)) == 1
    facts = store.get_project(project_id)["companies"][0]["facts"]
    assert len(facts) == 7 and any(f["details"] and f["details"].get("amount") == 4.2 for f in facts)   # EUR price kept
    assert fact_slot("price", "a", {"item": "Flat white", "unit": "per cup", "currency": "EUR", "amount": 4.2}) != \
        fact_slot("price", "a", {"item": "Flat white", "unit": "per cup", "currency": "USD", "amount": 4.2})


async def test_unreachable_or_missing_data_is_never_a_withdrawal(store, settings):
    research = Fake()
    project_id, _ = await run(store, research)
    before = store.get_project(project_id)["companies"]
    research.override[ROASTERS] = RuntimeError("timeout")
    research.override["Corner Cup Demo Cafe (fictional)"] = Finding(facts=[], notes={"price": "Page returned an error."})
    job = await refresh(store, settings, research, project_id, "watch")
    assert job["status"] == "no_change" and job["summary"]["unreachable"] == 1 and job["changes"] == []
    after = store.get_project(project_id)["companies"]
    assert [[f["id"] for f in c["facts"]] for c in after] == [[f["id"] for f in c["facts"]] for c in before]
    assert after[1]["notes"] == {}                         # a stored price is not replaced by "unknown"
    assert any("could not be checked. Stored findings are unchanged" in e["message"] for e in job["events"])
    for name in list(research.override):
        research.override[name] = RuntimeError("down")
    research.override["Grab and Go Demo Kiosk (fictional)"] = RuntimeError("down")
    job = await refresh(store, settings, research, project_id, "watch")
    assert job["status"] == "failed" and "unchanged" in job["message"] and len(store.list_plans(project_id)) == 1


async def test_upgrader_fills_gaps_within_bounds_and_claims_nothing_without_evidence(store, settings):
    research = Fake()
    project_id, _ = await run(store, research)
    kiosk = "Grab and Go Demo Kiosk (fictional)"
    job = await refresh(store, settings, research, project_id, "upgrade")
    assert job["status"] == "no_change" and "Nothing was improved" in job["message"] and job["revision"] is None
    assert job["summary"]["checked"] == 1               # only the competitor with missing evidence, not all three
    research.calls.clear()
    kiosk_page = "https://example.net/fieldwork-demo/coffee/grab-and-go"
    research.override[kiosk] = Finding(facts=[price(2.90, item="Espresso", url=kiosk_page)])
    job = await refresh(store, settings, research, project_id, "upgrade")
    assert job["status"] == "complete" and job["revision"] == 2 and job["summary"]["eligible"] == 1
    assert job["changes"][0]["change"] == "observed" and "newly observed price claim" in store.get_plan(project_id)["change_summary"]
    assert research.calls.count("scout") == 1 and [c for c in research.calls if c.startswith("research:")] == [f"research:{kiosk}"]
    kiosk_row = store.get_project(project_id)["companies"][2]
    assert "price" not in kiosk_row["notes"] and any(f["kind"] == "price" for f in kiosk_row["facts"])
    assert len(store.get_project(project_id)["companies"]) == 3      # scout offered nothing new; cap untouched


async def test_jobs_are_locked_idempotent_and_resumable(store, settings):
    research = Fake()
    project_id, run_id = await run(store, research)
    job_id = store.create_job(project_id, "watch", "manual")
    with pytest.raises(JobInProgress):
        store.create_job(project_id, "upgrade", "manual")
    research.override[ROASTERS] = Finding(facts=[price(4.60)])
    research.fail["analyze"] = RuntimeError("boom")
    job = await run_job(store, research, settings, job_id)
    assert job["status"] == "partial" and "previous plan is unchanged" in job["message"] and job["revision"] is None
    assert len(store.list_plans(project_id)) == 1 and counts(store)["fact_changes"] == 1     # evidence kept
    del research.fail["analyze"]
    research.calls.clear()
    store.reopen_job(job_id)
    job = await run_job(store, research, settings, job_id)
    assert job["status"] == "complete" and job["revision"] == 2
    assert not [c for c in research.calls if c.startswith("research:")] and counts(store)["fact_changes"] == 1
    store.mark_interrupted()
    assert store.get_job(job_id)["status"] == "complete"


# ---- scheduler ----

async def test_scheduler_is_opt_in_claims_once_and_does_not_catch_up(store, settings):
    assert Settings(_env_file=None).scheduler_enabled is False
    with pytest.raises(ValidationError):
        Settings(_env_file=None, watcher_interval_seconds=5)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, scheduler_jobs_per_tick=50)
    custom = Settings(_env_file=None, watcher_interval_seconds=10800, upgrader_interval_seconds=86400)
    assert (custom.interval("watch"), custom.interval("upgrade")) == (10800, 86400)
    research = Fake()
    project_id, _ = await run(store, research)
    start = now()
    assert await tick(store, research, settings, start + timedelta(days=400)) == []       # not opted in
    store.set_monitor(project_id, "watch", True, start + timedelta(seconds=settings.watcher_interval_seconds))
    assert await tick(store, research, settings, start) == []                              # not due yet
    late = start + timedelta(days=30)                                                      # 30 missed intervals
    ran = await tick(store, research, settings, late)
    assert len(ran) == 1 and store.get_job(ran[0])["trigger"] == "schedule" and store.get_job(ran[0])["kind"] == "watch"
    assert await tick(store, research, settings, late) == []                               # duplicate tick: no second job
    due = store.get_monitors(project_id)["watch"]["next_due_at"]
    assert due == (late + timedelta(seconds=settings.watcher_interval_seconds)).isoformat()
    busy = store.create_job(project_id, "upgrade", "manual")                               # overlap: skipped, not queued
    assert await tick(store, research, settings, late + timedelta(days=2)) == []
    store.finish_job(busy, "no_change", "done")
    assert len(store.list_jobs(project_id)) == 2
    store.set_monitor(project_id, "watch", False, None)
    assert await tick(store, research, settings, late + timedelta(days=90)) == []


def test_scheduler_does_not_start_unless_enabled(settings):
    with signed_in(create_app(settings, research=Fake())) as client:
        assert client.get("/api/config").json()["scheduler_enabled"] is False
        assert client.get("/api/config").json()["mode"] == "demo"


def test_cli_manual_trigger(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RESEARCH_MODE", "demo")
    monkeypatch.setenv("RESEARCH_DB", str(store.path))
    project_id, _ = asyncio.run(run(store, Fake()))
    assert cli_main(["watch", project_id]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "no_change"
    assert cli_main(["plan", project_id]) == 0
    assert capsys.readouterr().out.startswith("# Launch plan")
    assert cli_main(["migrate"]) == 0 and {"0002_orchestration", "pg-0001_schema"} & set(capsys.readouterr().out.split())


# ---- migrations ----

@pytest.mark.sqlite_only
def test_migration_preserves_existing_mvp_data(tmp_path, settings):
    path = tmp_path / "research.db"
    db = sqlite3.connect(path)
    db.executescript((Path(skills.__file__).with_name("migrations") / "0001_mvp.sql").read_text())
    db.execute("INSERT INTO projects VALUES ('11111111-1111-1111-1111-111111111111', 'Old idea', 'Paris', '2026-01-01T00:00:00+00:00')")
    db.execute("""INSERT INTO runs (id, project_id, mode, status, started_at, finished_at, message, analysis) VALUES
               ('r1', '11111111-1111-1111-1111-111111111111', 'demo', 'complete', '2026-01-01', '2026-01-01', 'Research report is ready.',
                '{"gap": {"text": "Old gap", "fact_ids": [1]}, "recommendations": []}')""")
    db.execute("INSERT INTO companies (domain) VALUES ('example.org')")
    db.execute("""INSERT INTO project_companies (project_id, company_id, position, name, website, discovery, status)
               VALUES ('11111111-1111-1111-1111-111111111111', 1, 0, 'Old Co', 'https://example.org/',
               '{"method": "demo_fixture", "url": "https://example.org/"}', 'researched')""")
    db.execute("""INSERT INTO facts (link_id, kind, statement, evidence_note, source_url, source_method)
               VALUES (1, 'offering', 'Old offer', 'Old note for this offer.', 'https://example.org/', 'demo_fixture')""")
    db.execute("INSERT INTO events (run_id, stage, message, at) VALUES ('r1', 'outcome', 'Research report is ready.', '2026-01-01')")
    db.commit()
    db.close()
    store = Store(path)
    store.initialize()
    assert store.migrate() == []                       # each version applies once
    project = store.get_project("11111111-1111-1111-1111-111111111111")
    assert (project["idea"], project["location"], project["status"], project["outcome"]) == ("Old idea", "Paris", "complete", "complete")
    assert project["analysis"]["gap"]["text"] == "Old gap" and project["plan"] is None and project["brief"] is None
    assert project["companies"][0]["facts"][0]["statement"] == "Old offer"
    assert store.request(project["id"]).location == "Paris"
    with signed_in(create_app(settings, research=Fake())) as client:
        url = f"/api/projects/{project['id']}"
        assert client.get(url).json()["companies"][0]["name"] == "Old Co"
        assert client.get(f"{url}/plan").status_code == 404
        assert client.post(f"{url}/jobs", json={"kind": "watch"}).status_code == 409
