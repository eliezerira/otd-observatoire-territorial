# OTD : Observatoire territorial dynamique

Tableau de bord cartographique qui réunit, pour un territoire, des indicateurs issus de l'open data national, présentés thème par thème : carte, chiffres clés, évolution sur 10 ans, et un dossier PDF téléchargeable.

**Site en ligne : https://otd-observatoire-territorial.vercel.app**

> [!WARNING]
> **Projet en cours de construction.**
> - **Données en partie fictives :** 10 indicateurs sur 45 sont réels (thèmes « Accessibilité aux équipements », « Commerces de proximité », « Mobilités domicile-travail » et « Bornes de recharge électrique », sources INSEE et data.gouv.fr). Les autres valeurs sont générées pour la démonstration et ne décrivent pas la réalité. Un badge « Données réelles » ou « Fictif » le précise sur chaque indicateur.
> - **Back-end en cours de refonte :** la base PostGIS, l'intégration automatique des autres sources et l'authentification ne sont pas encore branchées. Les pages de connexion et d'inscription sont visuelles : aucun compte n'est créé.

![Tableau de bord de l'OTD](docs/capture-tableau-de-bord.png)

## Ce que fait le site aujourd'hui

- **Territoires :** Nantes Métropole (24 communes) et Rennes Métropole (43 communes), à la maille commune.
- **15 thèmes en 6 piliers, 45 indicateurs :** cadre de vie et services, foncier et habitat, mobilités, environnement et risques, administratif, énergies.
- **Sélection libre :** chaque thème coché ajoute sa carte choroplèthe (5 classes par quantiles), 3 indicateurs et un graphique (évolution, ou répartition pour les données réelles).
- **Équipements sur la carte :** médecins généralistes, commerces alimentaires et bornes de recharge, avec une icône par type.
- **Flux domicile-travail :** lignes entre communes, d'épaisseur proportionnelle au nombre d'actifs.
- **Partage :** l'URL reprend la sélection, ce qui permet de partager une vue.
- **Recherche de commune :** zoom et mise en évidence sur la carte.
- **Exports :** dossier PDF de la sélection (page de garde, sommaire, une page par thème), indicateurs en CSV (format long), cartes en PNG.

## Stack

| Couche | Aujourd'hui | Cible |
|--------|-------------|-------|
| Front | Jinja2 + HTMX, MapLibre GL JS, Apache ECharts | Identique (React + Vite si besoin) |
| API | FastAPI | FastAPI |
| Données | Indicateurs réels issus de la BPE, du recensement et de la base des IRVE (fichiers), valeurs fictives pour le reste | PostgreSQL + PostGIS (schémas `raw`, `staging`, `ref`, `indic`, `diffusion`, `meta`) |
| Intégration | Scripts Python + DuckDB (`pipeline/bpe.py`, `pipeline/mobpro.py`, `pipeline/irve.py`) | Pipeline Python + SQL (dbt), exécution planifiée |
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

## Données réelles : les mobilités domicile-travail

`pipeline/mobpro.py` utilise la [base flux de mobilité du recensement 2023](https://www.insee.fr/fr/statistiques/8998300) de l'INSEE (Licence Ouverte) : actifs de 15 ans ou plus ayant un emploi, par commune de résidence et commune de travail.

| Indicateur | Calcul |
|---|---|
| Actifs travaillant hors de leur commune | Part des actifs en emploi dont la commune de travail n'est pas celle de résidence |
| Actifs travaillant dans le premier pôle d'emploi hors de leur commune | Pour chaque commune, part des actifs qui travaillent dans la première destination extérieure |

Les lignes de la carte additionnent les deux sens et relient les mairies. Seuls les flux de 200 actifs ou plus entre communes du territoire sont tracés. Limites : le recensement procède par sondage, les petits flux sont donc imprécis. La part modale de la voiture reste fictive, car cette base ne donne pas le mode de transport.

```bash
python pipeline/mobpro.py
```

## Données réelles : les bornes de recharge

`pipeline/irve.py` utilise la [base nationale des IRVE](https://www.data.gouv.fr/datasets/base-nationale-des-irve-data-gouv-infrastructures-de-recharge-pour-vehicules-electriques-donnees-statiques) (Licence Ouverte), version du 14 décembre 2026. Une ligne correspond à un point de recharge ; une borne peut en avoir plusieurs.

| Indicateur | Calcul |
|---|---|
| Points de recharge pour 1 000 habitants | Points distincts, rattachés à la commune par leur position |
| Part des points de recharge rapide | 50 kW ou plus, parmi les points dont la puissance est renseignée |
| Lieux équipés en bornes de recharge | Positions distinctes |

Limites : la base repose sur les déclarations des opérateurs. Une partie des points est en accès réservé, et la puissance manque pour environ 8 % d'entre eux.

```bash
python pipeline/irve.py
```

## Sources prévues

Pour les thèmes encore fictifs, les sources affichées sous chaque carte sont celles qui alimenteront les vrais indicateurs : INSEE (Filosofi, recensement), DVF, IGN (BD TOPO, contours IRIS), OCS GE, Géorisques, SDES, ODRÉ, OFGL, ADEME, ONPE.

## Feuille de route

1. ~~Maquette et front V1 avec données fictives~~ (fait)
2. ~~Premières données réelles : équipements (BPE), flux domicile-travail (recensement), bornes de recharge (IRVE)~~ (fait)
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
