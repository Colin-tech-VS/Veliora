"""Adresse exacte par le diagnostic énergétique (données ouvertes ADEME)."""

from __future__ import annotations

import unittest
from unittest import mock


class _R:
    def __init__(self, rows):
        self._rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return {"results": self._rows}


def _row(addr, surface=46.4, conso=453.5, ges=123.0):
    return {"adresse_ban": addr, "surface_habitable_logement": surface, "conso_5_usages_par_m2_ep": conso,
            "emission_ges_5_usages_par_m2": ges, "etiquette_dpe": "G", "etiquette_ges": "G",
            "nom_commune_ban": "Chaville", "code_postal_ban": "92370", "code_insee_ban": "92022",
            "_geopoint": "48.80,2.18", "type_batiment": "appartement"}


class DpeSignatureTests(unittest.TestCase):
    def _resolve(self, signature_rows, broad_rows=(), **feat):
        from crawler.address_match import resolver, sources
        from crawler.address_match.features import ListingFeatures

        calls = []

        class S:
            def get(self, url, params=None, timeout=None):
                calls.append((url, params["qs"]))
                strict = "conso_5_usages_par_m2_ep" in params["qs"]
                if "dpe02neuf" in url:
                    return _R([])
                return _R([dict(r) for r in (signature_rows if strict else broad_rows)])

        base = dict(city="Chaville", postcode="92370", surface=46, dpe_energy_class="G",
                    energy_consumption=454, co2_emission=123)
        base.update(feat)
        commune = {"citycode": "92022", "postcode": "92370", "city": "Chaville", "lat": 48.8, "lon": 2.18}
        with mock.patch.object(sources, "_session", lambda: S()), \
                mock.patch.object(resolver, "_resolve_commune", lambda f: commune), \
                mock.patch.object(resolver, "_market_m2", lambda c, f: None):
            return resolver.resolve_address(ListingFeatures(**base), enrich_cadastre=False), calls

    def test_current_ademe_datasets(self):
        from crawler.address_match import sources

        self.assertIn("/dpe03existant/lines", sources.DPE_EXISTANT)
        self.assertIn("/dpe02neuf/lines", sources.DPE_NEUF)

    def test_single_matching_diagnosis_gives_exact_address(self):
        res, calls = self._resolve([_row("15 Rue Léon Gambetta 92370 Chaville")])
        self.assertEqual(res["adresse_probable"], "15 Rue Léon Gambetta 92370 Chaville")
        self.assertEqual(res["precision"], "dpe_identique")
        self.assertGreaterEqual(res["score_confiance"], 95)
        self.assertIn("Diagnostic énergétique identique", res["candidats"][0]["raisons"][0])
        strict = [q for _, q in calls if "conso_5_usages_par_m2_ep" in q][0]
        self.assertIn("[453 TO 455]", strict)
        self.assertIn("emission_ges_5_usages_par_m2:[122 TO 124]", strict)
        self.assertNotIn("code_insee_commune_actualise", strict)

    def test_same_building_twice_is_one_address(self):
        rows = [_row("15 Rue Léon Gambetta 92370 Chaville"), _row("15 rue Leon Gambetta 92370 CHAVILLE")]
        res, _ = self._resolve(rows)
        self.assertEqual(res["precision"], "dpe_identique")

    def test_several_addresses_are_not_decided(self):
        rows = [_row("15 Rue Léon Gambetta 92370 Chaville"), _row("3 Rue du Bouquet 92370 Chaville")]
        res, _ = self._resolve(rows)
        self.assertIsNone(res["precision"])
        self.assertEqual(res["dpe_identiques"], 2)
        self.assertIsNone(res["adresse_probable"])  # on ne choisit pas une rue au hasard
        self.assertEqual(res["score_confiance"], 0)
        from crawler.address_quality import street_from_resolution

        self.assertIsNone(street_from_resolution(res, "Chaville", "92370"))

    def test_address_without_street_number_is_ignored(self):
        res, _ = self._resolve([_row("Rue du 8 Mai 1945 92370 Chaville")])
        self.assertIsNone(res["precision"])

    def test_lower_confidence_without_emissions(self):
        res, calls = self._resolve([_row("15 Rue Léon Gambetta 92370 Chaville")], co2_emission=None)
        self.assertEqual(res["precision"], "dpe_identique")
        self.assertGreaterEqual(res["score_confiance"], 88)
        self.assertFalse(any("emission_ges" in q for _, q in calls))

    def test_no_strict_search_without_consumption(self):
        res, calls = self._resolve([_row("15 Rue Léon Gambetta 92370 Chaville")], energy_consumption=None)
        self.assertIsNone(res["precision"])
        self.assertFalse(any("conso_5_usages_par_m2_ep" in q for _, q in calls))


class DpeTextTests(unittest.TestCase):
    def test_listing_wordings_are_read(self):
        from crawler.address_match.features import _CO2_RE, _CONSO_RE

        for text in ("270 kWh/m²/an", "270 kWhEP/m².an", "270 kWh ep / m2 / an", "270 kwh/m2.an"):
            self.assertEqual(_CONSO_RE.search(text).group(1), "270", text)
        for text in ("10 kg CO2/m²/an", "10 kgeqCO2/m².an", "10 kg CO₂ / m2 / an", "10 kg/m²/an"):
            self.assertEqual(_CO2_RE.search(text).group(1), "10", text)


if __name__ == "__main__":
    unittest.main()
