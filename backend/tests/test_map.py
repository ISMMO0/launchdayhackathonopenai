"""Suggested areas from the Strategist and the project map route; no external API calls."""
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from support import signed_in

from launchday import geocode
from launchday import plan as plans
from launchday.config import Settings
from launchday.demo import DemoResearch
from launchday.geocode import Geocoder, best_place, parse_place
from launchday.main import create_app
from launchday.models import Area, Strategy
from launchday.store import Store

ROW = {"osm_type": "relation", "osm_id": 2192616, "lat": "48.8873", "lon": "2.3165",
       "boundingbox": ["48.8746", "48.9002", "2.2919", "2.3305"], "display_name": "Paris 17e, Paris, France",
       "geojson": {"type": "Polygon", "coordinates": [[[2.29, 48.87], [2.33, 48.87], [2.33, 48.90], [2.29, 48.87]]]}}


def strategy(**updates) -> dict:
    return {"gap": None, "positioning": {"text": "Narrow focus", "fact_ids": [1]}, "how_to_compete": [], "options": [],
            "assumptions": ["Rent is viable."], "counterevidence": []} | updates


def test_strategy_saved_before_areas_still_loads_and_areas_stay_required():
    assert Strategy.model_validate(strategy()).areas == []
    assert "areas" in Strategy.model_json_schema()["required"]


def test_only_sourced_areas_with_reasons_and_checks_survive():
    areas = [
        {"name": "Batignolles", "rationale": "No competitor sits here.", "conditions": "Count passers-by.", "fact_ids": [1]},
        {"name": "Invented", "rationale": "Cites nothing known.", "conditions": "Check.", "fact_ids": [99]},
        {"name": "No checks", "rationale": "Has a reason.", "conditions": "", "fact_ids": [1]},
    ] + [{"name": f"Extra {n}", "rationale": "Reason.", "conditions": "Check.", "fact_ids": [1]} for n in range(3)]
    clean = plans.validate_strategy(Strategy.model_validate(strategy(areas=areas)), known={1})
    assert [area.name for area in clean.areas] == ["Batignolles", "Extra 0", "Extra 1"]


def test_parse_place_keeps_openstreetmap_values_and_rejects_bad_rows():
    place = parse_place(ROW)
    assert place["bbox"] == [48.8746, 48.9002, 2.2919, 2.3305] and place["geojson"]["type"] == "Polygon"
    assert place["source"]["url"] == "https://www.openstreetmap.org/relation/2192616"
    assert parse_place(ROW | {"osm_type": "invented"}) is None
    assert parse_place(ROW | {"lat": "123"}) is None
    assert parse_place(ROW | {"geojson": {"type": "Point", "coordinates": [2.3, 48.9]}})["geojson"] is None


def test_best_place_prefers_an_outline_over_a_point_with_the_same_name():
    # "Paris 17e" also names a business at one address; the arrondissement outline must win.
    point = ROW | {"osm_type": "node", "osm_id": 1, "display_name": "Paris 17e, Place Richard Baret",
                   "geojson": {"type": "Point", "coordinates": [2.32, 48.88]}}
    street = ROW | {"osm_type": "way", "osm_id": 2, "display_name": "Rue Lemercier",
                    "geojson": {"type": "LineString", "coordinates": [[2.32, 48.88], [2.33, 48.89]]}}
    assert best_place([point, ROW])["name"] == "Paris 17e, Paris, France"
    assert best_place([point, street])["name"] == "Rue Lemercier"
    assert best_place([point])["name"] == "Paris 17e, Place Richard Baret"
    assert best_place([]) is None


async def test_area_lookup_is_bounded_to_the_target_and_cached(tmp_path, monkeypatch):
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=[ROW])

    real = httpx.AsyncClient
    monkeypatch.setattr(geocode.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    store = Store(tmp_path / "research.db")
    store.initialize()
    geocoder = Geocoder(Settings(_env_file=None, geocoder_url="https://geo.example/search",
                                 geocoder_user_agent="FirstLaunch test (test@example.org)"), store)
    within = [48.87, 48.90, 2.29, 2.33]
    first = await geocoder.place("Batignolles, Paris 17e", within=within)
    again = await geocoder.place("batignolles,  PARIS 17e", within=within)
    assert first == again and len(seen) == 1
    assert seen[0]["bounded"] == "1" and seen[0]["viewbox"] == "2.29,48.9,2.33,48.87"


class AreaResearch(DemoResearch):
    """Demo fixtures plus one Strategist area citing a real saved fact, to exercise the live map path."""

    async def strategize(self, brief, companies, analysis):
        result = await super().strategize(brief, companies, analysis)
        fact = companies[0]["facts"][0]["id"]
        return result.model_copy(update={"areas": [Area(
            name="Batignolles", rationale="Competitors cluster elsewhere.", conditions="Count weekday passers-by.",
            fact_ids=[fact])]})


def finished_project(client, idea):
    project = client.post("/api/projects", json={"idea": idea, "location": "Paris 17e"}).json()
    for _ in range(400):
        body = client.get(f"/api/projects/{project['id']}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("research did not finish")


def test_demo_map_lists_areas_without_any_lookup(tmp_path):
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db",
                        geocoder_url="https://geo.example/search", geocoder_user_agent="FirstLaunch test (test@example.org)")
    with signed_in(create_app(settings)) as client:
        project = finished_project(client, "A specialty coffee shop")
        body = client.get(f"/api/projects/{project['id']}/map").json()
    assert body == {"location": "Paris 17e", "geocoding": False, "target": None, "areas": []}


def test_live_map_outlines_the_target_and_places_areas_inside_it(tmp_path, monkeypatch):
    calls = []

    async def place(self, query, within=None):
        calls.append((query, within))
        return parse_place(ROW) if within is None else parse_place(ROW | {"display_name": "Batignolles"})

    monkeypatch.setattr(Geocoder, "place", place)
    settings = Settings(_env_file=None, research_mode="live", research_db=tmp_path / "research.db",
                        geocoder_url="https://geo.example/search", geocoder_user_agent="FirstLaunch test (test@example.org)")
    with signed_in(create_app(settings, research=AreaResearch())) as client:
        project = finished_project(client, "A specialty coffee shop")
        body = client.get(f"/api/projects/{project['id']}/map").json()
        markdown = client.get(f"/api/projects/{project['id']}/plan").json()["markdown"]
    assert body["geocoding"] is True and body["target"]["name"] == "Paris 17e, Paris, France"
    assert [(area["name"], area["place"]["name"]) for area in body["areas"]] == [("Batignolles", "Batignolles")]
    assert calls == [("Paris 17e", None), ("Batignolles, Paris 17e", body["target"]["bbox"])]
    assert "Specific areas to consider" in markdown and "**Batignolles.**" in markdown
