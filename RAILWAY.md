# Déploiement Railway — document de suivi

> À relire en premier à chaque reprise du dossier Railway, et à mettre à jour à chaque passage.

## État (dernière mise à jour : 2026-12-08)

| Élément | Valeur |
|---|---|
| Projet Railway | `Veliora` — id `0de967f3-d203-44b3-a0ba-36b5f63a6476` |
| Environnement | `production` — id `682d57ff-1f2c-463b-9e6c-d06255555b9e` |
| Service | `web` — id `904a0479-44d6-410b-9383-3a8da4342b5b` |
| URL publique | https://web-production-75f8d134.up.railway.app |
| Volume | `web-volume` monté sur `/data` (SQLite + sauvegardes) |
| Dépôt source | `Colin-tech-VS/Veliora` |
| Branche auto-déployée | `main` |
| Région | `sfo` (défaut Railway ; envisager `europe-west4` avant d'y mettre des données) |
| Port | `PORT=8080` (domaine Railway ciblé sur 8080) |

## Comment ça marche

- `railway.json` : build par `Dockerfile`, healthcheck `/api/health` (300 s), redémarrage `ON_FAILURE`.
- `Dockerfile` : `python:3.12-slim` + `requirements.txt` + Chromium Playwright
  (`playwright install --with-deps chromium`) + `xvfb`. Démarre Gunicorn avec la
  même commande que le `Procfile` (Scalingo).
- `libatomic1` est requis par le Node embarqué de Playwright sur l'image slim
  (sans lui : `libatomic.so.1: cannot open shared object file` au build).
- Auto-déploiement : chaque push sur la branche connectée déclenche build + déploiement.
- Pas de phase `release` : l'init base se fait au boot (`gunicorn.conf.py` → `ensure_db_ready`).
  Ne pas utiliser `preDeployCommand` avec SQLite : les volumes n'y sont pas montés.

## Variables

- 72 variables posées : valeurs non vides de `scalingo.json`, plus
  `VELIORA_DB_PATH=/data/propscout.db`, `APP_PUBLIC_URL`, `SITE_URL` (URL Railway),
  `PORT=8080`, `FLASK_SECRET_KEY` (générée aléatoirement, propre à Railway).
- **Non posées (secrets que seul le propriétaire possède)** — à ajouter dans
  Railway → service `web` → Variables :
  - `DATABASE_URL` (Supabase) — sans elle l'app tourne sur une base **SQLite vide** dans le volume
  - `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID`
  - `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`
  - `SUPPORT_EMAIL`, `LEGAL_SIRET`, `LEGAL_ADDRESS`, `LEGAL_HOSTING`, `LEGAL_EMAIL`, `DEMO_BOOKING_URL`
  - selon usage : `CRAWL_PROXIES`, `STREAMESTATE_API_KEY`, `YOUSIGN_API_KEY`, `OLLAMA_*`, `WATERMARK_AI_*`

## Vérifié

- Build Docker local OK (image ≈ 2,1 Go), conteneur lancé avec volume `/data` :
  `/api/health`, `/`, `/crm`, `/offre`, `/estimation` → 200 ; base SQLite créée dans
  le volume ; Chromium Playwright se lance.

- 2026-12-08 : premier déploiement Railway `SUCCESS` (build ≈ 100 s) ; en ligne,
  `/api/health`, `/`, `/crm`, `/crm/auth`, `/offre`, `/estimation` → 200 ; `has_browser: true`.
- Auto-déploiement confirmé : un push sur la branche connectée relance build + déploiement.

- Note : un push sur `main` déclenche aussi le workflow `Deploy OVH` (sauf changements `.md` / `docs/` seuls).

## Reste à faire

- [x] Fichiers de déploiement fusionnés dans `main`, déclencheur Railway basculé sur `main` (2026-12-08).
- [ ] Ajouter les secrets ci-dessus dans Railway (au minimum `DATABASE_URL` pour retrouver les données de prod).
- [ ] Si Railway remplace Scalingo/OVH : domaine `veliora.fr` (Railway → Networking → Custom domain),
      mettre à jour `APP_PUBLIC_URL` / `SITE_URL`, et le webhook Stripe.
- [ ] Attention : deux instances sur la même base Supabase = garder `CRAWL_AUTO_START=false`
      sur l'une des deux pour ne pas doubler la veille.
