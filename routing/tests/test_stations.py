"""Corridor search: which stations are 'on the way'."""
from pathlib import Path

import numpy as np
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from routing.services.geo import haversine_miles, lookup_city
from routing.services.stations import (
    clear_station_cache, cumulative_miles, densify, stations_along_route,
)

SAMPLE = Path(__file__).parent / "sample_fuel_prices.csv"


class DensifyTests(SimpleTestCase):
    def test_gaps_never_exceed_limit_and_endpoints_kept(self):
        coords = np.array([[41.88, -87.63], [38.63, -90.20], [35.47, -97.52]])
        dense = densify(coords, max_gap_miles=1.0)
        gaps = haversine_miles(dense[:-1, 0], dense[:-1, 1], dense[1:, 0], dense[1:, 1])
        # lat/lon interpolation, so allow a few percent over the 1-mile target
        self.assertLessEqual(float(gaps.max()), 1.05)
        self.assertTrue(np.allclose(dense[0], coords[0]))
        self.assertTrue(np.allclose(dense[-1], coords[-1]))

    def test_densify_keeps_total_length(self):
        coords = np.array([[41.88, -87.63], [38.63, -90.20]])
        self.assertAlmostEqual(cumulative_miles(densify(coords))[-1], cumulative_miles(coords)[-1], delta=0.5)

    def test_single_point_unchanged(self):
        coords = np.array([[40.0, -100.0]])
        self.assertTrue(np.array_equal(densify(coords), coords))


class CorridorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_stations", str(SAMPLE), stdout=open("/dev/null", "w"))

    def setUp(self):
        clear_station_cache()

    def _route(self, *cities):
        return [lookup_city(*c.split(",")) for c in cities]

    def test_stations_sorted_and_within_corridor(self):
        route = self._route("Chicago,IL", "St. Louis,MO", "Oklahoma City,OK", "Albuquerque,NM", "Los Angeles,CA")
        found = stations_along_route(route, corridor_miles=10)
        self.assertTrue(found)
        miles = [s.route_mile for s in found]
        self.assertEqual(miles, sorted(miles))
        self.assertTrue(all(s.off_route_miles <= 10 + 1e-6 for s in found))
        self.assertNotIn("MIAMI OFF ROUTE", [s.name for s in found])

    def test_wider_corridor_finds_at_least_as_many(self):
        route = self._route("Chicago,IL", "St. Louis,MO", "Oklahoma City,OK")
        narrow = stations_along_route(route, corridor_miles=5)
        wide = stations_along_route(route, corridor_miles=50)
        self.assertGreaterEqual(len(wide), len(narrow))

    def test_scale_to_road_miles(self):
        route = self._route("Chicago,IL", "St. Louis,MO", "Oklahoma City,OK", "Albuquerque,NM", "Los Angeles,CA")
        found = stations_along_route(route, corridor_miles=10, scale_to_miles=2015.0)
        self.assertLessEqual(max(s.route_mile for s in found), 2015.0 + 1e-6)

    def test_route_far_from_all_stations(self):
        route = self._route("Fairbanks,AK", "Anchorage,AK")
        self.assertEqual(stations_along_route(route, corridor_miles=10), [])
