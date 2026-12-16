"""Ciblage de la veille : bonnes adresses de recherche, bonnes fiches, bons portails d'abord."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from unittest import mock

os.environ["VELIORA_DB_PATH"] = tempfile.mktemp(suffix=".db")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("SUPABASE_DB_URL", None)

from crawler.antibot import is_blocked_html  # noqa: E402
from crawler.city_urls import build_city_seed_urls, city_search_url_candidates  # noqa: E402

PV = "https://www.paruvendu.fr/immobilier/"


class ParuVenduTargetsTests(unittest.TestCase):
    def test_small_commune_uses_postcode_and_keeps_trailing_slash(self):
        cands = city_search_url_candidates(PV, "paruvendu", "Chaville")
        self.assertEqual(cands[0], "https://www.paruvendu.fr/immobilier/vente/chaville-92370/")
        self.assertIn("https://www.paruvendu.fr/immobilier/vente/chaville/", cands)
        seeds = build_city_seed_urls("https://www.paruvendu.fr", PV, "paruvendu", "Chaville")
        self.assertEqual(seeds[0], "https://www.paruvendu.fr/immobilier/vente/chaville-92370/")

    def test_listing_pattern_matches_only_property_ads(self):
        from crawler.adapters import DEFAULT_SOURCES

        cfg = next(c for c in DEFAULT_SOURCES if c.id == "paruvendu")
        ok = lambda u: any(re.search(p, u) for p in cfg.listing_patterns)  # noqa: E731
        self.assertTrue(ok("https://www.paruvendu.fr/immobilier/vente/appartement/1285256737A1KIVHAP000"))
        self.assertTrue(ok("https://www.paruvendu.fr/immobilier/location/maison/1298515227A1KILHMN000"))
        for junk in (
            "https://www.paruvendu.fr/a/voiture-occasion/renault/captur/1298725147A1KVVORECAP",
            "https://www.paruvendu.fr/immobilier/pro/iad-france-chaville-92370-177566",
            "https://www.paruvendu.fr/immobilier/prix-m2/chaville-92370",
            "https://www.paruvendu.fr/annonces/high-tech/modem-salernes-83690/1298700000",
            "https://www.paruvendu.fr/immobilier/annonces-immo/lille",
        ):
            self.assertFalse(ok(junk), junk)

    def test_anti_scraping_page_is_seen_as_a_block(self):
        page = (
            "<html><head><title>Annonces immobilier, voiture occasion</title></head><body>"
            "<h1>Nos systèmes ont détecté un trafic inhabituel depuis votre accès internet.</h1>"
            + "<p>immobilier vente appartement maison</p>" * 3000
            + "</body></html>"
        )
        self.assertTrue(is_blocked_html(page))


class SourceOrderTests(unittest.TestCase):
    def _order(self, proxies):
        from crawler import storage

        srcs = [
            {"id": "ag_seloger", "name": "SeLoger"},
            {"id": "ag_net_achat_terrain", "name": "Achat-Terrain.com", "is_custom": 1},
            {"id": "ag_net_entreparticuliers", "name": "Entre Particuliers", "is_custom": 1,
             "base_url": "https://www.entreparticuliers.com"},
            {"id": "ag_lesiteimmo", "name": "LeSiteImmo"},
            {"id": "ag_paruvendu", "name": "ParuVendu"},
        ]
        bases = {"ag_seloger": "seloger", "ag_lesiteimmo": "lesiteimmo", "ag_paruvendu": "paruvendu"}
        with mock.patch("crawler.portals.resolve_base_portal_id", side_effect=lambda i: bases.get(i)), \
             mock.patch.object(storage, "is_protected_portal_source", side_effect=lambda s: s["id"] == "ag_seloger"), \
             mock.patch.object(storage, "is_antibot_source", return_value=False), \
             mock.patch("crawler.config.CRAWL_PROXIES", proxies):
            return [s["name"] for s in sorted(srcs, key=storage._source_sort_key)]

    def test_without_residential_proxies_open_city_portals_come_first(self):
        self.assertEqual(
            self._order([]),
            ["ParuVendu", "LeSiteImmo", "Entre Particuliers", "Achat-Terrain.com", "SeLoger"],
        )

    def test_with_residential_proxies_big_portals_lead(self):
        self.assertEqual(self._order(["http://u:p@proxy:1"])[0], "SeLoger")




class ListCardsTests(unittest.TestCase):
    """Données lues sur la page de résultats (sans ouvrir la fiche)."""

    HTML = """
    <html><body><div class="results">
      <div class="card"><a href="/immobilier/vente/maison/1297296665A1KIVHMN000">
        <img src="https://img.example/1.jpg"><span>Voir d'autres photos</span><span>17</span>
        <div>1 046 000 €</div><h3>Maison</h3><span>146 m<sup>2</sup></span>
        <span>Chaville (92)</span><span>7 pièces</span><span>5 chambres</span>
        <span>Terrain 505 m<sup>2</sup></span>
        <img alt="pro : iad France" src="https://img.example/logo.png">
        <p>Située en plein centre-ville de Chaville, cette maison offre 7 pièces dont 5 chambres.</p>
      </a></div>
      <div class="card"><a href="/immobilier/vente/appartement/1298706610A1KIVHAP000">
        <span>Nouveau</span><span>4</span><div>139 500 €</div><h3>Appartement</h3>
        <span>20 m<sup>2</sup></span><span>Chaville (92)</span><span>Studio - 1 pièce</span>
      </a></div>
    </div></body></html>
    """
    PAGE = "https://www.paruvendu.fr/immobilier/vente/chaville-92370/"
    U1 = "https://www.paruvendu.fr/immobilier/vente/maison/1297296665A1KIVHMN000"
    U2 = "https://www.paruvendu.fr/immobilier/vente/appartement/1298706610A1KIVHAP000"

    def test_cards_price_surface_city(self):
        from crawler.list_cards import extract_cards

        cards = extract_cards(self.HTML, self.PAGE, [self.U1, self.U2])
        self.assertEqual(len(cards), 2)
        c1 = cards[self.U1]
        # Le compteur de photos (17) ne doit pas se coller au prix.
        self.assertEqual(c1["price"], 1046000)
        # Surface habitable, pas celle du terrain.
        self.assertEqual(c1["surface"], 146.0)
        self.assertEqual(c1["city"], "Chaville")
        self.assertEqual(c1["rooms"], 7)
        self.assertEqual(c1["image"], "https://img.example/1.jpg")
        self.assertEqual(c1["agency"], "iad France")
        self.assertNotIn("agency", cards[self.U2])
        self.assertEqual(cards[self.U2]["price"], 139500)
        self.assertEqual(cards[self.U2]["surface"], 20.0)

    def test_apply_hint_fills_lead(self):
        from crawler.extractors import LeadData
        from crawler.list_cards import apply_card_hint, clear_cards, remember_cards

        clear_cards()
        self.assertEqual(remember_cards(self.HTML, self.PAGE, [self.U1, self.U2]), 2)
        lead = LeadData(source_url=self.U1, source="ParuVendu")
        self.assertTrue(
            apply_card_hint(lead, self.U1, crawl_city="Chaville", crawl_postcode="92370")
        )
        self.assertEqual(lead.price, 1046000)
        self.assertEqual(lead.surface, 146.0)
        self.assertEqual(lead.city, "Chaville")
        self.assertEqual(lead.postcode, "92370")
        self.assertIn("Maison", lead.raw_extras["listing_title"])
        self.assertEqual(lead.agency, "iad France")
        self.assertEqual(lead.type, "agence")
        self.assertFalse(apply_card_hint(LeadData(source_url="x"), "https://autre.example/a"))
        # Sans contexte de recherche : le code postal vient du référentiel des communes.
        lead2 = LeadData(source_url=self.U2, source="ParuVendu")
        apply_card_hint(lead2, self.U2)
        self.assertEqual(lead2.postcode, "92370")
        clear_cards()

    def test_detail_budget_in_prudent_mode(self):
        from unittest import mock

        from crawler import prudent

        with mock.patch.object(prudent, "prudent_mode", return_value=True), mock.patch.object(
            prudent, "DETAILS_PER_SOURCE", 2
        ):
            prudent.reset_blocks()
            self.assertTrue(prudent.take_detail_slot())
            self.assertTrue(prudent.take_detail_slot())
            self.assertFalse(prudent.take_detail_slot())
            prudent.reset_blocks()
            self.assertTrue(prudent.take_detail_slot())
        prudent.reset_blocks()


if __name__ == "__main__":
    unittest.main()
