"""Mode prudent : portails protégés espacés quand il n'y a pas de proxy résidentiel."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

os.environ["VELIORA_DB_PATH"] = tempfile.mktemp(suffix=".db")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("SUPABASE_DB_URL", None)
os.environ.pop("CRAWL_PROXIES", None)
os.environ.pop("CRAWL_PROXY", None)
os.environ.pop("CRAWL_PRUDENT_MODE", None)

from crawler import prudent  # noqa: E402

OPEN = {"id": "paruvendu", "name": "ParuVendu"}
LBC = {"id": "leboncoin", "name": "Leboncoin"}
PAP = {"id": "pap", "name": "PAP"}
T0 = 1_800_000_000


def _protected(src):
    return src["id"] in ("leboncoin", "pap")


@mock.patch("crawler.storage.is_protected_portal_source", side_effect=_protected)
class PrudentModeTests(unittest.TestCase):
    def test_open_portals_first_protected_last(self, _m):
        kept, deferred = prudent.plan_sources([LBC, OPEN, PAP], "ag-order", now=T0)
        self.assertEqual([s["id"] for s in kept], ["paruvendu", "leboncoin", "pap"])
        self.assertEqual(deferred, [])

    def test_protected_portal_waits_after_a_visit(self, _m):
        prudent.record_result(LBC, "ag-wait", 12, now=T0)
        kept, deferred = prudent.plan_sources([LBC, OPEN], "ag-wait", now=T0 + 60)
        self.assertEqual([s["id"] for s in kept], ["paruvendu"])
        self.assertEqual(deferred, ["Leboncoin"])
        kept, deferred = prudent.plan_sources([LBC, OPEN], "ag-wait", now=T0 + prudent.BASE_COOLDOWN_SEC + 1)
        self.assertEqual([s["id"] for s in kept], ["paruvendu", "leboncoin"])

    def test_failures_double_the_wait_and_success_resets_it(self, _m):
        prudent.record_result(PAP, "ag-back", 0, now=T0)
        t1 = T0 + prudent.cooldown_after(1)
        self.assertEqual(prudent.plan_sources([PAP], "ag-back", now=t1 - 10)[1], ["PAP"])
        self.assertEqual(prudent.plan_sources([PAP], "ag-back", now=t1 + 10)[1], [])
        prudent.record_result(PAP, "ag-back", 0, now=t1 + 10)
        self.assertEqual(prudent._state("ag-back")["pap"][1], 2)
        prudent.record_result(PAP, "ag-back", 5, now=t1 + 20)
        self.assertEqual(prudent._state("ag-back")["pap"][1], 0)

    def test_wait_is_capped(self, _m):
        self.assertEqual(prudent.cooldown_after(1), prudent.BASE_COOLDOWN_SEC * 2)
        self.assertEqual(prudent.cooldown_after(50), prudent.MAX_COOLDOWN_SEC)

    def test_open_portals_are_never_delayed(self, _m):
        prudent.record_result(OPEN, "ag-open", 0, now=T0)
        self.assertEqual(prudent.plan_sources([OPEN], "ag-open", now=T0 + 1), ([OPEN], []))

    def test_open_portal_that_blocks_is_paused_then_resumes(self, _m):
        prudent.record_result(OPEN, "ag-blk", 3, blocked=True, now=T0)
        self.assertEqual(prudent.plan_sources([OPEN], "ag-blk", now=T0 + 60), ([], ["ParuVendu"]))
        later = T0 + prudent.cooldown_after(1) + 1
        self.assertEqual(prudent.plan_sources([OPEN], "ag-blk", now=later), ([OPEN], []))
        prudent.record_result(OPEN, "ag-blk", 4, now=later)
        self.assertNotIn("paruvendu", prudent._state("ag-blk"))

    def test_source_is_left_after_repeated_blocks(self, _m):
        prudent.reset_blocks()
        self.assertFalse(prudent.should_stop_source())
        for _ in range(prudent.STOP_AFTER_BLOCKS):
            prudent.note_block("https://exemple.test/page")
        self.assertTrue(prudent.should_stop_source())
        prudent.reset_blocks()
        self.assertFalse(prudent.should_stop_source())

    def test_mode_is_off_with_residential_proxies(self, _m):
        prudent.record_result(LBC, "ag-proxy", 0, now=T0)
        with mock.patch("crawler.config.CRAWL_PROXIES", ["http://u:p@proxy:1"]):
            self.assertFalse(prudent.prudent_mode())
            self.assertEqual(prudent.plan_sources([LBC, OPEN], "ag-proxy", now=T0 + 1), ([LBC, OPEN], []))


if __name__ == "__main__":
    unittest.main()
