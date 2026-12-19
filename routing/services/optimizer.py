"""Choose where to buy fuel, and how much, at minimum total cost.

This is the classic "gas station problem". With a fixed tank range and stops
ordered along the route, this greedy rule is optimal:

  At the current stop, look ahead one full tank.
  * If a cheaper stop is in range, buy only enough to reach the first one.
  * Otherwise fill the tank (or buy just enough to finish, if the
    destination is in range) and drive to the cheapest stop in range.

Assumptions (all configurable in settings / per request):
  * range 500 miles, 10 mpg  -> 50-gallon tank
  * the truck leaves with an empty tank, so it fills up at a stop near the
    origin (within ORIGIN_RADIUS_MILES); fuel used to drive there is billed
    at that stop's price. Pass start_fuel_miles to start with fuel instead.
  * the truck arrives at the destination with an empty tank, so the total
    cost is exactly the fuel the trip burns.

min_purchase_gallons: skip an optional top-up smaller than this when the
tank already reaches the next stop (avoids 1-gallon stops).

min_saving_per_gallon: a station only counts as "cheaper" if it beats the
current price by at least this much. 0 gives the strict cost optimum (proven
in the tests); a few cents avoids extra stops that save almost nothing.
"""
from __future__ import annotations

from routing.domain import FuelPlan, FuelStop, RouteStation


class NoFeasiblePlan(Exception):
    """No sequence of stops can complete the trip (-> HTTP 422)."""


def plan_fuel_stops(
    stations: list[RouteStation],
    total_miles: float,
    tank_range_miles: float,
    mpg: float,
    start_fuel_miles: float = 0.0,
    origin_radius_miles: float = 25.0,
    min_saving_per_gallon: float = 0.0,
    min_purchase_gallons: float = 0.0,
) -> FuelPlan:
    if start_fuel_miles > tank_range_miles:
        raise ValueError("start_fuel_miles cannot exceed the tank range")

    # Planning positions: stops right by the origin count as mile 0.
    def pos(s: RouteStation) -> float:
        return 0.0 if s.route_mile <= origin_radius_miles else s.route_mile

    candidates = sorted((s for s in stations if s.route_mile < total_miles), key=lambda s: (pos(s), s.price))
    plan = FuelPlan()

    if start_fuel_miles >= total_miles:
        return plan  # no purchase needed

    # Current state: position, fuel (in miles of range), current stop's price.
    if start_fuel_miles > 0:
        here_pos, fuel, here_price, here = 0.0, start_fuel_miles, 0.0, None  # already-paid fuel
    else:
        origin_stops = [s for s in candidates if pos(s) == 0.0]
        if not origin_stops:
            raise NoFeasiblePlan(
                f"No fuel station within {origin_radius_miles:g} miles of the start; "
                "pass start_fuel_miles if the truck already has fuel."
            )
        here = min(origin_stops, key=lambda s: s.price)
        here_pos, fuel, here_price = 0.0, 0.0, here.price

    while True:
        # At a stop we can fill up to a full tank; before any stop we only
        # have the fuel we started with.
        reach = tank_range_miles if here is not None else fuel
        in_range = [s for s in candidates if here_pos < pos(s) <= here_pos + reach]
        cheaper = next((s for s in in_range if s.price < here_price - min_saving_per_gallon), None)
        dest_in_range = total_miles - here_pos <= reach

        if cheaper is not None:
            target_pos, nxt = pos(cheaper), cheaper
            buy = max(0.0, (target_pos - here_pos) - fuel)
        elif dest_in_range:
            target_pos, nxt = total_miles, None
            buy = max(0.0, (total_miles - here_pos) - fuel)
        else:
            if not in_range:
                raise NoFeasiblePlan(
                    f"Gap of more than {tank_range_miles:g} miles without a fuel station "
                    f"after mile {here_pos:.0f}."
                )
            nxt = min(in_range, key=lambda s: (s.price, -pos(s)))
            target_pos = pos(nxt)
            buy = tank_range_miles - fuel

        if here is None:
            buy = 0.0
        elif buy < min_purchase_gallons * mpg and fuel >= target_pos - here_pos:
            buy = 0.0  # a small optional top-up: not worth a stop, the tank already reaches the target
        if buy > 1e-9:
            gallons = buy / mpg
            plan.stops.append(FuelStop(here, fuel, gallons, gallons * here.price))
        fuel = fuel + buy - (target_pos - here_pos)

        if nxt is None:
            break
        here, here_pos, here_price = nxt, target_pos, nxt.price

    plan.total_gallons = sum(s.gallons for s in plan.stops)
    plan.total_cost = sum(s.cost for s in plan.stops)
    return plan
