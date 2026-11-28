import asyncio

from .models import AnalystOutput, Candidate, Fact, Finding, Insight, Pin, ProjectInput, Source, normalized_domain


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


class DemoResearch:
    async def scout(self, request: ProjectInput) -> list[Candidate]:
        await asyncio.sleep(1.1)
        return [
            Candidate(name=name, website=website, domain=normalized_domain(website),
                      discovery=source(website, f"Visit {name}"))
            for name, website, *_ in MUSEUMS
        ]

    async def research(self, request: ProjectInput, company: Candidate) -> Finding:
        index, row = next((i, r) for i, r in enumerate(MUSEUMS) if r[0] == company.name)
        name, _, address, offering, lat, lng, coordinate_page, fact_url = row
        await asyncio.sleep(0.8 + index * 0.55)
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

    async def analyze(self, request: ProjectInput, companies: list[dict]) -> AnalystOutput:
        await asyncio.sleep(0.75)
        ids = [fact["id"] for company in companies for fact in company["facts"] if fact["kind"] == "offering"]
        return AnalystOutput(
            gap=Insight(
                text="A workshop-first gallery could appeal to visitors who want to make something, "
                     "alongside institutions whose visitor pages emphasize exhibitions.",
                fact_ids=ids,
            ),
            recommendations=[
                Insight(text="Pilot a 90-minute evening design workshop and measure paid reservations.", fact_ids=ids),
                Insight(text="Interview recent museum visitors about how often they seek a guided making session.", fact_ids=ids),
            ],
        )
