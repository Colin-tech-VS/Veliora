"""Vue en direct de la veille : âge de la vue, adresse affichée, pas de clignotement."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


class LivePageLabelTests(unittest.TestCase):
    def test_label_keeps_site_and_path_only(self):
        from crawler.browser import live_page_label

        self.assertEqual(
            live_page_label("https://www.paruvendu.fr/immobilier/vente/chaville-92370/?p=2&x=secret"),
            "paruvendu.fr/immobilier/vente/chaville-92370/",
        )

    def test_label_is_ascii_and_ignores_non_web(self):
        from crawler.browser import live_page_label

        label = live_page_label("https://exemple.fr/château/é")
        label.encode("ascii")
        self.assertTrue(label.startswith("exemple.fr/"))
        self.assertEqual(live_page_label("about:blank"), "")
        self.assertEqual(live_page_label("https://user:pass@exemple.fr/a"), "exemple.fr/a")


class LiveFrameEndpointTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.frame = Path(self.dir.name) / "crawl_live.jpg"
        self.url = self.frame.with_suffix(".url")
        self.patches = [
            mock.patch("crawler.browser.LIVE_FRAME_PATH", self.frame),
            mock.patch("crawler.browser.LIVE_URL_PATH", self.url),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def _call(self, query=""):
        from app import api_crawler_live_frame, app

        with app.test_request_context("/api/crawler/live-frame" + query):
            return app.make_response(api_crawler_live_frame())

    def test_no_frame(self):
        r = self._call()
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.headers["X-Live-State"], "none")

    def test_new_then_same(self):
        self.frame.write_bytes(b"\xff\xd8\xff\xd9")
        self.url.write_text("paruvendu.fr/immobilier/", encoding="ascii")
        r = self._call()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["X-Live-State"], "new")
        self.assertEqual(r.headers["X-Live-Url"], "paruvendu.fr/immobilier/")
        stamp = r.headers["X-Live-Stamp"]
        r.close()
        again = self._call("?since=" + stamp)
        self.assertEqual(again.status_code, 204)
        self.assertEqual(again.headers["X-Live-State"], "same")

    def test_frame_kept_during_pauses_then_dropped(self):
        self.frame.write_bytes(b"\xff\xd8\xff\xd9")
        old = time.time() - 60
        os.utime(self.frame, (old, old))
        r = self._call()
        self.assertEqual(r.status_code, 200)  # une pause d'une minute ne fait pas disparaître la vue
        self.assertGreaterEqual(int(r.headers["X-Live-Age"]), 59)
        r.close()
        old = time.time() - 600
        os.utime(self.frame, (old, old))
        self.assertEqual(self._call().headers["X-Live-State"], "none")


if __name__ == "__main__":
    unittest.main()
