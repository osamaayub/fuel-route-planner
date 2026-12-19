"""External clients: request shape and error handling (no network)."""
from unittest import mock

import requests
from django.test import SimpleTestCase

from routing.clients import http, osrm
from routing.clients.http import ExternalServiceError


def _resp(payload):
    r = mock.Mock(status_code=200)
    r.json.return_value = payload
    r.raise_for_status.return_value = None
    return r


class OsrmClientTests(SimpleTestCase):
    def test_parses_route_and_swaps_lon_lat(self):
        payload = {"code": "Ok", "routes": [{
            "distance": 160934.4, "duration": 7200,
            "geometry": {"coordinates": [[-87.63, 41.88], [-90.20, 38.63]]},
        }]}
        with mock.patch.object(http.session, "get", return_value=_resp(payload)) as get:
            route = osrm.fetch_route((41.88, -87.63), (38.63, -90.20))
        self.assertAlmostEqual(route.distance_miles, 100.0, places=3)
        self.assertAlmostEqual(route.duration_hours, 2.0)
        self.assertEqual(route.coordinates[0], (41.88, -87.63))
        url = get.call_args.args[0]
        self.assertTrue(url.endswith("/route/v1/driving/-87.63,41.88;-90.2,38.63"))
        self.assertEqual(get.call_args.kwargs["params"]["overview"], "full")

    def test_network_error_becomes_external_service_error(self):
        with mock.patch.object(http.session, "get", side_effect=requests.ConnectionError("boom")):
            with self.assertRaises(ExternalServiceError):
                osrm.fetch_route((41.88, -87.63), (38.63, -90.20))

    def test_bad_json_becomes_external_service_error(self):
        r = _resp(None)
        r.json.side_effect = ValueError("not json")
        with mock.patch.object(http.session, "get", return_value=r):
            with self.assertRaises(ExternalServiceError):
                osrm.fetch_route((41.88, -87.63), (38.63, -90.20))

    def test_no_route(self):
        with mock.patch.object(http.session, "get", return_value=_resp({"code": "NoRoute", "routes": []})):
            with self.assertRaisesMessage(ExternalServiceError, "NoRoute"):
                osrm.fetch_route((41.88, -87.63), (21.3, -157.8))

    def test_session_sends_user_agent(self):
        self.assertTrue(http.session.headers.get("User-Agent"))
