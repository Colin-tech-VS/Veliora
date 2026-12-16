"""Mode prudent : veille sans proxies résidentiels, sans se faire bannir.

Sans ``CRAWL_PROXIES``, la veille sort par l'adresse du serveur (jamais par celle
des utilisateurs du CRM). Pour ne pas la griller sur les gros portails protégés
(Leboncoin, PAP, SeLoger…) :

* les portails ouverts passent d'abord, les portails protégés en dernier ;
* un portail protégé n'est tenté qu'une fois par fenêtre (6 h par défaut) ;
* après un passage sans résultat, la fenêtre double (jusqu'à 48 h) ; elle revient
  à la normale dès qu'il répond de nouveau.

Désactivable avec ``CRAWL_PRUDENT_MODE=false`` (inutile dès que des proxies
résidentiels sont configurés : le mode se coupe alors tout seul).
"""

from __future__ import annotations

import logging
import os
import time

logger = logging.getLogger(__name__)

BASE_COOLDOWN_SEC = max(600, int(os.getenv("CRAWL_PRUDENT_COOLDOWN_SEC", str(6 * 3600)) or 6 * 3600))
MAX_COOLDOWN_SEC = max(BASE_COOLDOWN_SEC, int(os.getenv("CRAWL_PRUDENT_MAX_COOLDOWN_SEC", str(48 * 3600)) or 48 * 3600))

_table_ready = False

# Blocages vus sur le portail en cours (remis à zéro à chaque portail).
_blocks = 0
STOP_AFTER_BLOCKS = max(1, int(os.getenv("CRAWL_PRUDENT_STOP_AFTER_BLOCKS", "2") or 2))


# Fiches détaillées ouvertes par portail et par passage (les autres annonces sont
# enregistrées depuis la page de résultats, sans requête supplémentaire).
DETAILS_PER_SOURCE = max(0, int(os.getenv("CRAWL_PRUDENT_DETAILS_PER_SOURCE", "6") or 6))
_details = 0


def reset_blocks() -> None:
    global _blocks, _details
    _blocks = 0
    _details = 0


def take_detail_slot() -> bool:
    """True s'il reste une fiche détaillée à ouvrir sur ce portail pour ce passage."""
    global _details
    if not prudent_mode():
        return True
    if _details >= DETAILS_PER_SOURCE:
        return False
    _details += 1
    return True


def note_block(url: str = "") -> None:
    """Appelé par le chargeur de pages quand un site répond par une page de blocage."""
    global _blocks
    _blocks += 1
    logger.warning("Blocage détecté (%s) — %s", _blocks, (url or "")[:120])


def note_source_down(host: str = "") -> None:
    """Le site du portail en cours ne répond plus : on le quitte tout de suite."""
    global _blocks
    _blocks = max(_blocks, STOP_AFTER_BLOCKS)
    logger.warning("Portail injoignable — abandon pour ce passage : %s", host)


def blocks_seen() -> int:
    return _blocks


def should_stop_source() -> bool:
    """En mode prudent, on quitte un portail dès qu'il commence à bloquer : insister
    est ce qui transforme un avertissement en bannissement."""
    return prudent_mode() and _blocks >= STOP_AFTER_BLOCKS


def prudent_mode() -> bool:
    from crawler.config import CRAWL_PROXIES

    if (os.getenv("CRAWL_PRUDENT_MODE") or "true").strip().lower() in ("0", "false", "no"):
        return False
    return not CRAWL_PROXIES


def cooldown_after(fails: int) -> int:
    """Durée d'attente avant le prochain essai, selon le nombre d'échecs consécutifs."""
    return int(min(MAX_COOLDOWN_SEC, BASE_COOLDOWN_SEC * (2 ** max(0, min(int(fails), 10)))))


def _conn():
    from crawler.storage import get_connection

    return get_connection()


def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS crawl_cooldowns (
            agency_id   TEXT NOT NULL,
            source_id   TEXT NOT NULL,
            next_try_at BIGINT NOT NULL,
            fails       INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (agency_id, source_id)
        )
        """
    )
    conn.commit()
    _table_ready = True


def _state(agency_id: str) -> dict[str, tuple[int, int]]:
    with _conn() as conn:
        _ensure(conn)
        rows = conn.execute(
            "SELECT source_id, next_try_at, fails FROM crawl_cooldowns WHERE agency_id = ?",
            (agency_id,),
        ).fetchall()
    out: dict[str, tuple[int, int]] = {}
    for r in rows:
        d = dict(r)
        out[d["source_id"]] = (int(d["next_try_at"] or 0), int(d["fails"] or 0))
    return out


def plan_sources(sources: list[dict], agency_id: str | None, *, now: float | None = None) -> tuple[list[dict], list[str]]:
    """(portails à crawler dans l'ordre, noms des portails protégés reportés)."""
    if not agency_id or not prudent_mode():
        return sources, []
    try:
        from crawler.storage import is_protected_portal_source

        now_i = int(now if now is not None else time.time())
        state = _state(agency_id)
        open_sources, due, deferred = [], [], []
        for src in sources:
            next_try, _fails = state.get(src.get("id") or "", (0, 0))
            if next_try > now_i:
                deferred.append(src)
            elif is_protected_portal_source(src):
                due.append(src)
            else:
                open_sources.append(src)
        return open_sources + due, [s.get("name") or s.get("id") or "?" for s in deferred]
    except Exception:  # noqa: BLE001 — en cas de doute, on ne bloque pas la veille
        logger.exception("Mode prudent — planification ignorée")
        return sources, []


def record_result(
    src: dict,
    agency_id: str | None,
    leads_found: int,
    *,
    blocked: bool = False,
    now: float | None = None,
) -> None:
    """Programme le prochain essai d'un portail.

    Portail protégé : toujours une fenêtre d'attente (doublée s'il n'a rien donné).
    Portail ouvert : aucune attente, sauf s'il vient de nous bloquer.
    """
    if not agency_id or not prudent_mode():
        return
    try:
        from crawler.storage import is_protected_portal_source

        source_id = src.get("id") or ""
        protected = is_protected_portal_source(src)
        now_i = int(now if now is not None else time.time())
        previous_fails = _state(agency_id).get(source_id, (0, 0))[1]
        if protected:
            fails = 0 if (leads_found > 0 and not blocked) else previous_fails + 1
            wait = BASE_COOLDOWN_SEC if fails == 0 else cooldown_after(fails)
        elif blocked:
            fails = previous_fails + 1
            wait = cooldown_after(fails)
        else:
            fails, wait = 0, 0
        with _conn() as conn:
            _ensure(conn)
            conn.execute(
                "DELETE FROM crawl_cooldowns WHERE agency_id = ? AND source_id = ?",
                (agency_id, source_id),
            )
            if wait:
                conn.execute(
                    "INSERT INTO crawl_cooldowns (agency_id, source_id, next_try_at, fails) VALUES (?, ?, ?, ?)",
                    (agency_id, source_id, now_i + wait, fails),
                )
            conn.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Mode prudent — résultat non enregistré")
