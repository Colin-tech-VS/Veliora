"""Loyer estimé, rendement locatif et tension locative d'une commune.

Deux sources publiques, par commune :

- « Carte des loyers » 2025 (ministère chargé du logement, estimations ANIL,
  Licence Ouverte 2.0) : loyer d'annonce médian au m², charges comprises, pour
  un appartement (1-2 pièces, 3 pièces et plus, toutes tailles) ou une maison ;
- recensement INSEE (« dossier complet » de la commune) : part de logements
  vacants et part de locataires, comparées à la moyenne française.

La lecture d'une fiche ne fait jamais d'appel réseau : ``rental_facts`` répond
depuis la mémoire ou la base, et lance au besoin une récupération en arrière-plan
(la valeur apparaît à la lecture suivante). Rien n'est inventé : sans indicateur
publié pour la commune, la fiche n'affiche ni loyer ni rendement.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone

import requests

logger = logging.getLogger(__name__)

TABULAR_API = "https://tabular-api.data.gouv.fr/api/resources/{rid}/data/"
SOURCE_RENT = "Carte des loyers 2025 (ministère du Logement, ANIL)"
SOURCE_RENT_URL = (
    "https://www.data.gouv.fr/datasets/"
    "carte-des-loyers-indicateurs-de-loyers-dannonce-par-commune-en-2025"
)
SOURCE_TENSION = "INSEE, recensement de la population"
INSEE_URL = "https://www.insee.fr/fr/statistiques/2011101?geo={geo}"

# Ressources de la Carte des loyers : une par segment.
RENT_RESOURCES = {
    "appartement_1_2": "14a1fe11-b2d1-49b3-9f6b-83d12df9482c",
    "appartement_3_plus": "5e3b28a4-cf56-43a3-ae79-43cceeb27f8c",
    "appartement": "55b34088-0964-415f-9df7-d87dd98a09be",
    "maison": "129f764d-b613-44e4-952c-5ff50a8c9b73",
}

REFRESH_DAYS = 30          # les deux sources sont annuelles
RETRY_FAILED_SEC = 6 * 3600
HTTP_TIMEOUT = 20
_UA = "Mozilla/5.0 (compatible; veliora-sync)"

_LOCK = threading.Lock()
_MEM: dict[str, dict | None] = {}
_PENDING: dict[str, float] = {}
_WORKERS = threading.Semaphore(2)
_FRANCE: dict | None = None


def enabled() -> bool:
    return (os.environ.get("RENTAL_STATS") or "on").strip().lower() not in ("off", "0", "false", "no")


def _key(city: str | None, postcode: str | None) -> str:
    c = re.sub(r"\s+", " ", (city or "").strip().lower())
    return f"{c}|{(postcode or '').strip()}"


# ─── Stockage ───────────────────────────────────────────────────────────────

def _ensure_schema(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS commune_rental_stats (
            city_key   TEXT PRIMARY KEY,
            insee_code TEXT,
            data       TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )


def _db_load(key: str) -> tuple[dict | None, float | None]:
    from crawler.storage import get_connection

    with get_connection() as conn:
        _ensure_schema(conn)
        row = conn.execute(
            "SELECT data, fetched_at FROM commune_rental_stats WHERE city_key = ?", (key,)
        ).fetchone()
    if not row:
        return None, None
    try:
        data = json.loads(row[0] if not isinstance(row, dict) else row["data"])
        stamp = row[1] if not isinstance(row, dict) else row["fetched_at"]
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds()
        return data, age
    except (ValueError, TypeError):
        return None, None


def _db_save(key: str, data: dict) -> None:
    from crawler.storage import get_connection

    with get_connection() as conn:
        _ensure_schema(conn)
        conn.execute(
            """INSERT INTO commune_rental_stats (city_key, insee_code, data, fetched_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(city_key) DO UPDATE SET
                   insee_code = excluded.insee_code,
                   data = excluded.data,
                   fetched_at = excluded.fetched_at""",
            (key, data.get("insee"), json.dumps(data, ensure_ascii=False),
             datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()


# ─── Récupération ───────────────────────────────────────────────────────────

def _num(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and n > 0 else None


def fetch_rents(insee: str) -> dict:
    """Loyers au m² publiés pour la commune : ``{segment: {m2, low, high, obs}}``."""
    out: dict[str, dict] = {}
    for segment, rid in RENT_RESOURCES.items():
        rows = None
        for attempt in range(2):  # la source coupe parfois une connexion : un second essai
            try:
                r = requests.get(
                    TABULAR_API.format(rid=rid),
                    params={"INSEE_C__exact": insee},
                    timeout=HTTP_TIMEOUT,
                    headers={"User-Agent": _UA},
                )
                r.raise_for_status()
                rows = r.json().get("data") or []
                break
            except (requests.RequestException, ValueError) as exc:
                logger.warning("Carte des loyers %s/%s : %s", insee, segment, exc)
                time.sleep(1.5)
        if rows is None:
            continue
        row = rows[0] if rows else None
        m2 = _num(row.get("loypredm2")) if row else None
        if not m2:
            continue
        out[segment] = {
            "m2": round(m2, 2),
            "low": round(_num(row.get("lwr.IPm2")) or m2, 2),
            "high": round(_num(row.get("upr.IPm2")) or m2, 2),
            "obs": int(_num(row.get("nbobs_com")) or 0),
        }
    return out


def _text(html: str) -> str:
    s = re.sub(r"<[^>]+>", " ", html)
    for a, b in (("&nbsp;", " "), ("&#160;", " "), ("\u00a0", " "), ("\u202f", " "),
                 ("&minus;", "-"), ("&eacute;", "é"), ("&egrave;", "è"), ("&amp;", "&")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def _pct(cell: str | None) -> float | None:
    if cell is None:
        return None
    try:
        return float(cell.replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def _table(html: str, prefix: str) -> list[list[str]] | None:
    for t in re.findall(r"<table[\s\S]*?</table>", html):
        cap = re.search(r"<caption[\s\S]*?</caption>", t)
        if not cap or not _text(cap.group(0)).startswith(prefix):
            continue
        return [
            [_text(c) for c in re.findall(r"<t[hd][\s\S]*?</t[hd]>", tr)]
            for tr in re.findall(r"<tr[\s\S]*?</tr>", t)
        ]
    return None


def parse_insee_housing(html: str) -> dict | None:
    """Part de logements vacants (tableau LOG T2) et de locataires (LOG T10)."""
    t2 = _table(html, "LOG T2 ")
    if not t2 or not t2[0]:
        return None
    years = t2[0][1:]
    vacant = next((row for row in t2 if row and row[0].startswith("Logements vacants")), None)
    if not vacant:
        return None
    last = None
    for i, year in enumerate(years):
        pct = _pct(vacant[i + 1]) if i + 1 < len(vacant) else None
        if pct is not None and year.strip().isdigit():
            last = (int(year), pct)
    if not last:
        return None
    renters = None
    t10 = _table(html, "LOG T10 ")
    row = next((r for r in (t10 or []) if r and r[0] == "Locataire"), None)
    if row and len(row) >= 4:
        renters = _pct(row[-3])
    return {"year": last[0], "vacancy_pct": last[1], "renters_pct": renters}


def _insee_page(geo: str) -> str | None:
    for attempt in range(3):
        if attempt:
            time.sleep(2.5 * attempt)
        try:
            r = requests.get(
                INSEE_URL.format(geo=geo),
                timeout=HTTP_TIMEOUT + 10,
                headers={"User-Agent": _UA, "Accept": "text/html"},
            )
            if r.ok:
                return r.text
            if r.status_code < 500:
                return None
        except requests.RequestException as exc:
            logger.warning("INSEE %s : %s", geo, exc)
    return None


def fetch_tension(insee: str) -> dict | None:
    global _FRANCE
    page = _insee_page(f"COM-{insee}")
    commune = parse_insee_housing(page) if page else None
    if not commune:
        return None
    if _FRANCE is None:
        fr_page = _insee_page("METRO-1")  # France métropolitaine (la page « France entière » est vide)
        _FRANCE = (parse_insee_housing(fr_page) if fr_page else None) or {}
    france = _FRANCE.get("vacancy_pct")
    commune["france_vacancy_pct"] = france
    commune["label"] = tension_label(commune["vacancy_pct"], france)
    commune["url"] = INSEE_URL.format(geo=f"COM-{insee}")
    return commune


def tension_label(vacancy: float, france: float | None) -> str:
    """Constat factuel sur la vacance, sans conclure à la place de l'agent.

    Peu de logements vides = les biens trouvent vite preneur. La mesure couvre
    toute la commune, tous logements confondus : elle reste un repère.
    """
    if france is None:
        return "part de logements vacants"
    gap = vacancy - france
    if gap <= -1.0:
        return "moins de logements vacants que la moyenne"
    if gap >= 1.0:
        return "plus de logements vacants que la moyenne"
    return "vacance proche de la moyenne"


def fetch_commune_stats(city: str | None, postcode: str | None) -> dict | None:
    """Appels réseau : à lancer hors du fil d'une requête web."""
    from crm.dvf import resolve_commune_code

    commune = resolve_commune_code(city or "", postcode or None)
    insee = (commune or {}).get("code")
    if not insee:
        return None
    return {
        "insee": insee,
        "commune": commune.get("nom") or city,
        "rents": fetch_rents(insee),
        "tension": fetch_tension(insee),
    }


def _refresh(key: str, city: str | None, postcode: str | None) -> None:
    try:
        with _WORKERS:  # deux communes à la fois au plus : on reste poli avec les sources
            data = fetch_commune_stats(city, postcode)
        if data and (data["rents"] or data["tension"]):
            _db_save(key, data)
            with _LOCK:
                _MEM[key] = data
    except Exception:  # noqa: BLE001 — une source en panne ne doit rien casser
        logger.exception("Statistiques locatives indisponibles pour %s", key)


def _schedule(key: str, city: str | None, postcode: str | None) -> None:
    now = time.time()
    with _LOCK:
        if now - _PENDING.get(key, 0) < RETRY_FAILED_SEC:
            return
        _PENDING[key] = now
    threading.Thread(
        target=_refresh, args=(key, city, postcode), name="rental-stats", daemon=True
    ).start()


def commune_stats(city: str | None, postcode: str | None) -> dict | None:
    """Statistiques connues pour la commune — sans jamais attendre le réseau."""
    if not (city or postcode):
        return None
    key = _key(city, postcode)
    with _LOCK:
        known = key in _MEM
        cached = _MEM.get(key)
    if known:
        if cached is None and enabled():
            _schedule(key, city, postcode)  # nouvel essai, espacé par RETRY_FAILED_SEC
        return cached
    try:
        data, age = _db_load(key)
    except Exception:  # noqa: BLE001
        logger.exception("Lecture commune_rental_stats")
        return None
    with _LOCK:
        _MEM[key] = data
    if enabled() and (data is None or (age or 0) > REFRESH_DAYS * 86400):
        _schedule(key, city, postcode)
    return data


# ─── Calcul pour une annonce ────────────────────────────────────────────────

def _segment(property_type: str | None, rooms: int | None) -> list[str]:
    kind = (property_type or "").strip().lower()
    if kind.startswith(("maison", "villa", "pavillon")):
        return ["maison"]
    if kind and not kind.startswith(("appartement", "studio", "duplex", "loft")):
        return []  # terrain, parking, local… : pas de loyer d'habitation
    if rooms and rooms <= 2:
        return ["appartement_1_2", "appartement"]
    if rooms and rooms >= 3:
        return ["appartement_3_plus", "appartement"]
    return ["appartement"]


def _round_rent(value: float) -> int:
    return int(round(value / 10.0) * 10)


_ROOMS_RE = re.compile(r"\b(?:[tf]\s?(\d)\b|(\d{1,2})\s*pi[eè]ces?)", re.IGNORECASE)


def _rooms(lead: dict) -> int | None:
    try:
        if lead.get("rooms"):
            return int(lead["rooms"])
    except (TypeError, ValueError):
        pass
    if re.search(r"\bstudio\b", str(lead.get("listing_title") or lead.get("title") or ""), re.I):
        return 1
    m = _ROOMS_RE.search(str(lead.get("listing_title") or lead.get("title") or ""))
    return int(m.group(1) or m.group(2)) if m else None


def rental_facts(lead: dict, *, rooms: int | None = None) -> dict | None:
    """Loyer estimé et rendement brut d'un bien à vendre, tension de sa commune."""
    rooms = rooms or _rooms(lead)
    stats = commune_stats(lead.get("city"), lead.get("postcode"))
    if not stats:
        return None
    out: dict = {}
    tension = stats.get("tension")
    if tension:
        out["tension"] = {
            "label": tension.get("label"),
            "vacancy_pct": tension.get("vacancy_pct"),
            "france_vacancy_pct": tension.get("france_vacancy_pct"),
            "renters_pct": tension.get("renters_pct"),
            "year": tension.get("year"),
            "source": SOURCE_TENSION,
            "url": tension.get("url"),
        }
    try:
        surface = float(lead.get("surface") or 0)
        price = float(lead.get("price") or 0)
    except (TypeError, ValueError):
        surface = price = 0.0
    rental = (lead.get("transaction_type") or "vente") == "location"
    rents = stats.get("rents") or {}
    ref = next((rents[s] for s in _segment(lead.get("property_type"), rooms) if s in rents), None)
    if ref and surface > 0:
        rent = ref["m2"] * surface
        out["rent_m2"] = ref["m2"]
        out["rent_source"] = SOURCE_RENT
        out["rent_source_url"] = SOURCE_RENT_URL
        if rental:
            # Annonce de location : on situe seulement le loyer demandé.
            if price > 0:
                out["asked_vs_median_pct"] = round((price / surface - ref["m2"]) / ref["m2"] * 100, 1)
        else:
            out["rent_estimate"] = _round_rent(rent)
            out["rent_low"] = _round_rent(ref["low"] * surface)
            out["rent_high"] = _round_rent(ref["high"] * surface)
            if price > 0:
                out["gross_yield_pct"] = round(rent * 12 / price * 100, 1)
    return out or None
