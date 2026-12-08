# OTD : Observatoire territorial dynamique

Tableau de bord cartographique qui réunit, pour un territoire, des indicateurs issus de l'open data national, présentés thème par thème : carte, chiffres clés, évolution sur 10 ans, et un dossier PDF téléchargeable.

**Site en ligne : https://otd-observatoire-territorial.vercel.app**

> [!WARNING]
> **Projet en cours de construction.**
> - **Données fictives :** toutes les valeurs affichées (indicateurs, cartes, graphiques, exports) sont générées pour la démonstration. Elles ne décrivent pas la réalité. Seuls les contours des communes sont réels (geo.api.gouv.fr).
> - **Back-end en cours de refonte :** la base PostGIS, le pipeline d'intégration des données open data et l'authentification ne sont pas encore branchés. Les pages de connexion et d'inscription sont visuelles : aucun compte n'est créé.

![Tableau de bord de l'OTD](docs/capture-tableau-de-bord.png)

## Ce que fait le site aujourd'hui

- **Territoires :** Nantes Métropole (24 communes) et Rennes Métropole (43 communes), à la maille commune.
- **14 thèmes en 6 piliers, 42 indicateurs :** cadre de vie et services, foncier et habitat, mobilités, environnement et risques, administratif, énergies.
- **Sélection libre :** chaque thème coché ajoute sa carte choroplèthe (5 classes par quantiles), 3 indicateurs avec leur évolution 2020-2025 et un graphique 2016-2025. L'URL reprend la sélection, ce qui permet de partager une vue.
- **Recherche de commune :** zoom et mise en évidence sur la carte.
- **Exports :** dossier PDF de la sélection (page de garde, sommaire, une page par thème), indicateurs en CSV (format long), cartes en PNG.

## Stack

| Couche | Aujourd'hui | Cible |
|--------|-------------|-------|
| Front | Jinja2 + HTMX, MapLibre GL JS, Apache ECharts | Identique (React + Vite si besoin) |
| API | FastAPI | FastAPI |
| Données | Générateur de valeurs fictives déterministes | PostgreSQL + PostGIS (schémas `raw`, `staging`, `ref`, `indic`, `diffusion`, `meta`) |
| Intégration | Aucune | Pipeline Python + SQL (dbt), exécution planifiée |
| Tuiles | GeoJSON servi par l'API | Tuiles vectorielles MVT (`ST_AsMVT` ou Martin) |
| PDF | Impression navigateur (en ligne), Playwright (en local) | Idem, QGIS Server pour les atlas |
| Accès | Pages visuelles sans comptes | Authentification et rôles public, partenaire, interne |
| Hébergement | Vercel | Vercel + base PostGIS hébergée |

## Sources prévues

Les sources affichées sous chaque carte sont celles qui alimenteront les vrais indicateurs : INSEE (BPE, Filosofi, recensement), DVF, IGN (BD TOPO, contours IRIS), OCS GE, Géorisques, SDES, ODRÉ, OFGL, ADEME, ONPE.

## Feuille de route

1. ~~Maquette et front V1 avec données fictives~~ (fait)
2. Socle de données : base PostGIS, référentiels géographiques (communes, IRIS), modèle d'indicateurs
3. Premier thème de bout en bout sur données réelles : logement (DVF)
4. Branchement de l'API sur la base, thème par thème, avec un badge « données réelles » ou « fictives »
5. Automatisation des mises à jour et page « Sources et fraîcheur »
6. Thèmes suivants, maille IRIS
7. Authentification et rôles d'accès, export GeoPackage

## Lancer en local

```bash
cd app
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-pdf.txt   # ou requirements.txt sans le PDF serveur
.venv/Scripts/python -m uvicorn otd.main:app --reload --port 8765
```

Puis ouvrir http://127.0.0.1:8765. Détails techniques : [app/README.md](app/README.md).

## Organisation du dépôt

- `app/` : application web (FastAPI + Jinja2 + HTMX + MapLibre + ECharts)
- `maquette/` : maquette de référence (couleurs, typographies, mise en page). Ce n'est pas du code de production.
- `docs/` : captures d'écran

## Auteur

Eliezer IRA, géomaticien.
