"""Plain data objects shared by every layer (no Django, no I/O)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Location:
    lat: float
    lon: float
    label: str
    source: str  # "coordinates" | "city_index" | "nominatim"


@dataclass
class RouteResult:
    coordinates: list[tuple[float, float]]  # (lat, lon) along the road
    distance_miles: float
    duration_hours: float


@dataclass
class RouteStation:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    price: float
    lat: float
    lon: float
    route_mile: float       # distance from the start, along the route
    off_route_miles: float  # straight-line distance from the route


@dataclass
class FuelStop:
    station: RouteStation
    fuel_on_arrival_miles: float
    gallons: float
    cost: float


@dataclass
class FuelPlan:
    stops: list[FuelStop] = field(default_factory=list)
    total_gallons: float = 0.0
    total_cost: float = 0.0
