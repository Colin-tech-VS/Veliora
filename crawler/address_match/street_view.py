"""Départage d'adresses candidates par comparaison de façades.

Quand les données publiques désignent plusieurs adresses possibles pour une
annonce, on compare la photo extérieure de l'annonce avec une vue de rue de
chaque adresse candidate. Un modèle de vision dit laquelle correspond — ou
qu'aucune ne correspond.

Sources :
- **Panoramax** (IGN / OpenStreetMap France) : vues de rue sous licence ouverte.
- **Modèle de vision** du fournisseur d'IA configuré (OVHcloud AI Endpoints).

Garde-fous :
- on ne compare que des adresses déjà candidates (jamais toute la ville) ;
- le modèle est interrogé deux fois, candidates dans un ordre différent : la
  réponse n'est retenue que si elle est la même les deux fois ;
- le résultat reste une **rue estimée, à confirmer** : jamais présenté comme sûr ;
- au moindre doute (photo d'intérieur, pas de vue de rue, réponses divergentes),
  aucune adresse n'est retenue.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import requests

logger = logging.getLogger(__name__)

PANORAMAX_SEARCH = "https://api.panoramax.xyz/api/search"
VISION_MODEL = os.getenv("AI_VISION_MODEL", "Qwen2.5-VL-72B-Instruct").strip()
MAX_CANDIDATES = 4
MIN_CANDIDATES = 2
SEARCH_RADIUS_M = 35
MIN_CONFIDENCE = 75
#: Confiance attribuée à une adresse reconnue : sous 70, la fiche affiche
#: « Rue estimée, à confirmer » et non « Adresse exacte ».
MATCH_CONFIDENCE = 65
MAX_PER_DAY = int(os.getenv("STREET_VIEW_MAX_PER_DAY", "150"))
_TIMEOUT = 20
_LETTERS = "ABCD"

_lock = threading.Lock()
_day = ""
_used = 0


def enabled() -> bool:
    """Actif si une clé d'IA est configurée (désactivable : STREET_VIEW_MATCH=off)."""
    if os.getenv("STREET_VIEW_MATCH", "auto").strip().lower() in ("0", "off", "false", "no"):
        return False
    from crm.ai.config import AI_API_KEY, AI_PROVIDER

    return bool(AI_API_KEY) and AI_PROVIDER == "ovh"


def _take_budget() -> bool:
    """Plafond quotidien de comparaisons (chaque comparaison = 2 appels au modèle)."""
    global _day, _used
    today = time.strftime("%Y-%m-%d")
    with _lock:
        if today != _day:
            _day, _used = today, 0
        if _used >= MAX_PER_DAY:
            return False
        _used += 1
        return True


@dataclass
class StreetPicture:
    url: str
    latitude: float
    longitude: float
    azimuth: float | None
    field_of_view: float | None
    taken_on: str


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Cap (0 = nord, 90 = est) du point 1 vers le point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def street_pictures(lat: float, lon: float, *, limit: int = 6) -> list[StreetPicture]:
    """Vues de rue Panoramax autour d'un point, de la plus proche à la plus lointaine."""
    try:
        r = requests.get(
            PANORAMAX_SEARCH,
            params={
                "place_position": f"{lon},{lat}",
                "place_distance": f"3-{SEARCH_RADIUS_M}",
                "limit": limit,
            },
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        features = r.json().get("features") or []
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Panoramax : %s", str(exc)[:140])
        return []
    out: list[StreetPicture] = []
    for f in features:
        try:
            plon, plat = f["geometry"]["coordinates"][:2]
            href = (f.get("assets") or {}).get("sd", {}).get("href")
        except (KeyError, TypeError, ValueError):
            continue
        if not href or not str(href).startswith("https://"):
            continue
        props = f.get("properties") or {}
        fov = (props.get("pers:interior_orientation") or {}).get("field_of_view")
        out.append(
            StreetPicture(
                url=href,
                latitude=float(plat),
                longitude=float(plon),
                azimuth=props.get("view:azimuth"),
                field_of_view=fov,
                taken_on=str(props.get("datetime") or "")[:10],
            )
        )
    out.sort(key=lambda p: _distance_m(lat, lon, p.latitude, p.longitude))
    return out


def _download(url: str, *, max_bytes: int = 6_000_000) -> bytes | None:
    if not re.match(r"^https?://", url or ""):
        return None
    try:
        r = requests.get(
            url,
            timeout=_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0 (compatible; image-fetch)"},
            stream=True,
        )
        r.raise_for_status()
        data = r.raw.read(max_bytes + 1, decode_content=True)
    except requests.RequestException as exc:
        logger.info("Image indisponible (%s) : %s", url[:80], str(exc)[:100])
        return None
    if not data or len(data) > max_bytes:
        return None
    return data


def _to_jpeg(img, *, max_side: int = 1024) -> bytes:
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def facade_view(data: bytes, picture: StreetPicture, lat: float, lon: float) -> bytes | None:
    """Recadre une vue de rue sur la direction de l'adresse visée.

    Une vue à 360° est une bande : son centre regarde dans la direction `azimuth`.
    On en garde un secteur de ~110° centré sur le cap vers l'adresse.
    """
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return None
    w, h = img.size
    fov = float(picture.field_of_view or 0)
    if fov >= 300 and picture.azimuth is not None and w >= 2 * h * 0.9:
        bearing = _bearing(picture.latitude, picture.longitude, lat, lon)
        rel = (bearing - float(picture.azimuth) + 180) % 360  # 180 = centre de l'image
        cx = int(w * rel / 360)
        half = int(w * 55 / 360)
        top, bottom = int(h * 0.22), int(h * 0.72)
        left, right = cx - half, cx + half
        if left < 0 or right > w:
            # Le secteur chevauche le bord : on recolle les deux morceaux.
            band = Image.new("RGB", (2 * half, bottom - top))
            a = img.crop(((left) % w, top, w, bottom))
            b = img.crop((0, top, (right) % w, bottom))
            band.paste(a.convert("RGB"), (0, 0))
            band.paste(b.convert("RGB"), (a.size[0], 0))
            img = band
        else:
            img = img.crop((left, top, right, bottom))
    return _to_jpeg(img)


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


_PROMPT = (
    "Tu compares des photos de bâtiments. L'image 1 est la photo d'une annonce immobilière. "
    "Les images suivantes, étiquetées {labels}, sont des vues de rue de bâtiments différents.\n"
    "Question : l'un de ces bâtiments est-il LE MÊME que celui de l'annonce ?\n"
    "Compare des détails précis et durables : forme du toit, nombre d'étages, nombre et disposition "
    "des fenêtres, matériaux et couleur de façade, balcons, portail, clôture. Ignore la saison, "
    "la lumière, les voitures.\n"
    "Si l'image 1 ne montre pas l'extérieur d'un bâtiment, ou si aucun bâtiment ne correspond "
    "clairement, réponds match = null. Ne devine pas.\n"
    "Réponds UNIQUEMENT par un objet JSON : "
    '{{"exterieur": true|false, "match": "A"|"B"|…|null, "confiance": 0-100, "raison": "une phrase"}}'
)


def _ask(listing_jpeg: bytes, facades: list[tuple[str, bytes]]) -> dict[str, Any] | None:
    """Un appel au modèle de vision. Renvoie le JSON de réponse, ou None."""
    from crm.ai.config import AI_API_KEY, AI_BASE_URL
    from crm.ai.providers.openai_compat import _PROVIDERS

    base = (AI_BASE_URL or _PROVIDERS["ovh"]["base_url"]).rstrip("/")
    content: list[dict[str, Any]] = [
        {"type": "text", "text": _PROMPT.format(labels=", ".join(l for l, _ in facades))},
        {"type": "text", "text": "Image 1 — photo de l'annonce :"},
        {"type": "image_url", "image_url": {"url": _data_url(listing_jpeg)}},
    ]
    for label, jpeg in facades:
        content.append({"type": "text", "text": f"Bâtiment {label} :"})
        content.append({"type": "image_url", "image_url": {"url": _data_url(jpeg)}})
    try:
        r = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {AI_API_KEY}"},
            json={
                "model": VISION_MODEL,
                "temperature": 0,
                "max_tokens": 200,
                "messages": [{"role": "user", "content": content}],
            },
            timeout=90,
        )
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"] or ""
    except (requests.RequestException, KeyError, IndexError, ValueError, TypeError) as exc:
        logger.warning("Comparaison de façades : %s", str(exc)[:140])
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _verdict(answer: dict[str, Any] | None, labels: list[str]) -> str | None:
    """Étiquette retenue par une réponse, ou None si elle n'est pas assez nette."""
    if not answer or answer.get("exterieur") is False:
        return None
    match = answer.get("match")
    if not isinstance(match, str) or match.strip().upper() not in labels:
        return None
    try:
        if float(answer.get("confiance") or 0) < MIN_CONFIDENCE:
            return None
    except (TypeError, ValueError):
        return None
    return match.strip().upper()


def decide(image_url: str, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Quelle adresse candidate montre le bâtiment de l'annonce ?

    `candidates` : dictionnaires avec `adresse`, `latitude`, `longitude`.
    Renvoie `{"adresse", "raison", "vue_du"}` ou None si rien n'est sûr.
    """
    usable = [
        c for c in candidates
        if c.get("adresse") and c.get("latitude") and c.get("longitude")
    ][:MAX_CANDIDATES]
    if len(usable) < MIN_CANDIDATES or not image_url:
        return None

    raw = _download(image_url)
    if not raw:
        return None
    try:
        from PIL import Image

        listing = Image.open(io.BytesIO(raw))
        listing.load()
        listing_jpeg = _to_jpeg(listing)
    except Exception:
        return None

    facades: list[tuple[dict[str, Any], bytes, str]] = []
    for cand in usable:
        lat, lon = float(cand["latitude"]), float(cand["longitude"])
        for pic in street_pictures(lat, lon)[:2]:
            data = _download(pic.url)
            view = facade_view(data, pic, lat, lon) if data else None
            if view:
                facades.append((cand, view, pic.taken_on))
                break
    # Il faut une vue pour CHAQUE candidate : sinon la comparaison est biaisée.
    if len(facades) != len(usable):
        return None
    if not _take_budget():
        logger.info("Comparaison de façades : plafond quotidien atteint")
        return None

    labels = list(_LETTERS[: len(facades)])
    first = _ask(listing_jpeg, [(labels[i], f[1]) for i, f in enumerate(facades)])
    pick = _verdict(first, labels)
    if not pick:
        return None
    chosen = facades[labels.index(pick)]

    # Contre-épreuve : mêmes bâtiments, ordre inversé. Même réponse exigée.
    reverse = list(reversed(facades))
    second = _ask(listing_jpeg, [(labels[i], f[1]) for i, f in enumerate(reverse)])
    pick2 = _verdict(second, labels)
    if not pick2 or reverse[labels.index(pick2)][0] is not chosen[0]:
        logger.info("Comparaison de façades : réponses divergentes, rien n'est retenu")
        return None

    reason = str((first or {}).get("raison") or "").strip()[:160]
    return {"adresse": chosen[0]["adresse"], "raison": reason, "vue_du": chosen[2]}


def refine_resolution(resolution: dict[str, Any], image_url: str | None) -> bool:
    """Complète une résolution indécise par la comparaison de façades.

    Ne touche à rien si une adresse est déjà retenue. Renvoie True si une adresse
    a été ajoutée (marquée « vue_de_rue », confiance volontairement modérée).
    """
    if not resolution or not resolution.get("ok") or resolution.get("adresse_probable"):
        return False
    if not image_url or not enabled():
        return False
    cands = resolution.get("candidats") or []
    same_dpe = [c for c in cands if c.get("dpe_identique")]
    pool = same_dpe if len(same_dpe) >= MIN_CANDIDATES else cands
    try:
        result = decide(image_url, pool)
    except Exception as exc:  # jamais bloquant pour la veille
        logger.warning("Comparaison de façades : %s", str(exc)[:160])
        return False
    if not result:
        return False
    when = f", vue du {result['vue_du']}" if result.get("vue_du") else ""
    reason = f"Façade reconnue sur une vue de rue (Panoramax{when}) — à confirmer"
    for c in cands:
        if c.get("adresse") == result["adresse"]:
            c["score"] = MATCH_CONFIDENCE
            c["raisons"] = [reason] + ([result["raison"]] if result.get("raison") else [])
    cands.sort(key=lambda c: -int(c.get("score") or 0))
    resolution["adresse_probable"] = result["adresse"]
    resolution["score_confiance"] = MATCH_CONFIDENCE
    resolution["precision"] = "vue_de_rue"
    resolution["note"] = None
    return True
