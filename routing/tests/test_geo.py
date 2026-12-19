"""Unit tests for the offline geography helpers."""
import math

import numpy as np
from django.test import SimpleTestCase

from routing.services.geo import (
    chord_to_miles, haversine_miles, in_usa, lookup_city, miles_to_chord,
    normalize_city, normalize_state, to_unit_vectors,
)


class NormalizeTests(SimpleTestCase):
    def test_city_abbreviations_and_punctuation(self):
        self.assertEqual(normalize_city("St. Louis"), "saint louis")
        self.assertEqual(normalize_city("  Ft  Worth "), "fort worth")
        self.assertEqual(normalize_city("Mt. Vernon"), "mount vernon")
        self.assertEqual(normalize_city("Coeur d'Alene"), "coeur dalene")

    def test_state_codes_and_names(self):
        self.assertEqual(normalize_state("tx"), "TX")
        self.assertEqual(normalize_state("California"), "CA")
        self.assertEqual(normalize_state("new york"), "NY")
        self.assertIsNone(normalize_state("Ontario"))
        self.assertIsNone(normalize_state(""))


class CityIndexTests(SimpleTestCase):
    def test_known_cities_resolve(self):
        lat, lon = lookup_city("Chicago", "IL")
        self.assertAlmostEqual(lat, 41.88, delta=0.2)
        self.assertAlmostEqual(lon, -87.63, delta=0.2)
        self.assertIsNotNone(lookup_city("St. Louis", "Missouri"))

    def test_unknown_city_or_state(self):
        self.assertIsNone(lookup_city("Atlantis", "TX"))
        self.assertIsNone(lookup_city("Chicago", "ZZ"))


class DistanceTests(SimpleTestCase):
    def test_haversine_known_distance(self):
        # Chicago -> Los Angeles is about 1,745 miles in a straight line
        d = float(haversine_miles(41.8781, -87.6298, 34.0522, -118.2437))
        self.assertAlmostEqual(d, 1745, delta=15)

    def test_haversine_zero_and_vectorised(self):
        self.assertEqual(float(haversine_miles(40, -100, 40, -100)), 0.0)
        d = haversine_miles(np.array([40, 41]), np.array([-100, -100]), np.array([41, 42]), np.array([-100, -100]))
        self.assertEqual(d.shape, (2,))
        self.assertTrue(np.allclose(d, 69.1, atol=0.5))  # one degree of latitude

    def test_chord_round_trip(self):
        for miles in (0.5, 10, 250):
            self.assertAlmostEqual(float(chord_to_miles(miles_to_chord(miles))), miles, places=6)

    def test_unit_vectors_are_unit_length(self):
        v = to_unit_vectors([0, 45, -30], [0, 90, -120])
        self.assertTrue(np.allclose(np.linalg.norm(v, axis=1), 1.0))


class InUsaTests(SimpleTestCase):
    def test_inside(self):
        for lat, lon in [(41.88, -87.63), (25.76, -80.19), (61.22, -149.9), (21.31, -157.86)]:
            self.assertTrue(in_usa(lat, lon), (lat, lon))

    def test_outside(self):
        for lat, lon in [(51.5, -0.12), (19.43, -99.13), (45.5, -73.0 + 100), (-33.9, 151.2)]:
            self.assertFalse(in_usa(lat, lon), (lat, lon))
