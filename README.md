# OTD : Observatoire territorial dynamique

Tableau de bord cartographique qui réunit, pour un territoire, des indicateurs issus de l'open data national, présentés thème par thème : carte, chiffres clés, évolution sur 10 ans, et un dossier PDF téléchargeable.

**Site en ligne : https://otd-observatoire-territorial.vercel.app**

> [!WARNING]
> **Projet en cours de construction.**
> - **Données en partie fictives :** 5 indicateurs sur 42 sont réels (thèmes « Accessibilité aux équipements » et « Commerces de proximité », source INSEE). Les autres valeurs sont générées pour la démonstration et ne décrivent pas la réalité. Un badge « Données réelles » ou « Fictif » le précise sur chaque indicateur.
> - **Back-end en cours de refonte :** la base PostGIS, l'intégration automatique des autres sources et l'authentification ne sont pas encore branchées. Les pages de connexion et d'inscription sont visuelles : aucun compte n'est créé.

![Tableau de bord de l'OTD](docs/capture-tableau-de-bord.png)

## Ce que fait le site aujourd'hui

- **Territoires :** Nantes Métropole (24 communes) et Rennes Métropole (43 communes), à la maille commune.
- **14 thèmes en 6 piliers, 42 indicateurs :** cadre de vie et services, foncier et habitat, mobilités, environnement et risques, administratif, énergies.
- **Sélection libre :** chaque thème coché ajoute sa carte choroplèthe (5 classes par quantiles), 3 indicateurs et un graphique (évolution, ou répartition pour les données réelles).
- **Équipements sur la carte :** médecins généralistes et commerces alimentaires, localisés par la Base permanente des équipements.
- **Partage :** l'URL reprend la sélection, ce qui permet de partager une vue.
- **Recherche de commune :** zoom et mise en évidence sur la carte.
- **Exports :** dossier PDF de la sélection (page de garde, sommaire, une page par thème), indicateurs en CSV (format long), cartes en PNG.

## Stack

| Couche | Aujourd'hui | Cible |
|--------|-------------|-------|
| Front | Jinja2 + HTMX, MapLibre GL JS, Apache ECharts | Identique (React + Vite si besoin) |
| API | FastAPI | FastAPI |
| Données | Indicateurs réels issus de la BPE (fichiers), valeurs fictives pour le reste | PostgreSQL + PostGIS (schémas `raw`, `staging`, `ref`, `indic`, `diffusion`, `meta`) |
| Intégration | Script Python + DuckDB pour la BPE (`pipeline/bpe.py`) | Pipeline Python + SQL (dbt), exécution planifiée |
| Tuiles | GeoJSON servi par l'API | Tuiles vectorielles MVT (`ST_AsMVT` ou Martin) |
| PDF | Impression navigateur (en ligne), Playwright (en local) | Idem, QGIS Server pour les atlas |
| Accès | Pages visuelles sans comptes | Authentification et rôles public, partenaire, interne |
| Hébergement | Vercel | Vercel + base PostGIS hébergée |

## Données réelles : les équipements

`pipeline/bpe.py` croise deux jeux INSEE de 2025 (Licence Ouverte) : la [Base permanente des équipements](https://www.insee.fr/fr/statistiques/8217525) et la [localisation et l'accès de la population aux équipements](https://www.data.gouv.fr/datasets/donnees-sur-la-localisation-et-lacces-de-la-population-aux-equipements), qui donne la distance entre chaque carreau habité de 200 m et l'équipement le plus proche.

| Indicateur | Calcul |
|---|---|
| Distance moyenne au médecin généraliste le plus proche | Moyenne des carreaux, pondérée par la population |
| Population à plus de 1 km d'une école élémentaire | Écoles primaires et élémentaires |
| Équipements et services pour 1 000 habitants | Tous les équipements de la BPE |
| Commerces alimentaires de proximité pour 1 000 habitants | Boulangeries, épiceries, supérettes, boucheries, etc. (hors supermarchés) |
| Distance moyenne à l'épicerie ou au supermarché le plus proche | Hypermarchés, supermarchés, supérettes, épiceries |

Limites : les distances suivent le trajet en voiture, pas les cheminements piétons. Il n'y a pas d'évolution, car l'INSEE signale des ruptures de série entre millésimes de la BPE.

```bash
python -m pip install -r pipeline/requirements.txt
python pipeline/bpe.py
```

## Sources prévues

Pour les thèmes encore fictifs, les sources affichées sous chaque carte sont celles qui alimenteront les vrais indicateurs : INSEE (Filosofi, recensement), DVF, IGN (BD TOPO, contours IRIS), OCS GE, Géorisques, SDES, ODRÉ, OFGL, ADEME, ONPE.

## Feuille de route

1. ~~Maquette et front V1 avec données fictives~~ (fait)
2. ~~Premières données réelles : équipements (BPE)~~ (fait)
3. Socle de données : base PostGIS, référentiels géographiques (communes, IRIS), modèle d'indicateurs
4. Premier thème alimenté par la base : logement (DVF)
5. Branchement de l'API sur la base, thème par thème
6. Automatisation des mises à jour et page « Sources et fraîcheur »
7. Thèmes suivants, maille IRIS
8. Authentification et rôles d'accès, export GeoPackage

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
- `pipeline/` : scripts qui transforment l'open data en indicateurs
- `maquette/` : maquette de référence (couleurs, typographies, mise en page). Ce n'est pas du code de production.
- `docs/` : captures d'écran

## Auteur

Eliezer IRA, géomaticien.
