"""
Données lues directement sur les pages de résultats (« cartes » d'annonces).

Une page de liste contient déjà, pour chaque annonce : prix, surface, ville,
type de bien, photo. Les mémoriser permet d'enregistrer une annonce utile même
quand la fiche détaillée est refusée (limite de débit, captcha), et de limiter
le nombre de requêtes envoyées à un portail.
"""
from __future__ import annotations

import re
import threading
from urllib.parse import urljoin

_MAX_HINTS = 4000
_lock = threading.Lock()
_hints: dict[str, dict] = {}

_PRICE_RE = re.compile(r"(\d{1,3}(?:[\s \xa0.]\d{3})+|\d{4,9})\s*€")
_SURFACE_RE = re.compile(r"(\d{1,4}(?:[.,]\d{1,2})?)\s*m\s*(?:2|²)(?![\w.])", re.I)
_CITY_RE = re.compile(r"([A-ZÀ-Ý][A-Za-zÀ-ÿ'’\- ]{1,40}?)\s*\((\d{2,5})\)")
_ROOMS_RE = re.compile(r"(\d{1,2})\s*pi[èe]ces?", re.I)
_BEDROOMS_RE = re.compile(r"(\d{1,2})\s*chambres?", re.I)
_TYPE_RE = re.compile(
    r"\b(appartement|maison|villa|studio|loft|duplex|terrain|immeuble|parking|"
    r"garage|local commercial|bureau|propri[ée]t[ée]|ch[âa]teau)\b",
    re.I,
)
_PLACEHOLDER_RE = re.compile(r"transparent|1x1|placeholder|blank\.|spacer|loading", re.I)
_PRO_ALT_RE = re.compile(r"\s*pro\s*:\s*(.{2,80})", re.I)
_NOISE_RE = re.compile(r"^(nouveau|exclusivit[ée]|voir d'autres photos|\d{1,3})$", re.I)


def _norm(url: str) -> str:
    from crawler.extractors import normalize_listing_url

    return (normalize_listing_url(url) or url or "").rstrip("/")


def _to_int(raw: str) -> int | None:
    digits = re.sub(r"\D", "", raw or "")
    if not digits:
        return None
    try:
        return int(digits)
    except ValueError:
        return None


def parse_card_strings(strings: list[str]) -> dict:
    """Extrait prix / surface / ville / type d'une liste de textes d'une carte."""
    strings = [re.sub(r"\s+", " ", s).strip() for s in strings if s and s.strip()]
    hint: dict = {}
    if not strings:
        return hint

    # Prix : le texte qui porte le symbole € (évite de coller le compteur de photos).
    for s in strings:
        if "€" not in s or "/m" in s.lower():
            continue
        m = _PRICE_RE.search(s)
        if m:
            price = _to_int(m.group(1))
            if price and 500 <= price <= 50_000_000:
                hint["price"] = price
                break

    flat = " ".join(strings)
    # Surface habitable : première surface qui ne suit pas « Terrain ».
    for m in _SURFACE_RE.finditer(flat):
        before = flat[max(0, m.start() - 12) : m.start()].lower()
        if "terrain" in before or "jardin" in before:
            continue
        try:
            surface = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        if 5 <= surface <= 5000:
            hint["surface"] = surface
            break

    m = _CITY_RE.search(flat)
    if m:
        city = m.group(1).strip(" -")
        # Retire un éventuel type de bien collé devant (« Appartement 37 m 2 Chaville »).
        city = re.split(r"\b(?:m\s*2|m²)\s+", city)[-1].strip()
        hint["city"] = city
        hint["area_code"] = m.group(2)

    m = _TYPE_RE.search(flat)
    if m:
        hint["property_type"] = m.group(1).capitalize()
    m = _ROOMS_RE.search(flat)
    if m:
        hint["rooms"] = int(m.group(1))
    m = _BEDROOMS_RE.search(flat)
    if m:
        hint["bedrooms"] = int(m.group(1))

    long_texts = [s for s in strings if len(s) >= 60 and not _NOISE_RE.match(s)]
    if long_texts:
        hint["description"] = max(long_texts, key=len)[:600]

    parts = [hint.get("property_type") or "Bien"]
    if hint.get("rooms"):
        parts.append(f"{hint['rooms']} pièce{'s' if hint['rooms'] > 1 else ''}")
    if hint.get("surface"):
        parts.append(f"{hint['surface']:g} m²")
    title = " ".join(parts)
    if hint.get("city"):
        title += f" — {hint['city']}"
    if hint.get("price") or hint.get("surface"):
        hint["title"] = title
    return hint


def extract_cards(html: str, page_url: str, urls: list[str]) -> dict[str, dict]:
    """Associe à chaque URL d'annonce les données visibles sur sa carte."""
    if not html or not urls:
        return {}
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover - bs4 est une dépendance du crawler
        return {}

    wanted = {_norm(u): u for u in urls}
    if not wanted:
        return {}
    soup = BeautifulSoup(html, "html.parser")
    out: dict[str, dict] = {}

    anchors_by_url: dict[str, list] = {}
    for a in soup.find_all("a", href=True):
        key = _norm(urljoin(page_url, a["href"]))
        if key in wanted:
            anchors_by_url.setdefault(key, []).append(a)

    def _listing_keys(node) -> set[str]:
        keys = set()
        for a in node.find_all("a", href=True):
            k = _norm(urljoin(page_url, a["href"]))
            if k in wanted:
                keys.add(k)
        return keys

    for key, anchors in anchors_by_url.items():
        best = None
        for a in anchors:
            node = a
            for _ in range(7):
                parent = node.parent
                if parent is None or parent.name in ("body", "html", "[document]"):
                    break
                # On ne remonte pas jusqu'à un bloc qui contient d'autres annonces.
                if len(_listing_keys(parent)) > 1:
                    break
                node = parent
            text_len = len(node.get_text(" ", strip=True))
            if best is None or text_len > best[0]:
                best = (text_len, node)
        if best is None or best[0] < 15 or best[0] > 4000:
            continue
        node = best[1]
        hint = parse_card_strings(list(node.stripped_strings))
        if not (hint.get("price") or hint.get("surface")):
            continue
        # Annonceur professionnel indiqué sur la carte (logo « pro : iad France »).
        for img in node.find_all("img"):
            m_pro = _PRO_ALT_RE.match(img.get("alt") or "")
            if m_pro:
                hint["agency"] = m_pro.group(1).strip()
                break
        for img in node.find_all("img"):
            # Image différée : la vraie adresse est dans data-src, src est un pixel vide.
            for attr in ("data-src", "data-original", "data-lazy-src", "data-lazy", "src"):
                src = (img.get(attr) or "").strip()
                if not src or src.startswith("data:") or _PLACEHOLDER_RE.search(src):
                    continue
                hint["image"] = urljoin(page_url, src)
                break
            if hint.get("image"):
                break
        out[key] = hint
    return out


def remember_cards(html: str, page_url: str, urls: list[str]) -> int:
    """Mémorise les cartes d'une page de résultats. Retourne le nombre trouvé."""
    try:
        cards = extract_cards(html, page_url, urls)
    except Exception:
        return 0
    if not cards:
        return 0
    with _lock:
        if len(_hints) + len(cards) > _MAX_HINTS:
            _hints.clear()
        _hints.update(cards)
    return len(cards)


def card_hint(url: str) -> dict | None:
    with _lock:
        hint = _hints.get(_norm(url))
        return dict(hint) if hint else None


def clear_cards() -> None:
    with _lock:
        _hints.clear()


def _postcode_for(
    city: str | None,
    code: str,
    crawl_city: str | None,
    crawl_postcode: str | None,
) -> str | None:
    """Code postal complet à partir de « Ville (92) » : la carte ne donne souvent que
    le département. Sans code postal, l'adresse serait cherchée dans toute la France."""
    code = (code or "").strip()
    if len(code) == 5:
        return code
    if not city:
        return None
    same_city = bool(crawl_city) and city.strip().lower() == crawl_city.strip().lower()
    if same_city and crawl_postcode and (not code or str(crawl_postcode).startswith(code)):
        return str(crawl_postcode)
    try:
        from crawler.fr_communes import resolve_commune

        row = resolve_commune(city, None)
    except Exception:
        row = None
    found = str((row or {}).get("postcode") or "")
    if len(found) == 5 and code and found.startswith(code):
        return found
    return None


def apply_card_hint(
    lead,
    url: str,
    *,
    crawl_city: str | None = None,
    crawl_postcode: str | None = None,
) -> bool:
    """Complète une annonce avec les données de sa carte. True si quelque chose a été ajouté."""
    hint = card_hint(url)
    if not hint:
        return False
    changed = False
    if hint.get("price") and not lead.price:
        lead.price = hint["price"]
        changed = True
    if hint.get("surface") and not lead.surface:
        lead.surface = hint["surface"]
        changed = True
    if hint.get("city") and not lead.city:
        lead.city = hint["city"]
        changed = True
    code = hint.get("area_code") or ""
    if not lead.postcode:
        postcode = _postcode_for(lead.city or hint.get("city"), code, crawl_city, crawl_postcode)
        if postcode:
            lead.postcode = postcode
            changed = True
    extras = dict(lead.raw_extras or {})
    if hint.get("agency") and not lead.agency:
        lead.agency = hint["agency"]
        lead.type = "agence"
        extras["publisher_audit"] = {
            "type": "agence",
            "agency": hint["agency"],
            "confidence": "high",
            "source": "list_card",
        }
        changed = True
    if hint.get("title") and not extras.get("listing_title"):
        extras["listing_title"] = hint["title"]
        changed = True
    if hint.get("image") and not extras.get("listing_image_url"):
        extras["listing_image_url"] = hint["image"]
    for k in ("description", "rooms", "bedrooms", "property_type"):
        if hint.get(k) and not extras.get(k):
            extras[k] = hint[k]
    extras["from_list_card"] = True
    lead.raw_extras = extras
    return changed
