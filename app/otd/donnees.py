"""Accès aux données de l'observatoire : valeurs réelles quand elles existent, sinon fictives.

Le reste de l'application ne passe que par ce module. Un indicateur est réel s'il figure
dans un fichier de indicateurs/, produit par un script de pipeline/, ou s'il est lu en direct
dans une API publique (sources_api.py). Les données réelles n'ont qu'un millésime par commune,
propre à leur source : `valeur` renvoie None pour les autres années, et pour les communes que
la source ne renseigne pas (secret statistique, trop peu de ventes…).
"""

import json
from functools import lru_cache
from pathlib import Path

from . import donnees_demo as demo
from . import sources_api
from .cartographie import representation
from .donnees_demo import communes
from .referentiel import AXE_PAR_ID, INDICATEUR_PAR_CODE, MILLESIME_COURANT, MILLESIMES, TERRITOIRES

# Code d'un indicateur réel -> jeu de données qui le contient
REELS = {code: jeu for chemin in sorted((Path(__file__).parent / "indicateurs").glob("*.json"))
         for jeu in [json.loads(chemin.read_text(encoding="utf-8"))] for code in jeu["valeurs"]}

# Groupe d'équipements affiché en points sur la carte du thème
POINTS_PAR_INDICATEUR = {"ACC_01": "medecin", "COM_01": "commerce", "REC_01": "borne", "COP_03": "composteur"}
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
    "composteur": {
        "Composteur de quartier": ("compost-quartier", "#2B8A3E"),
        "Composteur de résidence": ("compost-residence", "#B86E00"),
        "Composteur scolaire": ("compost-ecole", "#0B7A85"),
        "Composteur de jardin collectif": ("compost-jardin", "#C2255C"),
        "Autre composteur partagé": ("compost-autre", "#5B6472"),
    },
}

# Lignes de flux entre communes affichées sur la carte du thème
INDICATEURS_FLUX = {"MOB_01"}
ACTIFS_PAR_PIXEL = 1200  # épaisseur proportionnelle, même échelle pour tous les territoires


def est_reel(code: str) -> bool:
    return code in REELS or code in sources_api.SOURCE_PAR_CODE


def _jeu(code: str, territoire_id: str) -> dict:
    """Jeu de données d'un indicateur réel : fichier du dépôt, ou API en direct."""
    return REELS[code] if code in REELS else sources_api.jeu(code, territoire_id)


@lru_cache
def _territoire_par_commune() -> dict[str, str]:
    return {f["properties"]["code"]: t.id for t in TERRITOIRES for f in communes(t.id)}


def millesime(code: str, territoire_id: str) -> int:
    return _jeu(code, territoire_id)["millesime"] if est_reel(code) else MILLESIME_COURANT


def mise_a_jour(code: str, territoire_id: str) -> dict | None:
    """Pour une donnée lue par API : date de la source, et si l'on sert la copie de secours."""
    if code not in sources_api.SOURCE_PAR_CODE:
        return None
    jeu = _jeu(code, territoire_id)
    return {"date": "/".join(reversed(jeu["maj"].split("-"))), "secours": jeu["secours"]}


def millesimes_axes(axes: list[int], territoire_id: str) -> str:
    """Millésimes des indicateurs de ces thèmes, par exemple « 2023, 2025 et 2026 »."""
    annees = sorted({millesime(i.code, territoire_id) for a in axes for i in AXE_PAR_ID[a].indicateurs}) or [MILLESIME_COURANT]
    *debut, dernier = map(str, annees)
    return f"{', '.join(debut)} et {dernier}" if debut else dernier


def annees(code: str, territoire_id: str) -> list[int]:
    """Années pour lesquelles l'indicateur peut avoir une valeur."""
    return [millesime(code, territoire_id)] if est_reel(code) else MILLESIMES


def nature_axes(axes: list[int]) -> str:
    """« reel », « fictif » ou « mixte » pour l'ensemble des indicateurs de ces thèmes."""
    natures = {est_reel(i.code) for a in axes for i in AXE_PAR_ID[a].indicateurs}
    return "mixte" if len(natures) == 2 else "reel" if natures == {True} else "fictif"


def date_valeur(code: str, territoire_id: str) -> str:
    """Année ou période de la valeur affichée, par exemple « 2023 » ou « 2023–2025 »."""
    if est_reel(code) and code in (periodes := _jeu(code, territoire_id).get("periodes", {})):
        return periodes[code]
    return str(millesime(code, territoire_id))


def calcul_territoire(code: str, territoire_id: str) -> str | None:
    """Précision à afficher quand la valeur du territoire n'est pas un simple total ou taux d'ensemble."""
    return _jeu(code, territoire_id).get("calculs", {}).get(code) if est_reel(code) else None


def comparaison(code: str, territoire_id: str) -> tuple[int, float] | None:
    """(année, valeur du territoire) à laquelle comparer un indicateur réel, si la source le permet."""
    avant = _jeu(code, territoire_id).get("avant") if est_reel(code) else None
    v = avant["agregats"][territoire_id].get(code) if avant else None
    return None if v is None else (avant["millesime"], v)


def valeur(code: str, insee: str, annee: int | None = None) -> float | None:
    """Sans année : dernier millésime disponible. None si la valeur n'existe pas pour cette commune."""
    if est_reel(code):
        jeu = _jeu(code, _territoire_par_commune()[insee])
        return jeu["valeurs"][code][insee] if annee in (None, jeu["millesime"]) else None
    return demo.valeur(code, insee, annee or MILLESIME_COURANT)


def agregat(code: str, territoire_id: str, annee: int | None = None) -> float | None:
    if est_reel(code):
        jeu = _jeu(code, territoire_id)
        return jeu["agregats"][territoire_id][code] if annee in (None, jeu["millesime"]) else None
    return demo.agregat(code, territoire_id, annee or MILLESIME_COURANT)


def graphique(code: str, territoire_id: str) -> dict:
    """Titre, unité et points du graphique : répartition fournie par la source, à défaut classement des
    communes, ou évolution annuelle pour un indicateur fictif."""
    ind = INDICATEUR_PAR_CODE[code]
    if est_reel(code):
        prevu = _jeu(code, territoire_id).get("graphiques", {}).get(territoire_id, {}).get(code)
        if prevu:
            return prevu | {"type": "repartition"}
        rang = sorted(((v, f["properties"]["nom"]) for f in communes(territoire_id)
                       if (v := valeur(code, f["properties"]["code"])) is not None), key=lambda x: (-x[0], x[1]))
        return {"type": "classement", "titre": "Communes aux valeurs les plus élevées",
                "unite": ind.unite, "decimales": ind.decimales,
                "points": [{"libelle": nom, "valeur": v} for v, nom in rang[:5]]}
    serie = demo.serie(code, territoire_id)
    return {"type": "evolution", "titre": f"Évolution {serie[0]['annee']} – {serie[-1]['annee']}",
            "unite": ind.unite, "decimales": ind.decimales,
            "points": [{"libelle": str(p["annee"]), "valeur": p["valeur"]} for p in serie]}


@lru_cache
def _equipements(fichier: str, territoire_id: str) -> list[dict]:
    chemin = demo.DOSSIER_DATA / f"{fichier}-{territoire_id}.geojson"
    points = json.loads(chemin.read_text(encoding="utf-8"))["features"]
    return points


def _points(code: str, territoire_id: str) -> list[dict]:
    """Points à afficher sur la carte de cet indicateur, avec leur icône et leur couleur."""
    groupe = POINTS_PAR_INDICATEUR.get(code)
    if not groupe:
        return []
    if code in sources_api.SOURCE_PAR_CODE:
        source = _jeu(code, territoire_id)["points"]
    else:
        source = [p for p in _equipements(FICHIER_POINTS[groupe], territoire_id) if p["properties"]["groupe"] == groupe]
    points = []
    for p in source:
        icone, couleur = ICONES[groupe][p["properties"]["type"]]
        points.append(p | {"properties": p["properties"] | {"icone": icone, "couleur": couleur}})
    return points


def legende_points(code: str, territoire_id: str) -> list[dict]:
    """Types de points présents sur la carte de cet indicateur, dans l'ordre de ICONES."""
    presents = {p["properties"]["type"] for p in _points(code, territoire_id)}
    types = ICONES.get(POINTS_PAR_INDICATEUR.get(code), {})
    return [{"libelle": lib, "icone": icone} for lib, (icone, _) in types.items() if lib in presents]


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
    """Valeurs par commune, représentation et légende, avec les points et les flux éventuels.
    Les contours, identiques pour tous les indicateurs, viennent de cartographie.contours."""
    points = _points(code, territoire_id)
    valeurs = {f["properties"]["code"]: valeur(code, f["properties"]["code"]) for f in communes(territoire_id)}
    return representation(INDICATEUR_PAR_CODE[code], valeurs) | {
        "equipements": {"type": "FeatureCollection", "features": points} if points else None,
        "flux": _flux(territoire_id) if code in INDICATEURS_FLUX else None,
    }
