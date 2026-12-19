"""Nominatim geocoding client: only used for free-form street addresses."""
from __future__ import annotations

import logging

import requests
from django.conf import settings

from . import http
from .http import ExternalServiceError

logger = logging.getLogger(__name__)


def geocode(query: str) -> tuple[float, float, str] | None:
    """Look up an address inside the USA. Returns (lat, lon, display_name) or None."""
    params = {"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 1}
    try:
        resp = http.session.get(settings.NOMINATIM_URL, params=params, timeout=settings.EXTERNAL_TIMEOUT_SECONDS)
        resp.raise_for_status()
        results = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Nominatim request failed: %s", exc)
        raise ExternalServiceError("Geocoding service is unavailable, please retry.") from exc
    if not results:
        return None
    top = results[0]
    return float(top["lat"]), float(top["lon"]), top.get("display_name", query)
