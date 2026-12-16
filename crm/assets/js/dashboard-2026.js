/* Tableau de bord 2026 — raccourcis et état de la veille en clair. */
(function () {
  "use strict";

  const go = (view) => {
    if (typeof switchView === "function") switchView(view);
  };

  function wireShortcuts() {
    document.querySelectorAll("#view-dashboard [data-dx-view]").forEach((el) => {
      el.addEventListener("click", () => go(el.dataset.dxView));
    });
    document.querySelectorAll("#view-dashboard [data-dx-scroll]").forEach((el) => {
      el.addEventListener("click", () => {
        document.getElementById(el.dataset.dxScroll)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
    document.getElementById("dx-call-btn")?.addEventListener("click", () => {
      document.getElementById("dx-priorities")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    document.getElementById("dx-analyze-btn")?.addEventListener("click", () => go("analyze"));
  }

  function setVeille(state, title, desc, btnLabel) {
    const box = document.getElementById("dx-veille");
    if (!box) return;
    box.dataset.state = state;
    const t = document.getElementById("dx-veille-title");
    const d = document.getElementById("dx-veille-desc");
    const b = document.getElementById("dx-veille-btn");
    if (t) t.textContent = title;
    if (d) d.textContent = desc;
    if (b && btnLabel) b.textContent = btnLabel;
  }

  async function refreshVeille() {
    if (typeof api !== "function") return;
    let st;
    try {
      st = await api("/crawler/status");
    } catch {
      setVeille("off", "Veille", "État indisponible pour le moment.", "Voir");
      return;
    }
    const veille = st.veille || {};
    const city = veille.city || "";
    const where = city ? ` sur ${city}` : "";
    const portals = st.active_sources || 0;
    const today = st.found_today || 0;
    const blockers = Array.isArray(veille.blockers) ? veille.blockers : [];

    if (!city) {
      setVeille("todo", "Indiquez votre ville", "La veille a besoin de votre secteur pour chercher des annonces.", "Choisir ma ville");
      return;
    }
    if (blockers.length && !portals) {
      setVeille("todo", "Veille à régler", String(blockers[0]).slice(0, 140), "Régler");
      return;
    }
    if (st.is_crawling) {
      setVeille("run", `Recherche en cours${where}`, `${today} annonce${today > 1 ? "s" : ""} trouvée${today > 1 ? "s" : ""} aujourd’hui · ${portals} portail${portals > 1 ? "s" : ""} suivis.`, "Suivre");
      return;
    }
    if (st.veille_effective) {
      const mins = Math.max(1, Math.round((st.background_interval_sec || 1800) / 60));
      setVeille("on", `Veille active${where}`, `${today} annonce${today > 1 ? "s" : ""} trouvée${today > 1 ? "s" : ""} aujourd’hui · nouveau passage toutes les ${mins} min.`, "Gérer");
      return;
    }
    setVeille("off", "Veille en pause", "Relancez-la pour recevoir les nouvelles annonces automatiquement.", "Relancer");
  }

  function start() {
    wireShortcuts();
    refreshVeille();
    window.setInterval(() => {
      if (!document.hidden && document.getElementById("view-dashboard")?.classList.contains("active")) refreshVeille();
    }, 60000);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => setTimeout(start, 600));
  else setTimeout(start, 600);
})();
