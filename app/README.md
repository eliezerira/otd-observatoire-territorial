# OTD : application web (front V1)

FastAPI sert des pages Jinja2. HTMX met à jour le contenu sans recharger la page. Les cartes utilisent MapLibre GL JS et les graphiques Apache ECharts.

## Lancer

Depuis ce dossier `app/` :

```bash
python -m venv .venv                     # une seule fois
.venv/Scripts/python -m pip install -r requirements-pdf.txt   # ou requirements.txt sans le PDF serveur
.venv/Scripts/python -m uvicorn otd.main:app --reload --port 8765
```

Puis ouvrir http://127.0.0.1:8765

## Organisation

| Fichier | Rôle |
|---------|------|
| `otd/main.py` | Routes : page `/`, fragment HTMX `/fragments/contenu`, page imprimable `/rapport`, API `/api/carte/{code}`, exports `/api/export.pdf` et `/api/export.csv` |
| `otd/comptes.py` | Échanges avec Supabase (comptes, sélections) et session par cookies |
| `otd/routes_comptes.py` | Pages et actions des comptes |
| `otd/selection.py` | Lecture et écriture de la sélection dans l'adresse de la page |
| `otd/export_pdf.py` | Génération du dossier PDF (Playwright, processus séparé) |
| `otd/referentiel.py` | Territoires, 23 thèmes en 7 piliers et 195 indicateurs affichés (préfigure `ref.territoire_observe` et `indic.definition`) |
| `otd/cartographie.py` | Choix cartographiques : cercles ou aplats, classes de Jenks, pivot, légende, limite de la métropole, position des noms |
| `otd/donnees.py` | Seul point d'accès aux données : valeurs réelles quand elles existent, sinon fictives. Lira `diffusion` dans PostGIS à terme |
| `otd/indicateurs/*.json` | Indicateurs **réels**, un fichier par source et par millésime, produits par les scripts de `../pipeline/`. Format : valeurs par commune (`null` si la source ne les donne pas), valeurs de territoire, et selon les cas graphique, année de comparaison (`avant`), période et mode de calcul |
| `otd/sources_api.py` | Indicateurs **réels** lus en direct dans des API publiques : cache de 6 h en mémoire, délai maximal de 6 s par appel, bascule sur la copie de secours. Le mode d'emploi pour ajouter une source est en tête du fichier |
| `otd/secours/` | Copies de secours des API (ODbL pour les composteurs). À actualiser avec `python -m otd.sources_api` |
| `otd/geo.py` | Rattachement d'un point à sa commune |
| `otd/donnees_demo.py` | **Valeurs fictives** déterministes, pour les indicateurs pas encore branchés |
| `otd/templates/` | `dashboard.html` (page complète), `rapport.html` (dossier PDF), `partials/` (fragments rechargés par HTMX) et `auth/` (connexion, inscription, mot de passe oublié) |
| `otd/static/css/auth.css`, `otd/static/js/auth.js` | Style et comportement des pages de compte |
| `otd/static/css/otd.css` | Style repris de la maquette |
| `otd/static/js/otd.js` | Cartes, graphiques, recherche de commune, export PNG/CSV |
| `otd/static/data/` | Contours réels des communes (geo.api.gouv.fr), équipements (BPE) et bornes de recharge (IRVE) affichés en points, lignes de flux domicile-travail, par territoire |
| `otd/static/icones/` | Icônes des équipements affichés en points. Pictogrammes [Lucide](https://lucide.dev), licence ISC. Type, icône et couleur se règlent dans `ICONES` (`otd/donnees.py`) |

## Fonctionnement

- Cocher ou décocher un thème, ou changer de territoire, déclenche une requête HTMX vers `/fragments/contenu`. Le serveur renvoie la zone centrale et la liste des communes (swap hors bande). L'URL est mise à jour, ce qui permet de partager une vue.
- Chaque thème affiche au moins trois cartes (`NB_CARTES_MIN`), choisies dans le champ `cartes` de `referentiel.py`. Cliquer sur une vignette ajoute la carte de l'indicateur (`/fragments/carte/{code}`) ; chaque encadré contient un champ caché `carte`, envoyé avec les filtres et au PDF.
- Les contours viennent de `/api/contours/{territoire}`, chargé une fois par page. `/api/carte/{code}` ne donne que les valeurs, la couleur de chaque commune, la légende et le graphique.
- Une quantité additive (`Indicateur.quantite`, déduit de l'unité) est dessinée en cercles, le reste en aplats. Pour un nouvel indicateur dans une unité inédite, compléter `UNITES_QUANTITE` et `UNITES_LEGENDE`.
- Un navigateur limite le nombre de cartes WebGL ouvertes : seules celles proches de l'écran existent, les autres sont créées au défilement. Pour le PDF et le PNG, une seule carte cachée dessine les images l'une après l'autre.
- Export principal : **dossier PDF de la sélection**. Les thèmes de plus de 9 indicateurs passent en vignettes serrées. Le serveur ouvre `/rapport` dans un Chrome sans interface (Playwright), attend que les cartes soient dessinées, les fige en images puis imprime en A4 : page de garde avec sommaire, puis deux pages par thème (planche de cartes ; indicateurs, graphique et sources). Environ 2 s par carte sans carte graphique : 2 minutes pour les 23 thèmes.
- Exports secondaires : CSV des indicateurs (format long), PNG des cartes. GeoPackage viendra avec PostGIS.
- Deux modes de PDF (variable `OTD_PDF_MODE`) : `serveur` (défaut en local, Playwright) et `navigateur` (défaut sur Vercel) : le bouton ouvre `/rapport?imprimer=1` dans un nouvel onglet et lance l'impression, le visiteur choisit « Enregistrer au format PDF ».
- Navigateur du PDF serveur : Chrome installé sur la machine (`OTD_PDF_CHANNEL=chrome`, par défaut). Sur un serveur : `playwright install --with-deps chromium` et `OTD_PDF_CHANNEL=` (vide).

## Ajouter un territoire (démo)

1. Télécharger ses communes : `https://geo.api.gouv.fr/epcis/<SIREN>/communes?format=geojson&geometry=contour&fields=nom,code,population` vers `otd/static/data/<id>.geojson`
2. Ajouter une ligne dans `TERRITOIRES` (`otd/referentiel.py`)
3. Ajouter le fichier d'accès de sa région dans `ACCES` (`../pipeline/bpe.py`) et sa ville-centre dans `VILLE_CENTRE` (`../pipeline/mobpro.py`), puis relancer tous les scripts de `../pipeline/`

## Limites connues (V1)

- 195 indicateurs réels, avec un seul millésime par commune. 16 autres, sans source collectée, sont masqués : ce sont ceux qui ont une `plage` dans `referentiel.py`. Pour les revoir en local avec des valeurs fictives, passer `AFFICHER_FICTIFS` à `True`.
- Tout est affiché à la maille commune. La maille IRIS viendra avec PostGIS et Martin.
- Les bibliothèques JS sont chargées depuis un CDN (unpkg, jsdelivr). Il faudra les embarquer avant la mise en production.
- Les comptes n'ont pas encore de rôles (public, partenaire, interne).

## Déploiement (Vercel)

- Projet Vercel relié au dépôt GitHub, **dossier racine `app/`**. Chaque push sur `main` redéploie le site.
- `index.py` expose l'application FastAPI ; `requirements.txt` ne contient que le nécessaire au site (sans Playwright).
- Sur Vercel, la variable `VERCEL` est définie : le PDF passe automatiquement en mode navigateur, car Chromium ne tient pas dans une fonction.

## Comptes (Supabase)

Le navigateur ne parle qu'au serveur FastAPI, qui appelle Supabase. La session tient dans deux cookies `HttpOnly`, `SameSite=Lax` et `Secure` en HTTPS. Sans réglages, le site fonctionne sans comptes.

1. Exécuter `base/comptes.sql` dans l'éditeur SQL de Supabase : table `selections`, règles d'accès par ligne, suppression de son propre compte.
2. Renseigner `SUPABASE_URL` et `SUPABASE_ANON_KEY` (clé publiable) dans un `.env` non versionné d'un dossier parent, et dans les variables d'environnement de Vercel. Ni la clé secrète ni le mot de passe de la base ne sont nécessaires.
3. Dans Supabase, Authentication > URL Configuration : mettre l'adresse du site en ligne dans « Site URL » et autoriser `/auth/retour` pour chaque adresse (locale et en ligne) dans « Redirect URLs ».
4. Dans Authentication > Emails, coller les modèles de `base/emails/` (« Confirm signup » et « Reset password ») ; l'objet est écrit en tête de chaque fichier.
5. Brancher un service d'envoi (SMTP) : l'envoi intégré de Supabase est réservé aux tests, et un service d'envoi permet de choisir le nom de l'expéditeur.
