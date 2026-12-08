"""Données clés d'un prospect : calculs dérivés et note de qualité."""

from __future__ import annotations

import unittest

from crm.leads.key_facts import (
    address_precision,
    attach_key_facts,
    compute_key_facts,
    email_facts,
    phone_facts,
    relevance_score,
)

FULL = {
    "price": 300000,
    "surface": 75,
    "transaction_type": "vente",
    "dvf_median_m2": 3500,
    "dvf_sample_count": 42,
    "address": "12 rue de la République, 69002 Lyon",
    "city": "Lyon",
    "postcode": "69002",
    "phone": "06 11 22 33 44",
    "email": "jean.martin@orange.fr",
    "published_at": "2026-11-01",
    "mandate_score": 80,
}


class KeyFactsTests(unittest.TestCase):
    def test_price_per_m2_and_market_value(self):
        kf = compute_key_facts(FULL)
        self.assertEqual(kf["price_m2"], 4000)
        self.assertEqual(kf["market_m2"], 3500)
        self.assertEqual(kf["market_value"], 262000)  # 3500 × 75 = 262 500, arrondi au millier
        self.assertEqual(kf["market_gap_eur"], 37500)
        self.assertEqual(kf["market_gap_pct"], 14.3)
        self.assertEqual(kf["market_position"], "au-dessus du marché")
        self.assertEqual(kf["negotiation_margin"], 37500)
        self.assertLess(kf["market_value_low"], kf["market_value"])
        self.assertGreater(kf["market_value_high"], kf["market_value"])

    def test_under_market_has_no_negotiation_margin(self):
        kf = compute_key_facts({**FULL, "price": 220000})
        self.assertEqual(kf["market_position"], "sous le marché")
        self.assertIsNone(kf["negotiation_margin"])

    def test_missing_inputs_stay_empty_instead_of_invented(self):
        kf = compute_key_facts({"price": 250000, "city": "Lyon"})
        self.assertIsNone(kf["price_m2"])
        self.assertIsNone(kf["market_value"])
        self.assertIsNone(kf["market_gap_pct"])
        self.assertIsNone(kf["phone"])
        self.assertIn("surface", kf["missing"])
        self.assertIn("téléphone", kf["missing"])
        self.assertIn("adresse précise", kf["missing"])

    def test_rental_uses_monthly_unit_and_no_sale_market(self):
        kf = compute_key_facts({**FULL, "transaction_type": "location", "price": 900, "surface": 45})
        self.assertEqual(kf["price_m2"], 20.0)
        self.assertEqual(kf["price_m2_unit"], "€/m²/mois")
        self.assertIsNone(kf["market_value"])
        self.assertNotIn("référence de marché", kf["missing"])

    def test_phone_normalisation(self):
        self.assertEqual(phone_facts("+33 6 11 22 33 44"), {"display": "06 11 22 33 44", "tel": "+33611223344", "kind": "mobile"})
        self.assertEqual(phone_facts("04.72.11.22.33")["kind"], "fixe")
        self.assertIsNone(phone_facts("—"))
        self.assertIsNone(phone_facts("06 12 34"))
        self.assertIsNone(phone_facts("0000000000"))

    def test_email_validation(self):
        self.assertEqual(email_facts(" Jean.Martin@Orange.fr "), "jean.martin@orange.fr")
        self.assertIsNone(email_facts("—"))
        self.assertIsNone(email_facts("pas-un-email"))

    def test_address_precision_levels(self):
        self.assertEqual(address_precision("12 rue de la République, Lyon", "Lyon", "69002"), "exacte")
        self.assertEqual(address_precision("Rue de la République, Lyon", "Lyon", "69002"), "rue")
        self.assertEqual(address_precision("Lyon (69002)", "Lyon", "69002"), "commune")
        self.assertEqual(address_precision("", "Lyon", None), "commune")
        self.assertEqual(address_precision("", None, None), "inconnue")

    def test_data_quality_is_100_when_everything_is_known(self):
        self.assertEqual(compute_key_facts(FULL)["data_quality"], 100)
        self.assertEqual(compute_key_facts(FULL)["missing"], [])
        self.assertEqual(compute_key_facts({})["data_quality"], 0)

    def test_relevance_prefers_reachable_sellers(self):
        reachable = relevance_score(FULL)
        unreachable = relevance_score({**FULL, "phone": None, "email": None, "mandate_score": 95})
        self.assertGreater(reachable, unreachable)
        self.assertLessEqual(unreachable, 60)

    def test_attach_never_raises(self):
        lead = attach_key_facts({"price": "abc", "surface": object()})
        self.assertIn("key_facts", lead)
        lead = attach_key_facts(dict(FULL))
        self.assertEqual(lead["price_m2"], 4000)
        self.assertIn("relevance", lead)


if __name__ == "__main__":
    unittest.main()
