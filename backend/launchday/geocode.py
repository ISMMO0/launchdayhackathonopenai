import asyncio
import json
import re
import unicodedata
from time import monotonic

import httpx

from .config import Settings
from .models import Address, Fact, Pin, Source
from .store import Store, now


def normalized(value: str | None) -> str:
    if not value:
        return ""
    ascii_value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in ascii_value if not unicodedata.combining(c))))


def address_in_fact(address: Address, facts: list[Fact]) -> bool:
    house, street, city = (normalized(v) for v in (address.house_number, address.street, address.city))
    if not all((house, street, city)) or not re.fullmatch("[a-z]{2}", address.country_code.lower()):
        return False
    return any(
        fact.kind == "location"
        and all(f" {part} " in f" {normalized(fact.statement)} " for part in (f"{house} {street}", city))
        for fact in facts
    )


class Geocoder:
    def __init__(self, settings: Settings, store: Store):
        self.url = settings.geocoder_url
        self.user_agent = settings.geocoder_user_agent
        self.store = store
        self.lock = asyncio.Lock()
        self.last_request = 0.0

    async def lookup(self, address: Address, facts: list[Fact]) -> Pin | None:
        if not self.url or not self.user_agent or not address_in_fact(address, facts):
            return None
        query = {
            "street": f"{address.house_number} {address.street}",
            "city": address.city,
            "countrycodes": address.country_code.lower(),
            "format": "jsonv2",
            "addressdetails": "1",
            "limit": "5",
        }
        if address.postcode:
            query["postalcode"] = address.postcode
        key = json.dumps([self.url, {k: normalized(v) for k, v in query.items()}], sort_keys=True)
        async with self.lock:
            cached, pin = self.store.get_geocode(key)
            if cached:
                return pin
            await asyncio.sleep(max(0, 1.1 - (monotonic() - self.last_request)))
            self.last_request = monotonic()
            try:
                async with httpx.AsyncClient(timeout=5, headers={"User-Agent": self.user_agent}) as client:
                    response = await client.get(self.url, params=query)
                    response.raise_for_status()
                    rows = response.json()
                pins = [pin for row in rows if (pin := matching_pin(address, row))]
                pin = pins[0] if len({(p.latitude, p.longitude) for p in pins}) == 1 else None
            except (httpx.HTTPError, ValueError, AttributeError, TypeError):
                return None
            self.store.save_geocode(key, pin)
            return pin


    @property
    def configured(self) -> bool:
        return bool(self.url and self.user_agent)

    async def place(self, query: str, within: list[float] | None = None) -> dict | None:
        """A named area (district, neighbourhood, street) with its outline. `within` is [south, north, west, east]:
        results outside it are rejected, so a suggested area cannot resolve to a namesake in another city."""
        if not self.configured or not normalized(query):
            return None
        params = {"q": query, "format": "jsonv2", "limit": "5", "polygon_geojson": "1", "polygon_threshold": "0.0005"}
        if within:
            south, north, west, east = within
            params |= {"viewbox": f"{west},{north},{east},{south}", "bounded": "1"}
        # v2: outlines preferred over points (best_place); v1 entries may hold a same-named shop.
        key = "place:v2:" + json.dumps([self.url, normalized(query), within], sort_keys=True)
        async with self.lock:
            cached, place = self.store.get_place(key)
            if cached:
                return place
            await asyncio.sleep(max(0, 1.1 - (monotonic() - self.last_request)))
            self.last_request = monotonic()
            try:
                async with httpx.AsyncClient(timeout=8, headers={"User-Agent": self.user_agent}) as client:
                    response = await client.get(self.url, params=params)
                    response.raise_for_status()
                    rows = response.json()
                place = best_place(rows)
            except (httpx.HTTPError, ValueError, AttributeError, TypeError, IndexError):
                return None
            self.store.save_place(key, place)
            return place


def best_place(rows: list[dict]) -> dict | None:
    """Prefer an outline (district, neighbourhood) over a street line, and either over a single point such as a
    shop that happens to share the name. Among equals, keep OpenStreetMap's own ranking."""
    shapes = {"Polygon": 0, "MultiPolygon": 0, "LineString": 1, "MultiLineString": 1}
    ranked = sorted(rows, key=lambda row: shapes.get((row.get("geojson") or {}).get("type"), 2))
    return next((place for row in ranked if (place := parse_place(row))), None)


def parse_place(row: dict) -> dict | None:
    """Coordinates and outline exactly as OpenStreetMap returned them, with a link to the object."""
    kind, object_id = row.get("osm_type"), str(row.get("osm_id"))
    if kind not in ("node", "way", "relation") or not object_id.isascii() or not object_id.isdecimal():
        return None
    latitude, longitude = float(row["lat"]), float(row["lon"])
    south, north, west, east = (float(value) for value in row["boundingbox"])
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180 and south <= north and west <= east):
        return None
    shape = row.get("geojson")
    if not isinstance(shape, dict) or shape.get("type") not in ("Polygon", "MultiPolygon", "LineString", "MultiLineString"):
        shape = None
    return {"name": str(row.get("display_name", ""))[:200], "latitude": latitude, "longitude": longitude,
            "bbox": [south, north, west, east], "geojson": shape,
            "source": {"url": f"https://www.openstreetmap.org/{kind}/{object_id}", "title": "OpenStreetMap",
                       "method": "geocode", "retrieved_at": now().isoformat()}}


def matching_pin(address: Address, row: dict) -> Pin | None:
    result = row.get("address", {})
    required = {
        "house_number": address.house_number,
        "road": address.street,
        "country_code": address.country_code,
    }
    if address.postcode:
        required["postcode"] = address.postcode
    if any(normalized(result.get(key)) != normalized(value) for key, value in required.items()):
        return None
    city_keys = ("city", "town", "village", "municipality", "borough", "city_district")
    if normalized(address.city) not in {normalized(result.get(key)) for key in city_keys}:
        return None
    kind, object_id = row.get("osm_type"), str(row.get("osm_id"))
    if kind not in ("node", "way", "relation") or not object_id.isascii() or not object_id.isdecimal():
        return None
    try:
        return Pin(
            latitude=row.get("lat"), longitude=row.get("lon"),
            source=Source(url=f"https://www.openstreetmap.org/{kind}/{object_id}",
                          title="OpenStreetMap address match", method="geocode", retrieved_at=now()),
        )
    except ValueError:
        return None
