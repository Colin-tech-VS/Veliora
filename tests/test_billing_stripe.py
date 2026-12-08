"""Stripe : webhooks signés et retour Checkout avec le SDK récent.

Régression : depuis stripe-python 13+, ``StripeObject`` n'est plus un ``dict``
(``.get`` lève une exception) et ``current_period_end`` vit sur les items de
l'abonnement. Le service doit fonctionner avec ces objets comme avec des dicts.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ["VELIORA_DB_PATH"] = tempfile.mktemp(suffix=".db")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("SUPABASE_DB_URL", None)
os.environ["STRIPE_SECRET_KEY"] = "sk_test_dummy"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test_dummy"
os.environ["STRIPE_REQUIRE_PAYMENT"] = "true"

import stripe  # noqa: E402

PERIOD_END = 1_900_000_000


def _sub_object(agency_id: str, status: str = "active", sub_id: str = "sub_test_1"):
    return stripe.Subscription.construct_from(
        {
            "id": sub_id,
            "object": "subscription",
            "customer": "cus_test_1",
            "status": status,
            "metadata": {"agency_id": agency_id},
            "items": {"object": "list", "data": [{"id": "si_1", "current_period_end": PERIOD_END}]},
        },
        "sk_test_dummy",
    )


def _signed(payload: dict) -> tuple[bytes, str]:
    body = json.dumps(payload).encode()
    ts = int(time.time())
    sig = stripe.WebhookSignature._compute_signature(f"{ts}.{body.decode()}", "whsec_test_dummy")
    return body, f"t={ts},v1={sig}"


class StripeBillingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from crawler.storage import init_db

        init_db()

    def setUp(self):
        from crm.auth.service import register_agency

        res = register_agency(
            agency_name=f"Agence Test {time.time_ns()}",
            admin_email=f"admin{time.time_ns()}@example.com",
            password="MotDePasse!2026",
            city="Lyon",
        )
        self.agency_id = res["user"]["agency_id"]
        self.sub_id = f"sub_{time.time_ns()}"
        patcher = mock.patch("crm.email.service.send_payment_confirmed_email", return_value=True)
        patcher2 = mock.patch("crm.email.service.send_welcome_email", return_value=True)
        self.mail_paid = patcher.start()
        self.mail_welcome = patcher2.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(patcher2.stop)

    def _billing(self):
        from crm.billing.storage import get_agency_billing, invalidate_agency_billing_cache

        invalidate_agency_billing_cache()
        return get_agency_billing(self.agency_id)

    def test_new_agency_requires_payment(self):
        from crm.billing.access import agency_has_active_subscription

        self.assertEqual(self._billing()["subscription_status"], "pending")
        self.assertFalse(agency_has_active_subscription(self.agency_id))

    def test_webhook_rejects_bad_signature(self):
        from crm.billing.stripe_service import handle_webhook

        with self.assertRaises(ValueError):
            handle_webhook(b"{}", "t=1,v1=bad")

    def test_checkout_completed_webhook_activates_agency(self):
        from crm.billing.access import agency_has_active_subscription
        from crm.billing.stripe_service import handle_webhook

        body, sig = _signed(
            {
                "id": "evt_1",
                "object": "event",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_test_1",
                        "object": "checkout.session",
                        "client_reference_id": self.agency_id,
                        "customer": "cus_test_1",
                        "subscription": self.sub_id,
                        "metadata": {"agency_id": self.agency_id},
                    }
                },
            }
        )
        with mock.patch("stripe.Subscription.retrieve", return_value=_sub_object(self.agency_id, sub_id=self.sub_id)):
            out = handle_webhook(body, sig)
            # Second passage (retour navigateur) : pas de second e-mail.
            handle_webhook(body, sig)
        self.assertEqual(out["type"], "checkout.session.completed")
        row = self._billing()
        self.assertEqual(row["subscription_status"], "active")
        self.assertEqual(row["stripe_customer_id"], "cus_test_1")
        self.assertEqual(row["stripe_subscription_id"], self.sub_id)
        self.assertTrue(str(row["subscription_current_period_end"]).startswith("2030-"))
        self.assertTrue(agency_has_active_subscription(self.agency_id))
        self.assertEqual(self.mail_welcome.call_count, 1)

    def test_verify_session_with_stripe_objects(self):
        from crm.billing.stripe_service import verify_checkout_session

        session = stripe.checkout.Session.construct_from(
            {
                "id": "cs_test_2",
                "object": "checkout.session",
                "client_reference_id": self.agency_id,
                "customer": "cus_test_1",
                "payment_status": "paid",
                "status": "complete",
                "metadata": {"agency_id": self.agency_id},
                "subscription": _sub_object(self.agency_id, sub_id=self.sub_id).to_dict(),
            },
            "sk_test_dummy",
        )
        with mock.patch("stripe.checkout.Session.retrieve", return_value=session):
            out = verify_checkout_session("cs_test_2", self.agency_id)
            with self.assertRaises(ValueError):
                verify_checkout_session("cs_test_2", "autre-agence")
        self.assertEqual(out["subscription_status"], "active")

    def test_payment_failed_and_cancel(self):
        from crm.billing.access import agency_has_active_subscription
        from crm.billing.stripe_service import handle_webhook, sync_subscription_from_stripe

        sync_subscription_from_stripe(_sub_object(self.agency_id, sub_id=self.sub_id))
        self.assertTrue(agency_has_active_subscription(self.agency_id))

        body, sig = _signed(
            {
                "id": "evt_2",
                "object": "event",
                "type": "invoice.payment_failed",
                "data": {
                    "object": {
                        "id": "in_1",
                        "object": "invoice",
                        "parent": {"subscription_details": {"subscription": self.sub_id}},
                    }
                },
            }
        )
        handle_webhook(body, sig)
        self.assertEqual(self._billing()["subscription_status"], "past_due")
        self.assertFalse(agency_has_active_subscription(self.agency_id))

        body, sig = _signed(
            {
                "id": "evt_3",
                "object": "event",
                "type": "customer.subscription.deleted",
                "data": {"object": _sub_object(self.agency_id, "canceled", self.sub_id).to_dict()},
            }
        )
        handle_webhook(body, sig)
        self.assertEqual(self._billing()["subscription_status"], "canceled")


if __name__ == "__main__":
    unittest.main()
