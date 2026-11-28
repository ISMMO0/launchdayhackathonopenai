from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import tldextract
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

DOMAIN_PARTS = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)
Mode = Literal["demo", "live"]
Status = Literal["running", "complete", "partial", "failed", "interrupted"]
FactKind = Literal["offering", "price", "rating", "location"]
Idea = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=400)]
Location = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
EVIDENCE_KINDS = {"offering", "price", "rating", "location"}


def web_url(value: str) -> str:
    if len(value) > 1800 or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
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


class ProjectInput(BaseModel):
    idea: Idea
    location: Location


class CheckoutInput(BaseModel):
    email: str
    plan_id: Literal["solo", "builder"]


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


class FactOutput(ModelOutput):
    kind: FactKind
    statement: str
    source_url: str
    evidence_note: str
    observed_date: date | None


class ResearchOutput(ModelOutput):
    facts: list[FactOutput]
    address: Address | None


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


class Pin(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    source: Source


class Finding(BaseModel):
    facts: list[Fact]
    pin: Pin | None = None
