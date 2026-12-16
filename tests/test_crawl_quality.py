"""Qualité de collecte : coupe-circuit par site, lecture dédiée des fiches, données structurées."""
import unittest


class HostHealthTests(unittest.TestCase):
    def setUp(self):
        from crawler import host_health, prudent

        host_health.reset()
        prudent.reset_blocks()

    tearDown = setUp

    def test_dead_site_is_paused_after_two_network_failures(self):
        from crawler import host_health

        url = "https://www.site-mort.example/annonces/chaville"
        self.assertFalse(host_health.is_down(url))
        host_health.record(url, ok=False, detail="Page.goto: net::ERR_NAME_NOT_RESOLVED", now=1000)
        self.assertFalse(host_health.is_down(url, now=1001))
        host_health.record(url, ok=False, detail="Page.goto: net::ERR_NAME_NOT_RESOLVED", now=1002)
        self.assertTrue(host_health.is_down(url, now=1003))
        # Toute autre page du même site est écartée sans requête.
        self.assertTrue(host_health.is_down("https://www.site-mort.example/autre", now=1003))
        # La pause se termine d'elle-même.
        self.assertFalse(host_health.is_down(url, now=1003 + host_health.PAUSE_SEC))

    def test_success_or_ordinary_error_does_not_pause(self):
        from crawler import host_health

        url = "https://www.site-ok.example/a"
        host_health.record(url, ok=False, detail="HTTP 404", now=1)
        host_health.record(url, ok=False, detail="HTTP 404", now=2)
        self.assertFalse(host_health.is_down(url, now=3))
        host_health.record(url, ok=False, detail="ERR_CONNECTION_TIMED_OUT", now=4)
        host_health.record(url, ok=True, now=5)
        host_health.record(url, ok=False, detail="ERR_CONNECTION_TIMED_OUT", now=6)
        self.assertFalse(host_health.is_down(url, now=7))

    def test_fetch_page_skips_paused_site(self):
        from unittest import mock

        from crawler import browser, host_health

        url = "https://www.site-mort.example/x"
        host_health.record(url, ok=False, detail="ERR_NAME_NOT_RESOLVED")
        host_health.record(url, ok=False, detail="ERR_NAME_NOT_RESOLVED")
        with mock.patch.object(browser, "_fetch_page_once") as once:
            result = browser.fetch_page(url)
        once.assert_not_called()
        self.assertFalse(result.ok)


PARUVENDU_PAGE = """<html><head>
<title>Annonce vente appartement 1 pièce de 37m2 à Chaville (92370) - ParuVendu.fr ref 992782402292</title>
<meta name="description" content="Découvrez cette annonce appartement à vendre de 37m2 au prix de 343 000€ à Chaville (Hauts-de-Seine) proposée par l'agence immobilière L'ADRESSE ROMAINVILLE sur ParuVendu.fr ref 992782402292">
<script>var regex = "tel:$1"; dataLayer.push({"DPT":"92","CP":"92370","typebien":"APP","prixmax":"343000","surfmax":"37","DPE":"NC","chaine":"I","page":1,"typepage":"detail","rub":"IVH"});</script>
</head><body><h1>Appartement 1 pièce 37 m²</h1><p>343 000 €</p>
<ul><li>Nombre de pièces : 1</li><li>Surface : 37 m²</li></ul><p>Mise à jour 16/12/2026 à 09:05</p>
</body></html>"""

LESITEIMMO_PAGE = """<html><head>
<title>Vente appartement 4 p. 100 m² à Chaville — Réf. 2174921 · iad france</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Vente appartement 4 pièces 100 m² Chaville (92370)","image":"https://media.example/biens/1.jpg","offers":{"@type":"Offer","price":795000,"priceCurrency":"EUR"}}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Accommodation","numberOfRooms":4,"address":{"@type":"PostalAddress","addressLocality":"Chaville","postalCode":"92370"},"floorSize":{"@type":"QuantitativeValue","unitCode":"MTK","value":100}}</script>
<script type="application/ld+json">{"@type":"Organization","address":{"addressLocality":"Lieusaint","postalCode":"77127"}}</script>
</head><body><h1>Vente Appartement 4 pièces</h1><p>795 000 €</p><p>100 m²</p></body></html>"""


def _adapter(source_id):
    from crawler.adapters import DEFAULT_SOURCES, build_adapters

    cfg = next(c for c in DEFAULT_SOURCES if c.id == source_id)
    return build_adapters(
        [{"id": cfg.id, "name": cfg.name, "base_url": cfg.base_url, "search_url": cfg.search_url}]
    )[cfg.id]


class ListingParsingTests(unittest.TestCase):
    def test_paruvendu_listing(self):
        url = "https://www.paruvendu.fr/immobilier/vente/appartement/1285256737A1KIVHAP000"
        lead = _adapter("paruvendu").parse_listing(PARUVENDU_PAGE, url)
        self.assertEqual(lead.city, "Chaville")
        self.assertEqual(lead.postcode, "92370")
        self.assertEqual(lead.price, 343000)
        self.assertEqual(lead.surface, 37.0)
        self.assertEqual(lead.type, "agence")
        self.assertEqual(lead.agency, "L'ADRESSE ROMAINVILLE")
        self.assertEqual(lead.published_at, "2026-12-16")
        # Pas de valeur parasite prise pour un contact.
        self.assertIsNone(lead.phone)
        self.assertFalse((lead.first_name or "").strip())

    def test_paruvendu_private_seller(self):
        page = PARUVENDU_PAGE.replace(
            "proposée par l'agence immobilière L'ADRESSE ROMAINVILLE sur", "proposée par un particulier sur"
        )
        url = "https://www.paruvendu.fr/immobilier/vente/appartement/1285256737A1KIVHAP000"
        lead = _adapter("paruvendu").parse_listing(page, url)
        self.assertEqual(lead.type, "particulier")
        self.assertIsNone(lead.agency)

    def test_lesiteimmo_listing_uses_structured_data(self):
        url = "https://www.lesiteimmo.com/acheter/appartement-4pieces/chaville-92370/34349428"
        lead = _adapter("lesiteimmo").parse_listing(LESITEIMMO_PAGE, url)
        # La commune vient du bien, pas de l'adresse de l'agence (Lieusaint).
        self.assertEqual(lead.city, "Chaville")
        self.assertEqual(lead.postcode, "92370")
        self.assertEqual(lead.price, 795000)
        self.assertEqual(lead.surface, 100.0)
        self.assertEqual(lead.agency, "iad france")
        self.assertEqual(lead.type, "agence")
        self.assertEqual(lead.raw_extras.get("listing_image_url"), "https://media.example/biens/1.jpg")

    def test_lesiteimmo_follows_listings_not_category_pages(self):
        html = """
        <a href="/acheter/appartement-4pieces/chaville-92370/34349428">a</a>
        <a href="/acheter/appartement-4pieces/chaville-92370">catégorie</a>
        <a href="/neuf/programme/chaville-92370/31706042">programme</a>
        <a href="/agences-immobilieres/lieusaint-77127/6727-iad-france">agence</a>
        """
        links = _adapter("lesiteimmo").find_listings(
            html, "https://www.lesiteimmo.com/acheter/appartement/chaville-92370"
        )
        self.assertEqual(
            links, ["https://www.lesiteimmo.com/acheter/appartement-4pieces/chaville-92370/34349428"]
        )

    def test_junk_contacts_are_dropped(self):
        from crawler.extractors import LeadData, _drop_junk_contacts

        lead = LeadData(source_url="x", first_name="bre", last_name="de pièces", phone="tel:$1")
        _drop_junk_contacts(lead)
        self.assertIsNone(lead.phone)
        self.assertIsNone(lead.first_name)
        pro = LeadData(
            source_url="x", first_name="L'ADRESSE", last_name="ROMAINVILLE668 annonces",
            agency="L'ADRESSE ROMAINVILLE", type="agence",
        )
        _drop_junk_contacts(pro)
        self.assertIsNone(pro.first_name)
        self.assertIsNone(pro.last_name)
        keep = LeadData(source_url="x", first_name="Jean", last_name="Martin", phone="06 95 21 56 63")
        _drop_junk_contacts(keep)
        self.assertEqual(keep.phone, "06 95 21 56 63")
        self.assertEqual(keep.first_name, "Jean")


class CardCityTests(unittest.TestCase):
    """Une carte sans commune prouvée n'est pas enregistrée (pas d'annonce hors zone)."""

    def _engine(self):
        from crawler.engine import CrawlerEngine

        eng = CrawlerEngine.__new__(CrawlerEngine)
        eng._crawl_city = "Chaville"
        eng._crawl_postcode = None
        eng._crawl_commune_row = None
        return eng

    def test_city_from_card_or_url(self):
        eng = self._engine()
        of = "https://www.ouestfrance-immo.com/immobilier/vente/"
        self.assertTrue(eng._card_in_target_city("https://x.fr/a/1", {"city": "Chaville"}))
        self.assertFalse(eng._card_in_target_city("https://x.fr/a/1", {"city": "Groslay"}))
        self.assertTrue(eng._card_in_target_city(of + "appartement/chaville-92-92022/5-pieces-1.htm", {}))
        self.assertFalse(eng._card_in_target_city(of + "maison/groslay-95-95288/2.htm", {}))
        self.assertFalse(eng._card_in_target_city("https://x.fr/annonce/123", {}))

    def test_listing_url_names_city_without_agency_postcode(self):
        eng = self._engine()
        base = "https://www.lesiteimmo.com/acheter/appartement-4pieces/"
        self.assertTrue(eng._url_names_target_city(base + "chaville-92370/34349428"))
        self.assertFalse(eng._url_names_target_city(base + "viroflay-78220/34349428"))


if __name__ == "__main__":
    unittest.main()


class TwinFactsTests(unittest.TestCase):
    """Croisement interne : coordonnées publiées sur une autre annonce du même bien."""

    def _leads(self, **over):
        a = {"id": 1, "source": "paruvendu", "postcode": "92370", "surface": 100, "price": 795000,
             "rooms": 5, "property_fingerprint": "92370_100_800000", "address": "Chaville (92370)",
             "created_at": "2026-12-01"}
        b = {"id": 2, "source": "lesiteimmo", "postcode": "92370", "surface": 101, "price": 797000,
             "rooms": 5, "property_fingerprint": "92370_100_800000", "phone": "01 47 50 11 22",
             "address": "12 rue de Jouy, 92370 Chaville", "agency": "iad france",
             "source_url": "https://www.lesiteimmo.com/acheter/x/1", "created_at": "2026-12-02"}
        b.update(over)
        return a, b

    def test_contact_of_same_property_is_shown_with_origin(self):
        from crawler.storage import _annotate_dedup

        a, b = self._leads()
        _annotate_dedup([a, b])
        twin = a["_twins"][0]
        self.assertEqual(twin["phone"], "01 47 50 11 22")
        self.assertEqual(twin["address"], "12 rue de Jouy, 92370 Chaville")
        self.assertEqual(twin["source"], "lesiteimmo")
        self.assertEqual(a["address"], "Chaville (92370)")  # rien n'est recopié dans la fiche
        self.assertFalse(a.get("phone"))
        self.assertNotIn("_twins", b)  # l'annonce complète n'apprend rien de l'autre

    def test_different_rooms_or_transaction_are_not_crossed(self):
        from crawler.storage import _annotate_dedup

        a, b = self._leads(rooms=3)
        _annotate_dedup([a, b])
        self.assertNotIn("_twins", a)
        a, b = self._leads(rooms=None, listing_title="Appartement T3")
        a["rooms"], a["listing_title"] = None, "Maison 5 pièces"
        _annotate_dedup([a, b])
        self.assertNotIn("_twins", a)
        a, b = self._leads(transaction_type="location")
        _annotate_dedup([a, b])
        self.assertNotIn("_twins", a)

    def test_unrelated_listing_is_not_crossed(self):
        from crawler.storage import _annotate_dedup

        a, b = self._leads(property_fingerprint="92370_60_400000")
        _annotate_dedup([a, b])
        self.assertNotIn("_twins", a)
