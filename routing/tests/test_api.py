from pathlib import Path
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from routing.models import FuelStation
from routing.clients import http, osrm
from routing.clients.http import ExternalServiceError
from routing.domain import RouteResult
from routing.services.geo import haversine_miles, lookup_city
from routing.services.stations import clear_station_cache

SAMPLE = Path(__file__).parent / "sample_fuel_prices.csv"

# A fake "OSRM" route: Chicago -> ... -> Los Angeles through real city points.
WAYPOINTS = ["Chicago,IL", "Joliet,IL", "Springfield,IL", "St. Louis,MO", "Rolla,MO", "Tulsa,OK",
             "Oklahoma City,OK", "Amarillo,TX", "Tucumcari,NM", "Albuquerque,NM", "Gallup,NM",
             "Flagstaff,AZ", "Kingman,AZ", "Barstow,CA", "Los Angeles,CA"]


def fake_route(*_args, **_kwargs):
    pts = [lookup_city(*w.split(",")) for w in WAYPOINTS]
    miles = sum(float(haversine_miles(*a, *b)) for a, b in zip(pts, pts[1:])) * 1.15
    return RouteResult(coordinates=pts, distance_miles=miles, duration_hours=miles / 60)


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_stations", str(SAMPLE), stdout=open("/dev/null", "w"))

    def setUp(self):
        cache.clear()
        clear_station_cache()

    def test_loader_dedupes_and_geocodes(self):
        self.assertEqual(FuelStation.objects.count(), 23)  # 1 dup merged, 1 unknown city dropped
        self.assertEqual(float(FuelStation.objects.get(opis_id=1003).price), 3.199)
        self.assertIsNotNone(FuelStation.objects.get(opis_id=1004).latitude)  # "St. Louis"

    @mock.patch("routing.clients.osrm.fetch_route", side_effect=fake_route)
    def test_route_plan(self, route_mock):
        resp = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Los Angeles, CA"})
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        s = body["summary"]
        self.assertGreater(s["distance_miles"], 1800)
        self.assertGreaterEqual(s["fuel_stops"], 4)
        self.assertAlmostEqual(s["total_gallons"], s["distance_miles"] / 10, delta=0.1)
        names = [x["name"] for x in body["fuel_stops"]]
        self.assertNotIn("MIAMI OFF ROUTE", names)
        self.assertNotIn("LOS ANGELES TS", names)  # most expensive, never needed
        # consecutive stops never more than one tank apart
        miles = [0] + [x["route_mile"] for x in body["fuel_stops"]] + [s["distance_miles"]]
        self.assertTrue(all(b - a <= 500 + 25 for a, b in zip(miles, miles[1:])))
        self.assertEqual(body["meta"]["route_api_calls"], 1)
        self.assertEqual(body["meta"]["geocoding_api_calls"], 0)
        self.assertEqual(body["map"]["type"], "FeatureCollection")
        self.assertIn("/api/route/map/", body["map_url"])

        # second request + map page reuse the cached route: still one API call total
        self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Los Angeles, CA"})
        page = self.client.get("/api/route/map/", {"start": "Chicago, IL", "finish": "Los Angeles, CA"})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "leaflet")
        self.assertEqual(route_mock.call_count, 1)

    @mock.patch("routing.clients.osrm.fetch_route", side_effect=fake_route)
    def test_post_json_and_coordinates(self, _):
        resp = self.client.post("/api/route/", {"start": "41.8781,-87.6298", "finish": "Los Angeles, California",
                                                "start_fuel_miles": 500}, content_type="application/json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["start"]["resolved_by"], "coordinates")

    def test_validation(self):
        self.assertEqual(self.client.get("/api/route/", {"start": "Chicago, IL"}).status_code, 400)
        self.assertEqual(self.client.get("/api/route/", {"start": "51.5,-0.12", "finish": "Dallas, TX"}).status_code, 400)
        bad = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX", "start_fuel_miles": 900})
        self.assertEqual(bad.status_code, 400)

    @mock.patch("routing.clients.osrm.fetch_route", side_effect=ExternalServiceError("down"))
    def test_routing_outage_is_502(self, _):
        resp = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
        self.assertEqual(resp.status_code, 502)


class RealOsrmResponseTests(TestCase):
    """Replays real OSRM responses (captured from router.project-osrm.org)
    through the actual HTTP client code, so parsing is tested end to end."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_stations", str(SAMPLE), stdout=open("/dev/null", "w"))

    def setUp(self):
        cache.clear()
        clear_station_cache()

    def _replay(self, fixture):
        import json

        payload = json.loads((Path(__file__).parent / "fixtures" / fixture).read_text())
        response = mock.Mock(status_code=200)
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        return mock.patch.object(http.session, "get", return_value=response)

    def test_real_osrm_chicago_to_los_angeles(self):
        with self._replay("osrm_chicago_la.json") as get:
            resp = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Los Angeles, CA",
                                                   "corridor_miles": 50})
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        self.assertAlmostEqual(body["summary"]["distance_miles"], 2018.0, delta=1)  # 3,247,708 m
        self.assertEqual(get.call_count, 1)
        url = get.call_args.args[0]
        self.assertIn("/route/v1/driving/", url)
        self.assertTrue(body["fuel_stops"])

    def test_real_osrm_unreachable_destination(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {"code": "NoRoute", "routes": []}
        with mock.patch.object(http.session, "get", return_value=response):
            resp = self.client.get("/api/route/", {"start": "Chicago, IL", "finish": "Honolulu, HI"})
        self.assertEqual(resp.status_code, 502)


class DocsTests(TestCase):
    def test_openapi_schema_and_swagger_ui(self):
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)


class MapPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_fuel_stations", str(SAMPLE), stdout=open("/dev/null", "w"))

    @mock.patch("routing.clients.osrm.fetch_route", side_effect=fake_route)
    def test_map_page_sends_referrer_for_osm_tiles(self, _):
        cache.clear()
        page = self.client.get("/api/route/map/", {"start": "Chicago, IL", "finish": "Los Angeles, CA"})
        self.assertEqual(page["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertContains(page, 'referrerPolicy: "strict-origin-when-cross-origin"')
