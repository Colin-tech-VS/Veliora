"""Loyer estimé, rendement brut et vacance : calculs et lecture des sources."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("VELIORA_DB_PATH", tempfile.mktemp(suffix=".db"))

from crm import rental  # noqa: E402

STATS = {
    "insee": "92022",
    "commune": "Chaville",
    "rents": {
        "appartement_1_2": {"m2": 26.0, "low": 22.0, "high": 31.0, "obs": 1800},
        "appartement_3_plus": {"m2": 22.0, "low": 18.0, "high": 26.0, "obs": 700},
        "appartement": {"m2": 23.0, "low": 19.0, "high": 27.0, "obs": 2600},
        "maison": {"m2": 25.0, "low": 19.0, "high": 33.0, "obs": 100},
    },
    "tension": {"year": 2023, "vacancy_pct": 5.5, "renters_pct": 47.0,
                "france_vacancy_pct": 7.8, "label": "moins de logements vacants que la moyenne"},
}

INSEE_HTML = """
<table><caption>LOG T2 - Part des logements selon la catégorie (en %)</caption>
<tr><th>Catégorie de logement</th><th>2012</th><th>2017</th><th>2023</th></tr>
<tr><th>Résidences principales</th><td>92,0</td><td>91,5</td><td>92,1</td></tr>
<tr><th>Logements vacants</th><td>6,1</td><td>6,4</td><td>5,5</td></tr></table>
<table><caption>LOG T10 - Résidences principales selon le statut d'occupation</caption>
<tr><th></th><th>Nombre</th><th>%</th><th>Personnes</th><th>Ancienneté</th></tr>
<tr><th>Locataire</th><td>4 100</td><td>47,0</td><td>9 000</td><td>8,1</td></tr></table>
"""


class RentalFactsTests(unittest.TestCase):
    def _facts(self, lead, stats=STATS):
        with mock.patch.object(rental, "commune_stats", return_value=stats):
            return rental.rental_facts(lead)

    def test_sale_flat_uses_room_segment(self):
        f = self._facts({"city": "Chaville", "postcode": "92370", "surface": 50, "price": 300000,
                         "property_type": "Appartement", "listing_title": "Appartement T2 lumineux"})
        self.assertEqual(f["rent_m2"], 26.0)
        self.assertEqual(f["rent_estimate"], 1300)
        self.assertEqual((f["rent_low"], f["rent_high"]), (1100, 1550))
        self.assertEqual(f["gross_yield_pct"], 5.2)

    def test_house_and_large_flat(self):
        house = self._facts({"city": "Chaville", "surface": 100, "price": 800000, "property_type": "Maison"})
        self.assertEqual(house["rent_estimate"], 2500)
        flat = self._facts({"city": "Chaville", "surface": 80, "price": 500000,
                            "property_type": "Appartement", "listing_title": "4 pièces"})
        self.assertEqual(flat["rent_m2"], 22.0)

    def test_no_rent_without_surface_or_for_land(self):
        f = self._facts({"city": "Chaville", "price": 300000, "property_type": "Appartement"})
        self.assertNotIn("rent_estimate", f)
        self.assertIn("tension", f)
        land = self._facts({"city": "Chaville", "surface": 400, "price": 200000, "property_type": "Terrain"})
        self.assertNotIn("rent_estimate", land)

    def test_rental_listing_gets_no_yield(self):
        f = self._facts({"city": "Chaville", "surface": 40, "price": 1200, "transaction_type": "location",
                         "property_type": "Appartement", "listing_title": "T2"})
        self.assertNotIn("gross_yield_pct", f)
        self.assertNotIn("rent_estimate", f)
        self.assertEqual(f["asked_vs_median_pct"], 15.4)

    def test_unknown_commune_gives_nothing(self):
        self.assertIsNone(self._facts({"city": "Nulle-Part", "surface": 50, "price": 1}, stats=None))

    def test_parse_insee(self):
        d = rental.parse_insee_housing(INSEE_HTML)
        self.assertEqual(d, {"year": 2023, "vacancy_pct": 5.5, "renters_pct": 47.0})
        self.assertIsNone(rental.parse_insee_housing("<html></html>"))

    def test_labels(self):
        self.assertIn("moins", rental.tension_label(5.5, 7.8))
        self.assertIn("plus", rental.tension_label(12.0, 7.8))
        self.assertIn("proche", rental.tension_label(8.0, 7.8))

    def test_read_never_calls_network(self):
        with mock.patch.object(rental, "_schedule") as sched, \
             mock.patch.object(rental, "enabled", return_value=True), \
             mock.patch.object(rental.requests, "get", side_effect=AssertionError("réseau")):
            self.assertIsNone(rental.commune_stats("Ville-Test-Inconnue", "99999"))
            sched.assert_called_once()

    def test_store_and_reload(self):
        key = rental._key("Chaville", "92370")
        rental._db_save(key, STATS)
        rental._MEM.pop(key, None)
        with mock.patch.object(rental, "_schedule") as sched:
            self.assertEqual(rental.commune_stats("Chaville", "92370")["insee"], "92022")
            sched.assert_not_called()


if __name__ == "__main__":
    unittest.main()
