import json
from datetime import datetime
from typing import TypeVar

from openai import AsyncOpenAI
from openai.lib._parsing._responses import type_to_text_format_param
from pydantic import ValidationError
from openai.types.responses import Response

from .config import STAGE_BUDGETS, Settings, StageError
from .geocode import Geocoder
from .models import (
    BusinessBrief, Candidate, Fact, FactDetails, Finding, MarketAnalysis, ModelOutput, PlanDraft, ProjectInput,
    QualifierOutput, ResearchOutput, ScoutOutput, Source, Strategy, normalized_domain, web_url,
)
from .skills import SEARCH_AGENTS, load_skill
from .store import now

MAX_COMPETITORS = 5
MAX_FACTS = 8
Output = TypeVar("Output", bound=ModelOutput)

def response_sources(response: Response, at: datetime) -> dict[str, Source]:
    sources: dict[str, Source] = {}

    def record(url: str, method: str, title: str | None = None) -> None:
        try:
            url = web_url(url)
        except ValueError:
            return
        if url not in sources or sources[url].method != "web_open" or method == "web_open":
            previous = sources.get(url)
            sources[url] = Source(url=url, method=method, title=title or (previous.title if previous else None),
                                  retrieved_at=at)
        elif title:
            sources[url] = sources[url].model_copy(update={"title": title[:200]})

    for item in response.output:
        if item.type == "web_search_call" and item.status == "completed":
            action = item.action
            if action.type == "open_page" and action.url:
                record(action.url, "web_open")
            if action.type == "search":
                for result in action.sources or []:
                    record(result.url, "web_search")
        if item.type == "message":
            for content in item.content:
                if content.type != "output_text":
                    continue
                for annotation in content.annotations:
                    if annotation.type == "url_citation":
                        record(annotation.url, "web_search", (annotation.title or "")[:200] or None)
    return sources


def clean_details(kind: str, details: FactDetails | None) -> FactDetails | None:
    """Keep only structured values that are complete enough to compare; anything else stays unknown."""
    if details is None:
        return None
    text = lambda value, limit: (value.strip()[:limit] or None) if value else None  # noqa: E731
    if kind == "price":
        currency = (details.currency or "").strip().upper()
        item, unit = text(details.item, 80), text(details.unit, 60)
        if not (item or unit):
            return None
        priced = len(currency) == 3 and currency.isalpha() and details.amount is not None and 0 <= details.amount < 1e7
        return FactDetails(item=item, unit=unit, currency=currency if priced else None,
                           amount=details.amount if priced else None)
    if kind == "rating":
        platform = text(details.platform, 80)
        if not platform:
            return None
        scored = (details.signal != "theme" and details.score is not None and details.scale is not None
                  and 0 < details.scale <= 100 and 0 <= details.score <= details.scale)
        if not scored:
            return FactDetails(platform=platform, signal="theme")
        count = details.review_count if details.review_count is not None and details.review_count >= 0 else None
        return FactDetails(platform=platform, signal="score", score=details.score, scale=details.scale, review_count=count)
    return None


def sourced_facts(output: ResearchOutput, sources: dict[str, Source]) -> list[Fact]:
    facts = []
    seen = set()
    for item in output.facts:
        try:
            source = sources.get(web_url(item.source_url))
        except ValueError:
            continue
        statement, evidence = item.statement.strip(), item.evidence_note.strip()
        key = (item.kind, statement.casefold())
        if (source is None or not 3 <= len(statement) <= 300 or not 8 <= len(evidence) <= 350
                or key in seen or (item.observed_date and item.observed_date > now().date())):
            continue
        seen.add(key)
        facts.append(Fact(kind=item.kind, statement=statement, evidence_note=evidence,
                          observed_date=item.observed_date, source=source, details=clean_details(item.kind, item.details)))
        if len(facts) == MAX_FACTS:
            break
    return facts


def read_output(response: Response, schema: type[Output], agent: str) -> Output:
    budget = STAGE_BUDGETS[agent][0]
    if response.status == "incomplete":
        reason = getattr(response.incomplete_details, "reason", None)
        if reason == "max_output_tokens":
            raise StageError("truncated", f"The {agent} response was cut off at its {budget}-token output budget.")
        raise StageError("incomplete", f"The {agent} response was incomplete ({reason or 'no reason given'}).")
    if response.status != "completed":
        raise StageError("incomplete", f"The {agent} response ended with status {response.status}.")
    texts = []
    for item in response.output:
        if item.type == "message":
            for content in item.content:
                if content.type == "refusal":
                    raise StageError("refused", f"The model declined the {agent} request.")
                if content.type == "output_text":
                    texts.append(content.text)
    if len(texts) != 1:
        raise StageError("invalid", f"The {agent} response contained no structured result.")
    try:
        return schema.model_validate_json(texts[0])
    except ValidationError:
        raise StageError("invalid", f"The {agent} response did not match the required schema.") from None


def fact_rows(companies: list[dict]) -> list[dict]:
    """What reasoning stages see: saved facts only, with their IDs. No URLs to follow, no page text."""
    return [{"id": fact["id"], "competitor": company["name"], "kind": fact["kind"], "statement": fact["statement"],
             "details": fact.get("details"), "observed_date": fact.get("observed_date")}
            for company in companies for fact in company["facts"]]


def evidence_notes(companies: list[dict]) -> list[dict]:
    return [{"competitor": company["name"], "unavailable": company.get("notes") or {},
             "has_findings": bool(company["facts"])} for company in companies]


class LiveResearch:
    def __init__(self, settings: Settings, client: AsyncOpenAI, geocoder: Geocoder):
        self.settings = settings
        self.client = client
        self.geocoder = geocoder
        self.models = {
            "qualifier": settings.openai_qualifier_model, "scout": settings.openai_scout_model,
            "researcher": settings.openai_research_model, "analyst": settings.openai_analyst_model,
            "strategist": settings.openai_strategist_model, "planner": settings.openai_planner_model,
            "watcher": settings.openai_research_model, "upgrader": settings.openai_research_model,
        }

    async def ask(self, agent: str, data: dict, schema: type[Output]) -> tuple[Output, dict[str, Source]]:
        """One Responses call. Instructions are the agent's skill file; tools come from code, never from content.

        The response is checked before it is parsed: a truncated, refused or otherwise incomplete
        response raises StageError with the reason, so partial JSON is never treated as a result.
        """
        skill = load_skill(agent)
        max_output_tokens, timeout = STAGE_BUDGETS[agent]
        options = {}
        if agent in SEARCH_AGENTS:
            options = {
                "tools": [{"type": "web_search", "search_context_size": "medium"}],
                "tool_choice": "required",
                "max_tool_calls": 3,
                "include": ["web_search_call.action.sources"],
            }
        response = await self.client.responses.create(
            model=self.models[agent], instructions=skill.text,
            input=json.dumps(data, ensure_ascii=False, default=str),
            text={"format": type_to_text_format_param(schema)},
            reasoning={"effort": "low"}, max_output_tokens=max_output_tokens, store=False, timeout=timeout, **options,
        )
        return read_output(response, schema, agent), response_sources(response, now()) if options else {}

    async def qualify(self, request: ProjectInput) -> QualifierOutput:
        output, _ = await self.ask("qualifier", request.model_dump(), QualifierOutput)
        return output

    async def scout(self, brief: BusinessBrief) -> list[Candidate]:
        # Budget and constraints are private to the founder and are not needed to find competitors.
        output, sources = await self.ask(
            "scout", brief.model_dump(include={"idea", "business_type", "location", "target_customer"}), ScoutOutput)
        candidates = []
        domains = set()
        reported_domains = {normalized_domain(url) for url in sources}
        for item in output.companies:
            try:
                website = web_url(item.website)
                domain = normalized_domain(website)
                source = sources.get(web_url(item.discovery_url))
            except ValueError:
                continue
            name = item.name.strip()
            if source is None or domain in domains or domain not in reported_domains or not 2 <= len(name) <= 120:
                continue
            domains.add(domain)
            candidates.append(Candidate(name=name, domain=domain, website=website, discovery=source))
            if len(candidates) == MAX_COMPETITORS:
                break
        return candidates

    async def research(self, brief: BusinessBrief, company: Candidate, *, focus: list[str] | None = None,
                       known: list[dict] | None = None) -> Finding:
        """First research, or a Watcher/Upgrader recheck when `known` facts are supplied."""
        agent = "researcher" if known is None else ("upgrader" if focus else "watcher")
        data = {"market": brief.model_dump(include={"idea", "business_type", "location", "target_customer"}),
                "company": company.name, "website": company.website}
        if known is not None:
            data |= {"focus": focus or [], "known": [
                {"kind": fact["kind"], "statement": fact["statement"], "details": fact.get("details"),
                 "source_url": fact["source"]["url"]} for fact in known]}
        output, sources = await self.ask(agent, data, ResearchOutput)
        facts = sourced_facts(output, sources)
        pin = await self.geocoder.lookup(output.address, facts) if output.address and self.geocoder else None
        kinds = {fact.kind for fact in facts}
        notes = {gap.kind: gap.reason.strip()[:240] for gap in output.gaps if gap.kind not in kinds and gap.reason.strip()}
        return Finding(facts=facts, pin=pin, notes=notes)

    async def analyze(self, brief: BusinessBrief, companies: list[dict]) -> MarketAnalysis:
        output, _ = await self.ask("analyst", {"brief": brief.model_dump(), "facts": fact_rows(companies),
                                               "evidence_notes": evidence_notes(companies)}, MarketAnalysis)
        return output

    async def strategize(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis) -> Strategy:
        output, _ = await self.ask("strategist", {"brief": brief.model_dump(), "facts": fact_rows(companies),
                                                  "analysis": analysis.model_dump()}, Strategy)
        return output

    async def plan(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis,
                   strategy: Strategy) -> PlanDraft:
        output, _ = await self.ask("planner", {
            "brief": brief.model_dump(), "facts": fact_rows(companies), "evidence_notes": evidence_notes(companies),
            "analysis": analysis.model_dump(), "strategy": strategy.model_dump()}, PlanDraft)
        return output
