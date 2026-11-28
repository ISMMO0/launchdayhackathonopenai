"""Code-level validation of analyst/strategist/planner output and deterministic Markdown rendering.

The model (or demo template) proposes; this module decides what is kept. Any item that cites a fact
ID that is not stored for the project is dropped, and so is any evidence-based item that cites none.
"""
import copy

from .models import AnalystOutput, Area, Claim, Experiment, Insight, MarketAnalysis, Option, PlanDraft, Point, Strategy

CLAIM_LISTS = (
    "executive_summary", "target_users", "opportunity", "alternatives", "scope", "distribution", "pricing_logic",
    "before_launch", "first_week", "days_30", "days_60", "days_90", "operations", "risks", "kpis",
)
MAX_ITEMS = 6


def fact_index(companies: list[dict]) -> dict[int, dict]:
    return {fact["id"]: fact | {"competitor": company["name"]} for company in companies for fact in company["facts"]}


def _text(value: str, limit: int = 600) -> str | None:
    value = " ".join(value.split())
    return value if 5 <= len(value) <= limit else None


def _ids(fact_ids: list[int], known: set[int]) -> list[int] | None:
    """Deduplicated IDs, or None when any ID is not a stored fact of this project."""
    unique = list(dict.fromkeys(fact_ids))
    return unique if set(unique) <= known else None


def _points(points: list[Point], known: set[int]) -> list[Point]:
    kept = []
    for point in points:
        text, ids = _text(point.text), _ids(point.fact_ids, known)
        if text and ids:
            kept.append(Point(text=text, fact_ids=ids))
    return kept[:MAX_ITEMS]


def _strings(values: list[str], limit: int = 8) -> list[str]:
    return [text for value in values if (text := _text(value, 400))][:limit]


def validate_analysis(output: MarketAnalysis, known: set[int]) -> MarketAnalysis | None:
    clean = MarketAnalysis(
        comparisons=_points(output.comparisons, known), segments=_points(output.segments, known),
        demand_signals=_points(output.demand_signals, known), conflicts=_points(output.conflicts, known),
        missing_data=_strings(output.missing_data),
    )
    return clean if clean.comparisons or clean.segments or clean.demand_signals else None


def validate_strategy(output: Strategy, known: set[int]) -> Strategy | None:
    def one(point: Point | None) -> Point | None:
        return (_points([point], known) or [None])[0] if point else None

    options = []
    for option in output.options:
        name, rationale, conditions = _text(option.name, 120), _text(option.rationale), _text(option.conditions)
        ids = _ids(option.fact_ids, known)
        if name and rationale and conditions and ids:      # an option without conditions is not conditional
            options.append(Option(name=name, rationale=rationale, conditions=conditions, fact_ids=ids))
    areas = []
    for area in output.areas:
        name, rationale, conditions = _text(area.name, 80), _text(area.rationale), _text(area.conditions)
        ids = _ids(area.fact_ids, known)
        if name and rationale and conditions and ids:      # a place to open must say why and what to verify
            areas.append(Area(name=name, rationale=rationale, conditions=conditions, fact_ids=ids))
    clean = Strategy(
        gap=one(output.gap), positioning=one(output.positioning), how_to_compete=_points(output.how_to_compete, known)[:4],
        options=options[:3], areas=areas[:3], assumptions=_strings(output.assumptions),
        counterevidence=_points(output.counterevidence, known),
    )
    if not (clean.gap or clean.positioning) or not (clean.assumptions or clean.counterevidence):
        return None
    return clean


def _claims(claims: list[Claim], known: set[int]) -> list[Claim]:
    kept = []
    for claim in claims:
        text, ids = _text(claim.text), _ids(claim.fact_ids, known)
        if not text or ids is None:
            continue
        if claim.basis == "assumption":
            kept.append(Claim(text=text, basis="assumption", fact_ids=[]))
        elif ids:
            kept.append(Claim(text=text, basis=claim.basis, fact_ids=ids))
    return kept[:MAX_ITEMS]


def validate_plan(output: PlanDraft, known: set[int]) -> PlanDraft | None:
    data = {name: _claims(getattr(output, name), known) for name in CLAIM_LISTS}
    experiments = []
    for item in output.experiments:
        parts = [_text(item.name, 120), _text(item.hypothesis), _text(item.method), _text(item.success_metric)]
        ids = _ids(item.fact_ids, known)
        if all(parts) and ids:
            experiments.append(Experiment(name=parts[0], hypothesis=parts[1], method=parts[2],
                                          success_metric=parts[3], fact_ids=ids))
    budget = [line for line in output.budget if _text(line.category, 120) and _text(line.driver)][:10]
    clean = PlanDraft(**data, budget=budget, experiments=experiments[:5], open_questions=_strings(output.open_questions, 10))
    phases = clean.before_launch + clean.first_week + clean.days_30 + clean.days_60 + clean.days_90
    return clean if clean.executive_summary and phases else None


REQUIRED = {
    "executive_summary": "Executive summary", "target_users": "Target users", "opportunity": "Opportunity",
    "scope": "Product/service scope", "pricing_logic": "Pricing logic", "budget": "Startup budget categories",
    "before_launch": "Before launch", "first_week": "First week", "days_30": "30 days", "days_60": "60 days",
    "days_90": "90 days", "experiments": "Validation experiments", "operations": "Operations", "risks": "Risks",
    "kpis": "KPIs",
}


def count_items(plan: PlanDraft) -> int:
    return sum(len(getattr(plan, name)) for name in (*CLAIM_LISTS, "budget", "experiments"))


def missing_sections(plan: PlanDraft, strategy: Strategy, brief) -> list[str]:
    """Required sections that have no content left after validation. A heading is not content."""
    missing = [title for name, title in REQUIRED.items() if not getattr(plan, name)]
    if brief.business_type in ("physical", "software") and not (strategy.options and plan.distribution):
        missing.append("Location options" if brief.business_type == "physical" else "Distribution / go-to-market")
    return missing


def legacy_analysis(strategy: Strategy, plan: PlanDraft | None) -> AnalystOutput | None:
    """The MVP `analysis` field (gap + up to three first tests), derived from the validated outputs."""
    lead = strategy.gap or strategy.positioning
    tests = [Insight(text=f"{item.name}: {item.method}"[:420], fact_ids=item.fact_ids)
             for item in (plan.experiments if plan else [])][:3]
    if not lead and not tests:
        return None
    return AnalystOutput(gap=Insight(text=lead.text[:420], fact_ids=lead.fact_ids) if lead else None,
                         recommendations=tests)


# ---- Markdown ----

def _cell(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def _price(fact: dict) -> str:
    d = fact.get("details") or {}
    if d.get("amount") is None or not d.get("currency"):
        return fact["statement"]
    label = " ".join(part for part in (d.get("item"), d.get("unit")) if part)
    return f"{label}: {d['currency']} {d['amount']:.2f}".strip(": ")


def _signal(fact: dict) -> str:
    d = fact.get("details") or {}
    if d.get("score") is None or d.get("signal") == "theme":
        return fact["statement"]
    scale = f"/{d['scale']:g}" if d.get("scale") else ""
    count = f", {d['review_count']} reviews" if d.get("review_count") is not None else ""
    return f"{d['score']:g}{scale} on {d.get('platform') or 'unnamed platform'}{count}"


def _observed(fact: dict) -> str:
    source = fact["source"]
    if fact.get("observed_date"):
        return f"source date {fact['observed_date']}"
    if source.get("retrieved_at"):
        return f"retrieved {source['retrieved_at'][:10]}"
    return "fixture, no retrieval time" if source["method"] == "demo_fixture" else "time not recorded"


NOTE_LABELS = {"saved_data": "Summary of saved findings (chat answer)",
               "web_research": "Web research note (unverified hypothesis, not a competitor finding)"}


def add_note(structure: dict, note: dict, revision: int, created: str) -> tuple[str, dict, str]:
    """A new plan structure equal to the previous one plus one chat note. Nothing else is rewritten."""
    summary = f"Added a supplemental research note from the project chat ({NOTE_LABELS[note['basis']].lower()})."
    new = copy.deepcopy(structure) | {
        "revision": revision, "created_at": created, "trigger": "chat", "change_summary": [summary],
        "research_notes": [*structure.get("research_notes", []), note]}
    return render_markdown(new), new, summary


def render_markdown(s: dict) -> str:
    """Pure function of a stored plan structure, so any revision re-renders identically."""
    facts = fact_index(s["companies"])
    brief, plan, strategy, analysis = s["brief"], s["plan"], s["strategy"], s["analysis"]
    physical, software = brief["business_type"] == "physical", brief["business_type"] == "software"
    out: list[str] = []
    number = 0

    def cite(ids: list[int]) -> str:
        return " ".join(f"[F{i}]({facts[i]['source']['url']})" for i in ids if i in facts)

    def section(title: str) -> None:
        nonlocal number
        number += 1
        out.extend(["", f"## {number}. {title}", ""])

    def claims(items: list[dict]) -> None:
        for item in items:
            if item["basis"] == "assumption":
                out.append(f"- **Assumption (not observed):** {item['text']}")
            elif item["basis"] == "recommendation":
                out.append(f"- **Recommendation:** {item['text']} Based on {cite(item['fact_ids'])}.")
            else:
                out.append(f"- {item['text']} {cite(item['fact_ids'])}")

    def points(title: str, items: list[dict]) -> None:
        if items:
            out.extend([f"**{title}**", ""] + [f"- {p['text']} {cite(p['fact_ids'])}" for p in items] + [""])

    out.append(f"# Launch plan: {brief['idea']}")
    out.append("")
    if s["mode"] == "demo":
        out.append("> **Demo fixture.** Competitors, prices and reviews below are fictional sample data used to "
                   "demonstrate the workflow. This is not live market research and must not be used for decisions.")
    else:
        out.append("> Generated from live web research. Evidence notes are model paraphrases: open each linked "
                   "source before relying on a price or rating. Strategy and plan items are hypotheses.")
    out.extend(["", f"Revision {s['revision']} · {s['created_at'][:16].replace('T', ' ')} UTC · "
                    f"trigger: {s['trigger']} · mode: {s['mode']}"])
    review = s.get("review") or {}
    if review.get("missing_sections") or review.get("rejected_items"):
        out.extend(["", "> **Incomplete plan.** " + (
            "Required sections without validated content: " + ", ".join(review["missing_sections"]) + ". "
            if review.get("missing_sections") else "") + (
            f"{review['rejected_items']} proposed items were removed because they did not cite stored findings. "
            if review.get("rejected_items") else "") + "Missing content is not filled in with guesses."])
    if s.get("change_summary"):
        out.extend(["", "## What changed in this revision", ""] + [f"- {line}" for line in s["change_summary"]])

    section("Executive summary")
    claims(plan["executive_summary"])

    section("Business brief")
    unknown = "not provided"
    out.extend([
        f"- **Idea:** {brief['idea']}",
        f"- **Business type:** {brief['business_type']}",
        f"- **Location / market:** {brief['location'] or unknown}",
        f"- **Target customer:** {brief['target_customer'] or unknown + ' (treated as a hypothesis below)'}",
        f"- **Budget:** {brief['budget'] or unknown + ' (no total is assumed)'}",
        f"- **Constraints:** {'; '.join(brief['constraints']) or 'none stated'}",
    ])

    if plan["target_users"]:
        section("Target users")
        claims(plan["target_users"])

    section("Competitors and published pricing")
    out.extend(["| Competitor | Offer | Published price | Customer signal | Sources |", "| --- | --- | --- | --- | --- |"])
    for company in s["companies"]:
        by_kind = {kind: [f for f in company["facts"] if f["kind"] == kind] for kind in ("offering", "price", "rating")}
        notes = company.get("notes") or {}

        def cell(kind: str, show, empty: str) -> str:
            if by_kind[kind]:
                return "<br>".join(f"{_cell(show(f))} ({_observed(f)})" if kind != "offering" else _cell(show(f))
                                   for f in by_kind[kind])
            return f"Unknown: {_cell(notes[kind])}" if notes.get(kind) else empty

        ids = [f["id"] for kind in by_kind for f in by_kind[kind]]
        out.append("| " + " | ".join([
            f"[{_cell(company['name'])}]({company['website']})",
            cell("offering", lambda f: f["statement"], "No sourced offer saved"),
            cell("price", _price, "Unknown: no published price saved"),
            cell("rating", _signal, "Unknown: no attributable review evidence saved"),
            cite(ids) or "none",
        ]) + " |")
    out.extend(["", "Prices and ratings are as published at the stated time and can change. "
                    "\"Unknown\" means no eligible source was saved, not that the value is zero or absent."])

    if analysis:
        section("Market analysis")
        points("How competitors compare", analysis["comparisons"])
        points("Segments served", analysis["segments"])
        points("Demand signals", analysis["demand_signals"])
        points("Conflicting evidence", analysis["conflicts"])
        if analysis["missing_data"]:
            out.extend(["**Missing data**", ""] + [f"- {item}" for item in analysis["missing_data"]])

    section("Opportunity and alternatives")
    if strategy["gap"]:
        out.extend([f"**Market-gap hypothesis:** {strategy['gap']['text']} {cite(strategy['gap']['fact_ids'])}", ""])
    if strategy["positioning"]:
        out.extend([f"**Positioning:** {strategy['positioning']['text']} {cite(strategy['positioning']['fact_ids'])}", ""])
    points("How to compete", strategy["how_to_compete"])
    claims(plan["opportunity"])
    if plan["alternatives"]:
        out.extend(["", "**Alternatives considered**", ""])
        claims(plan["alternatives"])
    if strategy["counterevidence"]:
        out.append("")
        points("Counterevidence", strategy["counterevidence"])

    if plan["scope"]:
        section("Service scope" if physical else "Product scope")
        claims(plan["scope"])

    if strategy["options"] or plan["distribution"]:
        section("Location recommendation" if physical else
                "Go-to-market and distribution" if software else "Distribution")
        if physical:
            out.extend(["No footfall, rent or demographic data was collected. Each option is conditional on the "
                        "checks listed with it.", ""])
        for option in strategy["options"]:
            out.extend([f"- **{option['name']}.** {option['rationale']} {cite(option['fact_ids'])}",
                        f"  - *Holds only if:* {option['conditions']}"])
        if physical and strategy.get("areas"):
            out.extend(["", "Specific areas to consider (suggestions to verify on site, not findings):", ""])
            for area in strategy["areas"]:
                out.extend([f"- **{area['name']}.** {area['rationale']} {cite(area['fact_ids'])}",
                            f"  - *Verify first:* {area['conditions']}"])
        claims(plan["distribution"])

    if plan["pricing_logic"]:
        section("Pricing logic")
        claims(plan["pricing_logic"])

    if plan["budget"]:
        section("Startup budget")
        out.extend(["Categories to quote before committing. Scenarios are assumptions, not observed costs.", "",
                    "| Category | What drives the cost | Scenario (assumption) |", "| --- | --- | --- |"])
        out.extend(f"| {_cell(b['category'])} | {_cell(b['driver'])} | {_cell(b['scenario']) or 'Not estimated: get quotes'} |"
                   for b in plan["budget"])

    phases = [("Before launch", "before_launch"), ("First week", "first_week"), ("First 30 days", "days_30"),
              ("Days 31-60", "days_60"), ("Days 61-90", "days_90")]
    if any(plan[key] for _, key in phases):
        section("Launch phases")
        for title, key in phases:
            if plan[key]:
                out.extend([f"### {title}", ""])
                claims(plan[key])
                out.append("")

    if plan["experiments"]:
        section("Marketing and validation experiments")
        out.extend(["| Experiment | Hypothesis | Method | Success metric | Evidence |", "| --- | --- | --- | --- | --- |"])
        out.extend(f"| {_cell(e['name'])} | {_cell(e['hypothesis'])} | {_cell(e['method'])} | "
                   f"{_cell(e['success_metric'])} | {cite(e['fact_ids'])} |" for e in plan["experiments"])

    for title, key in (("Operations", "operations"), ("Risks", "risks"), ("KPIs", "kpis")):
        if plan[key]:
            section(title)
            claims(plan[key])

    if plan["open_questions"]:
        section("Unanswered questions")
        out.extend(f"- {item}" for item in plan["open_questions"])

    if strategy["assumptions"]:
        section("Assumptions")
        out.extend(f"- {item}" for item in strategy["assumptions"])

    if s.get("research_notes"):
        section("Supplemental research notes")
        out.extend(["Added on request from the project chat. Each note is a chat answer, not a verified competitor "
                    "finding: a web note is an unverified hypothesis until its source is opened and checked.", ""])
        for note in s["research_notes"]:
            label = NOTE_LABELS.get(note["basis"], NOTE_LABELS["web_research"])
            sources = " ".join(f"[{_cell(c['label'])}: {_cell(c.get('title') or 'source')}]({c['url']})"
                               for c in note["citations"])
            out.extend([f"- **Question:** {_cell(note['question'])}", f"  - **{label}:** {_cell(note['text'])}",
                        f"  - **Sources:** {sources} · added {note['added_at'][:10]}"])

    out.extend(["", "## Evidence appendix", "",
                "Every citation above links to the stored fact below. Method shows how the source reached the app.", "",
                "| ID | Competitor | Kind | Statement | Evidence note | Source | Method | Observed |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |"])
    for fact_id, fact in sorted(facts.items()):
        source = fact["source"]
        out.append(f"| F{fact_id} | {_cell(fact['competitor'])} | {fact['kind']} | {_cell(fact['statement'])} | "
                   f"{_cell(fact['evidence_note'])} | [{_cell(source.get('title') or 'source')}]({source['url']}) | "
                   f"{source['method']} | {_observed(fact)} |")

    out.extend(["", "## Provenance", "", "| Stage | Skill version | Skill SHA-256 | Model |", "| --- | --- | --- | --- |"])
    out.extend(f"| {p['stage']} | {p['skill_version']} | `{p['skill_sha256'][:12]}` | {p['model']} |"
               for p in s["provenance"]["stages"])
    return "\n".join(out).rstrip() + "\n"
