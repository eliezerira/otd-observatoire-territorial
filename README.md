# OTD : Observatoire territorial dynamique

**Objectif :** projet vitrine pour la recherche d'emploi (ingénieur SIG, chef de projet SIG).
**Territoire de départ :** Nantes Métropole, maille IRIS. D'autres territoires viendront ensuite.
**Statut :** front V1 fonctionnel avec des données fictives (2026-12-08). Voir [app/README.md](app/README.md).

## Architecture cible

| Couche | Choix | Rôle |
|--------|-------|------|
| Base | PostgreSQL + PostGIS | Données géographiques, indicateurs, séries temporelles |
| ETL | Python (GeoPandas, SQL) | Pipeline automatique : téléchargement open data, calcul des indicateurs |
| Tuiles | Martin (ou pg_tileserv) | Tuiles MVT servies depuis les tables et vues PostGIS |
| API | FastAPI | Indicateurs, séries, exports CSV/GeoJSON/GPKG, isochrones |
| Carte | MapLibre GL JS | Cartes interactives, styles par indicateur, export PNG |
| Graphiques | Apache ECharts ou Observable Plot | Évolutions, répartitions, comparaisons |
| Front | V1 : Jinja2 + HTMX servis par FastAPI. Plus tard : React + Vite si besoin | Dashboard |
| PDF | QGIS Server (mises en page, atlas) ou Playwright côté serveur | Cartes PDF normalisées |
| Accès | Rôles PostgreSQL + authentification API | Public, partenaire, interne |

## Thèmes (voir la maquette)

- **Cadre de vie et services :** accessibilité aux équipements, commerces de proximité, espaces verts
- **Foncier et habitat :** urbanisation, logement et pression immobilière, zones d'activité
- **Mobilités :** déplacements domicile-travail
- **Environnement et risques :** îlots de chaleur, risques naturels
- **Administratif** (ajouté le 2026-12-08) : découpage et institutions, fiscalité et finances locales
- **Énergies** (ajouté le 2026-12-08) : consommation d'énergie, production d'énergies renouvelables, précarité énergétique

## Feuille de route proposée

1. **Socle :** base PostGIS `otd`, chargement des contours IRIS de Nantes Métropole, Martin, FastAPI minimal et une page MapLibre
2. **Premier thème de bout en bout :** Logement (DVF), avec ETL, indicateurs, carte, graphique et export CSV
3. **Habillage :** reprise fidèle de la maquette (Jinja2 + HTMX), sélection de plusieurs thèmes
4. **Thèmes suivants**, un par un
5. **Exports PDF et GeoPackage, rôles d'accès**
6. **Déploiement** sur un VPS (Docker Compose) et nom de domaine

## Contenu du dossier

- `maquette/` : maquette de référence créée avec Claude (couleurs, typographies, mise en page). Ce n'est pas du code de production.
- `app/` : application web (FastAPI + Jinja2 + HTMX + MapLibre + ECharts)
