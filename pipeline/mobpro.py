"""Mobilités domicile-travail : du recensement de l'INSEE aux indicateurs de l'OTD.

Source (Licence Ouverte) : recensement de la population 2023, base flux de mobilité
« déplacements domicile - lieu de travail », actifs de 15 ans ou plus ayant un emploi,
par commune de résidence et commune de travail. Les positions des mairies, qui servent
d'extrémités aux lignes de flux, viennent de geo.api.gouv.fr.

Sorties, lues par l'application :
  - app/otd/indicateurs/mobpro.json : indicateurs par commune et par territoire ;
  - app/otd/static/data/flux-<territoire>.geojson : lignes de flux entre communes.

Lancer depuis la racine du dépôt :
    python -m pip install -r pipeline/requirements.txt
    python pipeline/mobpro.py
"""

import json
import sys
import urllib.request
import zipfile
from pathlib import Path

import duckdb

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "app"))
from otd.referentiel import TERRITOIRES  # noqa: E402

MILLESIME = 2023
BRUT = RACINE / "donnees_brutes"
DATA = RACINE / "app" / "otd" / "static" / "data"
SORTIE = RACINE / "app" / "otd" / "indicateurs" / "mobpro.json"
NOM = f"base-flux-mobilite-domicile-lieu-travail-{MILLESIME}"
URL = f"https://www.insee.fr/fr/statistiques/fichier/8998300/{NOM}_csv.zip"

VILLE_CENTRE = {"nantes-metropole": ("44109", "Nantes"), "rennes-metropole": ("35238", "Rennes")}
SEUIL_FLUX = 200  # actifs, deux sens cumulés : en dessous, l'estimation par sondage est trop fragile


def telecharger() -> Path:
    chemin = BRUT / f"{NOM}.csv"
    if not chemin.exists():
        BRUT.mkdir(exist_ok=True)
        print("Téléchargement de la base flux (environ 12 Mo)…")
        archive = BRUT / f"{NOM}.zip"
        urllib.request.urlretrieve(URL, archive)
        with zipfile.ZipFile(archive) as z:
            z.extract(f"{NOM}.csv", BRUT)
        archive.unlink()
    return chemin


def mairies(siren: str) -> dict[str, list[float]]:
    url = f"https://geo.api.gouv.fr/epcis/{siren}/communes?fields=code,mairie"
    with urllib.request.urlopen(url, timeout=60) as r:
        return {c["code"]: [round(x, 5) for x in c["mairie"]["coordinates"]] for c in json.load(r)}


def main() -> None:
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE flux AS
        SELECT CODGEO AS res, DCLT AS trav, NBFLUX_C23_ACTOCC15P::DOUBLE AS n
        FROM read_csv('{telecharger().as_posix()}', delim=';', header=true, all_varchar=true)""")
    valeurs, agregats, graphiques = {"MOB_01": {}, "MOB_03": {}}, {}, {}

    for t in TERRITOIRES:
        props = [f["properties"] for f in json.loads((DATA / t.geojson).read_text(encoding="utf-8"))["features"]]
        noms = {p["code"]: p["nom"] for p in props}
        centre, nom_centre = VILLE_CENTRE[t.id]
        flux: dict[str, dict[str, float]] = {}
        for res, trav, n in con.execute("SELECT res, trav, n FROM flux WHERE list_contains(?, res)",
                                        [list(noms)]).fetchall():
            flux.setdefault(res, {})[trav] = n

        # Contrôles : on s'arrête plutôt que de publier des données incomplètes
        manquantes = [c for c in noms if c not in flux]
        if manquantes:
            raise SystemExit(f"Communes sans donnée : {manquantes}")
        actifs = {c: sum(d.values()) for c, d in flux.items()}
        total = sum(actifs.values())
        habitants = sum(p["population"] for p in props)
        if not 0.35 < total / habitants < 0.6:
            raise SystemExit(f"Part d'actifs en emploi incohérente : {total:.0f} / {habitants} habitants")

        sortants = {c: actifs[c] - flux[c].get(c, 0) for c in noms}
        pole = {c: max(((n, d) for d, n in flux[c].items() if d != c), default=(0, None)) for c in noms}
        for c in noms:
            valeurs["MOB_01"][c] = round(100 * sortants[c] / actifs[c], 1)
            valeurs["MOB_03"][c] = round(100 * pole[c][0] / actifs[c], 1)
        agregats[t.id] = {"MOB_01": round(100 * sum(sortants.values()) / total, 1),
                          "MOB_03": round(100 * sum(n for n, _ in pole.values()) / total, 1)}

        # Où travaillent les actifs : quatre destinations qui s'excluent et totalisent 100 %
        propre = total - sum(sortants.values())
        vers_centre = sum(flux[c].get(centre, 0) for c in noms if c != centre)
        autres = sum(n for c in noms for d, n in flux[c].items() if d in noms and d not in (c, centre))
        parts = [("Leur commune", propre), (f"{nom_centre} (venant d’ailleurs)", vers_centre),
                 ("Autre commune de la métropole", autres), ("Hors métropole", total - propre - vers_centre - autres)]
        graphiques[t.id] = {"MOB_01": {
            "titre": "Où travaillent les actifs du territoire (%)", "unite": "%", "decimales": 1,
            "points": [{"libelle": lib, "valeur": round(100 * n / total, 1)} for lib, n in parts]}}

        # Lignes entre communes du territoire, les plus gros flux en dernier (dessinés au-dessus)
        pos = mairies(t.siren_epci)
        paires = []
        for a in noms:
            for b in noms:
                if a < b:
                    ab, ba = flux[a].get(b, 0), flux[b].get(a, 0)
                    if ab + ba >= SEUIL_FLUX:
                        paires.append((ab + ba, a, b, ab, ba))
        paires.sort()
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [pos[a], pos[b]]},
             "properties": {"a": noms[a], "b": noms[b], "ab": round(ab), "ba": round(ba), "total": round(n)}}
            for n, a, b, ab, ba in paires]}
        (DATA / f"flux-{t.id}.geojson").write_text(
            json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        internes = sum(n for c in noms for d, n in flux[c].items() if d in noms and d != c)
        print(f"{t.nom} : {total:.0f} actifs en emploi pour {habitants} habitants\n  {agregats[t.id]}"
              f"\n  {graphiques[t.id]['MOB_01']['points']}"
              f"\n  {len(paires)} lignes, {100 * sum(p[0] for p in paires) / internes:.0f} % des flux internes"
              f"\n  principaux : {[(noms[a], noms[b], round(n)) for n, a, b, _, _ in paires[-4:]]}"
              f"\n  premiers pôles hors ville-centre : "
              f"{[(noms[c], noms.get(d, d), round(n)) for c, (n, d) in pole.items() if d != centre]}")

    SORTIE.write_text(json.dumps({"millesime": MILLESIME, "valeurs": valeurs, "agregats": agregats,
                                  "graphiques": graphiques}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Écrit :", SORTIE.relative_to(RACINE))


if __name__ == "__main__":
    main()
