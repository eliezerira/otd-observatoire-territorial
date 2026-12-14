"""Bornes de recharge : de la base nationale des IRVE aux indicateurs de l'OTD.

Source (Licence Ouverte) : base nationale des infrastructures de recharge pour véhicules
électriques, consolidée chaque jour par data.gouv.fr. Une ligne par point de recharge (une
borne peut en avoir plusieurs) ; un même point déclaré par plusieurs organismes n'est compté
qu'une fois. Le rattachement à la commune se fait par la position, car
le code commune déclaré est souvent vide ou remplacé par un code postal.

Sorties, lues par l'application :
  - app/otd/indicateurs/irve.json : indicateurs par commune et par territoire ;
  - app/otd/static/data/bornes-<territoire>.geojson : stations affichées sur les cartes.

Lancer depuis la racine du dépôt (supprimer donnees_brutes/irve.csv pour actualiser) :
    python -m pip install -r pipeline/requirements.txt
    python pipeline/irve.py
"""

import json
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "app"))
from otd.referentiel import TERRITOIRES  # noqa: E402

BRUT = RACINE / "donnees_brutes"
DATA = RACINE / "app" / "otd" / "static" / "data"
SORTIE = RACINE / "app" / "otd" / "indicateurs" / "irve.json"
URL = "https://www.data.gouv.fr/api/1/datasets/r/eb76d20a-8501-400e-b336-d85724de5435"  # dernière version

RAPIDE = 50  # kW
TRANCHES = [("Moins de 10 kW", 0, 10), ("10–49 kW", 10, 50), ("50–149 kW", 50, 150), ("150 kW et plus", 150, 1e9)]


def telecharger() -> Path:
    chemin = BRUT / "irve.csv"
    if not chemin.exists():
        BRUT.mkdir(exist_ok=True)
        print("Téléchargement de la base nationale des IRVE (environ 115 Mo)…")
        partiel = chemin.with_suffix(".partiel")
        urllib.request.urlretrieve(URL, partiel)
        partiel.replace(chemin)
    return chemin


def contient(geometrie: dict, x: float, y: float) -> bool:
    """Point dans polygone, par parité des traversées (gère trous et multipolygones)."""
    polygones = [geometrie["coordinates"]] if geometrie["type"] == "Polygon" else geometrie["coordinates"]
    dedans = False
    for anneau in (a for p in polygones for a in p):
        for (x1, y1), (x2, y2) in zip(anneau, anneau[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                dedans = not dedans
    return dedans


def position_contredite(p: dict, dep: str) -> bool:
    """Adresse dans un autre département, sans code commune pour confirmer la position."""
    codes = re.findall(r"\b\d{5}\b", p["adresse"] or "")
    return bool(codes) and not any(c.startswith(dep) for c in codes) and not (p["insee"] or "").startswith(dep)


def indicateurs(points: list[dict], habitants: int) -> dict:
    connus = [p for p in points if p["kw"] > 0]
    return {"REC_01": round(1000 * len(points) / habitants, 2),
            "REC_02": round(100 * sum(p["kw"] >= RAPIDE for p in connus) / len(connus), 1) if connus else None,
            # par position : certains opérateurs déclarent une station par prise
            "REC_03": len({(round(p["x"], 5), round(p["y"], 5)) for p in points})}


def main() -> None:
    con = duckdb.connect()
    con.execute(f"""
        CREATE TABLE irve AS
        SELECT id_pdc_itinerance AS pdc, code_insee_commune AS insee,
               adresse_station AS adresse, datagouv_organization_or_owner AS source, last_modified AS maj,
               coalesce(TRY_CAST(puissance_nominale AS DOUBLE), 0) AS kw,
               TRY_CAST(consolidated_longitude AS DOUBLE) AS x, TRY_CAST(consolidated_latitude AS DOUBLE) AS y
        FROM read_csv('{telecharger().as_posix()}', delim=',', quote='"', escape='"', header=true, all_varchar=true)
        QUALIFY row_number() OVER (PARTITION BY pdc ORDER BY maj DESC) = 1""")
    derniere_maj = con.execute("SELECT max(maj) FROM irve").fetchone()[0]
    valeurs, agregats, graphiques = {"REC_01": {}, "REC_02": {}, "REC_03": {}}, {}, {}

    for t in TERRITOIRES:
        communes = json.loads((DATA / t.geojson).read_text(encoding="utf-8"))["features"]
        dep = communes[0]["properties"]["code"][:2]
        coords = [c for f in communes for p in (
            [f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"])
            for c in p[0]]
        xs, ys = [c[0] for c in coords], [c[1] for c in coords]
        cur = con.execute("SELECT * FROM irve WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ? ORDER BY pdc",
                          [min(xs), max(xs), min(ys), max(ys)])
        noms = [d[0] for d in cur.description]
        points = []
        for ligne in cur.fetchall():
            p = dict(zip(noms, ligne))
            p["commune"] = next((f["properties"]["code"] for f in communes
                                 if contient(f["geometry"], p["x"], p["y"])), None)
            if p["commune"]:
                points.append(p)
        bruts = len(points)
        points = [p for p in points if not position_contredite(p, dep)]
        if len(points) < 100:
            raise SystemExit(f"{t.nom} : seulement {len(points)} points de recharge, source à vérifier")

        par_commune = defaultdict(list)
        for p in points:
            par_commune[p["commune"]].append(p)
        for f in communes:
            c = f["properties"]
            for code, v in indicateurs(par_commune[c["code"]], c["population"]).items():
                valeurs[code][c["code"]] = v
        agregats[t.id] = indicateurs(points, sum(f["properties"]["population"] for f in communes))

        puissances = [p["kw"] for p in points]
        graphiques[t.id] = {"REC_01": {
            "titre": "Points de recharge par puissance", "unite": "points", "decimales": 0,
            "points": [{"libelle": lib, "valeur": sum(0 < k and a <= k < b for k in puissances)}
                       for lib, a, b in TRANCHES] + [{"libelle": "Non renseignée", "valeur": puissances.count(0)}]}}

        stations = defaultdict(list)
        for p in points:
            stations[round(p["x"], 5), round(p["y"], 5)].append(p["kw"])
        features = []
        for (x, y), kws in sorted(stations.items()):
            maxi = max(kws)
            type_ = ("Recharge rapide (50 kW ou plus)" if maxi >= RAPIDE else
                     "Recharge normale (moins de 50 kW)" if maxi > 0 else "Puissance non renseignée")
            detail = f"{len(kws)} point{'s' if len(kws) > 1 else ''} de recharge"
            if maxi:
                detail += f", jusqu’à {maxi:.0f} kW"
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [x, y]},
                             "properties": {"type": type_, "groupe": "borne", "nb": len(kws), "detail": detail}})
        (DATA / f"bornes-{t.id}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False,
                       separators=(",", ":")), encoding="utf-8")
        print(f"{t.nom} : {bruts} points de recharge, {bruts - len(points)} mal localisés, "
              f"{len(points)} retenus\n  {agregats[t.id]}\n  {graphiques[t.id]['REC_01']['points']}"
              f"\n  {len(features)} emplacements : {dict(Counter(f['properties']['type'] for f in features))}"
              f"\n  sans borne : {[f['properties']['nom'] for f in communes if not par_commune[f['properties']['code']]]}")

    SORTIE.write_text(json.dumps({"millesime": int(derniere_maj[:4]), "valeurs": valeurs, "agregats": agregats,
                                  "graphiques": graphiques}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Dernière mise à jour de la source :", derniere_maj, "\nÉcrit :", SORTIE.relative_to(RACINE))


if __name__ == "__main__":
    main()
