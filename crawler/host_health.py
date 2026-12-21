"""
Coupe-circuit par site : un domaine qui ne répond plus (nom introuvable, délai
dépassé, serveur en erreur) est mis de côté quelques heures au lieu d'être
réessayé page après page — c'est ce qui faisait perdre des heures à la veille.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

FAILS_BEFORE_PAUSE = max(1, int(os.getenv("CRAWL_HOST_FAILS_BEFORE_PAUSE", "2") or 2))
PAUSE_SEC = max(60, int(os.getenv("CRAWL_HOST_PAUSE_SEC", str(6 * 3600)) or 6 * 3600))

_NETWORK_RE = re.compile(
    r"NAME_NOT_RESOLVED|CONNECTION_TIMED_OUT|CONNECTION_REFUSED|CONNECTION_RESET|"
    r"CONNECTION_CLOSED|ADDRESS_UNREACHABLE|ERR_TIMED_OUT|SSL_PROTOCOL_ERROR|"
    # Certificat du site invalide (nom, date, autorité) : on ne contourne jamais la
    # vérification TLS, on met simplement le site de côté au lieu de réessayer sans fin.
    r"ERR_CERT_[A-Z_]+|CERTIFICATE_VERIFY_FAILED|"
    r"Name or service not known|Temporary failure in name resolution|"
    r"timed out|timeout|HTTP 50[0234]|HTTP 52\d",
    re.I,
)

_lock = threading.Lock()
_fails: dict[str, int] = {}
_down_until: dict[str, float] = {}


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_network_failure(detail: str | None) -> bool:
    return bool(detail and _NETWORK_RE.search(detail))


def is_down(url: str, *, now: float | None = None) -> bool:
    host = _host(url)
    if not host:
        return False
    now = time.time() if now is None else now
    with _lock:
        until = _down_until.get(host)
        if until is None:
            return False
        if now >= until:
            _down_until.pop(host, None)
            _fails.pop(host, None)
            return False
        return True


def record(url: str, *, ok: bool, detail: str | None = None, now: float | None = None) -> None:
    host = _host(url)
    if not host:
        return
    now = time.time() if now is None else now
    with _lock:
        if ok:
            _fails.pop(host, None)
            return
        if not is_network_failure(detail):
            return
        n = _fails.get(host, 0) + 1
        _fails[host] = n
        if n < FAILS_BEFORE_PAUSE or host in _down_until:
            return
        _down_until[host] = now + PAUSE_SEC
    logger.warning(
        "Site injoignable, mis de côté %s h : %s (%s)", round(PAUSE_SEC / 3600, 1), host, (detail or "")[:80]
    )
    try:
        from crawler.prudent import note_source_down

        note_source_down(host)
    except Exception:  # noqa: BLE001
        pass


def reset() -> None:
    with _lock:
        _fails.clear()
        _down_until.clear()
