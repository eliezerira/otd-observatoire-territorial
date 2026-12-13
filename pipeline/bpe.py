"""Équipements : de l'open data INSEE aux indicateurs de l'OTD.

Sources (Licence Ouverte) :
  - Base permanente des équipements (BPE) 2025, fichier détail géolocalisé ;
  - Localisation et accès de la population aux équipements 2025 : distance par la
    route entre chaque carreau habité de 200 m et l'équipement le plus proche.

Sorties, lues par l'application (aucune base de données requise) :
  - app/otd/indicateurs/bpe.json : indicateurs par commune et par territoire ;
  - app/otd/static/data/equipements-<territoire>.geojson : points affichés sur les cartes.

Lancer depuis la racine du dépôt :
    python -m pip install -r pipeline/requirements.txt
    python pipeline/bpe.py
"""

import json
import sys
import urllib.request
from pathlib import Path

import duckdb

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "app"))
from otd.referentiel import TERRITOIRES  # noqa: E402

MILLESIME = 2025
BRUT = RACINE / "donnees_brutes"
DATA = RACINE / "app" / "otd" / "static" / "data"
SORTIE = RACINE / "app" / "otd" / "indicateurs" / "bpe.json"

URL_BPE = "https://www.insee.fr/fr/statistiques/fichier/8217525/BPE25.parquet"
URL_ACCES = ("https://static.data.gouv.fr/resources/donnees-sur-la-localisation-et-lacces-"
             "de-la-population-aux-equipements/")
# Un fichier d'environ 1 Go par région : DuckDB n'en lit à distance que les parties utiles.
ACCES = {
    "nantes-metropole": URL_ACCES + "20260819-072500/donnees-2025-reg52.parquet",
    "rennes-metropole": URL_ACCES + "20260818-153615/donnees-2025-reg53.parquet",
}

MEDECIN = ["D265"]
ECOLE_ELEMENTAIRE = ["C108", "C109"]  # écoles primaires (avec classes élémentaires) et élémentaires
ALIMENTATION_GENERALE = ["B104", "B105", "B201", "B202"]  # hypermarché, supermarché, supérette, épicerie
COMMERCES_PROXIMITE = {
    "B201": "Supérette", "B202": "Épicerie", "B204": "Boucherie charcuterie", "B206": "Poissonnerie",
    "B207": "Boulangerie-pâtisserie", "B208": "Fruits et légumes", "B209": "Commerce de boissons",
    "B210": "Autre commerce alimentaire",
}
REGROUPEMENT = [  # libellés courts du graphique
    ("Boulangeries", ["B207"]), ("Épiceries, supérettes", ["B201", "B202"]), ("Boucheries", ["B204"]),
    ("Boissons", ["B209"]), ("Autres", ["B206", "B208", "B210"]),
]
TRANCHES = [("< 300 m", 0, 300), ("300–500 m", 300, 500), ("500 m–1 km", 500, 1000),
            ("1–2 km", 1000, 2000), ("> 2 km", 2000, 1e9)]
POINTS = {
    **{c: ("Médecin généraliste", "medecin") for c in MEDECIN},
    **{c: (lib, "commerce") for c, lib in COMMERCES_PROXIMITE.items()},
}


def liste_sql(codes) -> str:
    return ", ".join(f"'{c}'" for c in codes)


def telecharger_bpe() -> Path:
    chemin = BRUT / f"BPE{MILLESIME % 100}.parquet"
    if not chemin.exists():
        BRUT.mkdir(exist_ok=True)
        print("Téléchargement de la BPE (environ 170 Mo)…")
        partiel = chemin.with_suffix(".partiel")
        urllib.request.urlretrieve(URL_BPE, partiel)
        partiel.replace(chemin)
    return chemin


def carreaux(con, territoire: str, communes: list[str]) -> None:
    """Table acces(depcom, pop, medecin, ecole, alimentation) : distances en mètres par carreau."""
    types = MEDECIN + ECOLE_ELEMENTAIRE + ALIMENTATION_GENERALE

    def mini(codes):  # équipement le plus proche parmi plusieurs types
        return f"1000 * min(distance) FILTER (WHERE typeeq_id IN ({liste_sql(codes)}))"

    con.execute(f"""
        CREATE OR REPLACE TABLE acces AS
        SELECT idSrc, depcom, iris, any_value(pop) AS pop, {mini(MEDECIN)} AS medecin,
               {mini(ECOLE_ELEMENTAIRE)} AS ecole, {mini(ALIMENTATION_GENERALE)} AS alimentation
        FROM read_parquet('{ACCES[territoire]}')
        WHERE depcom IN ({liste_sql(communes)}) AND typeeq_id IN ({liste_sql(types)})
        GROUP BY idSrc, depcom, iris""")


def indicateurs_acces(con) -> dict[str | None, tuple]:
    """Par commune, et pour tout le territoire sous la clé None. Pondéré par la population."""
    lignes = con.execute("""
        SELECT depcom,
               sum(pop * medecin) / sum(pop) FILTER (WHERE medecin IS NOT NULL),
               100 * sum(pop) FILTER (WHERE ecole > 1000) / sum(pop) FILTER (WHERE ecole IS NOT NULL),
               sum(pop * alimentation) / sum(pop) FILTER (WHERE alimentation IS NOT NULL)
        FROM acces GROUP BY GROUPING SETS ((depcom), ())""").fetchall()
    return {depcom: (med, ecole or 0.0, alim) for depcom, med, ecole, alim in lignes}


def main() -> None:
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"CREATE VIEW bpe AS SELECT * FROM read_parquet('{telecharger_bpe().as_posix()}')")
    valeurs = {c: {} for c in ("ACC_01", "ACC_02", "ACC_03", "COM_01", "COM_03")}
    agregats, graphiques = {}, {}

    for t in TERRITOIRES:
        print(f"{t.nom}…")
        props = [f["properties"] for f in json.loads((DATA / t.geojson).read_text(encoding="utf-8"))["features"]]
        pop = {p["code"]: p["population"] for p in props}
        dans = f"DEPCOM IN ({liste_sql(pop)})"

        comptes = {c: (n, com) for c, n, com in con.execute(f"""
            SELECT DEPCOM, count(*), count(*) FILTER (WHERE TYPEQU IN ({liste_sql(COMMERCES_PROXIMITE)}))
            FROM bpe WHERE {dans} GROUP BY 1""").fetchall()}
        carreaux(con, t.id, list(pop))
        acces = indicateurs_acces(con)

        # Contrôles : on s'arrête plutôt que de publier des données incomplètes
        manquantes = [c for c in pop if c not in comptes or c not in acces or None in acces[c]]
        if manquantes:
            raise SystemExit(f"Communes sans donnée : {manquantes}")
        pop_carreaux = con.execute("SELECT sum(pop) FROM acces").fetchone()[0]
        if not 0.75 < pop_carreaux / sum(pop.values()) < 1.1:
            raise SystemExit(f"Population des carreaux incohérente : {pop_carreaux:.0f} / {sum(pop.values())}")

        def ligne(a, n, com, habitants):
            return {"ACC_01": round(a[0]), "ACC_02": round(a[1], 1), "ACC_03": round(1000 * n / habitants, 1),
                    "COM_01": round(1000 * com / habitants, 2), "COM_03": round(a[2])}

        for c in pop:
            for code, v in ligne(acces[c], *comptes[c], pop[c]).items():
                valeurs[code][c] = v
        total, total_com = (sum(v[i] for v in comptes.values()) for i in (0, 1))
        agregats[t.id] = ligne(acces[None], total, total_com, sum(pop.values()))

        parts = [con.execute("SELECT 100 * sum(pop) FILTER (WHERE medecin >= ? AND medecin < ?) / sum(pop) FROM acces",
                             [a, b]).fetchone()[0] or 0 for _, a, b in TRANCHES]
        par_type = dict(con.execute(f"SELECT TYPEQU, count(*) FROM bpe WHERE {dans} GROUP BY 1").fetchall())
        graphiques[t.id] = {
            "ACC_01": {"titre": "Part de la population selon la distance au médecin (%)", "unite": "%", "decimales": 1,
                       "points": [{"libelle": lib, "valeur": round(v, 1)} for (lib, _, _), v in zip(TRANCHES, parts)]},
            "COM_01": {"titre": "Commerces alimentaires de proximité par type", "unite": "commerces", "decimales": 0,
                       "points": [{"libelle": lib, "valeur": sum(par_type.get(c, 0) for c in codes)}
                                  for lib, codes in REGROUPEMENT]},
        }

        # Points : regroupés par adresse et par type, sans nom ni adresse (médecins : personnes physiques)
        points = con.execute(f"""
            SELECT round(LONGITUDE, 5), round(LATITUDE, 5), TYPEQU, count(*) FROM bpe
            WHERE {dans} AND TYPEQU IN ({liste_sql(POINTS)}) AND LONGITUDE IS NOT NULL
            GROUP BY 1, 2, 3 ORDER BY 3, 1, 2""").fetchall()
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [x, y]},
             "properties": {"type": POINTS[c][0], "groupe": POINTS[c][1], "nb": n}} for x, y, c, n in points]}
        (DATA / f"equipements-{t.id}.geojson").write_text(
            json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        attendus = sum(par_type.get(c, 0) for c in POINTS)
        print(f"  {total} équipements, {len(pop)} communes, population des carreaux {pop_carreaux:.0f} / "
              f"{sum(pop.values())}\n  points : {sum(p[3] for p in points)} équipements localisés sur {attendus}"
              f"\n  {agregats[t.id]}")

    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(json.dumps({"millesime": MILLESIME, "valeurs": valeurs, "agregats": agregats,
                                  "graphiques": graphiques}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Écrit :", SORTIE.relative_to(RACINE))


if __name__ == "__main__":
    main()
