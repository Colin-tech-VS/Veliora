"""Garantie : le champ `address` est toujours une voie (jamais vide ni ville seule)."""

from __future__ import annotations

import unittest

from crawler.address_quality import (
    ensure_street_address_from_data,
    has_approximate_address_marker,
    is_city_only_address,
    is_street_level_address,
    pick_best_address,
    pick_best_commune_fields,
    real_street_or_none,
    sanitize_location_triplet,
    mark_approximate_street,
    purge_invented_streets,
)
from crawler.extractors import LeadData
from crawler.validation import lead_from_db_row, merge_lead_for_update


class _Lead:
    def __init__(self, **kw):
        self.source_url = kw.get("source_url")
        self.city = kw.get("city")
        self.postcode = kw.get("postcode")
        self.address = kw.get("address")
        self.latitude = kw.get("latitude")
        self.longitude = kw.get("longitude")


class AddressGuaranteeTests(unittest.TestCase):
    def test_real_street_or_none_drops_estimates(self):
        self.assertIsNone(real_street_or_none(mark_approximate_street("3 rue Neuve")))
        self.assertIsNone(real_street_or_none("55 rue des Écoles (approx.)"))
        self.assertEqual(real_street_or_none("12 rue de la Paix"), "12 rue de la Paix")

    def test_no_invented_street_without_data(self):
        # Aucune rue dans l'annonce ni dans les données : l'adresse reste vide.
        lead = _Lead(source_url="https://x.fr/ad/77", city="Chaville", postcode="92370")
        found_real = ensure_street_address_from_data(lead, run_full_match=False)
        self.assertFalse(found_real)
        self.assertIsNone(lead.address)

    def test_legacy_invented_street_is_dropped(self):
        lead = _Lead(source_url="https://x.fr/ad/78", address="55 rue des Écoles (approx.)")
        ensure_street_address_from_data(lead, run_full_match=False)
        self.assertIsNone(lead.address)

    def test_purge_invented_streets(self):
        import sqlite3

        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE leads (id INTEGER PRIMARY KEY, address TEXT)")
        conn.executemany(
            "INSERT INTO leads (address) VALUES (?)",
            [("55 rue des Écoles (approx.)",), ("8 rue de la Ronce",), (None,)],
        )
        self.assertEqual(purge_invented_streets(conn), 1)
        rows = [r[0] for r in conn.execute("SELECT address FROM leads ORDER BY id")]
        self.assertEqual(rows, [None, "8 rue de la Ronce", None])

    def test_ensure_keeps_existing_real_street(self):
        lead = _Lead(source_url="https://x.fr/ad/1", address="8 rue de la Ronce", city="Lyon")
        ensure_street_address_from_data(lead, run_full_match=False)
        self.assertEqual(lead.address, "8 rue de la Ronce")

    def test_pick_best_commune_repairs_polluted_existing(self):
        city, pc, _ = pick_best_commune_fields(
            None,
            None,
            "12 rue de la Gare, Nantes",
            "44000",
            address="12 rue de la Gare",
        )
        self.assertEqual(city, "Nantes")
        self.assertEqual(pc, "44000")

    def test_merge_lead_for_update_loads_and_repairs_city(self):
        existing = lead_from_db_row(
            {
                "first_name": "Jean",
                "last_name": "Dupont",
                "phone": "0612345678",
                "email": "j@example.com",
                "address": "12 rue de la Gare",
                "city": "12 rue de la Gare, Nantes",
                "postcode": "44000",
                "source_url": "https://example.com/ad/1",
                "source": "test",
            }
        )
        fresh = LeadData(
            source="test",
            source_url="https://example.com/ad/1",
            address="12 rue de la Gare",
            price=250000,
            surface=65,
        )
        merged = merge_lead_for_update(existing, fresh)
        self.assertEqual(merged.city, "Nantes")
        self.assertEqual(merged.postcode, "44000")
        self.assertEqual(merged.address, "12 rue de la Gare")

    def test_sanitize_location_separates_street_and_city(self):
        addr, city, pc = sanitize_location_triplet(
            "12 rue de la Gare",
            "12 rue de la Gare, Nantes",
            "44000",
        )
        self.assertEqual(addr, "12 rue de la Gare")
        self.assertEqual(city, "Nantes")
        self.assertEqual(pc, "44000")

        addr2, city2, pc2 = sanitize_location_triplet(None, "Nantes (44000)", "44000")
        self.assertIsNone(addr2)
        self.assertEqual(city2, "Nantes")
        self.assertEqual(pc2, "44000")

    def test_pick_best_prefers_real_over_approx(self):
        approx = mark_approximate_street("118 boulevard de la République prolongée")
        real = "5 rue Neuve"
        # Même quand le repli est plus long, la vraie voie l'emporte.
        self.assertEqual(
            pick_best_address(real, approx, fresh_city="Brest", existing_city="Brest"),
            real,
        )
        self.assertEqual(
            pick_best_address(approx, real, fresh_city="Brest", existing_city="Brest"),
            real,
        )


    def test_sort_listing_urls_by_score(self):
        from crawler.site_discovery import sort_listing_urls_by_score

        urls = [
            "https://exemple.fr/immobilier/vente-appartement",
            "https://exemple.fr/annonce/vente-appartement-paris-1234567.html",
            "https://exemple.fr/contact",
        ]
        ordered = sort_listing_urls_by_score(urls)
        self.assertIn("1234567", ordered[0])


if __name__ == "__main__":
    unittest.main()
