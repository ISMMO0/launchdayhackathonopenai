import re
from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import tldextract
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing_extensions import Annotated

DOMAIN_PARTS = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)
Mode = Literal["demo", "live"]
Status = Literal["running", "complete", "partial", "failed", "interrupted"]
# Richer additive outcome; `status` keeps the five legacy values the UI knows.
Outcome = Literal["complete", "partial", "failed", "interrupted", "needs_input", "cancelled"]
FactKind = Literal["offering", "price", "rating", "location"]
Idea = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=400)]
Location = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
EVIDENCE_KINDS = {"offering", "price", "rating", "location"}


def web_url(value: str) -> str:
    # Hosted search can return a source without a URL; that is an invalid source, not a crash.
    if not isinstance(value, str) or len(value) > 1800 or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        raise ValueError("invalid source URL")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or parsed.username is not None or not parsed.hostname:
        raise ValueError("expected a public HTTP(S) URL")
    host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    parts = DOMAIN_PARTS(host)
    if not parts.top_domain_under_public_suffix or parsed.port not in {None, 80, 443}:
        raise ValueError("expected a public web domain")
    return urlunsplit((parsed.scheme, host, parsed.path or "/", parsed.query, ""))


def normalized_domain(url: str) -> str:
    return DOMAIN_PARTS(urlsplit(web_url(url)).hostname).top_domain_under_public_suffix


BusinessType = Literal["physical", "software", "other"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ProjectInput(BaseModel):
    """Public request. Only `idea` is required; `location` stays accepted exactly as before."""
    idea: Idea
    location: Location | None = None
    business_type: BusinessType | None = None
    target_customer: Short | None = None
    budget: Short | None = None
    constraints: list[Short] = Field(default_factory=list, max_length=8)


class CheckoutInput(BaseModel):
    """The checkout uses the signed-in account's email."""
    model_config = ConfigDict(extra="forbid")
    plan_id: Literal["starter", "pro"]


class AuthInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class ModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CandidateOutput(ModelOutput):
    name: str
    website: str
    discovery_url: str


class ScoutOutput(ModelOutput):
    companies: list[CandidateOutput]


class Address(ModelOutput):
    house_number: str
    street: str
    city: str
    country_code: str
    postcode: str | None


class FactDetails(ModelOutput):
    """Structured value of a price or customer signal. Every field is optional: unknown stays null."""
    item: str | None = None          # priced item or plan name
    unit: str | None = None          # "per cup", "per user per month"
    currency: str | None = None      # ISO code as published
    amount: float | None = None
    platform: str | None = None      # where a rating/review signal was published
    score: float | None = None
    scale: float | None = None
    review_count: int | None = None
    signal: Literal["score", "theme"] | None = None


class FactOutput(ModelOutput):
    kind: FactKind
    statement: str
    source_url: str
    evidence_note: str
    observed_date: date | None
    details: FactDetails | None = None


class GapOutput(ModelOutput):
    kind: Literal["offering", "price", "rating"]
    reason: str


class ResearchOutput(ModelOutput):
    facts: list[FactOutput]
    address: Address | None
    gaps: list[GapOutput] = Field(default_factory=list)


class Insight(ModelOutput):
    text: str
    fact_ids: list[int]


class AnalystOutput(ModelOutput):
    gap: Insight | None
    recommendations: list[Insight]


class Source(BaseModel):
    method: Literal["web_open", "web_search", "demo_fixture", "geocode"]
    url: str
    title: str | None = None
    retrieved_at: datetime | None = None


class Candidate(BaseModel):
    name: str
    website: str
    domain: str
    discovery: Source


class Fact(BaseModel):
    kind: FactKind
    statement: str
    evidence_note: str
    observed_date: date | None = None
    source: Source
    details: FactDetails | None = None


class Pin(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    source: Source


class Finding(BaseModel):
    facts: list[Fact]
    pin: Pin | None = None
    # Evidence that could not be obtained, by kind, with the honest reason ("no published price list").
    notes: dict[str, str] = Field(default_factory=dict)


def _norm(value: object) -> str:
    return " ".join(re.findall(r"[^\W_]+", str(value or "").casefold()))


def fact_comparable(kind: str, details: dict | None) -> bool:
    """True when the fact carries a structured value that can be compared across observations."""
    d = details or {}
    if kind == "price":
        return d.get("amount") is not None and bool(d.get("currency")) and bool(d.get("item") or d.get("unit"))
    return kind == "rating" and d.get("signal") != "theme" and d.get("score") is not None and bool(d.get("platform"))


def fact_slot(kind: str, statement: str, details: dict | None, source_url: str = "") -> str:
    """Stable identity of what a fact describes. Wording is never part of it.

    Comparable facts: kind + item + unit + currency (price) or platform + scale (rating score), so a
    currency or unit switch is a different slot, not a changed value. Text-only facts: kind + source
    page + item/platform, so a reworded paraphrase of the same page maps to the same slot.
    """
    d = details or {}
    if fact_comparable(kind, d):
        if kind == "price":
            return f"price:{_norm(d.get('item'))}|{_norm(d.get('unit'))}|{_norm(d.get('currency'))}"
        return f"rating:{_norm(d['platform'])}|{float(d.get('scale') or 0):g}"
    return f"text:{kind}:{source_url.casefold()}|{_norm(d.get('item') or d.get('platform'))}"


def fact_value(kind: str, statement: str, details: dict | None) -> str | None:
    """The comparable value (amount or score). None for text-only facts: paraphrases are not compared."""
    d = details or {}
    if not fact_comparable(kind, d):
        return None
    return f"{float(d['amount']):.2f}" if kind == "price" else f"{float(d['score']):.2f}"


# ---- Orchestration contracts: qualifier, analyst, strategist, planner ----

class BusinessBrief(ModelOutput):
    idea: str
    business_type: BusinessType
    location: str | None
    target_customer: str | None
    constraints: list[str]
    budget: str | None


class QualifierOutput(ModelOutput):
    brief: BusinessBrief
    idea_is_specific: bool


class Question(BaseModel):
    field: Literal["idea", "location"]
    question: str


class Point(ModelOutput):
    text: str
    fact_ids: list[int]


class MarketAnalysis(ModelOutput):
    comparisons: list[Point]
    segments: list[Point]
    demand_signals: list[Point]
    conflicts: list[Point]
    missing_data: list[str]


class Option(ModelOutput):
    name: str
    rationale: str
    conditions: str
    fact_ids: list[int]


class Area(ModelOutput):
    name: str                        # a named neighbourhood, district or street inside the target location
    rationale: str
    conditions: str                  # what must be verified on site before choosing it
    fact_ids: list[int]


class Strategy(ModelOutput):
    gap: Point | None
    positioning: Point | None
    how_to_compete: list[Point]
    options: list[Option]            # location options (physical) or go-to-market routes (software)
    areas: list[Area]                # physical only: specific places to consider; empty for software
    assumptions: list[str]
    counterevidence: list[Point]

    @model_validator(mode="before")
    @classmethod
    def _saved_before_areas(cls, data):
        # Strategies saved before `areas` existed stay readable; the field remains required for model output.
        if isinstance(data, dict) and "areas" not in data:
            data = data | {"areas": []}
        return data


class Claim(ModelOutput):
    text: str
    basis: Literal["evidence", "recommendation", "assumption"]
    fact_ids: list[int]


class BudgetLine(ModelOutput):
    category: str
    driver: str
    scenario: str | None             # an explicitly labelled assumption, never an observed cost


class Experiment(ModelOutput):
    name: str
    hypothesis: str
    method: str
    success_metric: str
    fact_ids: list[int]


class PlanDraft(ModelOutput):
    executive_summary: list[Claim]
    target_users: list[Claim]
    opportunity: list[Claim]
    alternatives: list[Claim]
    scope: list[Claim]
    distribution: list[Claim]
    pricing_logic: list[Claim]
    budget: list[BudgetLine]
    before_launch: list[Claim]
    first_week: list[Claim]
    days_30: list[Claim]
    days_60: list[Claim]
    days_90: list[Claim]
    experiments: list[Experiment]
    operations: list[Claim]
    risks: list[Claim]
    kpis: list[Claim]
    open_questions: list[str]
