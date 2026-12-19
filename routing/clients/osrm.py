"""OSRM routing client: exactly one HTTP call per (uncached) trip."""
from __future__ import annotations

import logging

import requests
from django.conf import settings

from routing.domain import RouteResult

from . import http
from .http import ExternalServiceError

logger = logging.getLogger(__name__)


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> RouteResult:
    """Return the full driving route between two (lat, lon) points."""
    (lat1, lon1), (lat2, lon2) = start, finish
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
    params = {"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"}
    try:
        resp = http.session.get(url, params=params, timeout=settings.EXTERNAL_TIMEOUT_SECONDS)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("OSRM request failed: %s", exc)
        raise ExternalServiceError("Routing service is unavailable, please retry.") from exc

    if data.get("code") != "Ok" or not data.get("routes"):
        raise ExternalServiceError(f"No drivable route found ({data.get('code', 'unknown')}).")

    route = data["routes"][0]
    return RouteResult(
        coordinates=[(lat, lon) for lon, lat in route["geometry"]["coordinates"]],
        distance_miles=route["distance"] / 1609.344,
        duration_hours=route["duration"] / 3600,
    )
