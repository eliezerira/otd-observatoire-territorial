# OTD : Observatoire territorial dynamique

Tableau de bord cartographique qui réunit, pour un territoire, des indicateurs issus de l'open data national, présentés thème par thème : carte, chiffres clés, évolutions, graphique, et un dossier PDF téléchargeable.

**Site en ligne : https://otd-observatoire-territorial.vercel.app**

> [!WARNING]
> **Projet en cours de construction.**
> - **195 indicateurs, tous issus de données réelles.** Trois thèmes prévus (espaces verts, zones d'activité, îlots de chaleur) et quelques indicateurs isolés sont masqués en attendant leurs données.
> - **Back-end en cours de refonte :** la base PostGIS et l'intégration automatique des autres sources ne sont pas encore branchées.

![Tableau de bord de l'OTD](docs/capture-tableau-de-bord.png)

## Ce que fait le site aujourd'hui

- **Territoires :** Nantes Métropole (24 communes) et Rennes Métropole (43 communes), à la maille commune.
- **23 thèmes en 7 piliers, 195 indicateurs :** population et économie, cadre de vie et services, foncier et habitat, mobilités, environnement et risques, administratif, énergies.
- **Sélection libre :** chaque thème coché ajoute trois cartes complémentaires, ses indicateurs (3 à 15, dans une liste défilante) et un graphique. Un clic sur un indicateur ajoute sa carte et actualise le graphique. Les cartes d'un thème se déplacent et zooment ensemble.
- **Sémiologie adaptée à la donnée :** cercles proportionnels pour les quantités, aplats pour les taux, deux teintes autour de zéro pour les soldes, hachures pour les données absentes. Classes par seuils naturels (Jenks), bornes réelles en légende, échelle et nord sur chaque carte.
- **Équipements sur la carte :** médecins généralistes, commerces alimentaires, bornes de recharge et composteurs partagés, avec une icône par type.
- **Flux domicile-travail :** lignes entre communes, d'épaisseur proportionnelle au nombre d'actifs.
- **Partage :** l'URL reprend la sélection et les cartes choisies, ce qui permet de partager une vue.
- **Comptes (facultatifs) :** inscription par e-mail, sélections enregistrées, mot de passe oublié, suppression du compte. Chaque utilisateur n'accède qu'à ses lignes, par des règles posées dans la base.
- **Recherche de commune :** zoom et mise en évidence sur la carte.
- **Exports :** dossier PDF de la sélection (page de garde, sommaire, deux pages par thème : planche de cartes, puis chiffres), indicateurs en CSV (format long), cartes en PNG avec titre, légende, échelle et sources.

## Stack

| Couche | Aujourd'hui | Cible |
|--------|-------------|-------|
| Front | Jinja2 + HTMX, MapLibre GL JS, Apache ECharts | Identique (React + Vite si besoin) |
| API | FastAPI | FastAPI |
| Données | Indicateurs réels issus d'une vingtaine de sources nationales (fichiers JSON) | PostgreSQL + PostGIS (schémas `raw`, `staging`, `ref`, `indic`, `diffusion`, `meta`) |
| Intégration | Scripts Python + DuckDB (`pipeline/`) et lecture directe d'API avec cache (`app/otd/sources_api.py`) | Pipeline Python + SQL (dbt), exécution planifiée |
| Tuiles | GeoJSON servi par l'API | Tuiles vectorielles MVT (`ST_AsMVT` ou Martin) |
| PDF | Impression navigateur (en ligne), Playwright (en local) | Idem, QGIS Server pour les atlas |
| Accès | Consultation et exports libres, comptes Supabase pour enregistrer ses sélections | Rôles public, partenaire, interne |
| Hébergement | Vercel | Vercel + base PostGIS hébergée |

## Données réelles : vue d'ensemble

| Script | Sources (sans clé d'accès) | Thèmes |
|---|---|---|
| `pipeline/insee.py` | API Melodi de l'INSEE : recensement 2023, populations légales, état civil, Filosofi, SIDE, capacité touristique | Population, revenus et emploi, entreprises, logement, mobilités |
| `pipeline/nationales.py` | OFGL et DGFiP, Agence ORE, ODRÉ, ADEME (DPE), Géorisques, DVF, LOVAC et consommation d'espaces (Cerema), SSMSI, ONISR, ministère de l'Intérieur (élections), data.gouv.fr (vélo, arrêts, covoiturage, parc automobile) | Finances, énergie, risques, logement, urbanisation, sécurité, mobilités, élections |
| `pipeline/equipements.py` | Base permanente des équipements 2025 (INSEE) | Santé, enseignement, sport et culture, commerces, services publics |
| `pipeline/bpe.py`, `mobpro.py`, `irve.py` | Voir ci-dessous | Distances, flux domicile-travail, bornes |

Règles de calcul communes :

- La valeur d'un territoire se calcule sur les sommes (total des numérateurs sur total des dénominateurs), jamais en moyennant les taux des communes. Les exceptions (médianes fournies ou recalculées, moyennes de communes, taux d'imposition pondérés) sont signalées sur la vignette.
- Une commune sans donnée (secret statistique, moins de dix ventes) est hachurée sur la carte et absente du CSV.
- Une évolution n'est affichée que si la source permet de comparer deux années. Les relevés cyclables et la vacance LOVAC n'en ont pas : leur méthode ou leur couverture a changé.

```bash
python -m pip install -r pipeline/requirements.txt
python pipeline/insee.py
python pipeline/equipements.py
python pipeline/nationales.py            # ou une seule source : python pipeline/nationales.py dvf
```

Les réponses sont gardées dans `donnees_brutes/` (hors dépôt). Pour tout actualiser, vider `donnees_brutes/api/`. Les fichiers annuels ont une adresse versionnée, à changer dans le script à chaque nouveau millésime.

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

Les lignes de la carte additionnent les deux sens et relient les mairies. Seuls les flux de 200 actifs ou plus entre communes du territoire sont tracés. Limites : le recensement procède par sondage, les petits flux sont donc imprécis.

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

## Données en direct par API : les composteurs partagés

Ce thème n'utilise pas de script : le site interroge les API open data de [Nantes Métropole](https://data.nantesmetropole.fr/explore/dataset/512042839_composteurs-quartier-nantes-metropole/) (inventaire de l'association Compostri) et de [Rennes Métropole](https://data.rennesmetropole.fr/explore/dataset/composteurs-collectifs/). La réponse est gardée 6 heures en mémoire. Si une API ne répond pas, le site utilise la copie de secours du dépôt et le signale.

Les deux inventaires n'ont pas le même périmètre, leurs chiffres ne sont donc pas comparables. Ces données sont sous licence ODbL : les copies de `app/otd/secours/` restent sous cette licence.

## Sources prévues

Pour les indicateurs masqués, les sources envisagées sont OCS GE et BD TOPO (IGN), OpenStreetMap, Landsat et Sentinel-2, SIRENE et cadastre. Restent aussi à trouver à la maille communale : les logements autorisés (Sitadel) et la précarité énergétique (ONPE).

## Feuille de route

1. ~~Maquette et front V1 avec données fictives~~ (fait)
2. ~~Premières données réelles : équipements (BPE), flux domicile-travail (recensement), bornes de recharge (IRVE)~~ (fait)
3. ~~Enrichissement par les API et fichiers nationaux : 195 indicateurs réels~~ (fait), données lues en direct (commencé : composteurs partagés)
4. Socle de données : base PostGIS, référentiels géographiques (communes, IRIS), modèle d'indicateurs
5. Premier thème alimenté par la base : logement (DVF)
6. Branchement de l'API sur la base, thème par thème
7. Automatisation des mises à jour et page « Sources et fraîcheur »
8. Thèmes suivants, maille IRIS
9. ~~Authentification~~ (fait), rôles d'accès, export GeoPackage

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
