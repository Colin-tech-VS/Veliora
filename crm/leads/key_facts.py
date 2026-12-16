"""Données clés d'un prospect — calculées à partir de ce que la veille a collecté.

Rien n'est inventé : chaque valeur est soit lue sur l'annonce (prix, surface,
adresse, téléphone, e-mail), soit dérivée par un calcul explicite (prix au m²,
valeur de marché = médiane DVF × surface, écart au marché, marge de négociation).
Une donnée absente reste ``None`` et apparaît dans ``missing``.
"""

from __future__ import annotations

import re

_HOUSE_NUMBER_RE = re.compile(
    r"(?:^|[\s,])\d{1,4}\s?(?:bis|ter|quater|[a-d])?\s*,?\s+"
    r"(?:rue|avenue|av\.?|bd|boulevard|chemin|impasse|route|all[ée]es?|place|cours|quai|"
    r"sentier|passage|square|villa|lotissement|r[ée]sidence|mont[ée]e|faubourg|voie)\b",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)

# Poids de la note « qualité des données » (total 100).
_QUALITY_WEIGHTS = {
    "phone": 28,
    "price": 14,
    "surface": 14,
    "address": 20,
    "email": 10,
    "published_at": 6,
    "market": 8,
}

_ADDRESS_LEVELS = {
    "exacte": ("Adresse exacte", 1.0),
    "rue": ("Rue identifiée", 0.75),
    "approximative": ("Rue estimée, à confirmer", 0.45),
    "commune": ("Commune seule", 0.2),
    "inconnue": ("Adresse inconnue", 0.0),
}


def _num(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _clean(value) -> str:
    text = str(value or "").strip()
    return "" if text in ("—", "-", "None") else text


def phone_facts(raw) -> dict | None:
    """Téléphone normalisé (affichage, lien d'appel, mobile ou fixe)."""
    digits = re.sub(r"\D", "", _clean(raw))
    if digits.startswith("0033"):
        digits = "0" + digits[4:]
    elif digits.startswith("33") and len(digits) == 11:
        digits = "0" + digits[2:]
    if len(digits) != 10 or not digits.startswith("0") or digits[1] == "0":
        return None
    try:
        from crawler.extractors import is_fake_phone_digits

        if is_fake_phone_digits(digits):
            return None
    except Exception:  # noqa: BLE001
        pass
    kind = "mobile" if digits[1] in "67" else ("surtaxé" if digits[1] == "8" else "fixe")
    return {
        "display": " ".join(digits[i : i + 2] for i in range(0, 10, 2)),
        "tel": "+33" + digits[1:],
        "kind": kind,
    }


def email_facts(raw) -> str | None:
    email = _clean(raw).lower()
    if not email or not _EMAIL_RE.match(email):
        return None
    try:
        from crawler.extractors import is_placeholder_email

        if is_placeholder_email(email):
            return None
    except Exception:  # noqa: BLE001
        pass
    return email


def address_precision(address, city=None, postcode=None) -> str:
    """exacte (numéro + voie) · rue · approximative (voie estimée) · commune · inconnue."""
    addr = _clean(address)
    if not addr:
        return "commune" if _clean(city) or _clean(postcode) else "inconnue"
    try:
        from crawler.address_quality import has_approximate_address_marker, is_city_only_address

        if has_approximate_address_marker(addr):
            return "approximative"
        if is_city_only_address(addr, _clean(city) or None, _clean(postcode) or None):
            return "commune"
    except Exception:  # noqa: BLE001
        pass
    return "exacte" if _HOUSE_NUMBER_RE.search(addr) else "rue"


def _round_price(value: float) -> int:
    step = 1000 if value >= 100_000 else 500
    return int(round(value / step) * step)


def compute_key_facts(lead: dict) -> dict:
    """Synthèse chiffrée d'un prospect, prête à afficher."""
    price = _num(lead.get("price"))
    surface = _num(lead.get("surface"))
    rental = (lead.get("transaction_type") or "vente") == "location"
    median = None if rental else _num(lead.get("dvf_median_m2"))

    price_m2 = None
    if price and surface:
        price_m2 = round(price / surface, 1) if rental else int(round(price / surface))

    market_value = gap_eur = gap_pct = None
    if median and surface:
        market_value = _round_price(median * surface)
        if price:
            gap_eur = int(round(price - median * surface))
            gap_pct = round((price - median * surface) / (median * surface) * 100, 1)

    position = None
    if gap_pct is not None:
        if gap_pct >= 10:
            position = "au-dessus du marché"
        elif gap_pct <= -10:
            position = "sous le marché"
        else:
            position = "dans le marché"

    # Fourchette de valeur : médiane ± 8 % (dispersion usuelle autour de la médiane DVF).
    value_low = _round_price(market_value * 0.92) if market_value else None
    value_high = _round_price(market_value * 1.08) if market_value else None

    # Marge de négociation plausible : part du surcoût par rapport au marché.
    negotiation = None
    if gap_eur and gap_pct is not None and gap_pct >= 5:
        negotiation = _round_price(gap_eur)

    precision = address_precision(lead.get("address"), lead.get("city"), lead.get("postcode"))
    precision_label, precision_ratio = _ADDRESS_LEVELS[precision]
    phone = phone_facts(lead.get("phone"))
    email = email_facts(lead.get("email"))

    filled = {
        "phone": 1.0 if phone else 0.0,
        "price": 1.0 if price else 0.0,
        "surface": 1.0 if surface else 0.0,
        "address": precision_ratio,
        "email": 1.0 if email else 0.0,
        "published_at": 1.0 if _clean(lead.get("published_at") or lead.get("listedAt")) else 0.0,
        "market": 1.0 if (median or rental) else 0.0,
    }
    quality = int(round(sum(_QUALITY_WEIGHTS[k] * v for k, v in filled.items())))

    labels = {
        "phone": "téléphone",
        "email": "e-mail",
        "price": "prix",
        "surface": "surface",
        "published_at": "date de publication",
        "market": "référence de marché",
    }
    missing = [labels[k] for k in labels if filled[k] == 0.0]
    if precision in ("commune", "inconnue"):
        missing.append("adresse précise")

    contact = (
        "téléphone et e-mail" if phone and email
        else "téléphone" if phone
        else "e-mail" if email
        else "aucun contact direct"
    )

    rental_info = None
    try:
        from crm.rental import rental_facts

        rental_info = rental_facts(lead)
    except Exception:  # noqa: BLE001 — un indicateur absent ne bloque jamais la fiche
        rental_info = None

    return {
        "rental": rental_info,
        "surface": surface,
        "price": int(price) if price else None,
        "price_m2": price_m2,
        "price_m2_unit": "€/m²/mois" if rental else "€/m²",
        "market_m2": int(median) if median else None,
        "market_value": market_value,
        "market_value_low": value_low,
        "market_value_high": value_high,
        "market_gap_eur": gap_eur,
        "market_gap_pct": gap_pct,
        "market_position": position,
        "market_sample": lead.get("dvf_sample_count") if median else None,
        "negotiation_margin": negotiation,
        "address_precision": precision,
        "address_precision_label": precision_label,
        "phone": phone,
        "email": email,
        "contact": contact,
        "data_quality": quality,
        "missing": missing,
    }


def relevance_score(lead: dict, facts: dict | None = None) -> int:
    """Pertinence d'appel : potentiel de mandat pondéré par l'exploitabilité de la fiche.

    Un excellent score sans moyen de joindre le vendeur vaut moins qu'un bon
    score avec un numéro : 75 % Score Mandat, 25 % qualité des données, puis
    plafond si aucun contact direct n'est connu.
    """
    facts = facts or compute_key_facts(lead)
    try:
        mandate = float(lead.get("mandate_score") or lead.get("score") or 0)
    except (TypeError, ValueError):
        mandate = 0.0
    score = 0.75 * mandate + 0.25 * facts["data_quality"]
    if not facts["phone"] and not facts["email"]:
        score = min(score, 60.0)
    return int(round(max(0.0, min(100.0, score))))


def attach_key_facts(lead: dict) -> dict:
    """Ajoute ``key_facts``, ``price_m2``, ``data_quality`` et ``relevance`` au prospect."""
    try:
        facts = compute_key_facts(lead)
        lead["key_facts"] = facts
        lead["price_m2"] = facts["price_m2"]
        lead["data_quality"] = facts["data_quality"]
        lead["relevance"] = relevance_score(lead, facts)
    except Exception:  # noqa: BLE001 — ne jamais casser l'affichage d'une fiche
        lead.setdefault("key_facts", None)
    return lead
