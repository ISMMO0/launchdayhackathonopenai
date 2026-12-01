import asyncio
import json
import time
from datetime import datetime, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from support import signed_in
from openai import AsyncOpenAI
from pydantic import SecretStr

from launchday.codex_builder import CodexBuilder
from launchday.config import Settings
from launchday.demo import DemoResearch
from launchday.geocode import address_in_fact, matching_pin
from launchday.live import LiveResearch, response_sources, sourced_facts
from launchday.main import create_app
from launchday.models import Address, Candidate, Fact, Finding, ProjectInput, ResearchOutput, Source, normalized_domain, web_url
from launchday.pipeline import run_project
from launchday.prototype import LandingDetails, LandingItem, LandingSection, PrototypeSite
from launchday.store import RunInProgress, Store

PROJECT = {"idea": "A hands-on design workshop gallery", "location": "New York City"}
MOCK_TIME = datetime(2026, 5, 4, tzinfo=timezone.utc)


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "https://localhost/a", "https://user@museum.org/",
    "https://127.0.0.1/", "https://museum.org:8012/", "https://museum.org/my file",
])
def test_invalid_sources_are_rejected(url):
    with pytest.raises(ValueError):
        web_url(url)


def test_normalized_domain_uses_public_suffix():
    assert normalized_domain("https://WWW.tickets.Example.CO.UK/#visit") == "example.co.uk"
    assert normalized_domain("https://foo.github.io/") == "foo.github.io"
    assert web_url("https://WWW.Example.org/#visit") == "https://www.example.org/"



def test_search_sources_without_a_url_or_title_are_skipped_not_fatal():
    """Regression: hosted search returned a source with url=None, and web_url raised TypeError, failing the
    whole stage (seen as intermittent 'Prototype build failed (TypeError)')."""
    good = "https://example.org/menu"
    searched = SimpleNamespace(type="web_search_call", status="completed", action=SimpleNamespace(
        type="search", sources=[SimpleNamespace(url=None), SimpleNamespace(url=good)]))
    untitled = SimpleNamespace(type="url_citation", url="https://example.org/about", title=None)
    no_url = SimpleNamespace(type="url_citation", url=None, title="Nothing")
    message = SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", annotations=[untitled, no_url])])
    sources = response_sources(SimpleNamespace(output=[searched, message]), MOCK_TIME)
    assert set(sources) == {good, "https://example.org/about"}
    assert sources["https://example.org/about"].title is None
    with pytest.raises(ValueError):
        web_url(None)


def test_facts_need_reported_url_and_keep_provenance():
    listing = "https://example.org/visit"
    opened = SimpleNamespace(type="web_search_call", status="completed",
                             action=SimpleNamespace(type="open_page", url=listing))
    searched = SimpleNamespace(type="web_search_call", status="completed",
                               action=SimpleNamespace(type="search", sources=[SimpleNamespace(url="https://example.org/prices")]))
    failed = SimpleNamespace(type="web_search_call", status="failed",
                             action=SimpleNamespace(type="open_page", url="https://example.org/offerings"))
    citation = SimpleNamespace(type="url_citation", url=listing, title="Visit Example")
    message = SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", annotations=[citation])])
    sources = response_sources(SimpleNamespace(output=[opened, searched, failed, message]), MOCK_TIME)
    output = ResearchOutput.model_validate({
        "address": None,
        "facts": [
            {"kind": "location", "statement": "2 Main Street, Boston", "source_url": listing + "#map",
             "evidence_note": "Visitor information lists this address.", "observed_date": "2026-04-01"},
            {"kind": "price", "statement": "Admission is USD 5", "source_url": "https://example.org/prices",
             "evidence_note": "Admission is listed at 5 dollars.", "observed_date": None},
            {"kind": "rating", "statement": "3 out of 5", "source_url": "https://example.org/unknown",
             "evidence_note": "Unsubstantiated rating.", "observed_date": None},
            {"kind": "offering", "statement": "Hands-on lessons", "source_url": "https://example.org/offerings",
             "evidence_note": "Hands-on classes are listed.", "observed_date": None},
        ],
    })
    location, price = sourced_facts(output, sources)
    assert location.source.method == "web_open"
    assert location.source.title == "Visit Example"
    assert location.source.retrieved_at == MOCK_TIME
    assert location.observed_date.isoformat() == "2026-04-01"
    assert price.source.method == "web_search"
    assert price.observed_date is None


def test_geocode_requires_sourced_precise_address_and_provider_match():
    address = Address(house_number="2", street="Main Street", city="Boston", postcode="02108", country_code="us")
    fact = Fact(kind="location", statement="2 Main Street, Boston", evidence_note="Published visit address.",
                source=Source(url="https://example.org/", method="web_search"))
    row = {"address": {"house_number": "2", "road": "Main Street", "city": "Boston", "postcode": "02108",
                       "country_code": "us"}, "lat": "42.36", "lon": "-71.06", "osm_type": "way", "osm_id": 123}
    assert address_in_fact(address, [fact])
    assert not address_in_fact(address, [fact.model_copy(update={"statement": "Main Street, Boston"})])
    assert matching_pin(address, row).source.url == "https://www.openstreetmap.org/way/123"
    assert matching_pin(address, row | {"address": row["address"] | {"house_number": "20"}}) is None
    assert matching_pin(address, row | {"lat": "nan"}) is None


def test_live_missing_key_never_switches_to_demo(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(_env_file=None, research_mode="live", research_db=tmp_path / "research.db")
    with signed_in(create_app(settings)) as client:
        config = client.get("/api/config").json()
        assert config["mode"] == "live"
        assert config["live_configured"] is False
        response = client.post("/api/projects", json=PROJECT)
        assert response.status_code == 503
        assert "OPENAI_API_KEY" in response.json()["detail"]
        assert client.get("/api/projects").json()["projects"] == []


def test_demo_is_explicit_and_survives_app_restart(tmp_path):
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db")
    with signed_in(create_app(settings)) as client:
        assert client.get("/api/config").json()["mode"] == "demo"
        running = client.post("/api/projects", json=PROJECT)
        assert running.status_code == 202
        assert client.post("/api/projects", json=PROJECT).status_code == 409
        url = running.headers["Location"]
        assert client.get(url).json()["events"][0]["message"] == "Research started."
        for _ in range(150):
            result = client.get(url).json()
            if result["status"] != "running":
                break
            time.sleep(0.1)
        assert result["status"] == "complete"
        assert result["mode"] == "demo"
        assert len(result["companies"]) == 3
        assert all(company["pin"] and company["pin"]["source"]["method"] == "demo_fixture"
                   for company in result["companies"])
        assert all(fact["source"]["retrieved_at"] is None
                   for company in result["companies"] for fact in company["facts"])
        assert all(fact["kind"] != "price" for company in result["companies"] for fact in company["facts"])
    with signed_in(create_app(settings)) as client:
        assert client.get(url).json() == result
        assert client.get("/api/projects").json()["projects"][0]["id"] == result["id"]


@pytest.mark.parametrize("mode", ["demo", "live"])
def test_prototype_starts_once_and_survives_restart(tmp_path, monkeypatch, mode):
    settings = Settings(
        _env_file=None, research_mode=mode, research_db=tmp_path / "research.db",
        openai_api_key=SecretStr(""), codex_api_key=SecretStr("test-key" if mode == "live" else ""),
    )
    store = Store(settings.research_db)
    release = Event()

    async def build(report):
        assert report["id"] == project_id
        assert report["companies"][0]["facts"][0]["statement"] == "Design classes."
        assert await asyncio.to_thread(release.wait, 5)
        detail = LandingItem(title="Intro workshop", description="Try a hands-on class.")
        section = LandingSection(title="The pilot", items=[detail, detail, detail])
        return PrototypeSite(
            name="Design Room", theme="pine", headline="Learn by making.",
            description="Join a local design workshop.", offer_title="Intro workshop",
            offer_description="Try a hands-on class.", action_label="Join the list",
            landing=LandingDetails(overview=detail, benefits=section, steps=section, faq=section, signup=detail),
        )

    builder = AsyncMock(side_effect=build)
    if mode == "demo":
        monkeypatch.setattr("launchday.main.demo_prototype", builder)
    else:
        monkeypatch.setattr(CodexBuilder, "build", builder)
    with signed_in(create_app(settings)) as client:
        config = client.get("/api/config").json()
        assert config["codex_configured"] == (mode == "live")
        assert config["live_configured"] is False
        project_id, run_id = store.create(ProjectInput(**PROJECT), mode, client.user_id)
        url = f"/api/projects/{project_id}"
        assert client.post(url + "/prototype").status_code == 409
        source = Source(url="https://example.com/", method="demo_fixture")
        company = Candidate(name="Example", website=source.url, domain="example.com", discovery=source)
        link_id, = store.save_candidates(project_id, run_id, [company])
        store.save_finding(run_id, link_id, company.name, Finding(facts=[
            Fact(kind="offering", statement="Design classes.", evidence_note="Workshop schedule.", source=source),
        ]))
        store.finish(run_id, "partial", "Saved findings are available.")
        for _ in range(2):
            response = client.post(url + "/prototype")
            assert response.status_code == 202
            assert response.json() == {"status": "building", "site": None}
        release.set()
        for _ in range(30):
            prototype = client.get(url).json()["prototype"]
            if prototype["status"] != "building":
                break
            time.sleep(0.05)
        assert prototype["status"] == "ready"
        assert prototype["site"]["name"] == "Design Room"
        assert prototype["site"]["landing"]["overview"]["title"] == "Intro workshop"
    with signed_in(create_app(settings)) as client:
        assert client.get(url).json()["prototype"] == prototype
        assert client.post(url + "/prototype").json() == prototype
    builder.assert_awaited_once()


async def test_failed_competitor_preserves_success_and_domain_reuse(tmp_path, monkeypatch):
    store = Store(tmp_path / "db")
    store.initialize()
    request = ProjectInput(**PROJECT)
    research = DemoResearch()
    candidates = await research.scout(request)
    monkeypatch.setattr(research, "scout", AsyncMock(return_value=candidates))
    actual_research = research.research

    async def partly_failing(project, candidate, **options):
        if candidate.name == candidates[0].name:
            raise RuntimeError("source unavailable")
        return await actual_research(project, candidate, **options)

    monkeypatch.setattr(research, "research", partly_failing)
    ids = store.create(request, "demo")
    with pytest.raises(RunInProgress):
        store.create(request, "demo")
    await run_project(store, research, *ids, request)
    report = store.get_project(ids[0])
    assert report["status"] == "partial"
    assert [company["status"] for company in report["companies"]] == ["unverified", "researched", "researched"]
    assert report["analysis"]["gap"]["fact_ids"]

    new_ids = store.create(request, "demo")
    store.save_candidates(*new_ids, candidates)
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM companies").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM project_companies").fetchone()[0] == 6


def test_restart_marks_interrupted_and_does_not_rerun(tmp_path):
    path = tmp_path / "research.db"
    store = Store(path)
    store.initialize()
    project, _ = store.create(ProjectInput(**PROJECT), "live")
    settings = Settings(_env_file=None, research_mode="demo", research_db=path)
    with signed_in(create_app(settings)) as client:
        result = client.get(f"/api/projects/{project}").json()
        assert result["status"] == "interrupted"
        assert result["mode"] == "live"
        assert [event["stage"] for event in result["events"]] == ["scout", "outcome"]


async def test_hosted_search_request_shape_with_official_sdk(tmp_path):
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/responses"
        assert body["model"] == "gpt-5.4-mini"
        assert body["tools"][0]["type"] == "web_search"
        assert body["tool_choice"] == "required" and body["max_tool_calls"] == 3
        assert body["store"] is False
        assert body["text"]["format"]["strict"] is True
        assert body["text"]["format"]["schema"]["additionalProperties"] is False
        return httpx.Response(200, json={
            "id": "resp_local", "object": "response", "created_at": 0, "model": body["model"], "status": "completed",
            "output": [
                {"type": "web_search_call", "id": "ws_local", "status": "completed",
                 "action": {"type": "search", "sources": [{"type": "url", "url": "https://example.org/visit"}]}},
                {"type": "message", "id": "msg_local", "role": "assistant", "status": "completed",
                 "content": [{"type": "output_text", "annotations": [], "text": json.dumps({"companies": [
                     {"name": "Example Museum", "website": "https://example.org/", "discovery_url": "https://example.org/visit"},
                     {"name": "Invented Museum", "website": "https://invented.org/", "discovery_url": "https://example.org/visit"},
                 ]})}]},
            ],
        })

    settings = Settings(_env_file=None, research_db=tmp_path / "db")
    async with AsyncOpenAI(api_key="mock-transport-only", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as client:
        research = LiveResearch(settings, client, None)
        candidates = await research.scout(ProjectInput(**PROJECT))
    assert [candidate.domain for candidate in candidates] == ["example.org"]
    assert candidates[0].discovery.method == "web_search"
