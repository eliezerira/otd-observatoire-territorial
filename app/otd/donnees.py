"""Accès aux données de l'observatoire : valeurs réelles quand elles existent, sinon fictives.

Le reste de l'application ne passe que par ce module. Un indicateur est réel s'il
figure dans indicateurs/bpe.json, produit par pipeline/bpe.py. Les données réelles n'ont
qu'un millésime : `valeur` renvoie None pour les autres années.
"""

import json
from functools import lru_cache
from pathlib import Path

from . import donnees_demo as demo
from .donnees_demo import PALETTE, classe, communes, seuils
from .referentiel import AXE_PAR_ID, INDICATEUR_PAR_CODE, MILLESIME_COURANT

BPE = json.loads((Path(__file__).parent / "indicateurs" / "bpe.json").read_text(encoding="utf-8"))

# Équipements affichés en points sur la carte du thème, et leur libellé de légende
POINTS_PAR_INDICATEUR = {
    "ACC_01": [("medecin", "Médecins généralistes")],
    "COM_01": [("commerce", "Commerces alimentaires")],
}


def est_reel(code: str) -> bool:
    return code in BPE["valeurs"]


def nature_axes(axes: list[int]) -> str:
    """« reel », « fictif » ou « mixte » pour l'ensemble des indicateurs de ces thèmes."""
    natures = {est_reel(i.code) for a in axes for i in AXE_PAR_ID[a].indicateurs}
    return "mixte" if len(natures) == 2 else "reel" if natures == {True} else "fictif"


def valeur(code: str, insee: str, annee: int = MILLESIME_COURANT) -> float | None:
    if est_reel(code):
        return BPE["valeurs"][code][insee] if annee == BPE["millesime"] else None
    return demo.valeur(code, insee, annee)


def agregat(code: str, territoire_id: str, annee: int = MILLESIME_COURANT) -> float | None:
    if est_reel(code):
        return BPE["agregats"][territoire_id][code] if annee == BPE["millesime"] else None
    return demo.agregat(code, territoire_id, annee)


def graphique(code: str, territoire_id: str) -> dict:
    """Titre, unité et points du graphique : répartition (réel) ou évolution annuelle (fictif)."""
    if est_reel(code):
        return BPE["graphiques"][territoire_id][code] | {"type": "repartition"}
    ind = INDICATEUR_PAR_CODE[code]
    serie = demo.serie(code, territoire_id)
    return {"type": "evolution", "titre": f"Évolution {serie[0]['annee']} – {serie[-1]['annee']}",
            "unite": ind.unite, "decimales": ind.decimales,
            "points": [{"libelle": str(p["annee"]), "valeur": p["valeur"]} for p in serie]}


@lru_cache
def _equipements(territoire_id: str) -> list[dict]:
    chemin = demo.DOSSIER_DATA / f"equipements-{territoire_id}.geojson"
    return json.loads(chemin.read_text(encoding="utf-8"))["features"]


def carte(code: str, territoire_id: str) -> dict:
    """FeatureCollection prête pour MapLibre, avec la légende et les équipements éventuels."""
    vals = {f["properties"]["code"]: valeur(code, f["properties"]["code"]) for f in communes(territoire_id)}
    bornes = seuils(list(vals.values()))
    groupes = [g for g, _ in POINTS_PAR_INDICATEUR.get(code, [])]
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": f["geometry"],
            "properties": {
                "insee": f["properties"]["code"],
                "nom": f["properties"]["nom"],
                "valeur": vals[f["properties"]["code"]],
                "classe": classe(vals[f["properties"]["code"]], bornes),
            },
        } for f in communes(territoire_id)],
        "legende": {"seuils": bornes, "couleurs": PALETTE, "min": min(vals.values()), "max": max(vals.values())},
        "equipements": {"type": "FeatureCollection", "features": [
            f for f in _equipements(territoire_id) if f["properties"]["groupe"] in groupes]} if groupes else None,
    }
