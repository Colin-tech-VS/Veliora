/* Accueil Veliora — calculateur de rentabilité, synchro des prix, FAQ. */

(function () {
  // Retire seulement d'anciens service workers qui couvraient tout le site ;
  // celui de l'application (/crm) est conservé pour le mode webapp et les notifications.
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker
      .getRegistrations()
      .then((regs) => regs.forEach((r) => { if (!/\/crm\/?$/.test(new URL(r.scope).pathname)) r.unregister(); }))
      .catch(() => {});
  }

  const fmt = (n) => new Intl.NumberFormat("fr-FR").format(Math.round(n)) + " €";
  const mandats = document.getElementById("roi-mandats");
  const commission = document.getElementById("roi-commission");
  const priceEl = document.getElementById("home-price-ht");

  function price() {
    const v = parseInt((priceEl && priceEl.textContent || "").replace(/\D/g, ""), 10);
    return Number.isFinite(v) && v > 0 ? v : 500;
  }

  function renderRoi() {
    if (!mandats || !commission) return;
    const m = Number(mandats.value);
    const c = Number(commission.value);
    const gross = m * c;
    const net = gross - price();
    document.getElementById("roi-mandats-out").textContent = String(m);
    document.getElementById("roi-commission-out").textContent = fmt(c);
    document.getElementById("roi-gross").textContent = fmt(gross);
    const out = document.getElementById("roi-net");
    out.textContent = (net >= 0 ? "+" : "−") + fmt(Math.abs(net));
    out.classList.toggle("is-neg", net < 0);
  }

  if (mandats && commission) {
    mandats.addEventListener("input", renderRoi);
    commission.addEventListener("input", renderRoi);
    renderRoi();
    // Le prix réel arrive de /api/public/config (vitrine.js) : on recalcule alors.
    if (priceEl) new MutationObserver(renderRoi).observe(priceEl, { childList: true, characterData: true, subtree: true });
  }

  // FAQ : une seule réponse ouverte à la fois.
  const items = document.querySelectorAll(".hx-faq details");
  items.forEach((d) => {
    d.addEventListener("toggle", () => {
      if (!d.open) return;
      items.forEach((o) => { if (o !== d) o.open = false; });
    });
  });
})();
