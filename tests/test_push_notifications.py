"""Notifications push : clés VAPID, abonnements, envoi et nettoyage."""

from __future__ import annotations

import base64
import os
import tempfile
import unittest
from unittest import mock

os.environ["VELIORA_DB_PATH"] = tempfile.mktemp(suffix=".db")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("SUPABASE_DB_URL", None)
os.environ.pop("VAPID_PUBLIC_KEY", None)
os.environ.pop("VAPID_PRIVATE_KEY", None)

from crm.notifications import push  # noqa: E402


def _client_subscription(endpoint: str = "https://push.example.test/send/abc") -> dict:
    """Abonnement réaliste : vraie clé P-256 côté navigateur."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return {"endpoint": endpoint, "keys": {"p256dh": b64(raw), "auth": b64(os.urandom(16))}}


class _Resp:
    def __init__(self, status_code: int):
        self.status_code = status_code
        self.text = ""
        self.reason = ""
        self.headers = {}


@unittest.skipUnless(push.push_available(), "pywebpush non installé")
class PushTests(unittest.TestCase):
    def test_vapid_keys_are_generated_once_and_persisted(self):
        pub, priv = push.vapid_keys()
        raw_pub = base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4))
        self.assertEqual(len(raw_pub), 65)
        self.assertEqual(raw_pub[0], 4)
        push._keys_cache = None  # simule un redémarrage du processus
        self.assertEqual(push.vapid_keys(), (pub, priv))

    def test_invalid_subscription_is_rejected(self):
        with self.assertRaises(ValueError):
            push.save_subscription("ag-x", "u1", {"endpoint": "http://insecure", "keys": {}})

    def test_subscribe_is_idempotent_and_scoped_to_agency(self):
        sub = _client_subscription("https://push.example.test/send/idem")
        push.save_subscription("ag-1", "u1", sub)
        push.save_subscription("ag-1", "u1", sub)
        self.assertEqual(push.count_subscriptions("ag-1"), 1)
        self.assertEqual(push.count_subscriptions("ag-autre"), 0)
        push.delete_subscription(sub["endpoint"], "ag-autre")
        self.assertEqual(push.count_subscriptions("ag-1"), 1)
        push.delete_subscription(sub["endpoint"], "ag-1")
        self.assertEqual(push.count_subscriptions("ag-1"), 0)

    def test_send_push_encrypts_and_posts_to_endpoint(self):
        sub = _client_subscription("https://push.example.test/send/ok")
        push.save_subscription("ag-send", "u1", sub)
        with mock.patch("pywebpush.requests.post", return_value=_Resp(201)) as post:
            sent = push.send_push("ag-send", "Titre", "Corps", url="/crm?view=leads")
        self.assertEqual(sent, 1)
        args, kwargs = post.call_args
        self.assertEqual(args[0], sub["endpoint"])
        self.assertIn("vapid", kwargs["headers"]["authorization"].lower())
        self.assertTrue(kwargs["data"])  # charge utile chiffrée
        self.assertNotIn(b"Titre", kwargs["data"])

    def test_expired_subscription_is_removed(self):
        sub = _client_subscription("https://push.example.test/send/gone")
        push.save_subscription("ag-gone", "u1", sub)
        with mock.patch("pywebpush.requests.post", return_value=_Resp(410)):
            self.assertEqual(push.send_push("ag-gone", "T", "B"), 0)
        self.assertEqual(push.count_subscriptions("ag-gone"), 0)

    def test_send_push_never_raises(self):
        sub = _client_subscription("https://push.example.test/send/boom")
        push.save_subscription("ag-boom", "u1", sub)
        with mock.patch("pywebpush.requests.post", side_effect=RuntimeError("réseau")):
            self.assertEqual(push.send_push("ag-boom", "T", "B"), 0)
        self.assertEqual(push.count_subscriptions("ag-boom"), 1)

    def test_no_subscription_means_nothing_sent(self):
        self.assertEqual(push.send_push("ag-vide", "T", "B"), 0)
        self.assertEqual(push.send_push("", "T", "B"), 0)

    def test_crawl_end_notifies_the_job_agency(self):
        with mock.patch("crawler.storage.get_crawl_job", return_value={"agency_id": "ag-crawl"}), \
             mock.patch.object(push, "send_push", return_value=1) as sp:
            self.assertEqual(push.notify_crawl_done("job1", "completed", "12 annonces"), 1)
        self.assertEqual(sp.call_args.args[0], "ag-crawl")
        self.assertIn("terminée", sp.call_args.args[1])
        with mock.patch("crawler.storage.get_crawl_job", return_value=None):
            self.assertEqual(push.notify_crawl_done("inconnu", "failed", ""), 0)


if __name__ == "__main__":
    unittest.main()
