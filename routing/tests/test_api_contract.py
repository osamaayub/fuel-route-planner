"""API contract: response shape, maths, caching and error format."""
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from routing.services.stations import clear_station_cache

from .test_api import SAMPLE, fake_route

TRIP = {"start": "Chicago, IL", "finish": "Los Angeles, CA"}


class ApiContractTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_stations", str(SAMPLE), stdout=open("/dev/null", "w"))

    def setUp(self):
        cache.clear()
        clear_station_cache()
        patcher = mock.patch("routing.clients.osrm.fetch_route", side_effect=fake_route)
        self.route_mock = patcher.start()
        self.addCleanup(patcher.stop)

    def test_cost_is_sum_of_stops_and_gallons_match_mpg(self):
        body = self.client.get("/api/route/", TRIP).json()
        stops, s = body["fuel_stops"], body["summary"]
        self.assertAlmostEqual(sum(x["cost"] for x in stops), s["total_fuel_cost"], delta=0.05)
        self.assertAlmostEqual(sum(x["gallons"] for x in stops), s["total_gallons"], delta=0.05)
        for x in stops:
            self.assertAlmostEqual(x["gallons"] * x["price_per_gallon"], x["cost"], delta=0.02)
            self.assertLessEqual(x["gallons"], 50 + 1e-6)  # 500 mi / 10 mpg tank
        self.assertEqual(s["fuel_stops"], len(stops))

    def test_geojson_has_route_line_and_stop_points(self):
        feats = self.client.get("/api/route/", TRIP).json()["map"]["features"]
        kinds = [f["geometry"]["type"] for f in feats]
        self.assertIn("LineString", kinds)
        self.assertGreaterEqual(kinds.count("Point"), 3)  # start, finish, stops
        line = next(f for f in feats if f["geometry"]["type"] == "LineString")
        lon, lat = line["geometry"]["coordinates"][0]
        self.assertLess(lon, -60)  # GeoJSON is [lon, lat]
        self.assertGreater(lat, 20)

    def test_repeat_request_is_cached(self):
        first = self.client.get("/api/route/", TRIP).json()["meta"]
        second = self.client.get("/api/route/", TRIP).json()["meta"]
        self.assertEqual(first["route_api_calls"], 1)
        self.assertEqual(second["route_api_calls"], 0)
        self.assertTrue(second["route_cached"])
        self.assertEqual(self.route_mock.call_count, 1)

    def test_post_and_get_give_same_plan(self):
        get = self.client.get("/api/route/", TRIP).json()["summary"]
        post = self.client.post("/api/route/", TRIP, content_type="application/json").json()["summary"]
        self.assertEqual(get["total_fuel_cost"], post["total_fuel_cost"])

    def test_full_tank_needs_less_bought_fuel(self):
        empty = self.client.get("/api/route/", TRIP).json()["summary"]
        full = self.client.get("/api/route/", {**TRIP, "start_fuel_miles": 500}).json()["summary"]
        self.assertLess(full["total_gallons"], empty["total_gallons"])

    def test_errors_have_single_error_field(self):
        cases = [
            self.client.get("/api/route/", {"start": "Chicago, IL"}),
            self.client.get("/api/route/", {**TRIP, "corridor_miles": 0}),
            self.client.get("/api/route/", {**TRIP, "start_fuel_miles": -5}),
            self.client.post("/api/route/", "{not json", content_type="application/json"),
        ]
        for resp in cases:
            self.assertEqual(resp.status_code, 400, resp.content)
            self.assertEqual(list(resp.json()), ["error"])

    def test_method_not_allowed(self):
        self.assertEqual(self.client.delete("/api/route/", TRIP).status_code, 405)

    def test_health(self):
        resp = self.client.get("/api/health/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "stations_loaded": 23})
