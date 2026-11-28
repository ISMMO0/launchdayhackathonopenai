import asyncio
from typing import Protocol

from .models import AnalystOutput, Candidate, Finding, ProjectInput
from .store import Store


class Research(Protocol):
    async def scout(self, request: ProjectInput) -> list[Candidate]: ...
    async def research(self, request: ProjectInput, company: Candidate) -> Finding: ...
    async def analyze(self, request: ProjectInput, companies: list[dict]) -> AnalystOutput: ...


async def run_project(store: Store, research: Research, project_id: str, run_id: str, request: ProjectInput) -> None:
    try:
        await execute(store, research, project_id, run_id, request)
    except asyncio.CancelledError:
        store.finish(run_id, "interrupted", "The server stopped during research. Saved findings are available.")
        raise
    except Exception:
        store.finish(run_id, "failed", "Research stopped unexpectedly. Any saved findings are available.")


async def execute(store: Store, research: Research, project_id: str, run_id: str, request: ProjectInput) -> None:
    try:
        candidates = (await asyncio.wait_for(research.scout(request), timeout=40))[:5]
    except Exception:
        store.finish(run_id, "failed", "The scout could not complete. Check the research configuration and try again.")
        return
    links = store.save_candidates(project_id, run_id, candidates)
    if not links:
        store.finish(run_id, "partial", "No eligible competitors were found for this market.")
        return

    store.event(run_id, "research", "Researchers are checking competitor sources.")
    concurrency = asyncio.Semaphore(3)

    async def research_one(link_id: int, company: Candidate) -> None:
        async with concurrency:
            try:
                finding = await asyncio.wait_for(research.research(request, company), timeout=45)
            except Exception:
                finding = Finding(facts=[])
            store.save_finding(run_id, link_id, company.name, finding)

    async with asyncio.TaskGroup() as jobs:
        for link, company in zip(links, candidates, strict=True):
            jobs.create_task(research_one(link, company))
    companies = store.get_project(project_id)["companies"]
    verified = sum(bool(company["facts"]) for company in companies)
    if not verified:
        store.finish(run_id, "partial", "Competitors were identified. No eligible facts could be saved.")
        return

    store.event(run_id, "analysis", "The analyst is reviewing the saved findings.")
    try:
        analysis = await asyncio.wait_for(research.analyze(request, companies), timeout=35)
    except Exception:
        analysis = None
    if analysis is None or not (analysis.gap or analysis.recommendations):
        store.finish(run_id, "partial", "Saved findings are available. The analysis could not be completed.")
    elif verified < len(companies):
        store.finish(run_id, "partial", "Research finished with gaps. Some competitors have no saved findings.", analysis)
    else:
        store.finish(run_id, "complete", "Research report is ready.", analysis)
