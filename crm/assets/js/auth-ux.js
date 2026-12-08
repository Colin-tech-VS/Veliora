/* Veliora — confort de saisie sur la page connexion / inscription :
   afficher / masquer le mot de passe, jauge de robustesse, titres selon l'onglet. */

(function () {
  const EYE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
  const EYE_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M10.6 5.1A10.9 10.9 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.3 4.2M6.5 6.6C3.6 8.5 2 12 2 12s3.6 7 10 7a10.5 10.5 0 0 0 4.3-.9"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';

  document.querySelectorAll('.auth-page input[type="password"]').forEach((input) => {
    const wrap = document.createElement("span");
    wrap.className = "ax-pw";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ax-pw-toggle";
    btn.setAttribute("aria-label", "Afficher le mot de passe");
    btn.setAttribute("aria-pressed", "false");
    btn.innerHTML = EYE;
    btn.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.innerHTML = show ? EYE_OFF : EYE;
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "Masquer le mot de passe" : "Afficher le mot de passe");
    });
    wrap.appendChild(btn);
  });

  function level(pw) {
    if (!pw) return 0;
    let score = 0;
    if (pw.length >= 8) score++;
    if (pw.length >= 12) score++;
    if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
    if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) score++;
    return Math.max(1, score);
  }

  const LABELS = ["", "Trop court ou trop simple", "Correct", "Solide", "Très solide"];
  ["reg-password", "reset-password"].forEach((id) => {
    const input = document.getElementById(id);
    if (!input) return;
    const field = input.closest(".form-field");
    const meter = document.createElement("span");
    meter.className = "ax-strength";
    meter.setAttribute("aria-hidden", "true");
    meter.innerHTML = "<i></i><i></i><i></i><i></i>";
    const label = document.createElement("span");
    label.className = "ax-strength-label";
    label.setAttribute("aria-live", "polite");
    field.appendChild(meter);
    field.appendChild(label);
    input.addEventListener("input", () => {
      const l = level(input.value);
      meter.dataset.level = String(l);
      label.textContent = LABELS[l];
    });
  });

  // Titre de la carte selon le volet affiché.
  const title = document.querySelector(".auth-brand-title");
  const TITLES = {
    login: "Bon retour.",
    register: "Créez votre espace agence.",
    forgot: "Mot de passe oublié ?",
    reset: "Nouveau mot de passe.",
  };
  function syncTitle(name) {
    if (!name) {
      const panel = document.querySelector(".auth-panel.active");
      name = panel ? panel.id.replace("form-", "") : "login";
    }
    if (title) title.textContent = TITLES[name] || "Veliora";
  }
  document.addEventListener("veliora:auth-panel", (e) => syncTitle(e.detail));
  window.addEventListener("load", () => syncTitle());
  syncTitle();
})();
