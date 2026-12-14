"""Données lues en direct dans des API publiques.

Chaque source donne, pour un territoire, un « jeu » de même forme que les fichiers de
indicateurs/ (millesime, valeurs, agregats, graphiques), avec en plus la date de mise à jour
et les points à afficher. La réponse est gardée en mémoire DUREE_CACHE secondes. Si l'API ne
répond pas, on sert la dernière réponse connue, sinon la copie de secours du dépôt.

Ajouter une source : écrire une fonction `lire_...` et une fonction `jeu_...`, puis déclarer
ses indicateurs dans SOURCES. Actualiser les copies de secours : python -m otd.sources_api
"""

import json
import logging
import threading
import time
import urllib.request
from collections import Counter
from pathlib import Path

from .donnees_demo import communes
from .geo import commune_du_point
from .referentiel import TERRITOIRES

DUREE_CACHE = 6 * 3600
SURFACES = json.loads((Path(__file__).parent / "indicateurs" / "surface.json").read_text(encoding="utf-8"))["valeurs"]["ADM_05"]
DELAI_REPRISE = 300  # après un échec, on ne réinterroge pas l'API avant 5 minutes
DELAI_MAX = 6  # secondes accordées à chaque appel
SECOURS = Path(__file__).parent / "secours"
journal = logging.getLogger("otd.sources_api")


def _json(url: str):
    with urllib.request.urlopen(url, timeout=DELAI_MAX) as reponse:
        return json.load(reponse)


# ---------- Composteurs partagés (licence ODbL) ----------

API_COMPOSTEURS = {
    "nantes-metropole": "https://data.nantesmetropole.fr/api/explore/v2.1/catalog/datasets/"
                        "512042839_composteurs-quartier-nantes-metropole",
    "rennes-metropole": "https://data.rennesmetropole.fr/api/explore/v2.1/catalog/datasets/composteurs-collectifs",
}
TYPES_COMPOSTEURS = {  # catégorie de la source nantaise -> type affiché
    "Composteur ouvert au quartier": "Composteur de quartier",
    "Composteur en résidence - copropriété": "Composteur de résidence",
    "Composteur Pédagogique en établissement scolaire": "Composteur scolaire",
    "Jardin": "Composteur de jardin collectif",
}


def lire_composteurs(territoire_id: str) -> dict:
    """Appelle l'API et n'en garde que l'utile, sans nom ni adresse."""
    url = API_COMPOSTEURS[territoire_id]
    maj = _json(url)["metas"]["default"]["modified"][:10]
    composteurs = []
    for r in _json(url + "/exports/json"):
        position = r.get("location") or r.get("geo_point_2d")
        if not position:
            continue
        if territoire_id == "rennes-metropole":  # inventaire limité aux immeubles et lotissements
            type_ = "Composteur de résidence"
        else:
            type_ = TYPES_COMPOSTEURS.get(r.get("categorie"), "Autre composteur partagé")
        annee = str(r.get("annee") or "")[:4]
        composteurs.append({"x": round(position["lon"], 5), "y": round(position["lat"], 5), "type": type_,
                            "domaine": r.get("domaine"), "annee": int(annee) if annee.isdigit() else None})
    if not composteurs:
        raise ValueError("réponse vide")
    return {"maj": maj, "composteurs": composteurs}


def jeu_composteurs(territoire_id: str, brut: dict) -> dict:
    features = communes(territoire_id)
    habitants = {f["properties"]["code"]: f["properties"]["population"] for f in features}
    localises = [c | {"commune": commune_du_point(features, c["x"], c["y"])} for c in brut["composteurs"]]
    localises = [c for c in localises if c["commune"]]
    nb = Counter(c["commune"] for c in localises)

    if territoire_id == "rennes-metropole":
        titre = "Composteurs par domaine"
        parts = Counter({"privé": "Domaine privé", "public": "Domaine public"}.get(c["domaine"], "Non renseigné")
                        for c in localises)
    else:
        titre = "Composteurs par type"
        parts = Counter(c["type"].removeprefix("Composteur de ").removeprefix("Composteur ").capitalize()
                        for c in localises)
    return {
        "millesime": int(brut["maj"][:4]),
        "maj": brut["maj"],
        "valeurs": {"COP_01": {c: round(10000 * nb[c] / h, 1) for c, h in habitants.items()},
                    "COP_02": {c: nb[c] for c in habitants},
                    "COP_03": {c: round(nb[c] / SURFACES[c], 2) for c in habitants}},
        "agregats": {territoire_id: {"COP_01": round(10000 * len(localises) / sum(habitants.values()), 1),
                                     "COP_02": len(localises),
                                     "COP_03": round(len(localises) / sum(SURFACES[c] for c in habitants), 2)}},
        "graphiques": {territoire_id: {"COP_01": {
            "titre": titre, "unite": "composteurs", "decimales": 0,
            "points": [{"libelle": lib, "valeur": n} for lib, n in parts.most_common()]}}},
        "points": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [c["x"], c["y"]]},
                    "properties": {"type": c["type"], "groupe": "composteur", "nb": 1,
                                   "detail": f"En service depuis {c['annee']}" if c["annee"] else ""}}
                   for c in localises],
    }


# ---------- Mécanique commune ----------

# nom de la source -> (lecture de l'API, calcul du jeu, codes des indicateurs)
SOURCES = {"composteurs": (lire_composteurs, jeu_composteurs, ("COP_01", "COP_02", "COP_03"))}
SOURCE_PAR_CODE = {code: nom for nom, (_, _, codes) in SOURCES.items() for code in codes}

_cache: dict[tuple[str, str], tuple[float, dict]] = {}  # (source, territoire) -> (expiration, jeu)
_verrou = threading.Lock()


def jeu(code: str, territoire_id: str) -> dict:
    """Jeu de données à jour pour cet indicateur et ce territoire."""
    cle = (SOURCE_PAR_CODE[code], territoire_id)
    with _verrou:  # une seule requête à la fois vers l'API, les autres attendent le résultat
        expiration, connu = _cache.get(cle, (0, None))
        if time.monotonic() < expiration:
            return connu
        lire, calculer, _ = SOURCES[cle[0]]
        try:
            resultat, duree = calculer(territoire_id, lire(territoire_id)) | {"secours": False}, DUREE_CACHE
        except Exception as erreur:  # réseau, format inattendu : le site doit rester disponible
            journal.warning("API %s indisponible pour %s : %r", *cle, erreur)
            if connu is None:
                brut = json.loads((SECOURS / f"{cle[0]}-{territoire_id}.json").read_text(encoding="utf-8"))
                connu = calculer(territoire_id, brut)
            resultat, duree = connu | {"secours": True}, DELAI_REPRISE
        _cache[cle] = (time.monotonic() + duree, resultat)
        return resultat


if __name__ == "__main__":
    SECOURS.mkdir(exist_ok=True)
    for nom, (lire, calculer, _) in SOURCES.items():
        for t in TERRITOIRES:
            brut = lire(t.id)
            resultat = calculer(t.id, brut)
            (SECOURS / f"{nom}-{t.id}.json").write_text(
                json.dumps(brut, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(nom, t.nom, brut["maj"], f"{len(resultat['points'])} localisés sur {len(brut['composteurs'])}",
                  resultat["agregats"][t.id], resultat["graphiques"][t.id]["COP_01"]["points"])
