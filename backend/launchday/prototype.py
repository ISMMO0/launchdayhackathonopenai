import asyncio
from typing import Annotated, Literal

from pydantic import StringConstraints

from .models import ModelOutput

ShortCopy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Heading = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
BodyCopy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class PrototypeSite(ModelOutput):
    name: ShortCopy
    theme: Literal["plum", "pine", "terracotta"]
    headline: Heading
    description: BodyCopy
    offer_title: Heading
    offer_description: BodyCopy
    action_label: ShortCopy


def report_brief(project: dict) -> dict:
    return {
        "idea": project["idea"],
        "location": project["location"],
        "analysis": project["analysis"],
        "competitors": [
            {
                "name": company["name"],
                "findings": [
                    {key: fact[key] for key in ("id", "kind", "statement")}
                    for fact in company["facts"]
                ],
            }
            for company in project["companies"] if company["facts"]
        ],
    }


async def demo_prototype(project: dict) -> PrototypeSite:
    await asyncio.sleep(2)
    recommendations = (project["analysis"] or {}).get("recommendations", [])
    if recommendations and project["idea"].casefold() == "a hands-on design workshop gallery":
        return PrototypeSite(
            name="The Making Room",
            theme="terracotta",
            headline="Make something worth keeping.",
            description="A hands-on design workshop gallery for curious people who want to make, explore and learn together.",
            offer_title="An evening in the workshop",
            offer_description="Start with a guided 90-minute design workshop. Leave with something you made and an idea for what to try next.",
            action_label="Join the workshop list",
        )
    return PrototypeSite(
        name=project["idea"][:60],
        theme="plum",
        headline=project["idea"][:120],
        description=f"A launch concept for {project['location']}. Register your interest in the first pilot.",
        offer_title="The first pilot",
        offer_description="Register your interest in an introductory pilot for this business.",
        action_label="Join the pilot list",
    )
