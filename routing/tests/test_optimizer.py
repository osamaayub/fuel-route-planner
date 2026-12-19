import itertools
import random

from django.test import SimpleTestCase

from routing.services.optimizer import NoFeasiblePlan, plan_fuel_stops
from routing.domain import RouteStation


def st(mile, price, i=0):
    return RouteStation(i, f"S{i}", "", "", "", price, 0, 0, mile, 0)


def brute_force(stations, total, cap, mpg):
    """Exact DP over integer fuel levels (miles) — reference answer."""
    pts = sorted(stations, key=lambda s: s.route_mile)
    best = {0: 0.0}  # fuel-left -> cost, at position 0 with an origin stop
    pos = 0
    nodes = [(s.route_mile, s.price) for s in pts] + [(total, None)]
    for k, (mile, price) in enumerate(nodes):
        drive = mile - pos
        best = {f - drive: c for f, c in best.items() if f - drive >= 0}
        if not best:
            return None
        pos = mile
        if price is None:
            return min(c for f, c in best.items() if f == 0) if 0 in best else min(best.values())
        new = {}
        for f, c in best.items():
            for g in range(f, cap + 1):
                cost = c + (g - f) / mpg * price
                if cost < new.get(g, float("inf")):
                    new[g] = cost
        best = new


class OptimizerTests(SimpleTestCase):
    def test_buys_only_what_it_needs_before_cheaper_stop(self):
        plan = plan_fuel_stops([st(0, 4.0, 1), st(100, 3.0, 2)], 300, 500, 10)
        self.assertEqual([s.station.opis_id for s in plan.stops], [1, 2])
        self.assertAlmostEqual(plan.stops[0].gallons, 10)   # 100 mi at $4
        self.assertAlmostEqual(plan.stops[1].gallons, 20)   # 200 mi at $3
        self.assertAlmostEqual(plan.total_cost, 40 + 60)

    def test_multiple_stops_for_long_trip(self):
        stations = [st(m, 3.5, i) for i, m in enumerate(range(0, 1500, 120))]
        plan = plan_fuel_stops(stations, 1450, 500, 10)
        self.assertGreaterEqual(len(plan.stops), 3)
        self.assertAlmostEqual(plan.total_gallons, 145)  # arrive empty

    def test_start_with_fuel_short_trip_costs_nothing(self):
        plan = plan_fuel_stops([], 300, 500, 10, start_fuel_miles=500)
        self.assertEqual(plan.total_cost, 0)

    def test_gap_longer_than_tank_is_reported(self):
        with self.assertRaises(NoFeasiblePlan):
            plan_fuel_stops([st(0, 3, 1), st(600, 3, 2)], 900, 500, 10)

    def test_no_station_near_origin(self):
        with self.assertRaises(NoFeasiblePlan):
            plan_fuel_stops([st(100, 3, 1)], 300, 500, 10)

    def test_matches_exact_dp_on_random_routes(self):
        rng = random.Random(7)
        for _ in range(60):
            total = rng.randint(200, 1400)
            miles = sorted({0, *rng.sample(range(1, total), rng.randint(3, 12))})
            stations = [st(m, round(rng.uniform(2.8, 4.5), 2), i) for i, m in enumerate(miles)]
            expected = brute_force(stations, total, 500, 10)
            try:
                plan = plan_fuel_stops(stations, total, 500, 10, origin_radius_miles=0)
            except NoFeasiblePlan:
                self.assertIsNone(expected)
                continue
            self.assertAlmostEqual(plan.total_cost, expected, places=6)

    def test_min_saving_skips_stops_that_save_almost_nothing(self):
        stations = [st(0, 3.50, 1), st(100, 3.49, 2), st(200, 3.48, 3), st(300, 3.47, 4)]
        strict = plan_fuel_stops(stations, 450, 500, 10)
        relaxed = plan_fuel_stops(stations, 450, 500, 10, min_saving_per_gallon=0.05)
        self.assertEqual(len(strict.stops), 4)
        self.assertEqual(len(relaxed.stops), 1)
        self.assertLess(relaxed.total_cost - strict.total_cost, 1.0)  # < $1 more for 3 fewer stops

    def test_min_purchase_skips_tiny_top_ups_but_stays_feasible(self):
        rng = random.Random(3)
        for _ in range(40):
            total = rng.randint(600, 1500)
            miles = sorted({0, *rng.sample(range(1, total), 12)})
            stations = [st(m, round(rng.uniform(2.8, 4.5), 2), i) for i, m in enumerate(miles)]
            try:
                strict = plan_fuel_stops(stations, total, 500, 10, origin_radius_miles=0)
            except NoFeasiblePlan:
                continue
            relaxed = plan_fuel_stops(stations, total, 500, 10, origin_radius_miles=0, min_purchase_gallons=10)
            self.assertLessEqual(len(relaxed.stops), len(strict.stops))
            self.assertAlmostEqual(relaxed.total_gallons, total / 10, places=6)  # still covers the trip
