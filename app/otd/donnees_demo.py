"""Données de démonstration, FICTIVES.

Elles remplacent provisoirement la vue diffusion.v_indic (format long :
code, maille, id_maille, millésime, valeur). Les valeurs sont calculées de
façon déterministe à partir du code indicateur et du code INSEE : elles sont
stables d'un lancement à l'autre mais ne décrivent pas la réalité.
Les contours des communes, eux, sont réels (geo.api.gouv.fr).
"""

import hashlib
import json
import random
from functools import lru_cache
from pathlib import Path

from .referentiel import INDICATEUR_PAR_CODE, MILLESIME_COURANT, MILLESIMES, TERRITOIRE_PAR_ID

DOSSIER_DATA = Path(__file__).parent / "static" / "data"
PALETTE = ["#E4ECF8", "#B3C8EA", "#6F96D4", "#2F62B5", "#0B3D91"]


@lru_cache
def communes(territoire_id: str) -> tuple[dict, ...]:
    """Features GeoJSON des communes du territoire, triées par nom."""
    chemin = DOSSIER_DATA / TERRITOIRE_PAR_ID[territoire_id].geojson
    features = json.loads(chemin.read_text(encoding="utf-8"))["features"]
    return tuple(sorted(features, key=lambda f: f["properties"]["nom"]))


def _rng(*cles) -> random.Random:
    graine = hashlib.sha256("|".join(map(str, cles)).encode()).hexdigest()
    return random.Random(int(graine[:16], 16))


def valeur(code: str, insee: str, annee: int) -> float:
    ind = INDICATEUR_PAR_CODE[code]
    r = _rng(code, insee)
    # base centrée et tendance modérée : les séries restent dans la plage sans saturer
    base, tendance = r.uniform(0.25, 0.75), r.uniform(-0.025, 0.025)
    bruit = _rng(code, insee, annee).uniform(-0.02, 0.02)
    f = min(1.0, max(0.0, base + tendance * (annee - MILLESIME_COURANT) + bruit))
    return round(ind.mini + (ind.maxi - ind.mini) * f, ind.decimales)


def valeurs_communes(code: str, territoire_id: str, annee: int = MILLESIME_COURANT) -> dict[str, float]:
    return {f["properties"]["code"]: valeur(code, f["properties"]["code"], annee) for f in communes(territoire_id)}


def agregat(code: str, territoire_id: str, annee: int = MILLESIME_COURANT) -> float:
    """Moyenne pondérée par la population des communes."""
    poids = {f["properties"]["code"]: f["properties"].get("population") or 1 for f in communes(territoire_id)}
    vals = valeurs_communes(code, territoire_id, annee)
    total = sum(poids.values())
    return round(sum(vals[c] * poids[c] for c in vals) / total, INDICATEUR_PAR_CODE[code].decimales)


def serie(code: str, territoire_id: str) -> list[dict]:
    return [{"annee": a, "valeur": agregat(code, territoire_id, a)} for a in MILLESIMES]


def seuils(valeurs: list[float], nb_classes: int = 5) -> list[float]:
    """Bornes intérieures par quantiles (nb_classes - 1 valeurs)."""
    v = sorted(valeurs)
    return [v[min(len(v) - 1, round(len(v) * k / nb_classes))] for k in range(1, nb_classes)]


def classe(x: float, bornes: list[float]) -> int:
    return sum(x >= b for b in bornes)


def carte(code: str, territoire_id: str) -> dict:
    """FeatureCollection prête pour MapLibre, avec la légende."""
    vals = valeurs_communes(code, territoire_id)
    bornes = seuils(list(vals.values()))
    features = []
    for f in communes(territoire_id):
        insee = f["properties"]["code"]
        features.append({
            "type": "Feature",
            "geometry": f["geometry"],
            "properties": {
                "insee": insee,
                "nom": f["properties"]["nom"],
                "valeur": vals[insee],
                "classe": classe(vals[insee], bornes),
            },
        })
    return {
        "type": "FeatureCollection",
        "features": features,
        "legende": {"seuils": bornes, "couleurs": PALETTE, "min": min(vals.values()), "max": max(vals.values())},
    }
