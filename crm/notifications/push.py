"""Notifications push (Web Push / VAPID) — arrivent même quand l'app est fermée.

Les clés VAPID viennent de ``VAPID_PUBLIC_KEY`` / ``VAPID_PRIVATE_KEY`` si elles
sont définies ; sinon elles sont générées une fois et conservées en base
(table ``app_kv``), ce qui évite toute configuration manuelle.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import threading
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

_keys_lock = threading.Lock()
_keys_cache: tuple[str, str] | None = None
_tables_ready = False


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def ensure_push_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS push_subscriptions (
            endpoint    TEXT PRIMARY KEY,
            agency_id   TEXT NOT NULL,
            user_id     TEXT,
            p256dh      TEXT NOT NULL,
            auth        TEXT NOT NULL,
            user_agent  TEXT,
            created_at  TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_kv (
            key    TEXT PRIMARY KEY,
            value  TEXT NOT NULL
        )
        """
    )


def _conn():
    """Connexion avec tables garanties (création une seule fois par processus)."""
    from crawler.storage import get_connection

    return get_connection()


def _ensure(conn) -> None:
    global _tables_ready
    if not _tables_ready:
        ensure_push_tables(conn)
        conn.commit()
        _tables_ready = True


def push_available() -> bool:
    try:
        import pywebpush  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def _generate_keys() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    private = ec.generate_private_key(ec.SECP256R1())
    raw_private = private.private_numbers().private_value.to_bytes(32, "big")
    raw_public = private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return _b64u(raw_public), _b64u(raw_private)


def vapid_keys() -> tuple[str, str]:
    """(clé publique, clé privée) au format base64url."""
    global _keys_cache
    if _keys_cache:
        return _keys_cache
    with _keys_lock:
        if _keys_cache:
            return _keys_cache
        pub = (os.getenv("VAPID_PUBLIC_KEY") or "").strip()
        priv = (os.getenv("VAPID_PRIVATE_KEY") or "").strip()
        if pub and priv:
            _keys_cache = (pub, priv)
            return _keys_cache
        with _conn() as conn:
            _ensure(conn)
            rows = conn.execute(
                "SELECT key, value FROM app_kv WHERE key IN (?, ?)",
                ("vapid_public", "vapid_private"),
            ).fetchall()
            stored = {dict(r)["key"]: dict(r)["value"] for r in rows}
            if stored.get("vapid_public") and stored.get("vapid_private"):
                _keys_cache = (stored["vapid_public"], stored["vapid_private"])
                return _keys_cache
            pub, priv = _generate_keys()
            conn.execute("DELETE FROM app_kv WHERE key IN (?, ?)", ("vapid_public", "vapid_private"))
            conn.execute("INSERT INTO app_kv (key, value) VALUES (?, ?)", ("vapid_public", pub))
            conn.execute("INSERT INTO app_kv (key, value) VALUES (?, ?)", ("vapid_private", priv))
            conn.commit()
        _keys_cache = (pub, priv)
        logger.info("Clés VAPID générées et enregistrées en base")
        return _keys_cache


def _contact() -> str:
    mail = (os.getenv("SUPPORT_EMAIL") or os.getenv("SMTP_FROM") or "support@veliora.fr").strip()
    if "<" in mail and ">" in mail:
        mail = mail[mail.index("<") + 1 : mail.index(">")]
    return f"mailto:{mail}"


def save_subscription(agency_id: str, user_id: str | None, subscription: dict, user_agent: str = "") -> None:
    endpoint = (subscription or {}).get("endpoint") or ""
    keys = (subscription or {}).get("keys") or {}
    p256dh, auth = keys.get("p256dh") or "", keys.get("auth") or ""
    if not endpoint.startswith("https://") or not p256dh or not auth:
        raise ValueError("Abonnement push invalide")
    with _conn() as conn:
        _ensure(conn)
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
        conn.execute(
            """INSERT INTO push_subscriptions
               (endpoint, agency_id, user_id, p256dh, auth, user_agent, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (endpoint, agency_id, user_id or "", p256dh, auth, (user_agent or "")[:300], _now()),
        )
        conn.commit()


def delete_subscription(endpoint: str, agency_id: str | None = None) -> None:
    if not endpoint:
        return
    with _conn() as conn:
        _ensure(conn)
        if agency_id:
            conn.execute(
                "DELETE FROM push_subscriptions WHERE endpoint = ? AND agency_id = ?",
                (endpoint, agency_id),
            )
        else:
            conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
        conn.commit()


def list_subscriptions(agency_id: str) -> list[dict]:
    with _conn() as conn:
        _ensure(conn)
        rows = conn.execute(
            "SELECT endpoint, p256dh, auth, user_id FROM push_subscriptions WHERE agency_id = ?",
            (agency_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def count_subscriptions(agency_id: str) -> int:
    return len(list_subscriptions(agency_id))


def send_push(
    agency_id: str,
    title: str,
    body: str,
    *,
    url: str = "/crm",
    tag: str = "veliora",
) -> int:
    """Envoie une notification à tous les appareils abonnés de l'agence.

    Renvoie le nombre d'appareils servis. Les abonnements expirés (404/410)
    sont supprimés. Ne lève jamais : une notification ne doit pas casser l'appelant.
    """
    try:
        if not agency_id or not push_available():
            return 0
        subs = list_subscriptions(agency_id)
        if not subs:
            return 0
        from pywebpush import WebPushException, webpush

        _pub, priv = vapid_keys()
        payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag})
        sent = 0
        for sub in subs:
            try:
                webpush(
                    subscription_info={
                        "endpoint": sub["endpoint"],
                        "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
                    },
                    data=payload,
                    vapid_private_key=priv,
                    vapid_claims={"sub": _contact()},
                    ttl=3600,
                    timeout=10,
                )
                sent += 1
            except WebPushException as exc:
                code = getattr(getattr(exc, "response", None), "status_code", None)
                if code in (404, 410):
                    delete_subscription(sub["endpoint"])
                else:
                    logger.warning("Push refusé (%s) : %s", code, str(exc)[:200])
            except Exception as exc:  # noqa: BLE001
                logger.warning("Push en échec : %s", str(exc)[:200])
        return sent
    except Exception:  # noqa: BLE001
        logger.exception("send_push")
        return 0


def notify_crawl_done(job_id: str, status: str, message: str) -> int:
    """Notification de fin de veille (lancée manuellement ou automatique)."""
    try:
        from crawler.storage import get_crawl_job

        job = get_crawl_job(job_id) or {}
        agency_id = job.get("agency_id")
        if not agency_id:
            return 0
        ok = status == "completed"
        title = "Veliora — veille terminée" if ok else "Veliora — veille interrompue"
        return send_push(agency_id, title, (message or "Veille portails")[:180], url="/crm", tag="veliora-crawl")
    except Exception:  # noqa: BLE001
        logger.exception("notify_crawl_done")
        return 0
