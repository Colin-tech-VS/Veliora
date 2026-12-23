# Déploiement Railway — document de suivi

> À relire en premier à chaque reprise du dossier Railway, et à mettre à jour à chaque passage.

## État (dernière mise à jour : 2026-12-08, passage 3 — refonte vitrine + Postgres + Stripe)

| Élément | Valeur |
|---|---|
| Projet Railway | `Veliora` — id `0de967f3-d203-44b3-a0ba-36b5f63a6476` |
| Environnement | `production` — id `682d57ff-1f2c-463b-9e6c-d06255555b9e` |
| Service | `web` — id `904a0479-44d6-410b-9383-3a8da4342b5b` |
| URL publique | https://web-production-75f8d134.up.railway.app |
| Base de données | service Railway `Postgres` — id `b9d695ea-d2b2-4e83-a3c7-88937e3f305c`, image `ghcr.io/railwayapp-templates/postgres-ssl:17`, volume `postgres-volume` sur `/var/lib/postgresql/data` |
| Lien web → base | `DATABASE_URL=${{Postgres.DATABASE_URL}}` (réseau privé `postgres.railway.internal`) ; schéma créé au boot via `VELIORA_AUTO_SCHEMA=true` |
| Volume web | `web-volume` monté sur `/data` (ancien SQLite, plus utilisé ; sert aux sauvegardes/fichiers) |
| Dépôt source | `Colin-tech-VS/Veliora` |
| Branche auto-déployée | `main` |
| Région | `europe-west4-drams3a` (Pays-Bas) pour `web` et `Postgres` |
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
- [ ] Ajouter les secrets Stripe / SMTP ci-dessus dans Railway (la base est déjà branchée).
- [ ] Stripe : créer le webhook `https://<domaine>/api/billing/webhook` (événements `checkout.session.completed`,
      `customer.subscription.created/updated/deleted`, `invoice.paid`, `invoice.payment_failed`) et poser `STRIPE_WEBHOOK_SECRET`.
      Tant que `STRIPE_SECRET_KEY` est vide, le paiement est désactivé et les nouvelles agences sont actives sans payer.
- [ ] Base Railway neuve (vide) : migrer les données Supabase si besoin (`pg_dump` → `psql`), non fait.
- [ ] Si Railway remplace Scalingo/OVH : domaine `veliora.fr` (Railway → Networking → Custom domain),
      mettre à jour `APP_PUBLIC_URL` / `SITE_URL`, et le webhook Stripe.
- [ ] Attention : deux instances sur la même base Supabase = garder `CRAWL_AUTO_START=false`
      sur l'une des deux pour ne pas doubler la veille.

## Passage 3 (2026-12-08) — ce qui a changé

- **Vitrine refaite** : nouvelle couche `vitrine/assets/css/veliora-2026.css` (chargée après `vitrine.css`
  sur les 5 pages) — polices Fraunces + Manrope, navigation flottante, boutons, pied de page ;
  `vitrine/index.html` réécrit (classes `.hx-*`) + `vitrine/assets/js/home.js` (calculateur de
  rentabilité, FAQ). Les identifiants lus par `vitrine.js` (prix, support, démo) sont conservés.
  Le CRM a été refait au passage 4.
- **Stripe réparé** (`crm/billing/stripe_service.py`) : avec stripe-python 17, `StripeObject` n'est plus
  un dict → le webhook et le retour Checkout plantaient. Conversion en dict (`_plain`), fin de période
  lue sur les items, abonnement d'une facture lu dans `parent`, `customer_update` pour un client existant,
  e-mails de bienvenue envoyés une seule fois. `stripe` borné `<18`. Tests : `tests/test_billing_stripe.py`.
- **Estimation réparée** : erreur de syntaxe dans `vitrine/assets/js/estimation-lp.js` (ligne 552) qui
  bloquait tout le script de la page `/estimation`.
- **PostgreSQL standard validé** en local (Docker) : création du schéma (26 tables), inscription, connexion.

## Passage 4 (2026-12-08) — CRM, inscription, notifications, webapp

- **Page connexion / inscription** (`crm/auth.html`) : mise en page en deux colonnes (panneau de marque
  animé + carte), couche `crm/assets/css/auth-2026.css` (classes `.ax-*`) et `crm/assets/js/auth-ux.js`
  (afficher le mot de passe, jauge de solidité, titre par onglet). La logique d'inscription est inchangée.
- **CRM** (`crm/index.html`) : couche `crm/assets/css/app-2026.css` (`.nx-*`, chargée après `mobile.css`)
  + `crm/assets/js/shell-2026.js`. Sur ordinateur la barre latérale devient une barre flottante en pilule
  avec menus déroulants ; sur mobile, en-tête clair + barre d'onglets flottante. Les vues internes gardent
  leur structure (seules couleurs / polices / cartes changent via les variables CSS).
- **Notifications** : cloche dans l'en-tête → panneau (push sur cet appareil, briefing e-mail, alertes,
  score minimum, envois de test). Push réel via Web Push : `crm/notifications/push.py`, routes
  `/api/push/config|subscribe|unsubscribe|test`, tables `push_subscriptions` et `app_kv`.
  Clés VAPID générées et stockées en base automatiquement (optionnel : `VAPID_PUBLIC_KEY` /
  `VAPID_PRIVATE_KEY` dans Railway). Envoi en fin de veille (`crawler/engine.py`) et pour les alertes
  d'opportunités (`crm/notifications/service.py`). Dépendance `pywebpush`. Tests : `tests/test_push_notifications.py`.
  Les e-mails (briefing, alertes) attendent toujours les variables SMTP.
- **Webapp installable** : `crm/manifest.webmanifest` (portée `/crm`, raccourcis, icônes PNG),
  `crm/sw.js` (cache `veliora-crm-v11`, réception des push, clic → ouvre la bonne vue), bandeau
  d'installation et indicateur hors ligne. `vitrine/assets/js/home.js` ne désinscrit plus le service worker du CRM.
  iPhone : les push n'arrivent qu'après « Ajouter à l'écran d'accueil ».
- **Bug corrigé** : `/api/bootstrap` renvoyait 500 (`row_scalar` recevait un curseur) — `velora_db/connection.py`
  et `crawler/storage.py`.
- Non vérifié : réception réelle d'un push sur un téléphone (impossible en navigateur de test sans service
  push) ; le chiffrement et l'appel au service sont couverts par les tests.

## Passage 5 (2026-12-08) — simplification demandée

- **Lignes dorées retirées** : bordures d'accent dorées (haut / gauche des blocs) supprimées dans
  `crm/assets/css/styles.css`, `mobile.css`, `vitrine/assets/css/vitrine.css`, `annonces.css`, `crm/auth.html`.
  Ne pas en remettre : l'utilisateur n'en veut pas. Bloc actif = contour ardoise ou fond, jamais de filet doré.
- **En-tête CRM simplifié** (`app-2026.css` section « Passage 5 », `shell-2026.js`) : il ne reste que
  titre · recherche · cloche · avatar. L'avatar ouvre un menu (compte et export, inviter, portails,
  notifications, déconnexion) qui déclenche les anciens boutons, masqués en CSS. Sur ordinateur, cloche + avatar
  sont déplacés dans la barre de navigation (une seule barre, entrées en texte seul). Sur mobile, la recherche
  se déplie avec la loupe, le bouton menu est remplacé par l'onglet « Plus » de la barre du bas
  (Briefing · Prospects · Portails · Pipeline · Plus).
- **Tableau de bord allégé** : `#ux-workflow` et les encarts `.onboarding-spot` masqués (le bandeau
  « Premiers pas » suffit).
- **Méga menu du site public** : bouton « Produit » dans la navigation des 5 pages (`.hx-mega*` dans
  `veliora-2026.css`, logique dans `vitrine/assets/js/vitrine.js`) ; accordéon sur mobile.

## Passage 6 (2026-12-08) — veille automatique et données clés

- **Veille automatique** : `CRAWL_AUTO_START` vaut désormais `true` par défaut (`crawler/config.py`) — la
  boucle de fond lance une veille par agence sans clic. Une première veille part aussi dès l'inscription
  (`_start_first_crawl` dans `app.py`, coupable avec `CRAWL_ON_SIGNUP=false`). Pour couper sur une instance
  (deux serveurs sur la même base) : `CRAWL_AUTO_START=false`.
- **Données clés** (`crm/leads/key_facts.py`, branché dans `crawler/storage.py::_row_to_lead`) : chaque
  prospect porte `key_facts` (surface, prix, prix au m², valeur de marché = médiane DVF × surface avec
  fourchette ± 8 %, écart en € et %, marge de négociation, téléphone normalisé mobile / fixe, e-mail validé,
  précision d'adresse exacte / rue / approximative / commune, qualité des données /100, champs manquants)
  ainsi que `price_m2`, `data_quality`, `relevance`. Aucune valeur inventée : donnée absente = `None`.
- **Pertinence** : `relevance` = 75 % Score Mandat + 25 % qualité des données, plafonné à 60 sans contact
  direct. La liste Prospects est triée dessus (`kfCompareRelevance`).
- **Affichage** : `crm/assets/js/key-facts.js` (chargé avant `app.js`) — bloc « Données clés » dans la
  fiche, téléphone / e-mail cliquables et prix au m² dans la liste. Styles `.kf-*` dans `app-2026.css`.
- Railway : variable `CRAWL_AUTO_START` passée à `true` sur le service `web` (2026-12-08) ; `/api/health` renvoie `auto_start: true`.
- Tests : `tests/test_key_facts.py`. L'extraction elle-même (`crawler/extractors.py`) n'a pas été modifiée.
- Non vérifié : une veille réelle sur les portails depuis Railway (blocages anti-robot possibles ;
  des proxys résidentiels `CRAWL_PROXIES` améliorent nettement le taux de réussite).

## Passage 7 (2026-12-08) — veille sans Decodo (mode prudent)

- L'utilisateur ne veut pas (pour l'instant) de proxies résidentiels et n'a qu'un téléphone : pas de worker local.
  La veille sort par l'adresse du serveur Railway, jamais par celle des utilisateurs du CRM.
- `crawler/prudent.py` : actif tant que `CRAWL_PROXIES` est vide (coupable : `CRAWL_PRUDENT_MODE=false`).
  Portails ouverts d'abord ; portails protégés (LBC, PAP, SeLoger…) en dernier, une tentative par fenêtre de
  6 h, doublée après chaque passage sans résultat (max 48 h), remise à 6 h dès qu'ils répondent. Table
  `crawl_cooldowns`. Branché dans `crawler/engine.py::_job_scan_all` (veille uniquement, pas les crawls manuels).
- Cadence par défaut de la veille : 30 min sans proxies résidentiels (5 min avec). `CRAWL_BACKGROUND_INTERVAL_SEC` prime.
- Railway : `CRAWL_BACKGROUND_INTERVAL_SEC` passée de 300 à 1800 sur le service `web`.
- `/api/health` → `background_crawl.prudent_mode`. Tests : `tests/test_prudent_mode.py`.
- Prix au m² ajouté sur les cartes mobiles de la liste Prospects.

## Passage 8 (2026-12-16) — veille sans annonces : proxys gratuits en panne

- Symptôme : la veille tournait mais 0 annonce. Journaux Railway : `ERR_PROXY_CONNECTION_FAILED` /
  `ERR_TIMED_OUT` sur presque chaque page — le pool de proxys publics gratuits ne répond pas.
- Correctif : `CRAWL_AUTO_FREE_PROXIES` vaut `false` par défaut (`crawler/config.py`) → sites ouverts
  crawlés en connexion directe depuis le serveur, à la cadence du mode prudent. Variable posée aussi sur Railway.
- Pour diagnostiquer : journaux du déploiement via l'API Railway (`deploymentLogs`), filtrer `crawler.`.

## Passage 9 (2026-12-16) — veille sans annonces : ciblage et pages de résultats

Causes trouvées en rejouant la veille en local sur une vraie commune (Chaville) :

- **Ordre des sources** (`crawler/storage.py::_source_sort_key`) : les portails protégés puis des sites
  nationaux par ordre alphabétique passaient avant les portails qui savent chercher par ville. Désormais :
  portails ouverts par ville (`OPEN_CITY_PORTAL_ORDER` : ParuVendu, Ouest-France Immo, LeSiteImmo, Superimmo,
  EtreProprio) → sites de particuliers → sites ajoutés par l'agence → reste → portails protégés en dernier
  (en premier seulement si `CRAWL_PROXIES` est renseigné).
- **ParuVendu** : l'adresse de recherche par ville était fausse (404). Bonne forme :
  `/immobilier/vente/{ville}-{code postal}/` avec la barre finale (`crawler/city_urls.py`). Les liens suivis
  sont limités aux vraies annonces (`strict_patterns=True` dans `crawler/adapters.py`, respecté aussi par
  `crawler/discovery_pipeline.py`) : plus de pages d'agences, de voitures ni de « prix au m² ».
- **Blocages** : la page « trafic inhabituel » de ParuVendu est reconnue (`crawler/antibot.py`). En mode
  prudent, dès qu'un portail refuse une page on n'insiste pas (`crawler/prudent.py` : `note_block`,
  `should_stop_source`, `CRAWL_PRUDENT_STOP_AFTER_BLOCKS`=2) et il est mis en pause comme un portail protégé.
- **Cartes de résultats** (`crawler/list_cards.py`, nouveau) : prix, surface, ville, type, photo sont lus
  sur la page de liste (1 requête = toutes les annonces de la page). Utilisé quand la fiche est refusée,
  jugée incohérente, ou au-delà du quota de fiches détaillées par portail et par passage
  (`CRAWL_PRUDENT_DETAILS_PER_SOURCE`, 6 par défaut). Une annonce déjà complète dont le prix n'a pas bougé
  n'est pas rechargée. Les annonces issues d'une carte n'ont pas encore de téléphone : il est récupéré
  aux passages suivants, quelques fiches à la fois.
- **Ville** : si l'adresse de la fiche contient `ville-codepostal` (ex. `/chaville-92370/`), elle fait foi
  (`engine._url_names_target_city`) — LeSiteImmo était rejeté « hors zone » à tort.
- La lecture des cartes vaut aussi pour le bouton « Lancer » (crawl manuel), pas seulement la veille.
  Après un refus, on ne relance ni le navigateur ni la « 2e lecture » (c'était plusieurs minutes perdues par fiche).
- Validé en local sur Chaville : 27 annonces ParuVendu en ~7 min (6 fiches lues + 21 cartes), toutes avec
  prix, surface, ville, code postal. Téléphone : 0 sur ParuVendu (masqué derrière un formulaire).
- À vérifier au prochain passage : comparatif DVF non calculé pendant le test local ; LeSiteImmo (fiches
  jugées « incohérentes », désormais rattrapées par la carte) ; Superimmo (adresse ville à corriger :
  `/achat/ile-de-france/hauts-de-seine/chaville-92370`) ; jeux ADEME DPE renvoient 404 (identifiants changés).
- Tests : `tests/test_crawl_targets.py` (adresses, motifs, ordre, cartes, quota).
- Limite connue : depuis une adresse de centre de données (Railway), ParuVendu peut afficher son captcha
  après quelques fiches ; la liste reste lisible, d'où le repli sur les cartes. Leboncoin, PAP, SeLoger
  restent inaccessibles sans proxies résidentiels.

## Passage 10 (2026-12-16) — plus aucune rue inventée (demande explicite de l'utilisateur)

- **Règle** : une rue n'apparaît que si elle vient de l'annonce ou d'un rapprochement de données (DPE/BAN).
  Sinon l'adresse reste vide et le CRM affiche la commune. Ne jamais réintroduire de repli.
- Supprimé dans `crawler/address_quality.py` : la liste de rues génériques (`synthesize_approx_street`) et la
  rue tirée du centre de la commune (`_street_from_ban_geocode`). `crm/maps/service.py::_best_street_from_coords`
  ne renvoie plus rien (les coordonnées viennent souvent du centre-ville).
- Marqueur : une rue estimée par les données porte désormais « (rue estimée) » (`APPROX_MARKER`). L'ancien
  « (approx.) » (`LEGACY_APPROX_MARKER`) désigne les rues inventées : elles sont effacées de la base à chaque
  démarrage (`purge_invented_streets`, journal « Adresses inventées effacées »).
- Tests : `tests/test_address_quality.py`.

## Passage 11 (2026-12-16) — refonte du tableau de bord après connexion (« Accueil »)

- Demande : « revoie complètement le design de la partie après connexion, le dashboard client (plus UX friendly) ».
- `crm/index.html` : `#view-dashboard` entièrement restructuré (classe `.dx`), une seule colonne de lecture :
  bonjour + phrase de synthèse + 2 boutons → 3 chiffres du jour → état de la veille en clair → priorité n°1 →
  liste « À appeler en priorité » (6 lignes, filtres en pastilles) → Alertes / Mes portails / Activité →
  « Votre mois » (si données) → « Comment ça marche » (4 étapes, masquable).
  Les identifiants attendus par `app.js` sont conservés (`radar-*`, `roi-*`, `activity-feed`, `source-chart`, `crm-howto`).
- Nouveaux fichiers : `crm/assets/css/dashboard-2026.css` (chargé après `app-2026.css`),
  `crm/assets/js/dashboard-2026.js` (raccourcis + bandeau de veille via `/api/crawler/status`).
- `crm/assets/js/app.js` : `renderRadarBriefing` (salutation, synthèse, lignes `dx-row`, `dxLeadFacts`), états vides
  rédigés, « Mes portails » limité aux portails productifs, vue renommée « Accueil » (ex-« Briefing »).
- Bruit retiré : bandeau des modes (`#product-modes`) et légende de parcours (`#ux-workflow`) masqués ;
  widget flottant de veille masqué sur l'accueil ; plus de messages empilés à la reprise d'une veille.
- Correctif annexe : `crm/ai/storage.py::ensure_ai_tables` protégé par un verrou (erreur 500 sur
  `/api/ai/conversations` juste après un démarrage, vue dans les journaux Railway).
- Vérifié par captures (390 px et 1440 px) : pas de débordement horizontal, aucune erreur console,
  clic sur une ligne → fiche ouverte. Cache hors ligne : `veliora-crm-v17`.
- Reste possible : appliquer le même langage (`.dx-*`) aux vues Prospects, Portails, Pipeline.

## Passage 12 (2026-12-16) — « la veille s'est arrêtée » + qualité de collecte

Constat dans les journaux Railway (3 h de veille) : après le premier passage ParuVendu, un cycle durait
1 h 45 et ne rapportait rien — 276 tentatives sur `annoncesjaunes.fr` (nom de domaine introuvable), 253 sur
`acheter-louer.fr` (délai dépassé), et 8 à 15 min perdues par portail qui refuse le serveur.

- `crawler/host_health.py` (nouveau) : coupe-circuit par site. 2 échecs réseau (`CRAWL_HOST_FAILS_BEFORE_PAUSE`)
  → site mis de côté 6 h (`CRAWL_HOST_PAUSE_SEC`), le portail en cours est quitté (`prudent.note_source_down`)
  et mis en pause. Branché dans `crawler/browser.py::fetch_page`.
- `ParuVenduAdapter` (`crawler/adapters.py`) : lecture dédiée — code postal/prix/surface (couche de données de
  la page), ville (titre), agence nommée ou particulier (méta description), date de mise à jour.
  L'ancienne lecture produisait des parasites (« tel:$1 », nom « bre de pièces »).
- `LeSiteImmoAdapter` : agence lue dans le titre ; motif d'annonce strict (plus de pages de catégorie
  enregistrées comme annonces).
- `crawler/extractors.py::apply_structured_listing_data` : données schema.org publiées par les sites (commune,
  code postal, rue, surface, prix, photo), pour tous les adaptateurs. `_drop_junk_contacts` : un téléphone
  ou un nom douteux vaut « inconnu ».
- `engine._url_names_target_city` : fonctionne même sans code postal d'agence.
- Cartes : l'agence est lue sur la carte ParuVendu (logo « pro : … ») ; une carte n'est enregistrée que si sa
  commune est prouvée (carte ou adresse de la fiche) — Ouest-France enregistrait des annonces hors zone.
- Validé en local (Chaville, 8 min) : 49 annonces ParuVendu, toutes avec prix, surface, commune, code postal,
  photo ; 48 identifiées comme agences avec leur nom, 1 sans agence. Aucune adresse inventée.
- Tests : `tests/test_crawl_quality.py`.
- **Téléphone ParuVendu** : le numéro est chiffré dans la page et affiché par leur script après clic
  (protection anti-collecte). Décision : on ne le décode pas. Les annonces ParuVendu sont surtout des agences.
- État des portails depuis un serveur (sans proxies résidentiels), testé le 16/12 : ParuVendu OK, LeSiteImmo OK ;
  Ouest-France Immo et AVendreALouer 403 ; Superimmo 503 ; Maison&Appartement 502 ; Notaires 404 (adresse à
  revoir) ; EtreProprio répond mais sans recherche par ville (liste nationale) ; BienIci = application
  JavaScript, aucun lien. Leboncoin/PAP/SeLoger : proxies résidentiels obligatoires.

## Passage 13 — site public : présentation de l'Accueil (16/12, NON POUSSÉ)

- Demande : le site public doit expliquer le fonctionnement du tableau de bord et ses avantages.
- `vitrine/index.html` : nouvelle section `#accueil` (entre « Comment ça marche » et « Produit ») — aperçu
  fidèle de l'Accueil (phrase du jour, 3 chiffres, état de la veille, priorité n°1, lignes avec €/m²) et
  6 avantages. Styles `.hx-dash*` à la fin de `vitrine/assets/css/veliora-2026.css` (`?v=4` sur toutes les pages).
- Textes remis à jour (index, offre, legal) : « Briefing » → « Accueil », « collez vos URLs » → « indiquez
  votre ville, la veille démarre seule », « ~5 min » → « plusieurs fois par jour ».
- Vérifié : captures 390 px et 1440 px, pas de débordement, pas d'erreur JS ; suite de tests OK.
- **À décider par le client** : la bande des portails cite encore Leboncoin, PAP, SeLoger (inactifs sans
  proxies résidentiels). Non modifié.
- **Bloc de veille en arrière-plan sur téléphone** : il passait sur la barre de navigation. Dans
  `crm/assets/css/app-2026.css` (bloc `max-width: 900px`) : `.crawl-dock`, `.script-dock`, `.script-panel`
  remontés à 92 px du bas ; le bloc devient une petite pastille (titre, étape, barre, croix — 230 × 62 px).
  Mesuré à 390 px : 20 px d'écart avec la barre. `app-2026.css?v=5`, cache `veliora-crm-v18`.
- **Vue en direct de la veille** (écran « Veille en cours ») : on ne voyait qu'une bande de 112 px, et la vue
  disparaissait dès que le robot faisait une pause (image périmée après 12 s, relevé toutes les 5 s).
  - `crawler/browser.py` : `_wait_page_styled` (attend les feuilles de style, 2,5 s max, une fois par page)
    avant la capture ; `live_page_label` + fichier `data/crawl_live.url` (site + chemin, sans paramètres).
  - `app.py::/api/crawler/live-frame` : vue gardée 3 min ; en-têtes `X-Live-State` (new/same/none),
    `X-Live-Stamp`, `X-Live-Age`, `X-Live-Url` ; `?since=` évite de renvoyer la même image.
  - `crm/assets/js/app.js` : relevé toutes les 2 s, pastille « ● EN DIRECT » si la vue a moins de 15 s,
    sinon « Vue il y a N s » ; l'adresse réelle s'affiche dans la barre. `app-2026.css` : page entière
    aux proportions 1366 × 900. `app.js?v=98`, `app-2026.css?v=6`, cache `veliora-crm-v19`.
  - Tests : `tests/test_live_frame.py` (113 tests OK). Vérifié en local avec une vraie capture du robot.
  - Limites : pas de vue quand une page est lue sans navigateur ; le fichier de capture est commun à
    toutes les agences (pages publiques d'annonces uniquement).
- **Fiche d'un bien sur téléphone** : c'était une demi-feuille où le contenu n'avait que 345 px sur 844
  (les boutons prenaient la moitié de l'écran) et 52 textes sous 13 px. Dans `app-2026.css` (bloc
  `max-width: 900px`, sélecteur `#lead-drawer`) : plein écran, contenu 664 px, aucun texte sous 13 px,
  barre d'actions réduite à une ligne de statuts défilante + « Appeler » / « Plus d'actions » (le reste
  s'ouvre avec ce bouton, via `:has(#drawer-actions-secondary.open)`). Liseré bronze du bloc
  « Rapprochement » retiré. `app-2026.css?v=7`, cache `veliora-crm-v20`.
- **Passage 13 poussé sur `main`** (commit 9989ef7) à la demande du client ; la fiche plein écran est en
  commit local, non poussée.
- **Consigne du client : ne rien pousser avant son accord** (un push redémarre l'appli et coupe la veille
  en cours ; elle repart seule au démarrage). Commit local uniquement.

## Passage 14 — assistant IA : OVHcloud AI Endpoints à la place de Groq (16/12, NON POUSSÉ)

- Demande : remplacer Groq par un modèle ouvert servi par l'API OVH, bien adapté au site.
- `crm/ai/config.py` : `DEFAULT_AI_PROVIDER = "ovh"` ; clé lue dans `AI_API_KEY` ou
  `OVH_AI_ENDPOINTS_ACCESS_TOKEN` ; `AI_FALLBACK_MODEL`.
- `crm/ai/providers/openai_compat.py` : fournisseur `ovh` (base
  `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1`), modèle `Mistral-Small-3.2-24B-Instruct-2506`
  (français, rapide, 131 000 jetons de contexte), secours `Meta-Llama-3_3-70B-Instruct` sur 429 / 404 / 5xx /
  réseau, uniquement tant qu'aucun texte n'a été affiché. Une clé refusée (401/403) n'est pas réessayée.
  Groq reste déclaré pour ne pas couper une installation encore réglée sur `AI_PROVIDER=groq`.
- `crm/ai/context.py` : chaque annonce transmise à l'assistant porte surface, €/m² calculé, vendeur,
  présence d'un téléphone, écart au marché ; nouvelle section « Données — règles absolues » (ne rien
  inventer, écran « Accueil », veille automatique).
- `crawler/ai_discovery.py` suit le même fournisseur par défaut.
- Tests : `tests/test_ai_ovh.py` (126 tests OK). **Vérifié avec la vraie clé OVH** (variable `OVH_API_KEY`
  de l'environnement de travail, jamais affichée) : clé acceptée, modèle présent, premier mot en 0,8 s,
  réponse en 1,5 s. Ce test a révélé des accents cassés (« numÃ©ro ») : le flux est maintenant lu en UTF-8.
  Non testé : l'assistant complet dans le CRM avec le vrai portefeuille.
- Noms de clé acceptés : `AI_API_KEY`, `OVH_AI_ENDPOINTS_ACCESS_TOKEN`, `OVH_API_KEY`.
- **À faire par le client dans Railway** : `AI_PROVIDER=ovh` et `AI_API_KEY=<jeton OVH>`. Tant que
  `AI_PROVIDER=groq` y est défini, l'assistant reste sur Groq.

## Passage 15 — croisement interne des annonces d'un même bien (16/12, NON POUSSÉ)

- Demande : croiser les données (y compris internes) pour trouver téléphone et adresse précise.
- `crawler/storage.py` : `_attach_twin_facts` (appelé par `_annotate_dedup`) — pour chaque fiche, liste le
  téléphone, l'e-mail et l'adresse avec numéro de voie **publiés sur une autre annonce du même bien**
  (champ `_twins`, calculé à la lecture, rien n'est recopié en base). Gardes : même empreinte
  (code postal + surface + prix), adresses non contradictoires, même type de transaction, même nombre de
  pièces (`_rooms_hint` : champ ou titre « T3 », « 5 pièces », « studio »).
- `crm/assets/js/key-facts.js` : bloc « Même bien, autre annonce » dans les données clés, avec la
  provenance (portail, agence, lien) et la mention « à confirmer ». `key-facts.js?v=4`,
  `app-2026.css?v=8`, cache `veliora-crm-v21`.
- Tests : `TwinFactsTests` dans `tests/test_crawl_quality.py` (129 tests OK). Vérifié en capture mobile.
- **Limite décidée** : pas de recherche du numéro personnel d'un particulier sur internet (RGPD) ; seuls
  les numéros publiés dans une annonce ou le numéro public d'une agence sont utilisés.
- Constat : la table `leads` n'a ni colonne `rooms` ni `agency_name` (l'agence est dans `agency`).
- Production (logs du 16/12) : `Veliora IA : provider=groq … key=(vide)` — l'assistant n'a aucune clé en
  production ; passer à OVH ne casse donc rien.
- À faire ensuite : rebrancher les diagnostics ADEME (identifiants de jeux de données changés, 404).

## Passage 16 — adresse exacte par le diagnostic énergétique (16/12, NON POUSSÉ)

- Demande : trouver l'adresse exacte du bien. Pas de numéro d'agence. Numéro de particulier : légal seulement.
- Panne réparée : `crawler/address_match/sources.py` pointait sur des jeux ADEME disparus (404).
  Nouveaux jeux : `dpe03existant`, `dpe02neuf` ; le champ `code_insee_commune_actualise` n'existe plus (400).
- Nouveau : recherche stricte « signature » (consommation ±1, émissions ±1, surface ±2 m² dans la commune).
  `resolver._signature_match` : une seule adresse → `precision = "dpe_identique"`, confiance 95 (88 sans
  émissions). Plusieurs adresses → aucune n'est retenue.
- Correction d'un risque existant : quand plusieurs adresses étaient à égalité, l'ancienne logique en
  désignait une avec une note de 100. Désormais égalité (`TIE_MARGIN = 4`) = pas de rue affichée
  (`AMBIGUOUS_MAX_SCORE = 30`, sous le seuil de `street_from_resolution`).
- `features.py` : lecture de « kWhEP/m².an », « kgeqCO2/m².an », « kg CO₂ ».
- Tests : `tests/test_dpe_address.py` (137 tests OK). Mesure réelle sur 20 diagnostics de Chaville :
  14 bonnes adresses affichées, 6 sans rue (ambiguës ou sans numéro), 0 fausse. Mesure optimiste : les
  chiffres venaient du diagnostic lui-même ; une annonce peut les arrondir ou ne pas les afficher.
- Limite : il faut que la fiche de l'annonce ait été lue (pas seulement la carte de la liste) pour avoir
  la consommation. En mode prudent, 6 fiches par portail et par passage.
- Idée du client à étudier : départager les adresses candidates en comparant la photo extérieure de
  l'annonce avec des vues de rue (modèle de vision OVH ; images libres Panoramax plutôt que Google).

## Passage 17 — départage des adresses par les vues de rue (16/12, NON POUSSÉ)

- Passage 16 poussé sur `main` (commit ad55ac3), déploiement réussi à 20:00 UTC.
- Demande : comparer la photo extérieure de l'annonce avec des vues de rue.
- `crawler/address_match/street_view.py` (nouveau) : vues de rue **Panoramax** (licence ouverte, pas Google),
  recadrées vers l'adresse visée (`facade_view`, vues à 360°) ; modèle de vision OVH
  (`AI_VISION_MODEL`, défaut `Qwen2.5-VL-72B-Instruct`). `decide` compare 2 à 4 adresses candidates, deux
  fois dans un ordre différent ; la réponse n'est gardée que si elle est identique et nette (≥ 75).
- `queue.resolve_and_store_lead_address` appelle `refine_resolution` seulement quand aucune adresse n'est
  retenue. Résultat : `precision = "vue_de_rue"`, confiance 65 → affiché « Rue estimée, à confirmer ».
- Réglages : `STREET_VIEW_MATCH=off` pour couper, `STREET_VIEW_MAX_PER_DAY` (150). Actif seulement si une
  clé OVH est configurée (`AI_API_KEY` / `OVH_API_KEY`) — **sans clé en production, rien ne se lance**.
- Tests : `tests/test_street_view.py` (145 tests OK). Essai réel sur 6 maisons de Chaville : 1 reconnue
  (la bonne), 5 sans réponse, 0 fausse. Essai optimiste et étroit : la « photo d'annonce » était une autre
  vue de rue de la même maison. Non testé sur de vraies photos d'annonces.
- Constat : `api-adresse.data.gouv.fr` coupe la connexion depuis le bac à sable (non vérifié en production).
- **Mis en ligne le 16/12 à 20:13 UTC** (commit be0f3b5 sur `main`). Variables Railway réglées à la demande
  du client : `AI_PROVIDER=ovh` et `AI_API_KEY` (clé OVH, jamais affichée). Logs : `provider=ovh`, clé
  présente, veille redémarrée. Reste à confirmer par le client : l'assistant répond dans le CRM.

## Passage 18 — Démo vidéo sur le site public (en ligne le 16/12, commit 5daa860 sur main)

- Demande : plus de `mailto` pour la démo, une vraie vidéo d'utilisation du CRM avec mise en situation et voix.
- `vitrine/assets/video/demo-crm.mp4` (1 min 26, 1280×720, 3,3 Mo) + `.vtt` (sous-titres) + `.jpg` (affiche).
  C'est un **enregistrement d'écran du vrai CRM** (données fictives, agence « Agence des Coteaux », Claire),
  voix de synthèse française (Piper, voix `fr_FR-siwis`). **Pas de personne filmée** : impossible avec nos outils.
- Site : nouvelle section `#demo` dans `vitrine/index.html` (avant `#accueil`) ; boutons « Réserver une démo »
  (mailto) et « Démo 20 min » remplacés par « Voir la démo vidéo » (`#demo`, `/#demo`). `DEMO_BOOKING_URL`
  n'est plus utilisé par le site. `app.py` : types `video/mp4` et `text/vtt` (lecture partielle 206 vérifiée).
- CRM : le bouton « ▶ Prendre en charge cette annonce » de la fiche **attribue vraiment** l'annonce à l'agent
  connecté (`POST /api/leads/<id>/assign`) et ouvre le pipeline ; avant, il renvoyait seulement vers Affaires.
- Versions : `veliora-2026.css?v=5`, `vitrine.js?v=10`, `app.js?v=99`, cache SW `veliora-crm-v22`.
- Refaire la vidéo : `tools/demo-video/` (`record.js` Playwright, `seed.py` données fictives, `narration.json`),
  puis montage ffmpeg (voix placée au début de chaque scène). Lancer le CRM local avec `CRAWL_ON_SIGNUP=false`.
- Tests : 145 OK. Vérifié : section sans débordement à 390 et 1440 px, aucune erreur JS.
  Non vérifié : lecture réelle sur iPhone (le navigateur de test ne lit pas le H.264).
- Dépôt `Colin-tech-VS/StartRent` consulté (lecture seule) : réutilisables pour Veliora = carte des loyers ANIL,
  tension locative INSEE, géocodage IGN (données publiques). **Ne pas reprendre les annonces Fluximmo**
  (contrat : pas de redistribution, pénalité 10 000 €). StartRent n'a ni téléphone ni adresse des annonces.

## Passage 19 — Loyer estimé, rendement brut, logements vacants (en ligne le 17/12, commit a3bfa92 sur main)

- Idée reprise de StartRent, avec des données publiques uniquement. Nouveau module `crm/rental.py` :
  « Carte des loyers » 2025 (ANIL, API tabular-api.data.gouv.fr, 4 segments : appartement 1-2 p., 3 p. et +,
  tous, maison) et INSEE « dossier complet » (part de logements vacants, part de locataires ; référence =
  France métropolitaine `METRO-1`, car la page « France entière » `FE-1` est vide).
- La lecture d'une fiche ne fait **aucun appel réseau** : cache mémoire + table `commune_rental_stats`
  (clé ville|code postal) ; la récupération part en arrière-plan (2 communes à la fois, nouvel essai après
  6 h, rafraîchi après 30 jours). La valeur apparaît donc à la lecture suivante. `RENTAL_STATS=off` coupe tout.
- `compute_key_facts` ajoute `key_facts.rental` ; fiche (`key-facts.js`) : tuiles « Loyer estimé » (avec
  fourchette), « Rendement brut », « Logements vacants » + ligne de source. Annonce de location : loyer médian
  de la commune et écart du loyer demandé, pas de rendement. Terrain/parking : pas de loyer.
  L'assistant reçoit loyer, rendement et vacance (`crm/ai/context.py`).
- Choix : pas d'étiquette « tendu / détendu » (Paris 11e sortait « détendu » avec 12 % de vacance) ; on
  affiche le chiffre et la comparaison à la moyenne. Limite connue : le loyer au m² est celui d'un bien type,
  donc trop haut pour une grande surface (dit sur la fiche).
- Versions : `app-2026.css?v=9`, `key-facts.js?v=5`, cache SW `veliora-crm-v23`.
- Tests : `tests/test_rental.py` (154 tests OK, à lancer avec `RENTAL_STATS=off`). Essai réel : Chaville
  (22,97 €/m² appartement, 5,5 % de vacance), Saint-Étienne, Paris 11e, Guéret ; affichage vérifié dans le CRM local.

## Passage 20 — Nouvelle voix off de la démo (en ligne le 21/12, commit 7b46357 sur main)

- Retour client : la voix Piper était trop robotique. Refaite avec **Chatterbox multilingue** (Resemble AI,
  licence MIT, Hugging Face), timbre pris sur 12 s du corpus **SIWIS** (voix française enregistrée pour la
  synthèse, CC BY 4.0, jeu `Rcarvalo/siwis-fr-24k`). Tourne sur processeur : ~30 s de calcul pour 5 s de voix.
- Chaque phrase est générée jusqu'à 3-5 fois et **relue par transcription automatique** (Whisper) ; la prise la
  plus fidèle au texte est gardée (`tools/demo-video/voice.py`). Les phrases très courtes sortent mal seules
  (« Un doute ? » fusionnée avec la suivante). « ventes réelles » remplacé par « vraies ventes » (prononciation).
- Écran réenregistré sur les nouvelles durées : vidéo de 1 min 35 (4,1 Mo). Fichiers servis avec `?v=2`.
- Limite : je ne peux pas écouter le son ; la fidélité au texte est vérifiée, pas le naturel. À valider à l'oreille.

## Passage 21 — Préparation du lancement (en ligne le 23/12, commit 3e2edca sur main)

**Constat production (journaux du 20 au 21/12)** : la veille n'enregistrait presque rien (1 annonce en 4 jours
hors ParuVendu). Rejoué en local (navigateur du conteneur : monter une copie MODIFIABLE de `/root/.pki`, sinon
erreur de certificat du proxy du bac à sable ; propre au bac à sable, pas à la production).
- **EtreProprio** : pas d'adresse « ville » → page nationale → annonces de Lyon, Lille, Nantes ouvertes une à une
  puis rejetées. Adresse vérifiée : `/immobilier-vente-{ville}-v{INSEE}` (+ /maison, /appartement). 0 → 9 annonces.
- **Entre Particuliers** : adresse vérifiée `/annonces-immobilieres/vente/{ville}-{code postal}`. 0 → 6 annonces.
  Les modèles d'adresse du catalogue acceptent maintenant `{postcode}` et `{insee}`.
- **Communes accentuées** : `slugify` supprimait les lettres accentuées (« Sèvres » → `s-vres`) → toutes les
  adresses de recherche des villes accentuées étaient fausses. Corrigé (accents retirés).
- **Filtre avant ouverture** : une annonce dont l'adresse web nomme une autre commune (nom + code postal/INSEE
  dans le même segment) n'est plus ouverte (`listing_url_likely_in_city`).
- **Ville manquante** : annonce validée dans la commune cible mais sans ville extraite → ville renseignée (pas de rue).
- **Gaspillage** : certificat invalide (`ERR_CERT_*`, ex. bskimmobilier, 1 181 essais) → site mis de côté 6 h ;
  site qui bloque (ex. bienveo, 24 adresses tentées) → l'exploration s'arrête dès le blocage.
- Vérifié en local : ParuVendu 50 annonces, LeSiteImmo 25, EtreProprio 9, Entre Particuliers 6 (Chaville).
  **Ouest-France Immo** renvoie une page anti-robot (« Challenge Validation ») : non contourné, volontairement.
- Reste connu : ~40 % des fiches EtreProprio/Entre Particuliers rejetées « plusieurs prix/surfaces » (annonces
  similaires sur la fiche). Les sites d'agences (Century 21, Orpi…) ne sont pas la cible de la pige.

**Site public** : plus de promesse Leboncoin / PAP / SeLoger (ils bloquent les robots) ; sites cités = ceux
vérifiés (ParuVendu, LeSiteImmo, EtreProprio, Entre Particuliers) ; mention honnête dans « Transparence » et l'Offre.
Même correction dans le CRM (écran de démarrage, page Veille, aide, « Analyser une annonce »).

**Inscription** : autocomplétion « Sèvres » → Sèvres (92) en premier (nom exact d'abord) ; deux agences peuvent
porter le même nom (identifiant court + ville, puis numéro) ; seul l'e-mail doit être unique.

**Adresse publique** : `crm.config.public_base_url()` (APP_PUBLIC_URL → SITE_URL → RAILWAY_PUBLIC_DOMAIN) pour
les retours Stripe, le lien « mot de passe oublié » et les e-mails — plus jamais `localhost` en production.
Mentions légales : hébergeur Railway Corporation renseigné par défaut (`LEGAL_HOSTING`).

Tests : `tests/test_launch_fixes.py` → **164 tests OK**. Cache SW `veliora-crm-v24`.

### À fournir par le client avant d'encaisser (variables Railway)
- Paiement : `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET` (webhook Stripe vers
  `/api/billing/webhook`), `STRIPE_PRICE_ID` facultatif (sinon prix 500 € HT/mois créé à la volée),
  `STRIPE_REQUIRE_PAYMENT=true`.
- E-mails : `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS`.
- Domaine : `SITE_URL` et `APP_PUBLIC_URL` = le domaine ; `SUPPORT_EMAIL` / `LEGAL_EMAIL` = adresses qui existent.
- Mentions légales : `LEGAL_COMPANY_NAME` (raison sociale), `LEGAL_SIRET`, `LEGAL_ADDRESS`.
- À faire valider : CGV, confidentialité, cadre de la pige (RGPD, démarchage) par un juriste ou la FNAIM.

## Tester en local

```bash
docker build -t veliora-test .            # derrière un proxy : voir le Dockerfile de test dans l'historique
python -m unittest discover -s tests      # 164 tests OK ; test_portal_inquiry ignoré sans pytest
```
