"""Géométrie minimale, sans dépendance : rattacher un point à sa commune."""


def contient(geometrie: dict, x: float, y: float) -> bool:
    """Point dans polygone, par parité des traversées (gère trous et multipolygones)."""
    polygones = [geometrie["coordinates"]] if geometrie["type"] == "Polygon" else geometrie["coordinates"]
    dedans = False
    for anneau in (a for p in polygones for a in p):
        for (x1, y1), (x2, y2) in zip(anneau, anneau[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                dedans = not dedans
    return dedans


def commune_du_point(communes, x: float, y: float) -> str | None:
    """Code INSEE de la commune qui contient le point, parmi ces features GeoJSON."""
    return next((f["properties"]["code"] for f in communes if contient(f["geometry"], x, y)), None)
