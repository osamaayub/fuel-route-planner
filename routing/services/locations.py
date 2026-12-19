"""Turn user input into a coordinate, preferring offline resolution."""
from __future__ import annotations

import re

from routing.clients import nominatim
from routing.domain import Location

from .geo import in_usa, lookup_city, normalize_state

_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class LocationError(ValueError):
    pass


def resolve_location(text: str) -> Location:
    text = (text or "").strip()
    if not text:
        raise LocationError("Location is required.")

    # 1) "lat,lon"
    match = _COORD_RE.match(text)
    if match:
        lat, lon = float(match.group(1)), float(match.group(2))
        if not in_usa(lat, lon):
            raise LocationError(f"'{text}' is not inside the USA (expected 'lat,lon').")
        return Location(lat, lon, text, "coordinates")

    # 2) "City, ST" / "City, State" from the offline index (no API call)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) >= 2 and normalize_state(parts[-1]):
        hit = lookup_city(parts[-2], parts[-1])
        if hit:
            return Location(hit[0], hit[1], f"{parts[-2].title()}, {normalize_state(parts[-1])}", "city_index")

    # 3) Free-form address -> Nominatim (one call)
    result = nominatim.geocode(text)
    if not result:
        raise LocationError(f"Could not find '{text}' in the USA.")
    lat, lon, label = result
    if not in_usa(lat, lon):
        raise LocationError(f"'{text}' is not inside the USA.")
    return Location(lat, lon, label, "nominatim")
