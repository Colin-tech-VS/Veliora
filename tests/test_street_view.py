"""Départage d'adresses par comparaison de façades (vues de rue libres + modèle de vision)."""

from __future__ import annotations

import io
import unittest
from unittest import mock


def _jpeg(size=(400, 300), color=(120, 130, 140)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


CANDS = [
    {"adresse": "15 Rue A 92370 Chaville", "latitude": 48.80, "longitude": 2.18, "score": 30, "raisons": []},
    {"adresse": "3 Rue B 92370 Chaville", "latitude": 48.81, "longitude": 2.19, "score": 30, "raisons": []},
]


class StreetViewTests(unittest.TestCase):
    def _decide(self, answers, *, pictures=True, cands=None):
        from crawler.address_match import street_view as sv

        pic = sv.StreetPicture("https://img.test/p.jpg", 48.8001, 2.1801, 80, 360, "2024-06-07")
        asked = []

        def fake_ask(listing, facades):
            asked.append([label for label, _ in facades])
            return answers[len(asked) - 1]

        with mock.patch.object(sv, "_download", lambda url, **k: _jpeg((2048, 1024)) if "img.test" in url else _jpeg()), \
                mock.patch.object(sv, "street_pictures", lambda lat, lon, **k: [pic] if pictures else []), \
                mock.patch.object(sv, "_ask", fake_ask), \
                mock.patch.object(sv, "_take_budget", lambda: True):
            return sv.decide("https://annonce.test/photo.jpg", [dict(c) for c in (cands or CANDS)]), asked

    def test_same_answer_twice_is_kept(self):
        yes_a = {"exterieur": True, "match": "A", "confiance": 90, "raison": "même toit"}
        yes_b = {"exterieur": True, "match": "B", "confiance": 88, "raison": "même toit"}
        # 2e appel : ordre inversé, donc la même adresse porte l'étiquette B.
        res, asked = self._decide([yes_a, yes_b])
        self.assertEqual(res["adresse"], "15 Rue A 92370 Chaville")
        self.assertEqual(res["vue_du"], "2024-06-07")
        self.assertEqual(len(asked), 2)

    def test_diverging_answers_keep_nothing(self):
        yes_a = {"exterieur": True, "match": "A", "confiance": 90}
        res, _ = self._decide([yes_a, yes_a])  # A puis A = deux adresses différentes
        self.assertIsNone(res)

    def test_doubt_keeps_nothing(self):
        for answer in (
            {"exterieur": False, "match": "A", "confiance": 95},   # photo d'intérieur
            {"exterieur": True, "match": None, "confiance": 90},   # aucun bâtiment
            {"exterieur": True, "match": "A", "confiance": 60},    # pas assez net
            {"exterieur": True, "match": "Z", "confiance": 99},    # étiquette inconnue
            None,                                                   # modèle en panne
        ):
            res, asked = self._decide([answer, answer])
            self.assertIsNone(res)
            self.assertEqual(len(asked), 1)

    def test_needs_a_street_view_for_every_candidate(self):
        res, asked = self._decide([], pictures=False)
        self.assertIsNone(res)
        self.assertEqual(asked, [])

    def test_single_candidate_is_not_compared(self):
        res, asked = self._decide([], cands=CANDS[:1])
        self.assertIsNone(res)
        self.assertEqual(asked, [])

    def test_resolution_gets_an_estimated_street_only(self):
        from crawler.address_match import street_view as sv
        from crawler.address_quality import APPROX_MARKER, street_from_resolution

        res = {"ok": True, "adresse_probable": None, "score_confiance": 0,
               "candidats": [dict(c, dpe_identique=True) for c in CANDS]}
        found = {"adresse": "3 Rue B 92370 Chaville", "raison": "même portail", "vue_du": "2024-06-07"}
        with mock.patch.object(sv, "enabled", lambda: True), mock.patch.object(sv, "decide", lambda u, c: found):
            self.assertTrue(sv.refine_resolution(res, "https://annonce.test/photo.jpg"))
        self.assertEqual(res["adresse_probable"], "3 Rue B 92370 Chaville")
        self.assertEqual(res["precision"], "vue_de_rue")
        self.assertLess(res["score_confiance"], 70)
        self.assertIn("à confirmer", res["candidats"][0]["raisons"][0])
        self.assertIn(APPROX_MARKER, street_from_resolution(res, "Chaville", "92370"))

    def test_does_nothing_when_address_known_or_disabled(self):
        from crawler.address_match import street_view as sv

        known = {"ok": True, "adresse_probable": "1 Rue C", "candidats": CANDS}
        with mock.patch.object(sv, "enabled", lambda: True), mock.patch.object(sv, "decide", side_effect=AssertionError):
            self.assertFalse(sv.refine_resolution(known, "https://annonce.test/photo.jpg"))
        open_res = {"ok": True, "adresse_probable": None, "candidats": CANDS}
        with mock.patch.object(sv, "enabled", lambda: False), mock.patch.object(sv, "decide", side_effect=AssertionError):
            self.assertFalse(sv.refine_resolution(open_res, "https://annonce.test/photo.jpg"))
            self.assertFalse(sv.refine_resolution(open_res, None))

    def test_panorama_is_cropped_towards_the_address(self):
        from PIL import Image

        from crawler.address_match import street_view as sv

        pic = sv.StreetPicture("u", 48.80, 2.18, 0, 360, "")
        out = Image.open(io.BytesIO(sv.facade_view(_jpeg((2048, 1024)), pic, 48.80, 2.19)))
        self.assertLess(out.size[0], 1100)   # un secteur, pas la bande entière
        self.assertAlmostEqual(sv._bearing(48.80, 2.18, 48.80, 2.19), 90, delta=1)


if __name__ == "__main__":
    unittest.main()
