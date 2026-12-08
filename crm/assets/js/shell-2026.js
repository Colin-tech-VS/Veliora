/* Veliora CRM — ossature 2026 : menus de la barre de navigation, panneau
   Notifications (push + e-mail), installation de l'app, état hors connexion. */

(function () {
  const $ = (id) => document.getElementById(id);
  const desktop = () => window.matchMedia("(min-width: 901px)").matches;
  const toast = (msg, kind) => (typeof window.showToast === "function" ? window.showToast(msg, kind || "info", 4200) : console.log(msg));

  function token() {
    return localStorage.getItem("veliora_token") || localStorage.getItem("propscout_token") || "";
  }

  async function call(path, body) {
    const base = typeof API === "string" ? API : "/api";
    const res = await fetch(base + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json", ...(token() ? { Authorization: "Bearer " + token() } : {}) },
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = {};
    try { data = await res.json(); } catch { /* corps vide */ }
    if (!res.ok && !data.error) data.error = "Erreur " + res.status;
    return data;
  }

  /* ─── Menus déroulants de la barre de navigation (ordinateur) ─── */
  const groups = Array.from(document.querySelectorAll(".sidebar .nav-group"));
  const closeMenus = (except) => groups.forEach((g) => { if (g !== except) g.classList.remove("nx-open"); });

  groups.forEach((group) => {
    const toggle = group.querySelector(".nav-group-toggle");
    if (!toggle) return;
    toggle.setAttribute("aria-haspopup", "true");
    toggle.addEventListener("click", () => {
      if (!desktop()) return;
      const open = !group.classList.contains("nx-open");
      closeMenus(group);
      group.classList.toggle("nx-open", open);
    });
    group.querySelectorAll(".nav-item").forEach((item) =>
      item.addEventListener("click", () => {
        if (!desktop()) return;
        closeMenus();
        // Referme aussi le menu ouvert au survol.
        group.style.pointerEvents = "none";
        setTimeout(() => { group.style.pointerEvents = ""; }, 350);
      }),
    );
  });

  document.addEventListener("click", (e) => { if (!e.target.closest(".sidebar .nav-group")) closeMenus(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenus(); closePanel(); } });

  /* ─── En-tête simplifié : recherche repliable (mobile), menu du compte, barre unique (ordinateur) ─── */
  const header = document.querySelector(".app .header");
  const headerBar = document.querySelector(".app .header-bar");
  const headerEnd = document.querySelector(".app .header-end");
  const sidebar = document.querySelector(".app > .sidebar");
  const avatar = $("header-avatar");
  let accountMenu = null;
  const icon = (d) => `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;

  if (headerEnd && header) {
    const sb = document.createElement("button");
    sb.type = "button";
    sb.className = "header-icon-btn";
    sb.id = "nx-search-btn";
    sb.title = "Rechercher";
    sb.setAttribute("aria-label", "Rechercher");
    sb.setAttribute("aria-expanded", "false");
    sb.innerHTML = icon('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>').replace("<svg ", '<svg width="18" height="18" ');
    headerEnd.prepend(sb);
    sb.addEventListener("click", () => {
      const open = header.classList.toggle("nx-search-open");
      sb.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) setTimeout(() => $("global-search")?.focus(), 60);
    });
  }

  // Ordinateur : cloche + compte dans la barre de navigation ; mobile : dans l'en-tête.
  if (headerEnd && headerBar && sidebar) {
    const slot = document.createElement("div");
    slot.className = "nx-slot";
    sidebar.appendChild(slot);
    const place = () => {
      const target = desktop() ? slot : headerBar;
      if (headerEnd.parentElement !== target) target.appendChild(headerEnd);
      closeAccount();
    };
    place();
    window.matchMedia("(min-width: 901px)").addEventListener("change", place);
  }

  function closeAccount() {
    if (!accountMenu) return;
    accountMenu.classList.remove("is-open");
    avatar && avatar.setAttribute("aria-expanded", "false");
  }

  function openAccount() {
    if (!accountMenu) {
      accountMenu = document.createElement("div");
      accountMenu.className = "nx-menu";
      accountMenu.id = "nx-account-menu";
      accountMenu.setAttribute("role", "menu");
      document.body.appendChild(accountMenu);
    }
    const agency = ($("header-agency-name")?.textContent || "").trim() || "Mon agence";
    const mail = avatar?.title || "";
    const canInvite = $("btn-invite-collab") && !$("btn-invite-collab").hidden;
    accountMenu.innerHTML = `
      <div class="nx-menu-head"><b></b><span></span></div>
      <button type="button" role="menuitem" data-act="account">${icon('<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0116 0"/>')}Compte et export</button>
      ${canInvite ? `<button type="button" role="menuitem" data-act="invite">${icon('<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0114 0M19 8v6M22 11h-6"/>')}Inviter un collaborateur</button>` : ""}
      <button type="button" role="menuitem" data-act="portals">${icon('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 3 2.5 15 0 18M12 3c-2.5 3-2.5 15 0 18"/>')}Portails surveillés</button>
      <button type="button" role="menuitem" data-act="notif">${icon('<path d="M6 8a6 6 0 1112 0c0 7 3 8 3 8H3s3-1 3-8z"/><path d="M10 20a2 2 0 004 0"/>')}Notifications</button>
      <hr>
      <button type="button" role="menuitem" class="nx-danger" data-act="logout">${icon('<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/>')}Déconnexion</button>`;
    accountMenu.querySelector(".nx-menu-head b").textContent = agency;
    accountMenu.querySelector(".nx-menu-head span").textContent = mail;
    const r = avatar.getBoundingClientRect();
    accountMenu.style.top = Math.round(r.bottom + 10) + "px";
    accountMenu.style.right = Math.max(12, Math.round(window.innerWidth - r.right)) + "px";
    accountMenu.classList.add("is-open");
    avatar.setAttribute("aria-expanded", "true");
  }

  if (avatar) {
    avatar.setAttribute("role", "button");
    avatar.setAttribute("tabindex", "0");
    avatar.setAttribute("aria-haspopup", "menu");
    avatar.setAttribute("aria-expanded", "false");
    avatar.setAttribute("aria-label", "Menu du compte");
    const toggleAccount = (e) => {
      e.stopPropagation();
      accountMenu && accountMenu.classList.contains("is-open") ? closeAccount() : openAccount();
    };
    avatar.addEventListener("click", toggleAccount);
    avatar.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleAccount(e); } });
    document.addEventListener("click", (e) => {
      const act = e.target.closest("#nx-account-menu [data-act]")?.dataset.act;
      if (act) {
        closeAccount();
        if (act === "account") $("btn-account-menu")?.click();
        else if (act === "invite") $("btn-invite-collab")?.click();
        else if (act === "portals") window.switchView && window.switchView("crawler");
        else if (act === "notif") openPanel();
        else if (act === "logout") $("btn-logout")?.click();
      } else if (!e.target.closest("#nx-account-menu")) closeAccount();
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAccount(); });
    window.addEventListener("resize", closeAccount);
  }

  // Onglet « Plus » de la barre mobile : ouvre le menu complet.
  $("nx-more")?.addEventListener("click", () => $("mobile-nav-toggle")?.click());

  /* ─── Raccourcis d'application : /crm?view=… ─── */
  window.addEventListener("load", () => {
    const view = new URLSearchParams(location.search).get("view");
    if (!view || typeof window.switchView !== "function") return;
    setTimeout(() => { try { window.switchView(view); } catch { /* vue inconnue */ } }, 600);
  });

  /* ─── Panneau Notifications ─── */
  const bell = $("btn-notifications");
  let panel, backdrop, pushCfg = null, prefs = null;

  function b64ToBytes(b64) {
    const pad = "=".repeat((4 - (b64.length % 4)) % 4);
    const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
  }

  const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent);
  const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  async function currentSubscription() {
    if (!pushSupported()) return null;
    try {
      const reg = await navigator.serviceWorker.ready;
      return await reg.pushManager.getSubscription();
    } catch { return null; }
  }

  function buildPanel() {
    backdrop = document.createElement("div");
    backdrop.className = "nx-panel-backdrop";
    backdrop.addEventListener("click", closePanel);
    panel = document.createElement("div");
    panel.className = "nx-panel";
    panel.id = "nx-notif-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Notifications");
    panel.innerHTML = `
      <h2>Notifications</h2>
      <p>Soyez prévenu quand une veille se termine ou qu’une opportunité à fort potentiel apparaît.</p>
      <div class="nx-status" id="nx-push-status" aria-live="polite">Vérification…</div>
      <div class="nx-row">
        <div><b>Sur cet appareil</b><span>Notification même quand Veliora est fermé.</span></div>
        <label class="nx-switch"><input type="checkbox" id="nx-push-toggle" aria-label="Notifications sur cet appareil"><i></i></label>
      </div>
      <div class="nx-actions"><button type="button" class="btn btn-secondary btn-sm" id="nx-push-test">Envoyer une notification de test</button></div>
      <div class="nx-row" style="margin-top:1rem">
        <div><b>Briefing du matin par e-mail</b><span>Vos priorités d’appel du jour.</span></div>
        <label class="nx-switch"><input type="checkbox" id="nx-pref-briefing" aria-label="Briefing du matin par e-mail"><i></i></label>
      </div>
      <div class="nx-row">
        <div><b>Alertes opportunités</b><span>Nouveaux vendeurs au-dessus du score choisi.</span></div>
        <label class="nx-switch"><input type="checkbox" id="nx-pref-alerts" aria-label="Alertes opportunités"><i></i></label>
      </div>
      <div class="nx-row">
        <div><b>Score minimum des alertes</b><span id="nx-score-out">80 / 100</span></div>
        <input type="range" id="nx-pref-score" min="50" max="95" step="5" value="80" aria-label="Score minimum des alertes" style="width:130px;accent-color:var(--brand-accent)">
      </div>
      <div class="nx-status" id="nx-mail-status" hidden></div>
      <div class="nx-actions"><button type="button" class="btn btn-secondary btn-sm" id="nx-mail-test">Envoyer un e-mail de test</button></div>`;
    document.body.append(backdrop, panel);

    $("nx-push-toggle").addEventListener("change", (e) => (e.target.checked ? enablePush() : disablePush()));
    $("nx-push-test").addEventListener("click", testPush);
    $("nx-mail-test").addEventListener("click", testMail);
    ["nx-pref-briefing", "nx-pref-alerts"].forEach((id) => $(id).addEventListener("change", savePrefs));
    $("nx-pref-score").addEventListener("input", (e) => { $("nx-score-out").textContent = e.target.value + " / 100"; });
    $("nx-pref-score").addEventListener("change", savePrefs);
  }

  function setStatus(text, kind) {
    const el = $("nx-push-status");
    if (!el) return;
    el.textContent = text;
    el.className = "nx-status" + (kind ? " is-" + kind : "");
  }

  async function refreshPanel() {
    const [cfg, pr, sub] = await Promise.all([call("/push/config"), call("/notifications/prefs"), currentSubscription()]);
    pushCfg = cfg;
    prefs = pr.prefs || {};
    const toggle = $("nx-push-toggle");
    const active = Boolean(sub) && Notification.permission === "granted";
    toggle.checked = active;
    toggle.disabled = false;
    $("nx-push-test").disabled = !active;
    if (!pushSupported()) {
      toggle.disabled = true;
      setStatus(isIos() && !standalone()
        ? "Sur iPhone / iPad : ajoutez d’abord Veliora à l’écran d’accueil (Partager → Sur l’écran d’accueil), puis activez les notifications depuis l’app."
        : "Ce navigateur ne prend pas en charge les notifications push.", "warn");
    } else if (!cfg.available) {
      toggle.disabled = true;
      setStatus("Notifications push indisponibles sur le serveur pour le moment.", "warn");
    } else if (Notification.permission === "denied") {
      toggle.disabled = true;
      setStatus("Notifications bloquées pour ce site : autorisez-les dans les réglages du navigateur, puis revenez ici.", "warn");
    } else if (active) {
      setStatus("Notifications actives sur cet appareil.", "ok");
    } else {
      setStatus("Notifications désactivées sur cet appareil.");
    }
    $("nx-pref-briefing").checked = Boolean(prefs.daily_briefing);
    $("nx-pref-alerts").checked = Boolean(prefs.alerts);
    $("nx-pref-score").value = prefs.min_score || 80;
    $("nx-score-out").textContent = (prefs.min_score || 80) + " / 100";
    const mail = $("nx-mail-status");
    mail.hidden = Boolean(cfg.email_enabled);
    mail.className = "nx-status is-warn";
    mail.textContent = "L’envoi d’e-mails n’est pas encore configuré sur le serveur : ces réglages seront appliqués dès qu’il le sera.";
    $("nx-mail-test").disabled = !cfg.email_enabled;
    const dot = $("nx-bell-dot");
    if (dot) dot.hidden = !active;
  }

  async function enablePush() {
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") { toast("Notifications refusées par le navigateur.", "warning"); return refreshPanel(); }
      if (!pushCfg || !pushCfg.public_key) pushCfg = await call("/push/config");
      const reg = await navigator.serviceWorker.ready;
      const sub = (await reg.pushManager.getSubscription()) ||
        (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(pushCfg.public_key) }));
      const out = await call("/push/subscribe", { subscription: sub.toJSON() });
      if (out.error) throw new Error(out.error);
      toast("Notifications activées sur cet appareil.", "success");
    } catch (err) {
      toast("Activation impossible : " + (err && err.message ? err.message : "erreur inconnue"), "error");
    }
    refreshPanel();
  }

  async function disablePush() {
    try {
      const sub = await currentSubscription();
      if (sub) {
        await call("/push/unsubscribe", { endpoint: sub.endpoint });
        await sub.unsubscribe();
      }
      toast("Notifications désactivées sur cet appareil.", "info");
    } catch { /* déjà désabonné */ }
    refreshPanel();
  }

  async function testPush() {
    const out = await call("/push/test", {});
    toast(out.ok ? "Notification de test envoyée." : (out.error || "Envoi impossible."), out.ok ? "success" : "error");
  }

  async function testMail() {
    const out = await call("/notifications/test", { kind: "briefing" });
    toast(out.ok ? "E-mail de test envoyé." : (out.error || "Aucun e-mail envoyé."), out.ok ? "success" : "error");
  }

  async function savePrefs() {
    const out = await call("/notifications/prefs", {
      daily_briefing: $("nx-pref-briefing").checked,
      alerts: $("nx-pref-alerts").checked,
      min_score: Number($("nx-pref-score").value),
    });
    toast(out.ok ? "Préférences enregistrées." : (out.error || "Enregistrement impossible."), out.ok ? "success" : "error");
  }

  function openPanel() {
    if (!panel) buildPanel();
    panel.classList.add("is-open");
    backdrop.classList.add("is-open");
    bell.setAttribute("aria-expanded", "true");
    refreshPanel().catch(() => setStatus("Impossible de charger l’état des notifications.", "warn"));
  }

  function closePanel() {
    if (!panel) return;
    panel.classList.remove("is-open");
    backdrop.classList.remove("is-open");
    bell && bell.setAttribute("aria-expanded", "false");
  }

  if (bell) {
    bell.addEventListener("click", () => (panel && panel.classList.contains("is-open") ? closePanel() : openPanel()));
    // Pastille verte si l'appareil est déjà abonné.
    currentSubscription().then((sub) => {
      const dot = $("nx-bell-dot");
      if (dot) dot.hidden = !(sub && Notification.permission === "granted");
    });
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", (e) => {
      if (e.data && e.data.type === "PUSH_RECEIVED") toast(e.data.title + (e.data.body ? " — " + e.data.body : ""), "info");
    });
  }

  /* ─── Installation de l'application ─── */
  const DISMISS_KEY = "veliora_install_bar_dismissed";
  window.addEventListener("beforeinstallprompt", () => {
    if (standalone() || localStorage.getItem(DISMISS_KEY) === "1") return;
    const bar = document.createElement("div");
    bar.className = "nx-install";
    bar.innerHTML = `<img src="/vitrine/assets/img/veliora-icon-180.png" alt="" width="38" height="38">
      <div><b>Installer Veliora</b><span>Accès direct, plein écran et notifications.</span></div>
      <button type="button" class="btn btn-sm" id="nx-install-go">Installer</button>
      <button type="button" class="nx-x" id="nx-install-x" aria-label="Fermer">✕</button>`;
    document.body.appendChild(bar);
    setTimeout(() => bar.classList.add("is-open"), 1800);
    const hide = () => { bar.classList.remove("is-open"); setTimeout(() => bar.remove(), 600); };
    $("nx-install-go").addEventListener("click", () => { $("pwa-install-btn")?.click(); hide(); });
    $("nx-install-x").addEventListener("click", () => { localStorage.setItem(DISMISS_KEY, "1"); hide(); });
    window.addEventListener("appinstalled", hide);
  });

  /* ─── Indicateur hors connexion ─── */
  const off = document.createElement("div");
  off.className = "nx-offline";
  off.setAttribute("role", "status");
  off.textContent = "Hors connexion — dernières données enregistrées";
  document.body.appendChild(off);
  const syncOnline = () => off.classList.toggle("is-open", !navigator.onLine);
  window.addEventListener("online", syncOnline);
  window.addEventListener("offline", syncOnline);
  syncOnline();
})();
