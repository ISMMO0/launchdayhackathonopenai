from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    amount: str
    projects_per_month: int
    description: str


PLANS = {
    "solo": Plan(
        key="solo",
        name="Solo",
        amount="19.00",
        projects_per_month=2,
        description="For an independent founder exploring a couple of projects.",
    ),
    "builder": Plan(
        key="builder",
        name="Builder",
        amount="39.00",
        projects_per_month=6,
        description="For a founder developing several project ideas each month.",
    ),
}


def public_plans() -> list[dict]:
    return [
        {
            "id": plan.key,
            "name": plan.name,
            "amount": plan.amount,
            "currency": "EUR",
            "interval": "1 month",
            "projects_per_month": plan.projects_per_month,
            "description": plan.description,
        }
        for plan in PLANS.values()
    ]
