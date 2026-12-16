/* Veliora CRM — affichage des « données clés » d'un prospect.
   Les valeurs sont calculées côté serveur (crm/leads/key_facts.py) ; ce fichier
   ne fait que les mettre en forme. Chargé avant app.js, qui appelle ces fonctions. */

function kfEsc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function kfEuro(n) {
  return n == null ? "—" : `${Math.round(n).toLocaleString("fr-FR")} €`;
}

function kfNum(n) {
  return Number(n).toLocaleString("fr-FR");
}

/** Tri : pertinence d'appel (score mandat pondéré par la qualité de la fiche). */
function kfCompareRelevance(a, b) {
  return (
    (b.relevance ?? b.mandate_score ?? 0) - (a.relevance ?? a.mandate_score ?? 0) ||
    (b.mandate_score || 0) - (a.mandate_score || 0)
  );
}

/** Téléphone (cliquable) + e-mail sous le nom, dans les listes. */
function leadContactLinesHtml(lead) {
  const kf = lead.key_facts || {};
  const phone = kf.phone
    ? `<a class="kf-link" href="tel:${kfEsc(kf.phone.tel)}" onclick="event.stopPropagation()">${kfEsc(kf.phone.display)}</a>`
    : `<span class="kf-muted">Téléphone non trouvé</span>`;
  const email = kf.email
    ? `<div class="phone"><a class="kf-link kf-link-mail" href="mailto:${kfEsc(kf.email)}" onclick="event.stopPropagation()">${kfEsc(kf.email)}</a></div>`
    : "";
  return `<div class="phone">${phone}</div>${email}`;
}

/** Prix au m² (et référence de marché) sous le prix, dans les listes. */
function leadPriceM2Html(lead) {
  const kf = lead.key_facts || {};
  if (!kf.price_m2) return "";
  const market = kf.market_m2 ? ` · marché ${kfNum(kf.market_m2)}` : "";
  return `<div class="kf-m2">${kfNum(kf.price_m2)} ${kfEsc(kf.price_m2_unit || "€/m²")}${market}</div>`;
}

/** Bloc « Données clés » de la fiche prospect. */
function buildDrawerKeyFactsHtml(lead) {
  const kf = lead.key_facts;
  if (!kf) return "";
  const rental = lead.transaction_type === "location";
  const tile = (label, value, hint = "", tone = "") =>
    `<div class="kf-tile${tone ? ` kf-${tone}` : ""}"><span class="kf-label">${label}</span><strong class="kf-value">${value}</strong>${hint ? `<span class="kf-hint">${hint}</span>` : ""}</div>`;

  const gapTone = kf.market_gap_pct == null ? "" : kf.market_gap_pct >= 10 ? "warn" : kf.market_gap_pct <= -10 ? "good" : "";
  const gap = kf.market_gap_pct == null ? "—" : `${kf.market_gap_pct > 0 ? "+" : ""}${String(kf.market_gap_pct).replace(".", ",")} %`;
  const gapHint =
    kf.market_gap_eur == null
      ? rental ? "Non calculé pour une location" : "Disponible après le comparatif DVF"
      : `${kf.market_gap_eur > 0 ? "+" : "−"}${kfEuro(Math.abs(kf.market_gap_eur))} · ${kfEsc(kf.market_position || "")}`;
  const valueHint = kf.market_value
    ? `entre ${kfEuro(kf.market_value_low)} et ${kfEuro(kf.market_value_high)}${kf.market_sample ? ` · ${kf.market_sample} ventes` : ""}`
    : rental ? "Non calculée pour une location" : "Disponible après le comparatif DVF";
  const phone = kf.phone ? `<a class="kf-link" href="tel:${kfEsc(kf.phone.tel)}">${kfEsc(kf.phone.display)}</a>` : "Non trouvé";
  const email = kf.email ? `<a class="kf-link" href="mailto:${kfEsc(kf.email)}">${kfEsc(kf.email)}</a>` : "Non trouvé";
  const communeLabel = [lead.postcode, lead.city].filter(Boolean).join(" ");
  // Rue non confirmée (voie de repli) : on affiche la commune, pas une rue inventée.
  const address = kf.address_precision === "approximative"
    ? (communeLabel || "—")
    : (lead.address && lead.address !== "—" ? lead.address : communeLabel || "—");
  const missing = (kf.missing || []).length
    ? `<p class="kf-missing">À compléter : ${kfEsc(kf.missing.join(", "))}.</p>`
    : `<p class="kf-missing kf-missing-ok">Fiche complète.</p>`;

  return `
    <div class="drawer-section kf-block" id="drawer-key-facts">
      <div class="kf-head">
        <div class="drawer-section-title">Données clés</div>
        <span class="kf-quality" title="Part des informations utiles réellement trouvées">Qualité des données ${kf.data_quality}/100</span>
      </div>
      <div class="kf-grid">
        ${tile("Surface", kf.surface ? `${String(kf.surface).replace(".", ",")} m²` : "—")}
        ${tile("Prix affiché", kfEuro(kf.price), rental ? "par mois" : "")}
        ${tile("Prix au m²", kf.price_m2 ? `${kfNum(kf.price_m2)} ${kfEsc(kf.price_m2_unit)}` : "—", kf.market_m2 ? `marché : ${kfNum(kf.market_m2)} €/m²` : "")}
        ${tile("Valeur de marché calculée", kfEuro(kf.market_value), valueHint)}
        ${tile("Écart au marché", gap, gapHint, gapTone)}
        ${kf.negotiation_margin ? tile("Marge de négociation", kfEuro(kf.negotiation_margin), "surcoût par rapport au marché", "warn") : ""}
        ${tile("Téléphone", phone, kf.phone ? kfEsc(kf.phone.kind) : "")}
        ${tile("E-mail", email)}
        <div class="kf-tile kf-wide"><span class="kf-label">Adresse</span><strong class="kf-value">${kfEsc(address)}</strong><span class="kf-hint kf-precision kf-precision-${kfEsc(kf.address_precision)}">${kfEsc(kf.address_precision_label)}</span></div>
      </div>
      ${missing}
    </div>`;
}
