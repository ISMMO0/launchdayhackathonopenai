import asyncio
import re

from .models import (
    BusinessBrief, Candidate, Fact, FactDetails, Finding, MarketAnalysis, Pin, PlanDraft, ProjectInput,
    QualifierOutput, Source, Strategy, normalized_domain,
)


def source(url: str, title: str) -> Source:
    return Source(url=url, title=title, method="demo_fixture")


# A fixed demonstration market. Coordinates were checked against the linked place entries.
MUSEUMS = [
    (
        "Museum of Modern Art", "https://visit.moma.org/select", "11 West 53rd Street, New York",
        "Modern and contemporary art exhibitions.", 40.7617, -73.9775, "Museum_of_Modern_Art",
        "https://en.wikipedia.org/wiki/Museum_of_Modern_Art",
    ),
    (
        "Cooper Hewitt", "https://www.cooperhewitt.org/visit/", "2 East 91st Street, New York",
        "Design exhibitions and collections.", 40.7847, -73.9581, "Cooper_Hewitt%2C_Smithsonian_Design_Museum",
        "https://www.cooperhewitt.org/visit/",
    ),
    (
        "Museum of Arts and Design", "https://madmuseum.org/visit", "2 Columbus Circle, New York",
        "Craft, design, and art exhibitions.", 40.76750, -73.98194, "Museum_of_Arts_and_Design",
        "https://madmuseum.org/visit",
    ),
]


# Fictional competitors on IANA-reserved example domains. Nothing here describes a real business:
# attaching sample prices or ratings to real brands would be fabrication, even in a demo.
def _price(statement: str, item: str, unit: str, currency: str, amount: float) -> tuple:
    return ("price", statement, "The fixture price list shows this price.",
            FactDetails(item=item, unit=unit, currency=currency, amount=amount))


def _score(platform: str, score: float, count: int) -> tuple:
    return ("rating", f"Rated {score:g} out of 5 from {count} reviews on {platform}.",
            "The fixture listing shows this average score and review count.",
            FactDetails(platform=platform, score=score, scale=5, review_count=count, signal="score"))


def _theme(platform: str, statement: str) -> tuple:
    return ("rating", statement, "Paraphrase of a recurring point in the fixture reviews; not a quotation.",
            FactDetails(platform=platform, signal="theme"))


def _offer(statement: str) -> tuple:
    return ("offering", statement, "The fixture page describes this offer.", None)


COFFEE = [
    ("Fixture Roasters (fictional)", "https://example.com/fieldwork-demo/coffee/fixture-roasters", [
        _offer("Specialty espresso bar with single-origin filter coffee and a small pastry counter."),
        _price("A flat white is listed at EUR 4.20.", "Flat white", "per cup", "EUR", 4.20),
        _price("A filter coffee is listed at EUR 3.50.", "Filter coffee", "per cup", "EUR", 3.50),
        _score("Fixture review listing", 4.6, 312),
        _theme("Fixture review listing", "Reviewers praise the coffee quality and several mention there are few seats."),
    ], {}),
    ("Corner Cup Demo Cafe (fictional)", "https://example.org/fieldwork-demo/coffee/corner-cup", [
        _offer("Neighbourhood cafe with all-day brunch and laptop-friendly seating."),
        _price("A cappuccino is listed at EUR 3.80.", "Cappuccino", "per cup", "EUR", 3.80),
        _theme("Fixture review listing", "Reviewers repeatedly mention long waits during weekend brunch."),
    ], {}),
    ("Grab and Go Demo Kiosk (fictional)", "https://example.net/fieldwork-demo/coffee/grab-and-go", [
        _offer("Takeaway-only espresso kiosk beside a transit stop, open from 06:30 on weekdays."),
        _score("Fixture review listing", 3.9, 128),
    ], {"price": "The fixture page has no published price list."}),
]
SAAS = [
    ("LedgerLoop Demo (fictional)", "https://example.com/fieldwork-demo/saas/ledgerloop", [
        _offer("Invoicing with automated payment reminders and bank-feed reconciliation for freelancers."),
        _price("The Starter plan is listed at USD 12 per user per month.", "Starter plan", "per user per month", "USD", 12),
        _price("The Pro plan is listed at USD 29 per user per month.", "Pro plan", "per user per month", "USD", 29),
        _score("Fixture software directory", 4.4, 210),
        _theme("Fixture software directory", "Reviewers who work alone describe the initial setup as long."),
    ], {}),
    ("Remindly Demo (fictional)", "https://example.org/fieldwork-demo/saas/remindly", [
        _offer("Reminder automation add-on for existing invoicing tools, by email and SMS, with a free tier."),
        _price("The paid plan is listed at USD 9 per month for up to 50 invoices.", "Paid plan", "per month, up to 50 invoices", "USD", 9),
    ], {"rating": "The review platform was not accessible in the fixture; no review evidence is stored."}),
    ("SuiteDemo Enterprise (fictional)", "https://example.net/fieldwork-demo/saas/suitedemo", [
        _offer("Full accounting suite for small and mid-size teams with approval workflows."),
        _score("Fixture software directory", 4.1, 1020),
        _theme("Fixture software directory", "Reviewers praise the breadth of features; small teams describe it as heavy."),
    ], {"price": "The fixture pricing page says contact sales; no price is published."}),
]
FIXTURES = {"coffee": COFFEE, "saas": SAAS}
PHYSICAL = r"\b(coffee|caf[eé]|espresso|bakery|tea ?room|restaurant|bar|shop|store|boutique|studio|gym|salon|gallery|museum|workshop|clinic|kiosk|food truck)\b"
SOFTWARE = r"\b(saas|software|app|platform|api|plugin|extension|dashboard|online tool|web tool|marketplace)\b"
VAGUE = {"", "online", "anywhere", "unknown", "tbd", "n/a", "na", "none", "?", "somewhere", "not sure"}


def business_type(idea: str) -> str:
    text = idea.casefold()
    if re.search(SOFTWARE, text):
        return "software"
    return "physical" if re.search(PHYSICAL, text) else "other"


def fixture_name(idea: str) -> str:
    text = idea.casefold()
    if re.search(r"\b(coffee|caf[eé]|espresso|bakery|tea ?room)\b", text):
        return "coffee"
    return "saas" if business_type(idea) == "software" else "museum"


class DemoResearch:
    """Explicit demo provider: fixed fixtures and rule-based templates. It never calls a model or the web."""
    models = dict.fromkeys(("qualifier", "scout", "researcher", "analyst", "strategist", "planner", "watcher", "upgrader"),
                           "demo-fixture (no model)")

    def __init__(self, delay: float = 1.0):
        self.delay = delay

    async def pause(self, seconds: float) -> None:
        if self.delay:
            await asyncio.sleep(seconds * self.delay)

    async def qualify(self, request: ProjectInput) -> QualifierOutput:
        words = re.findall(r"[^\W\d_]{3,}", request.idea)
        location = request.location
        if not location:
            # Only a place the founder literally wrote ("... in Lyon") is used; nothing is guessed.
            match = re.search(r"\bin ((?:[A-Z][\w'-]+)(?: [A-Z][\w'-]+){0,2})\s*[.!]?$", request.idea)
            location = match.group(1) if match else None
        return QualifierOutput(
            brief=BusinessBrief(
                idea=request.idea, business_type=request.business_type or business_type(request.idea),
                location=location, target_customer=request.target_customer,
                constraints=list(request.constraints), budget=request.budget),
            idea_is_specific=len(words) >= 3 and not re.fullmatch(r"(?i)\W*(a|an|some|my)?\s*(new )?(business|company|startup|something|idea|project)( idea)?( online)?\W*", request.idea),
        )

    async def scout(self, request) -> list[Candidate]:
        await self.pause(1.1)
        name = fixture_name(request.idea)
        if name == "museum":
            return [
                Candidate(name=name, website=website, domain=normalized_domain(website),
                          discovery=source(website, f"Visit {name}"))
                for name, website, *_ in MUSEUMS
            ]
        return [Candidate(name=company, website=url, domain=normalized_domain(url),
                          discovery=source(url, f"{company} fixture page")) for company, url, *_ in FIXTURES[name]]

    async def research(self, request, company: Candidate, *, focus=None, known=None) -> Finding:
        for rows in FIXTURES.values():
            for index, (name, url, facts, notes) in enumerate(rows):
                if name == company.name:
                    await self.pause(0.5 + index * 0.3)
                    page = source(url, f"{name} fixture page")
                    return Finding(notes=notes, facts=[
                        Fact(kind=kind, statement=statement, evidence_note=note, details=details, source=page)
                        for kind, statement, note, details in facts])
        index, row = next((i, r) for i, r in enumerate(MUSEUMS) if r[0] == company.name)
        name, _, address, offering, lat, lng, coordinate_page, fact_url = row
        await self.pause(0.8 + index * 0.55)
        visit = source(fact_url, f"{name} museum information")
        return Finding(
            facts=[
                Fact(kind="offering", statement=offering,
                     evidence_note="The linked source describes the museum's exhibition focus.", source=visit),
                Fact(kind="location", statement=address,
                     evidence_note="The linked source lists this museum address.", source=visit),
            ],
            pin=Pin(latitude=lat, longitude=lng, source=source(
                f"https://en.wikipedia.org/wiki/{coordinate_page}", f"{name} published coordinates",
            )),
        )

    async def analyze(self, brief: BusinessBrief, companies: list[dict]) -> MarketAnalysis:
        await self.pause(0.4)
        return templates.analysis(brief, companies)

    async def strategize(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis) -> Strategy:
        await self.pause(0.3)
        return templates.strategy(brief, companies, analysis)

    async def plan(self, brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis,
                   strategy: Strategy) -> PlanDraft:
        await self.pause(0.3)
        return templates.plan(brief, companies, analysis, strategy)


from . import templates  # noqa: E402  (templates imports nothing from this module)
