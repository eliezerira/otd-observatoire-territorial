"""Choix cartographiques de l'observatoire : sémiologie, discrétisation, géométries d'habillage.

Règles appliquées à chaque indicateur :
 - une quantité (nombre d'équipements, habitants, hectares…) se lit en cercles proportionnels,
   car colorer une commune selon un nombre brut ferait surtout voir les grandes communes ;
 - un taux, un prix ou une distance se lit en aplats, du clair au foncé, en 5 classes au plus ;
 - les classes suivent les seuils naturels (Jenks), qui regroupent les communes qui se ressemblent ;
 - une valeur qui change de sens autour d'un pivot (0 pour un solde) prend deux teintes opposées ;
 - quand plusieurs communes sont à zéro, elles forment une classe à part.
"""

from functools import lru_cache

from .donnees_demo import communes
from .geo import contient
from .referentiel import Indicateur

PALETTE = ["#E4ECF8", "#B3C8EA", "#6F96D4", "#2F62B5", "#0B3D91"]
SOUS_PIVOT = ["#F6D3AE", "#DE9148", "#9A4A0B"]   # du plus proche au plus éloigné du pivot
SUR_PIVOT = ["#C3D3EE", "#6F96D4", "#0B3D91"]
ZERO = "#FFFFFF"
# Couleurs retenues dans une palette de 5 ou de 4 teintes, selon le nombre de classes
TEINTES = {5: {1: [2], 2: [1, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 3, 4]},
           4: {1: [1], 2: [0, 2], 3: [0, 1, 3], 4: [0, 1, 2, 3]}}


# ---------- Discrétisation ----------

def jenks(valeurs: list[float], k: int) -> list[float]:
    """Plus petite valeur de chaque classe, pour k classes de variance interne minimale (Fisher-Jenks).
    Les valeurs égales restent toujours dans la même classe."""
    distinctes = sorted(set(valeurs))
    k, n = min(k, len(distinctes)), len(distinctes)
    poids = [valeurs.count(v) for v in distinctes]
    sw, sx, sxx = [0.0], [0.0], [0.0]
    for v, p in zip(distinctes, poids):
        sw.append(sw[-1] + p), sx.append(sx[-1] + p * v), sxx.append(sxx[-1] + p * v * v)

    def ecart(i, j):  # somme des carrés des écarts de distinctes[i:j]
        return sxx[j] - sxx[i] - (sx[j] - sx[i]) ** 2 / (sw[j] - sw[i])

    cout = [ecart(0, j) if j else 0.0 for j in range(n + 1)]
    coupes = []
    for c in range(2, k + 1):
        nouveau, coupe = [float("inf")] * (n + 1), [0] * (n + 1)
        for j in range(c, n + 1):
            nouveau[j], coupe[j] = min((cout[i] + ecart(i, j), i) for i in range(c - 1, j))
        cout = nouveau
        coupes.append(coupe)
    debuts, j = [], n
    for coupe in reversed(coupes):
        j = coupe[j]
        debuts.append(distinctes[j])
    return [distinctes[0]] + debuts[::-1]


def _rang(v: float, debuts: list[float]) -> int:
    return sum(v >= d for d in debuts) - 1


def _nb_classes(n: int) -> int:
    return 3 if n < 12 else 4 if n < 20 else 5


def _couleurs_aplat(ind: Indicateur, connues: list[float]) -> tuple[dict[float, tuple], str]:
    """Pour chaque valeur : (ordre dans la légende, couleur). Et la méthode, à écrire sous la carte."""
    distinctes = sorted(set(connues))
    if ind.modalites:
        teintes = TEINTES[5][len(ind.modalites)]
        return {v: (int(v), PALETTE[teintes[int(v) - 1]]) for v in distinctes}, "Catégories définies par la source"
    if distinctes[0] < ind.pivot < distinctes[-1]:
        # mêmes seuils des deux côtés : une même intensité vaut un même écart au pivot
        debuts = jenks([abs(v - ind.pivot) for v in connues], 3)
        rangs = {v: _rang(abs(v - ind.pivot), debuts) for v in distinctes}
        return ({v: (r, SUR_PIVOT[r]) if v >= ind.pivot else (-r - 1, SOUS_PIVOT[r]) for v, r in rangs.items()},
                f"Deux teintes de part et d’autre de {ind.pivot:g}, seuils naturels (Jenks)")
    if len(distinctes) == 1:
        return {distinctes[0]: (0, PALETTE[2])}, "Même valeur dans toutes les communes"
    if distinctes[0] == 0 and connues.count(0) >= 3:
        positives = [v for v in connues if v > 0]
        debuts = jenks(positives, min(4, _nb_classes(len(positives))))
        teintes = TEINTES[4][len(debuts)]
        return ({v: (0, ZERO) if v == 0 else (1 + (r := _rang(v, debuts)), PALETTE[1:][teintes[r]]) for v in distinctes},
                "Valeurs nulles à part, puis seuils naturels (Jenks)")
    debuts = jenks(connues, _nb_classes(len(connues)))
    teintes = TEINTES[5][len(debuts)]
    return {v: (r := _rang(v, debuts), PALETTE[teintes[r]]) for v in distinctes}, "Seuils naturels (Jenks)"


def _valeur_ronde(x: float, decimales: int) -> float:
    """Valeur de légende lisible : 1, 2 ou 5 fois une puissance de 10, sans dépasser x."""
    candidats = [m * 10.0 ** e for e in range(-decimales, 9) for m in (1, 2, 5) if m * 10.0 ** e <= x]
    return round(max(candidats), decimales) if candidats else 0


def representation(ind: Indicateur, valeurs: dict[str, float | None]) -> dict:
    """Mode de représentation, couleur de chaque commune et légende."""
    arrondies = {c: None if v is None else round(v, ind.decimales) + 0.0 for c, v in valeurs.items()}
    connues = [v for v in arrondies.values() if v is not None]
    commun = {"manquantes": len(valeurs) - len(connues)}
    if ind.quantite:
        maxi = max(connues)
        reperes = sorted({maxi, _valeur_ronde(maxi / 3.5, ind.decimales), _valeur_ronde(maxi / 18, ind.decimales)} - {0})
        return {"mode": "cercles",
                "communes": {c: {"valeur": v} for c, v in arrondies.items()},
                "legende": commun | {"max": maxi, "reperes": reperes, "nulles": connues.count(0),
                                     "methode": "Surface des cercles proportionnelle à la valeur"}}
    par_valeur, methode = _couleurs_aplat(ind, connues)
    classes = []
    for cle in sorted(set(par_valeur.values())):
        membres = [v for v in connues if par_valeur[v] == cle]
        classes.append({"couleur": cle[1], "min": min(membres), "max": max(membres), "nb": len(membres),
                        "libelle": ind.modalites[int(membres[0]) - 1] if ind.modalites else None})
    return {"mode": "aplats",
            "communes": {c: {"valeur": v, "couleur": None if v is None else par_valeur[v][1]} for c, v in arrondies.items()},
            "legende": commun | {"classes": classes, "methode": methode}}


# ---------- Habillage ----------

def _centre(geometrie: dict) -> list[float]:
    """Point où placer le cercle et le nom : centre de gravité, ou point le plus intérieur s'il tombe dehors."""
    anneau = geometrie["coordinates"][0]
    aire = cx = cy = 0.0
    x0, y0 = anneau[0]
    for (x1, y1), (x2, y2) in zip(anneau, anneau[1:]):
        d = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        aire, cx, cy = aire + d, cx + d * (x1 + x2 - 2 * x0), cy + d * (y1 + y2 - 2 * y0)
    x, y = x0 + cx / (3 * aire), y0 + cy / (3 * aire)
    if not contient(geometrie, x, y):
        xs, ys = [p[0] for p in anneau], [p[1] for p in anneau]
        grille = [(min(xs) + (max(xs) - min(xs)) * i / 30, min(ys) + (max(ys) - min(ys)) * j / 30)
                  for i in range(31) for j in range(31)]
        x, y = max((p for p in grille if contient(geometrie, *p)),
                   key=lambda p: min((p[0] - a) ** 2 + (p[1] - b) ** 2 for a, b in anneau))
    return [round(x, 5), round(y, 5)]


def _contour(features) -> list[list]:
    """Limite de la métropole : les segments qui n'appartiennent qu'à une commune, remis bout à bout."""
    segments = {}
    for f in features:
        for anneau in f["geometry"]["coordinates"]:
            for a, b in zip(map(tuple, anneau), map(tuple, anneau[1:])):
                cle = (min(a, b), max(a, b))
                segments[cle] = None if cle in segments else (a, b)
    suivants = dict(s for s in segments.values() if s)
    anneaux = []
    while suivants:
        depart, point = suivants.popitem()
        anneau = [depart, point]
        while point != depart:
            point = suivants.pop(point)
            anneau.append(point)
        anneaux.append([list(p) for p in anneau])
    return anneaux


@lru_cache
def contours(territoire_id: str) -> dict:
    """Géométries communes à toutes les cartes d'un territoire, chargées une seule fois par la page."""
    features = communes(territoire_id)
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "geometry": f["geometry"], "properties": {
            "insee": f["properties"]["code"], "nom": f["properties"]["nom"],
            "population": f["properties"]["population"], "centre": _centre(f["geometry"])}} for f in features],
        "limite": _contour(features),
    }
