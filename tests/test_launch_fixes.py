"""Corrections avant lancement : adresses de veille, communes accentuées, inscriptions."""

import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("VELIORA_DB_PATH", tempfile.mktemp(suffix=".db"))

from crawler.city_urls import city_search_url_candidates, listing_url_likely_in_city  # noqa: E402
from crawler.fr_communes import search_communes, slugify  # noqa: E402
from crawler import host_health  # noqa: E402


class CityUrlTests(unittest.TestCase):
    def test_accents_are_folded(self):
        self.assertEqual(slugify("Sèvres"), "sevres")
        self.assertEqual(slugify("Saint-Étienne"), "saint-etienne")
        self.assertEqual(slugify("L'Haÿ-les-Roses"), "l-hay-les-roses")

    def test_etreproprio_city_url(self):
        urls = city_search_url_candidates("", "a_etreproprio", "Chaville", postcode="92370")
        self.assertEqual(urls[0], "https://www.etreproprio.com/immobilier-vente-chaville-v92022")

    def test_entreparticuliers_city_url(self):
        urls = city_search_url_candidates("", "a_net_entreparticuliers", "Chaville", postcode="92370")
        self.assertEqual(urls[0], "https://www.entreparticuliers.com/annonces-immobilieres/vente/chaville-92370")

    def test_paruvendu_accented_city(self):
        urls = city_search_url_candidates("", "a_paruvendu", "Sèvres")
        self.assertEqual(urls[0], "https://www.paruvendu.fr/immobilier/vente/sevres-92310/")

    def test_listing_in_other_named_commune_is_skipped(self):
        for url in (
            "https://www.etreproprio.com/immobilier-vente-lyon-v69123/commerce",
            "https://www.etreproprio.com/immobilier-27611134-vente-maison-a-treillieres-44119-treillieres",
            "https://www.lesiteimmo.com/acheter/maison-6pieces/sevres-92310/34369147",
        ):
            self.assertFalse(listing_url_likely_in_city(url, "Chaville"), url)

    def test_listing_without_geo_or_in_target_is_kept(self):
        for url in (
            "https://www.lesiteimmo.com/acheter/maison-7pieces/chaville-92370/34193981",
            "https://www.leboncoin.fr/ad/ventes_immobilieres/2891234567",
            "https://www.example.fr/annonce/12345",
        ):
            self.assertTrue(listing_url_likely_in_city(url, "Chaville"), url)


class CommuneSearchTests(unittest.TestCase):
    def test_exact_name_first(self):
        self.assertEqual(search_communes("Sèvres", limit=3)[0]["postcode"], "92310")
        self.assertEqual(search_communes("Paris", limit=3)[0]["dept"], "75")


class HostHealthTests(unittest.TestCase):
    def test_bad_certificate_counts_as_unreachable(self):
        self.assertTrue(host_health.is_network_failure("Page.goto: net::ERR_CERT_COMMON_NAME_INVALID at https://x"))


class PublicUrlTests(unittest.TestCase):
    def test_never_localhost_on_railway(self):
        from crm.config import public_base_url

        env = {"RAILWAY_PUBLIC_DOMAIN": "web-x.up.railway.app"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("APP_PUBLIC_URL", None)
            os.environ.pop("SITE_URL", None)
            self.assertEqual(public_base_url(), "https://web-x.up.railway.app")
        with mock.patch.dict(os.environ, {"APP_PUBLIC_URL": "https://veliora.fr/"}):
            self.assertEqual(public_base_url(), "https://veliora.fr")


class RegisterTests(unittest.TestCase):
    def test_same_agency_name_in_two_cities(self):
        from crm.auth.service import register_agency

        with mock.patch("crawler.storage.seed_default_sources_for_agency"), \
             mock.patch("crm.email.service.send_welcome_email"):
            a = register_agency("Orpi Centre", "orpi1@example.com", "MotDePasse!2026", city="Lyon")
            b = register_agency("Orpi Centre", "orpi2@example.com", "MotDePasse!2026", city="Nantes")
        self.assertNotEqual(a["agency_id"], b["agency_id"])
        with self.assertRaises(ValueError):
            with mock.patch("crawler.storage.seed_default_sources_for_agency"):
                register_agency("Autre", "orpi1@example.com", "MotDePasse!2026", city="Lyon")


if __name__ == "__main__":
    unittest.main()
