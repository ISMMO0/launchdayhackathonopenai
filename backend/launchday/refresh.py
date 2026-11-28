"""Watcher and Upgrader: two bounded refresh services over an existing project.

Watcher  rechecks the competitors already known, looking for changed prices, ratings or offers.
Upgrader fills missing or stale evidence and may add competitors up to the project cap.

Both reuse the Researcher path and `Store.merge_finding`, which decides in code what counts as a
change. A competitor that cannot be reached changes nothing: missing data is never a withdrawal.
A new plan revision is written only when eligible evidence exists; the previous plan stays stored.
"""
import asyncio
from datetime import timedelta

from .config import Settings
from .models import BusinessBrief, Finding
from .pipeline import (
    MAX_COMPETITORS, RESEARCH_CONCURRENCY, TIMEOUTS, Research, candidate_of, meta, publish_plan, reason,
)
from .skills import SkillMissing
from .store import Store, now

KINDS = ("offering", "price", "rating")
AGENT = {"watch": "watcher", "upgrade": "upgrader"}


def upgrade_targets(companies: list[dict], stale_days: int) -> list[tuple[dict, list[str]]]:
    """Competitors with a missing evidence kind or evidence not verified within `stale_days`."""
    cutoff = (now() - timedelta(days=stale_days)).isoformat()
    targets = []
    for company in companies:
        missing = [kind for kind in KINDS if kind not in {fact["kind"] for fact in company["facts"]}]
        stale = sorted({fact["kind"] for fact in company["facts"] if (fact["verified_at"] or "") < cutoff} & set(KINDS))
        if missing or stale:
            targets.append((company, missing + [kind for kind in stale if kind not in missing]))
    return targets


def describe(change: dict) -> str:
    after, before = change["after"], change["before"]
    if change["change"] == "changed":
        return (f"{change['competitor']}: confirmed change. Was: \"{before['statement']}\" [F{before['id']}]. "
                f"Now: \"{after['statement']}\" [F{after['id']}].")
    return (f"{change['competitor']}: newly observed {after['kind']} claim, \"{after['statement']}\" [F{after['id']}]. "
            "It was not stored before; this does not show that the competitor changed.")


async def execute(store: Store, research: Research, settings: Settings, job: dict) -> None:
    job_id, kind, agent = job["id"], job["kind"], AGENT[job["kind"]]
    project = store.get_project(job["project_id"])
    run_id = project["run_id"]
    if not project["brief"]:
        store.finish_job(job_id, "failed", "This project has no qualified brief yet. Complete its research run first.")
        return
    brief = BusinessBrief.model_validate(project["brief"])
    info = meta(research, agent)
    companies = project["companies"][:MAX_COMPETITORS]
    if kind == "watch":
        targets = [(company, None) for company in companies]
    else:
        targets = upgrade_targets(companies, settings.upgrader_stale_days)
        room = MAX_COMPETITORS - len(project["companies"])
        if room > 0 and not store.stage(job_id, "discover"):
            try:
                found = await asyncio.wait_for(research.scout(brief), timeout=TIMEOUTS["scout"])
            except Exception:
                found = []
            known = {company["domain"] for company in project["companies"]}
            fresh = [c for c in found if c.domain not in known][:room]
            store.save_candidates(project["id"], run_id, fresh, owner=job_id, meta=meta(research, "scout"), stage="discover")
        added = (store.stage(job_id, "discover") or {"output": {"links": []}})["output"]["links"]
        if added:
            project = store.get_project(job["project_id"])
            targets += [(company, list(KINDS)) for company in project["companies"] if company["id"] in added]
    limit = asyncio.Semaphore(RESEARCH_CONCURRENCY)

    async def check(company: dict, focus: list[str] | None) -> dict:
        async with limit:
            done = store.stage(job_id, "research", str(company["id"]))
            if done:
                return done["output"]
            failed = False
            try:
                finding = await asyncio.wait_for(
                    research.research(brief, candidate_of(company), focus=focus, known=company["facts"]),
                    timeout=TIMEOUTS["researcher"])
            except Exception:
                finding, failed = Finding(facts=[]), True
            return store.merge_finding(job_id, run_id, company["id"], company["name"], finding,
                                       agent=agent, meta=info, failed=failed)

    results = await asyncio.gather(*(check(company, focus) for company, focus in targets))
    summary = {
        "checked": len(results), "unreachable": sum(r["failed"] for r in results),
        "confirmed_changes": sum(r["changed"] for r in results), "newly_observed": sum(r["observed"] for r in results),
        "reverified": sum(r["verified"] for r in results), "eligible": sum(r["eligible"] for r in results),
    }
    # Watcher: only a confirmed value change is a market change. Upgrader: any eligible new evidence.
    regenerate = summary["confirmed_changes"] if kind == "watch" else summary["eligible"]
    label = agent.capitalize()
    if not regenerate:
        if results and summary["unreachable"] == len(results):
            store.finish_job(job_id, "failed", f"{label} could not check any competitor. Stored evidence and plan are unchanged.", summary)
        elif summary["newly_observed"]:
            store.finish_job(job_id, "no_change",
                             f"{label} found no confirmed market change. {summary['newly_observed']} newly observed claims "
                             "were saved as evidence; the plan was not regenerated.", summary)
        elif kind == "watch":
            store.finish_job(job_id, "no_change", "Watcher found no market change. The current plan stands.", summary)
        else:
            store.finish_job(job_id, "no_change", "Upgrader found no new eligible evidence. Nothing was improved; "
                                                  "the current plan stands.", summary)
        return
    project = store.get_project(job["project_id"])
    parts = await reason(store, research, project, owner=job_id, job_id=job_id)
    if "plan" not in parts:
        store.finish_job(job_id, "partial", f"{label} saved new evidence, but a new plan could not be produced. "
                                            f"{parts['problem']['detail']} The previous plan is unchanged.", summary)
        return
    summary["missing_sections"] = parts["review"]["missing_sections"]
    lines = [describe(change) for change in store.get_job(job_id)["changes"]][:20]
    revision = publish_plan(store, research, project, parts, source_id=job_id, trigger=kind, change_summary=lines)
    partial = bool(summary["unreachable"] or summary["missing_sections"])
    store.finish_job(job_id, "partial" if partial else "complete",
                     f"{label} saved plan revision {revision} from "
                     f"{summary['confirmed_changes']} confirmed changes and {summary['newly_observed']} newly observed claims."
                     + (" Some competitors could not be checked." if summary["unreachable"] else "")
                     + (" The revision is incomplete: required sections lack validated content."
                        if summary["missing_sections"] else ""), summary, revision)


async def run_job(store: Store, research: Research, settings: Settings, job_id: str,
                  cancelled: set[str] | None = None) -> dict:
    """Run (or resume) one claimed job within its time budget. Always leaves the job in a final state."""
    job = store.get_job(job_id)
    try:
        await asyncio.wait_for(execute(store, research, settings, job), timeout=settings.job_time_budget_seconds)
    except asyncio.TimeoutError:
        store.finish_job(job_id, "partial", "The job reached its time budget. Evidence saved so far is kept.")
    except asyncio.CancelledError:
        if cancelled and job_id in cancelled:
            store.finish_job(job_id, "cancelled", "The job was cancelled. Evidence saved so far is kept.")
        else:
            store.finish_job(job_id, "interrupted", "The server stopped during this job. Saved evidence is kept.")
        raise
    except SkillMissing as error:
        store.finish_job(job_id, "failed", str(error))
    except Exception:
        store.finish_job(job_id, "failed", "The job stopped unexpectedly. Stored evidence and plan are unchanged.")
    return store.get_job(job_id)


async def tick(store: Store, research: Research, settings: Settings, at=None, *, runner=None) -> list[str]:
    """One scheduler pass: claim due opted-in projects and run their jobs one after another.

    Claiming advances each due time from now, so a long outage produces one job, not a backlog.
    """
    ran = []
    for kind in ("watch", "upgrade"):
        for _, job_id in store.claim_due(kind, at or now(), settings.interval(kind), settings.research_mode,
                                         settings.scheduler_jobs_per_tick):
            if job_id:
                if runner is None:
                    await run_job(store, research, settings, job_id)
                else:
                    await runner(job_id)
                ran.append(job_id)
    return ran


async def scheduler(store: Store, research: Research, settings: Settings, *, runner=None) -> None:
    while True:
        await asyncio.sleep(settings.scheduler_tick_seconds)
        try:
            await tick(store, research, settings, runner=runner)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass    # a failed pass must not stop future passes; job state is already recorded
