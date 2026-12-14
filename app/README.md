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
| `otd/main.py` | Routes : page `/`, fragment HTMX `/fragments/contenu`, page imprimable `/rapport`, API `/api/carte/{code}`, exports `/api/export.pdf` et `/api/export.csv`, pages `/connexion`, `/inscription`, `/mot-de-passe-oublie` |
| `otd/export_pdf.py` | Génération du dossier PDF (Playwright, processus séparé) |
| `otd/referentiel.py` | Territoires, 15 thèmes en 6 piliers et 45 indicateurs (préfigure `ref.territoire_observe` et `indic.definition`) |
| `otd/donnees.py` | Seul point d'accès aux données : valeurs réelles quand elles existent, sinon fictives. Lira `diffusion` dans PostGIS à terme |
| `otd/indicateurs/*.json` | Indicateurs **réels**, un fichier par source : `bpe.json` (`../pipeline/bpe.py`), `mobpro.json` (`../pipeline/mobpro.py`) et `irve.json` (`../pipeline/irve.py`). Chaque fichier porte son millésime |
| `otd/donnees_demo.py` | **Valeurs fictives** déterministes, pour les indicateurs pas encore branchés |
| `otd/templates/` | `dashboard.html` (page complète), `rapport.html` (dossier PDF), `partials/` (fragments rechargés par HTMX) et `auth/` (connexion, inscription, mot de passe oublié) |
| `otd/static/css/auth.css`, `otd/static/js/auth.js` | Style et comportement des pages d'authentification (contrôle des champs, écrans de confirmation) |
| `otd/static/css/otd.css` | Style repris de la maquette |
| `otd/static/js/otd.js` | Cartes, graphiques, recherche de commune, export PNG/CSV |
| `otd/static/data/` | Contours réels des communes (geo.api.gouv.fr), équipements (BPE) et bornes de recharge (IRVE) affichés en points, lignes de flux domicile-travail, par territoire |
| `otd/static/icones/` | Icônes des équipements affichés en points. Pictogrammes [Lucide](https://lucide.dev), licence ISC. Type, icône et couleur se règlent dans `ICONES` (`otd/donnees.py`) |

## Fonctionnement

- Cocher ou décocher un thème, ou changer de territoire, déclenche une requête HTMX vers `/fragments/contenu`. Le serveur renvoie la zone centrale et la liste des communes (swap hors bande). L'URL est mise à jour, ce qui permet de partager une vue.
- Chaque carte charge `/api/carte/{code}`, un GeoJSON qui contient la valeur, la classe (quantiles, 5 classes) et la légende.
- Export principal : **dossier PDF de la sélection**. Le serveur ouvre `/rapport` dans un Chrome sans interface (Playwright), attend que les cartes soient dessinées, les fige en images puis imprime en A4 : page de garde avec sommaire, puis une page par thème (carte, légende, 3 indicateurs, graphique, sources). Environ 10 s pour 3 thèmes, 17 s pour 14.
- Exports secondaires : CSV des indicateurs (format long), PNG des cartes. GeoPackage viendra avec PostGIS.
- Deux modes de PDF (variable `OTD_PDF_MODE`) : `serveur` (défaut en local, Playwright) et `navigateur` (défaut sur Vercel) : le bouton ouvre `/rapport?imprimer=1` dans un nouvel onglet et lance l'impression, le visiteur choisit « Enregistrer au format PDF ».
- Navigateur du PDF serveur : Chrome installé sur la machine (`OTD_PDF_CHANNEL=chrome`, par défaut). Sur un serveur : `playwright install --with-deps chromium` et `OTD_PDF_CHANNEL=` (vide).

## Ajouter un territoire (démo)

1. Télécharger ses communes : `https://geo.api.gouv.fr/epcis/<SIREN>/communes?format=geojson&geometry=contour&fields=nom,code,population` vers `otd/static/data/<id>.geojson`
2. Ajouter une ligne dans `TERRITOIRES` (`otd/referentiel.py`)
3. Ajouter le fichier d'accès de sa région dans `ACCES` (`../pipeline/bpe.py`) et sa ville-centre dans `VILLE_CENTRE` (`../pipeline/mobpro.py`), puis relancer les trois scripts

## Limites connues (V1)

- Données réelles pour 10 indicateurs sur 45, avec un seul millésime par source : ACC_01, ACC_02, ACC_03, COM_01, COM_03 (2025), MOB_01 et MOB_03 (2023), REC_01, REC_02 et REC_03 (2026). Les 35 autres sont fictifs. Un badge le précise sur chaque indicateur, et la colonne `nature` dans le CSV.
- Tout est affiché à la maille commune. La maille IRIS viendra avec PostGIS et Martin.
- Les bibliothèques JS sont chargées depuis un CDN (unpkg, jsdelivr). Il faudra les embarquer avant la mise en production.
- Les pages de connexion, d'inscription et de mot de passe oublié sont visuelles : les champs sont contrôlés dans le navigateur, mais aucun compte n'est créé et rien n'est envoyé au serveur. L'authentification réelle (rôles public, partenaire, interne) viendra avec le back-end.

## Déploiement (Vercel)

- Projet Vercel relié au dépôt GitHub, **dossier racine `app/`**. Chaque push sur `main` redéploie le site.
- `index.py` expose l'application FastAPI ; `requirements.txt` ne contient que le nécessaire au site (sans Playwright).
- Sur Vercel, la variable `VERCEL` est définie : le PDF passe automatiquement en mode navigateur, car Chromium ne tient pas dans une fonction.
