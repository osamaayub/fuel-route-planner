"""Geometry helpers and offline US city geocoding.

The city index is built from data/us_cities.csv (the open US Cities
Database by kelvins on GitHub, ~30k places; downloaded automatically on first use). It is used for two things:
  * giving every truck stop in the fuel-price file a coordinate (that file
    only has address/city/state), and
  * resolving "City, ST" inputs without calling any external API.
"""
from __future__ import annotations

import csv
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from django.conf import settings

EARTH_RADIUS_MI = 3958.8

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
STATE_CODES = set(STATE_NAMES.values())

_ABBREVIATIONS = [
    (r"^st\.?\s+", "saint "),
    (r"^ste\.?\s+", "sainte "),
    (r"^ft\.?\s+", "fort "),
    (r"^mt\.?\s+", "mount "),
    (r"^n\.?\s+", "north "),
    (r"^s\.?\s+", "south "),
    (r"^e\.?\s+", "east "),
    (r"^w\.?\s+", "west "),
]


def normalize_city(name: str) -> str:
    name = (name or "").strip().lower()
    for pattern, repl in _ABBREVIATIONS:
        name = re.sub(pattern, repl, name)
    name = re.sub(r"[^a-z0-9 ]", "", name)
    return re.sub(r"\s+", " ", name).strip()


def normalize_state(state: str) -> str | None:
    state = (state or "").strip()
    if state.upper() in STATE_CODES:
        return state.upper()
    return STATE_NAMES.get(state.lower())


CITY_DATA_URL = "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv"


def ensure_city_data() -> Path:
    """Download the public US cities dataset on first use (~1.7 MB, cached in data/)."""
    path = Path(settings.CITY_DATA_FILE)
    if not path.exists():
        import requests

        path.parent.mkdir(parents=True, exist_ok=True)
        resp = requests.get(CITY_DATA_URL, timeout=60)
        resp.raise_for_status()
        path.write_bytes(resp.content)
    return path


@lru_cache(maxsize=1)
def city_index() -> dict[tuple[str, str], tuple[float, float]]:
    """(normalized city, state code) -> (lat, lon)."""
    index: dict[tuple[str, str], tuple[float, float]] = {}
    path = ensure_city_data()
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            key = (normalize_city(row["CITY"]), row["STATE_CODE"].strip().upper())
            # First entry wins; duplicates are rare and very close together.
            index.setdefault(key, (float(row["LATITUDE"]), float(row["LONGITUDE"])))
    return index


def lookup_city(city: str, state: str) -> tuple[float, float] | None:
    code = normalize_state(state)
    if not code:
        return None
    return city_index().get((normalize_city(city), code))


def haversine_miles(lat1, lon1, lat2, lon2):
    """Vectorised great-circle distance in miles (accepts scalars or arrays)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def to_unit_vectors(lats, lons) -> np.ndarray:
    """Lat/lon (degrees) -> 3D unit vectors, so a KD-tree measures real distance."""
    lat = np.radians(np.asarray(lats, dtype=float))
    lon = np.radians(np.asarray(lons, dtype=float))
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))


def chord_to_miles(chord):
    return 2 * EARTH_RADIUS_MI * np.arcsin(np.clip(np.asarray(chord) / 2, 0, 1))


def miles_to_chord(miles: float) -> float:
    return 2 * math.sin(miles / (2 * EARTH_RADIUS_MI))


# Contiguous US + Alaska + Hawaii, loose box used only for input validation.
def in_usa(lat: float, lon: float) -> bool:
    lower48 = 24.0 <= lat <= 49.6 and -125.0 <= lon <= -66.5
    alaska = 51.0 <= lat <= 71.6 and -180.0 <= lon <= -129.9
    hawaii = 18.5 <= lat <= 22.5 and -160.5 <= lon <= -154.5
    return lower48 or alaska or hawaii
