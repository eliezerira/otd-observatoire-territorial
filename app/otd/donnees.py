"""Accès aux données de l'observatoire : valeurs réelles quand elles existent, sinon fictives.

Le reste de l'application ne passe que par ce module. Un indicateur est réel s'il figure
dans un fichier de indicateurs/, produit par un script de pipeline/. Les données réelles
n'ont qu'un millésime, propre à leur source : `valeur` renvoie None pour les autres années.
"""

import json
from functools import lru_cache
from pathlib import Path

from . import donnees_demo as demo
from .donnees_demo import PALETTE, classe, communes, seuils
from .referentiel import AXE_PAR_ID, INDICATEUR_PAR_CODE, MILLESIME_COURANT, MILLESIMES

# Code d'un indicateur réel -> jeu de données qui le contient
REELS = {code: jeu for chemin in sorted((Path(__file__).parent / "indicateurs").glob("*.json"))
         for jeu in [json.loads(chemin.read_text(encoding="utf-8"))] for code in jeu["valeurs"]}

# Groupe d'équipements affiché en points sur la carte du thème
POINTS_PAR_INDICATEUR = {"ACC_01": "medecin", "COM_01": "commerce", "REC_01": "borne"}
FICHIER_POINTS = {"medecin": "equipements", "commerce": "equipements", "borne": "bornes"}

# Type d'équipement -> icône (static/icones/<icone>.svg) et couleur, dans l'ordre de la légende
ICONES = {
    "medecin": {
        "Médecin généraliste": ("medecin", "#C2255C"),
    },
    "commerce": {
        "Boulangerie-pâtisserie": ("boulangerie", "#B86E00"),
        "Boucherie charcuterie": ("boucherie", "#B3261E"),
        "Poissonnerie": ("poissonnerie", "#0B7A85"),
        "Fruits et légumes": ("fruits-legumes", "#2B8A3E"),
        "Commerce de boissons": ("boissons", "#7B2D8B"),
        "Épicerie": ("epicerie", "#D9480F"),
        "Supérette": ("superette", "#0F1E33"),
        "Autre commerce alimentaire": ("autre", "#5B6472"),
    },
    "borne": {
        "Recharge rapide (50 kW ou plus)": ("recharge-rapide", "#7B2D8B"),
        "Recharge normale (moins de 50 kW)": ("recharge-normale", "#2B8A3E"),
        "Puissance non renseignée": ("recharge-inconnue", "#5B6472"),
    },
}

# Lignes de flux entre communes affichées sur la carte du thème
INDICATEURS_FLUX = {"MOB_01"}
ACTIFS_PAR_PIXEL = 1200  # épaisseur proportionnelle, même échelle pour tous les territoires


def est_reel(code: str) -> bool:
    return code in REELS


def millesime(code: str) -> int:
    return REELS[code]["millesime"] if est_reel(code) else MILLESIME_COURANT


def millesimes_axes(axes: list[int]) -> str:
    """Millésimes des indicateurs de ces thèmes, par exemple « 2023, 2025 et 2026 »."""
    annees = sorted({millesime(i.code) for a in axes for i in AXE_PAR_ID[a].indicateurs}) or [MILLESIME_COURANT]
    *debut, dernier = map(str, annees)
    return f"{', '.join(debut)} et {dernier}" if debut else dernier


def annees(code: str) -> list[int]:
    """Années pour lesquelles l'indicateur peut avoir une valeur."""
    return [millesime(code)] if est_reel(code) else MILLESIMES


def nature_axes(axes: list[int]) -> str:
    """« reel », « fictif » ou « mixte » pour l'ensemble des indicateurs de ces thèmes."""
    natures = {est_reel(i.code) for a in axes for i in AXE_PAR_ID[a].indicateurs}
    return "mixte" if len(natures) == 2 else "reel" if natures == {True} else "fictif"


def valeur(code: str, insee: str, annee: int | None = None) -> float | None:
    """Sans année : dernier millésime disponible. None si la valeur n'existe pas pour cette commune."""
    annee = annee or millesime(code)
    if est_reel(code):
        return REELS[code]["valeurs"][code][insee] if annee == millesime(code) else None
    return demo.valeur(code, insee, annee)


def agregat(code: str, territoire_id: str, annee: int | None = None) -> float | None:
    annee = annee or millesime(code)
    if est_reel(code):
        return REELS[code]["agregats"][territoire_id][code] if annee == millesime(code) else None
    return demo.agregat(code, territoire_id, annee)


def graphique(code: str, territoire_id: str) -> dict:
    """Titre, unité et points du graphique : répartition (réel) ou évolution annuelle (fictif)."""
    if est_reel(code):
        return REELS[code]["graphiques"][territoire_id][code] | {"type": "repartition"}
    ind = INDICATEUR_PAR_CODE[code]
    serie = demo.serie(code, territoire_id)
    return {"type": "evolution", "titre": f"Évolution {serie[0]['annee']} – {serie[-1]['annee']}",
            "unite": ind.unite, "decimales": ind.decimales,
            "points": [{"libelle": str(p["annee"]), "valeur": p["valeur"]} for p in serie]}


@lru_cache
def _equipements(fichier: str, territoire_id: str) -> list[dict]:
    chemin = demo.DOSSIER_DATA / f"{fichier}-{territoire_id}.geojson"
    points = json.loads(chemin.read_text(encoding="utf-8"))["features"]
    for p in points:
        icone, couleur = ICONES[p["properties"]["groupe"]][p["properties"]["type"]]
        p["properties"] |= {"icone": icone, "couleur": couleur}
    return points


def legende_points(code: str) -> list[dict]:
    """Types d'équipements à légender sous la carte de cet indicateur."""
    types = ICONES.get(POINTS_PAR_INDICATEUR.get(code), {})
    return [{"libelle": libelle, "icone": icone} for libelle, (icone, _) in types.items()]


def _largeur(actifs: float) -> float:
    return round(max(0.6, actifs / ACTIFS_PAR_PIXEL), 1)


@lru_cache
def _flux(territoire_id: str) -> dict:
    chemin = demo.DOSSIER_DATA / f"flux-{territoire_id}.geojson"
    fc = json.loads(chemin.read_text(encoding="utf-8"))
    for f in fc["features"]:
        f["properties"]["largeur"] = _largeur(f["properties"]["total"])
    return fc


def legende_flux(code: str) -> list[dict]:
    """Épaisseurs de référence à légender sous la carte de cet indicateur."""
    return [{"actifs": n, "largeur": _largeur(n)} for n in (1000, 5000, 15000)] if code in INDICATEURS_FLUX else []


def carte(code: str, territoire_id: str) -> dict:
    """FeatureCollection prête pour MapLibre, avec la légende et les équipements éventuels."""
    vals = {f["properties"]["code"]: valeur(code, f["properties"]["code"]) for f in communes(territoire_id)}
    bornes, mini = seuils(list(vals.values())), min(vals.values())
    groupe = POINTS_PAR_INDICATEUR.get(code)
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": f["geometry"],
            "properties": {
                "insee": f["properties"]["code"],
                "nom": f["properties"]["nom"],
                "valeur": vals[f["properties"]["code"]],
                # le minimum reste en classe 0, même si beaucoup de communes le partagent (zéros)
                "classe": classe(v, bornes) if (v := vals[f["properties"]["code"]]) > mini else 0,
            },
        } for f in communes(territoire_id)],
        "legende": {"seuils": bornes, "couleurs": PALETTE, "min": min(vals.values()), "max": max(vals.values())},
        "equipements": {"type": "FeatureCollection", "features": [
            f for f in _equipements(FICHIER_POINTS[groupe], territoire_id) if f["properties"]["groupe"] == groupe]} if groupe else None,
        "flux": _flux(territoire_id) if code in INDICATEURS_FLUX else None,
    }
