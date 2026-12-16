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
  const address = lead.address && lead.address !== "—" ? lead.address : [lead.postcode, lead.city].filter(Boolean).join(" ") || "—";
  const missing = (kf.missing || []).length
    ? `<p class="kf-missing">À compléter : ${kfEsc(kf.missing.join(", "))}.</p>`
    : `<p class="kf-missing kf-missing-ok">Fiche complète.</p>`;

  // Croisement interne : coordonnées publiées sur une autre annonce du même bien.
  const twins = Array.isArray(lead._twins) ? lead._twins : [];
  const twinRows = twins
    .map((t) => {
      const bits = [];
      if (t.phone) bits.push(`<a class="kf-link" href="tel:${kfEsc(String(t.phone).replace(/[^+\d]/g, ""))}">${kfEsc(t.phone)}</a>`);
      if (t.email) bits.push(`<a class="kf-link" href="mailto:${kfEsc(t.email)}">${kfEsc(t.email)}</a>`);
      if (t.address) bits.push(kfEsc(t.address));
      if (!bits.length) return "";
      const where = [t.source, t.seller].filter(Boolean).map(kfEsc).join(" · ") || "autre annonce";
      const safeUrl = /^https?:\/\//i.test(t.source_url || "") ? t.source_url : "";
      const link = safeUrl ? ` · <a class="kf-link" href="${kfEsc(safeUrl)}" target="_blank" rel="noopener noreferrer">voir l’annonce</a>` : "";
      return `<li><span class="kf-twin-main">${bits.join(" · ")}</span><span class="kf-hint">publié sur ${where}${link}</span></li>`;
    })
    .filter(Boolean)
    .join("");
  const twinBlock = twinRows
    ? `<div class="kf-twins"><span class="kf-label">Même bien, autre annonce</span><ul>${twinRows}</ul><span class="kf-hint">Coordonnées publiées sur une autre annonce du même bien — à confirmer avant d’appeler.</span></div>`
    : "";

  // Loyer estimé, rendement brut et tension locative (données publiques par commune).
  const rent = kf.rental || null;
  const pct = (n) => String(n).replace(".", ",");
  let rentTiles = "";
  if (rent) {
    if (rent.rent_estimate) {
      rentTiles += tile("Loyer estimé", `${kfNum(rent.rent_estimate)} €/mois`, `entre ${kfNum(rent.rent_low)} et ${kfNum(rent.rent_high)} € · charges comprises · ${pct(rent.rent_m2)} €/m²`);
    }
    if (rent.gross_yield_pct) {
      rentTiles += tile("Rendement brut", `${pct(rent.gross_yield_pct)} %`, "loyer estimé sur un an ÷ prix affiché, avant charges et impôts");
    }
    if (rental && rent.rent_m2) {
      const gapRent = rent.asked_vs_median_pct;
      rentTiles += tile("Loyer médian de la commune", `${pct(rent.rent_m2)} €/m²`, gapRent == null ? "charges comprises" : `loyer demandé ${gapRent > 0 ? "+" : ""}${pct(gapRent)} % par rapport à la médiane`);
    }
    const t = rent.tension;
    if (t && t.vacancy_pct != null) {
      const bits = [];
      if (t.label) bits.push(kfEsc(t.label) + (t.france_vacancy_pct ? ` (France métropolitaine ${pct(t.france_vacancy_pct)} %)` : ""));
      if (t.renters_pct) bits.push(`${pct(t.renters_pct)} % de locataires`);
      rentTiles += tile("Logements vacants", `${pct(t.vacancy_pct)} %`, bits.join(" · "));
    }
  }
  const rentSource = rentTiles
    ? `<p class="kf-hint kf-source">Loyers : Carte des loyers 2025 (ministère du Logement, ANIL), médiane de la commune pour un bien type : repère indicatif, souvent trop haut pour une grande surface. Vacance : INSEE, recensement${rent.tension && rent.tension.year ? " " + kfEsc(rent.tension.year) : ""}.</p>`
    : "";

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
        ${rentTiles}
        ${tile("Téléphone", phone, kf.phone ? kfEsc(kf.phone.kind) : "")}
        ${tile("E-mail", email)}
        <div class="kf-tile kf-wide"><span class="kf-label">Adresse</span><strong class="kf-value">${kfEsc(address)}</strong><span class="kf-hint kf-precision kf-precision-${kfEsc(kf.address_precision)}">${kfEsc(kf.address_precision_label)}</span></div>
      </div>
      ${rentSource}${twinBlock}${missing}
    </div>`;
}
