"""Glue: inputs -> route (1 API call, cached) -> stations -> fuel plan -> response."""
from __future__ import annotations

import hashlib
import time

from django.conf import settings
from django.core.cache import cache

from routing.clients import osrm
from routing.domain import RouteResult

from .locations import resolve_location
from .optimizer import plan_fuel_stops
from .stations import stations_along_route

MAX_MAP_POINTS = 2000


def _route_cache_key(start, finish) -> str:
    raw = f"{start[0]:.4f},{start[1]:.4f};{finish[0]:.4f},{finish[1]:.4f}"
    return "route:" + hashlib.sha1(raw.encode()).hexdigest()


def get_route(start, finish) -> tuple[RouteResult, bool]:
    """Return (route, served_from_cache). Same trip twice = zero API calls."""
    key = _route_cache_key(start, finish)
    route = cache.get(key)
    if route is not None:
        return route, True
    route = osrm.fetch_route(start, finish)
    cache.set(key, route, settings.ROUTE_CACHE_SECONDS)
    return route, False


def _downsample(coords, limit=MAX_MAP_POINTS):
    if len(coords) <= limit:
        return coords
    step = len(coords) / (limit - 1)
    return [coords[int(i * step)] for i in range(limit - 1)] + [coords[-1]]


def build_trip(start_text: str, finish_text: str, start_fuel_miles: float = 0.0,
               corridor_miles: float | None = None) -> dict:
    """Plan a trip; identical requests are answered from the cache (no API call, ~1 ms)."""
    t0 = time.perf_counter()
    plan_key = "plan:" + hashlib.sha1(
        repr((start_text.strip().lower(), finish_text.strip().lower(), start_fuel_miles, corridor_miles)).encode()
    ).hexdigest()
    cached = cache.get(plan_key)
    if cached is not None:
        cached["meta"] = {**cached["meta"], "route_api_calls": 0, "geocoding_api_calls": 0, "route_cached": True,
                          "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}
        return cached
    trip = _build_trip(start_text, finish_text, start_fuel_miles, corridor_miles, t0)
    cache.set(plan_key, trip, settings.ROUTE_CACHE_SECONDS)
    return trip


def _build_trip(start_text: str, finish_text: str, start_fuel_miles: float,
                corridor_miles: float | None, t0: float) -> dict:
    cfg = settings.FUEL_PLANNER
    corridor = corridor_miles or cfg["CORRIDOR_MILES"]

    start = resolve_location(start_text)
    finish = resolve_location(finish_text)
    route, cached = get_route((start.lat, start.lon), (finish.lat, finish.lon))

    stations = stations_along_route(route.coordinates, corridor, scale_to_miles=route.distance_miles)
    plan = plan_fuel_stops(
        stations,
        total_miles=route.distance_miles,
        tank_range_miles=cfg["TANK_RANGE_MILES"],
        mpg=cfg["MPG"],
        start_fuel_miles=start_fuel_miles,
        origin_radius_miles=cfg["ORIGIN_RADIUS_MILES"],
        min_saving_per_gallon=cfg["MIN_SAVING_PER_GALLON"],
        min_purchase_gallons=cfg["MIN_PURCHASE_GALLONS"],
    )

    stops = [
        {
            "stop_number": i,
            "opis_id": s.station.opis_id,
            "name": s.station.name,
            "address": s.station.address,
            "city": s.station.city,
            "state": s.station.state,
            "location": {"lat": s.station.lat, "lon": s.station.lon},
            "route_mile": round(s.station.route_mile, 1),
            "off_route_miles": round(s.station.off_route_miles, 1),
            "price_per_gallon": round(s.station.price, 3),
            "fuel_on_arrival_miles": round(s.fuel_on_arrival_miles, 1),
            "gallons": round(s.gallons, 2),
            "cost": round(s.cost, 2),
        }
        for i, s in enumerate(plan.stops, start=1)
    ]

    line = [[lon, lat] for lat, lon in _downsample(route.coordinates)]
    features = [{
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": line},
        "properties": {"kind": "route", "distance_miles": round(route.distance_miles, 1)},
    }]
    for kind, loc in (("start", start), ("finish", finish)):
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [loc.lon, loc.lat]},
            "properties": {"kind": kind, "label": loc.label},
        })
    for stop in stops:
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [stop["location"]["lon"], stop["location"]["lat"]]},
            "properties": {"kind": "fuel_stop", **{k: v for k, v in stop.items() if k != "location"}},
        })

    return {
        "start": {"query": start_text, "label": start.label, "lat": start.lat, "lon": start.lon,
                  "resolved_by": start.source},
        "finish": {"query": finish_text, "label": finish.label, "lat": finish.lat, "lon": finish.lon,
                   "resolved_by": finish.source},
        "summary": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_hours, 2),
            "fuel_stops": len(stops),
            "total_gallons": round(plan.total_gallons, 2),
            "total_fuel_cost": round(plan.total_cost, 2),
            "average_price_per_gallon": round(plan.total_cost / plan.total_gallons, 3) if plan.total_gallons else None,
        },
        "assumptions": {
            "tank_range_miles": cfg["TANK_RANGE_MILES"],
            "mpg": cfg["MPG"],
            "start_fuel_miles": start_fuel_miles,
            "corridor_miles": corridor,
            "min_saving_per_gallon": cfg["MIN_SAVING_PER_GALLON"],
            "min_purchase_gallons": cfg["MIN_PURCHASE_GALLONS"],
            "stations_considered": len(stations),
        },
        "fuel_stops": stops,
        "map": {"type": "FeatureCollection", "features": features},
        "meta": {
            "route_api_calls": 0 if cached else 1,
            "geocoding_api_calls": sum(loc.source == "nominatim" for loc in (start, finish)),
            "route_cached": cached,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
    }
