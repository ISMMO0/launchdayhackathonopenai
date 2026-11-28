import asyncio
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from .models import ModelOutput
from .website_artifact import WebsiteArtifact

ShortCopy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Heading = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
BodyCopy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class LandingItem(ModelOutput):
    title: Heading
    description: BodyCopy


class LandingSection(ModelOutput):
    title: Heading
    items: Annotated[list[LandingItem], Field(min_length=3, max_length=3)]


class LandingDetails(ModelOutput):
    overview: LandingItem
    benefits: LandingSection
    steps: LandingSection
    faq: LandingSection
    signup: LandingItem


class PrototypeSite(ModelOutput):
    name: ShortCopy
    theme: Literal["plum", "pine", "terracotta"]
    headline: Heading
    description: BodyCopy
    offer_title: Heading
    offer_description: BodyCopy
    action_label: ShortCopy
    landing: LandingDetails
    artifact: WebsiteArtifact | None = None


def report_brief(project: dict) -> dict:
    return {
        "idea": project["idea"],
        "location": project["location"],
        "analysis": project["analysis"],
        "business_brief": project.get("brief"),
        "launch_plan": project.get("launch_plan"),
        "saved_web_notes": project.get("saved_web_notes", []),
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
            landing=LandingDetails(
                overview=LandingItem(
                    title="A gallery you can get your hands on",
                    description="Love the ideas you see in galleries and wish you could try them yourself? "
                                "The Making Room is a New York workshop-gallery concept for curious beginners. "
                                "The first evening pairs guided design exercises with time to make your own piece.",
                ),
                benefits=LandingSection(title="What you’ll take away", items=[
                    LandingItem(title="A first piece of your own", description="Follow one design exercise from rough idea to finished piece you can take home."),
                    LandingItem(title="A technique you can try again", description="See how a facilitator approaches each step, then try it yourself with room to experiment."),
                    LandingItem(title="A starting point for next time", description="Leave with a variation on the exercise you can explore in your own time."),
                ]),
                steps=LandingSection(title="How the pilot works", items=[
                    LandingItem(title="Join the workshop list", description="Let us know you’re interested in the first New York evening."),
                    LandingItem(title="Review the session details", description="When the pilot is planned, review its details before deciding whether to take part."),
                    LandingItem(title="Make something in 90 minutes", description="If you join the pilot, follow a guided exercise and spend time developing your own design."),
                ]),
                faq=LandingSection(title="Before you join", items=[
                    LandingItem(title="Do I need design experience?", description="The first workshop is designed for curious beginners."),
                    LandingItem(title="Where and when is the workshop?", description="The pilot is planned for an evening in New York. The venue and date are still undecided."),
                    LandingItem(title="Does joining reserve a place?", description="Joining registers your interest. You can decide whether to attend when the session is confirmed."),
                ]),
                signup=LandingItem(
                    title="Interested in the first workshop?",
                    description="Join the list to register your interest in the New York pilot.",
                ),
            ),
        )
    return PrototypeSite(
        name=project["idea"][:60],
        theme="plum",
        headline=project["idea"][:120],
        description=f"A launch concept for {project['location']}. Register your interest in the first pilot.",
        offer_title="The first pilot",
        offer_description="Register your interest in an introductory pilot for this business.",
        action_label="Join the pilot list",
        landing=LandingDetails(
            overview=LandingItem(
                title="From idea to first trial",
                description=f"The idea is to bring this project to {project['location']} "
                            "and invite a first group to try it and share what works for them.",
            ),
            benefits=LandingSection(title="What the pilot gives you", items=[
                LandingItem(title="A first look", description="See how the idea would work in practice during an introductory pilot."),
                LandingItem(title="A choice to take part", description="Review the pilot details before making a decision."),
                LandingItem(title="A say in what comes next", description="Share feedback that can shape a later version."),
            ]),
            steps=LandingSection(title="How it works", items=[
                LandingItem(title="Register interest", description="Join the pilot list with your email address."),
                LandingItem(title="Review the plan", description="Check the pilot details when they are available."),
                LandingItem(title="Try the pilot", description="If it fits, take part and share your experience."),
            ]),
            faq=LandingSection(title="Questions about the pilot", items=[
                LandingItem(title="Where is it planned?", description=f"The project targets {project['location']}."),
                LandingItem(title="When will it start?", description="The pilot dates are still undecided."),
                LandingItem(title="Am I committing to attend?", description="The list records interest. You can decide whether to attend once details are available."),
            ]),
            signup=LandingItem(title="Want to try the pilot?", description="Register your interest in being part of the introductory trial."),
        ),
    )
