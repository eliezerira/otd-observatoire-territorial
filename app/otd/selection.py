"""Sélection de l'utilisateur : territoire, thèmes et cartes, lus et écrits dans l'adresse de la page."""

from urllib.parse import urlencode

from .referentiel import AXE_PAR_ID, AXES, AXES_DEFAUT, NB_CARTES_MIN, TERRITOIRE_DEFAUT, TERRITOIRE_PAR_ID


def lire_filtres(territoire: str | None, axe: list[str] | None) -> tuple[str, list[int]]:
    """Territoire et axes demandés. Sans paramètre axe : sélection par défaut.
    Avec axe= vide : aucune sélection (l'utilisateur a tout effacé)."""
    terr = territoire if territoire in TERRITOIRE_PAR_ID else TERRITOIRE_DEFAUT
    if axe is None:
        ids = set(AXES_DEFAUT)
    else:
        ids = {int(a) for a in axe if a.isdigit() and int(a) in AXE_PAR_ID}
    return terr, [a.id for a in AXES if a.id in ids]  # ordre du menu


def lire_cartes(carte: list[str] | None) -> dict[int, list[str]]:
    """Indicateurs à cartographier dans chaque thème, la carte principale en premier : ceux demandés
    (paramètres carte=CODE), complétés par ceux du référentiel jusqu'à NB_CARTES_MIN cartes."""
    cartes = {}
    for a in AXES:
        codes = [i.code for i in a.indicateurs]
        choix = [c for c in dict.fromkeys(carte or []) if c in codes]
        for c in [*a.cartes, *codes]:
            if len(choix) < NB_CARTES_MIN and c in codes and c not in choix:
                choix.append(c)
        cartes[a.id] = choix
    return cartes


def url_page(terr: str, axes: list[int], cartes: dict[int, list[str]]) -> str:
    params = [("territoire", terr)] + ([("axe", a) for a in axes] or [("axe", "")])
    defaut = lire_cartes(None)
    params += [("carte", c) for a in axes if cartes[a] != defaut[a] for c in cartes[a]]
    return "/?" + urlencode(params)
