"""Location parsing: coordinates, offline city index, Nominatim fallback."""
from unittest import mock

from django.test import SimpleTestCase

from routing.services.locations import LocationError, resolve_location


class ResolveLocationTests(SimpleTestCase):
    def test_coordinates(self):
        loc = resolve_location(" 41.8781 , -87.6298 ")
        self.assertEqual(loc.source, "coordinates")
        self.assertAlmostEqual(loc.lat, 41.8781)

    def test_coordinates_outside_usa(self):
        with self.assertRaisesMessage(LocationError, "not inside the USA"):
            resolve_location("48.8566,2.3522")

    @mock.patch("routing.clients.nominatim.geocode")
    def test_city_state_uses_offline_index_not_api(self, geocode):
        loc = resolve_location("Dallas, Texas")
        self.assertEqual(loc.source, "city_index")
        self.assertEqual(loc.label, "Dallas, TX")
        geocode.assert_not_called()

    @mock.patch("routing.clients.nominatim.geocode", return_value=(40.7484, -73.9857, "350 5th Ave, New York"))
    def test_street_address_falls_back_to_nominatim(self, geocode):
        loc = resolve_location("350 5th Ave, New York, NY 10118")
        self.assertEqual(loc.source, "nominatim")
        geocode.assert_called_once()

    @mock.patch("routing.clients.nominatim.geocode", return_value=(51.5, -0.12, "London"))
    def test_geocoded_result_outside_usa(self, _):
        with self.assertRaises(LocationError):
            resolve_location("10 Downing Street")

    @mock.patch("routing.clients.nominatim.geocode", return_value=None)
    def test_not_found(self, _):
        with self.assertRaisesMessage(LocationError, "Could not find"):
            resolve_location("Nowhereville")

    def test_empty(self):
        with self.assertRaisesMessage(LocationError, "required"):
            resolve_location("   ")
