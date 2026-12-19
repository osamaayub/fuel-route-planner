"""Find the truck stops that sit along a route.

All stations are held in memory as numpy arrays (a few thousand rows, loaded
once per process). For a route we:
  1. densify the polyline so no gap is longer than ~1 mile,
  2. build a KD-tree over the route points (as 3D unit vectors),
  3. query every station inside the route's bounding box for its nearest
     route point -> distance off-route and position (mile marker) on route.
Everything is vectorised; a coast-to-coast route takes a few milliseconds.
"""
from __future__ import annotations

import threading
import numpy as np
from scipy.spatial import cKDTree

from routing.domain import RouteStation

from .geo import chord_to_miles, haversine_miles, miles_to_chord, to_unit_vectors

_lock = threading.Lock()
_cache: dict | None = None


def clear_station_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _station_arrays() -> dict:
    global _cache
    if _cache is None:
        with _lock:
            if _cache is None:
                from routing.models import FuelStation

                rows = list(FuelStation.objects.values_list(
                    "id", "opis_id", "name", "address", "city", "state", "price", "latitude", "longitude"
                ))
                _cache = {
                    "rows": rows,
                    "lat": np.array([r[7] for r in rows], dtype=float),
                    "lon": np.array([r[8] for r in rows], dtype=float),
                    "price": np.array([float(r[6]) for r in rows], dtype=float),
                }
    return _cache


def densify(coords: np.ndarray, max_gap_miles: float = 1.0) -> np.ndarray:
    """Insert points so consecutive route points are at most max_gap apart (vectorised)."""
    if len(coords) < 2:
        return coords
    seg = haversine_miles(coords[:-1, 0], coords[:-1, 1], coords[1:, 0], coords[1:, 1])
    n = np.maximum(np.ceil(seg / max_gap_miles).astype(int), 1)   # sub-steps per segment
    seg_idx = np.repeat(np.arange(len(seg)), n)
    step = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + 1  # 1..n within each segment
    t = (step / np.repeat(n, n))[:, None]
    points = coords[seg_idx] + (coords[seg_idx + 1] - coords[seg_idx]) * t
    return np.vstack((coords[:1], points))


def cumulative_miles(coords: np.ndarray) -> np.ndarray:
    seg = haversine_miles(coords[:-1, 0], coords[:-1, 1], coords[1:, 0], coords[1:, 1])
    return np.concatenate(([0.0], np.cumsum(seg)))


def stations_along_route(route_coords, corridor_miles: float, scale_to_miles: float | None = None) -> list[RouteStation]:
    """Stations within `corridor_miles` of the route, sorted by route mile.

    `scale_to_miles` rescales the geometric mile markers to the router's
    reported road distance so fuel maths uses true driving miles.
    """
    data = _station_arrays()
    if not data["rows"]:
        return []

    coords = densify(np.asarray(route_coords, dtype=float))
    cum = cumulative_miles(coords)
    if scale_to_miles and cum[-1] > 0:
        cum = cum * (scale_to_miles / cum[-1])

    # Cheap bounding-box prefilter (corridor margin in degrees, generous).
    margin = corridor_miles / 50.0 + 0.1
    lat, lon = data["lat"], data["lon"]
    mask = (
        (lat >= coords[:, 0].min() - margin) & (lat <= coords[:, 0].max() + margin)
        & (lon >= coords[:, 1].min() - margin * 1.5) & (lon <= coords[:, 1].max() + margin * 1.5)
    )
    idx = np.nonzero(mask)[0]
    if idx.size == 0:
        return []

    tree = cKDTree(to_unit_vectors(coords[:, 0], coords[:, 1]))
    dist, nearest = tree.query(
        to_unit_vectors(lat[idx], lon[idx]), distance_upper_bound=miles_to_chord(corridor_miles)
    )
    keep = np.isfinite(dist)
    result = []
    for station_i, d, n in zip(idx[keep], dist[keep], nearest[keep]):
        r = data["rows"][station_i]
        result.append(RouteStation(
            opis_id=r[1], name=r[2], address=r[3], city=r[4], state=r[5], price=float(r[6]),
            lat=r[7], lon=r[8], route_mile=float(cum[n]), off_route_miles=float(chord_to_miles(d)),
        ))
    result.sort(key=lambda s: (s.route_mile, s.price))
    return result
