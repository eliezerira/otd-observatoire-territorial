"""Application web de l'Observatoire territorial dynamique (front V1).

Pages Jinja2 servies par FastAPI, mises à jour partielles avec HTMX.
Lancement : uvicorn otd.main:app --reload (depuis le dossier app/)
"""

import csv
import hashlib
import io
import math
import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import donnees
from .referentiel import (
    AXE_PAR_ID, AXES, AXES_DEFAUT, INDICATEUR_PAR_CODE, MILLESIME_COURANT,
    PILIERS, TERRITOIRE_DEFAUT, TERRITOIRE_PAR_ID, TERRITOIRES,
)

ICI = Path(__file__).parent

# Mode du dossier PDF :
#  - "serveur" : Playwright génère le PDF (local, ou hébergeur avec Chromium) ;
#  - "navigateur" : la page /rapport s'ouvre et lance l'impression du navigateur.
# Sur Vercel (variable VERCEL définie), Chromium ne tient pas dans une fonction : mode navigateur.
PDF_MODE = os.environ.get("OTD_PDF_MODE") or ("navigateur" if os.environ.get("VERCEL") else "serveur")
app = FastAPI(title="Observatoire territorial dynamique")
app.mount("/static", StaticFiles(directory=ICI / "static"), name="static")
templates = Jinja2Templates(directory=ICI / "templates")


def fmt(v: float, decimales: int = 1) -> str:
    """Nombre au format français : espace fine pour les milliers, virgule décimale."""
    return f"{v:,.{decimales}f}".replace(",", " ").replace(".", ",")


def evolution(unite: str, avant: float, apres: float, decimales: int) -> str:
    if unite.startswith("%") or unite == "‰":  # taux : écart en points
        return f"{'+' if apres >= avant else '−'}{fmt(abs(apres - avant), max(decimales, 1))} pt"
    if avant == 0:
        return "n.d."
    pct = (apres - avant) / abs(avant) * 100
    return f"{'+' if pct >= 0 else '−'}{fmt(abs(pct), 1)} %"


templates.env.filters["fmt"] = fmt


def statique(chemin: str) -> str:
    """URL d'un fichier statique avec l'empreinte de son contenu : elle change à chaque
    modification, donc le navigateur ne garde jamais une ancienne version en cache."""
    empreinte = hashlib.sha256((ICI / "static" / chemin).read_bytes()).hexdigest()[:10]
    return f"/static/{chemin}?v={empreinte}"


templates.env.globals["statique"] = statique


def lire_filtres(territoire: str | None, axe: list[str] | None) -> tuple[str, list[int]]:
    """Territoire et axes demandés. Sans paramètre axe : sélection par défaut.
    Avec axe= vide : aucune sélection (l'utilisateur a tout effacé)."""
    terr = territoire if territoire in TERRITOIRE_PAR_ID else TERRITOIRE_DEFAUT
    if axe is None:
        ids = set(AXES_DEFAUT)
    else:
        ids = {int(a) for a in axe if a.isdigit() and int(a) in AXE_PAR_ID}
    return terr, [a.id for a in AXES if a.id in ids]  # ordre du menu


def contexte(request: Request, terr: str, axes: list[int]) -> dict:
    sections = []
    debut_evol = MILLESIME_COURANT - 5
    for num, axe_id in enumerate(axes, start=1):
        axe = AXE_PAR_ID[axe_id]
        principal = axe.indicateurs[0]
        sections.append({
            "num": num,
            "axe": axe,
            "principal": principal,
            "indicateurs": [{
                "ind": ind,
                "valeur": donnees.agregat(ind.code, terr),
                "reel": donnees.est_reel(ind.code),
                "millesime": donnees.millesime(ind.code),
                # pas d'évolution pour les données réelles : un seul millésime
                "evolution": None if donnees.est_reel(ind.code) else evolution(
                    ind.unite, donnees.agregat(ind.code, terr, debut_evol),
                    donnees.agregat(ind.code, terr), ind.decimales),
            } for ind in axe.indicateurs],
            "nature": donnees.nature_axes([axe_id]),
            "graphique": donnees.graphique(principal.code, terr),
            "points": donnees.legende_points(principal.code),
            "flux": donnees.legende_flux(principal.code),
            "millesime": donnees.millesime(principal.code),
        })
    return {
        "request": request,
        "territoire": TERRITOIRE_PAR_ID[terr],
        "territoires": TERRITOIRES,
        "communes": [f["properties"] for f in donnees.communes(terr)],
        "piliers": [(p, [a for a in AXES if a.pilier == p]) for p in PILIERS],
        "selection": axes,
        "sections": sections,
        "nature": donnees.nature_axes(axes),
        "millesime": MILLESIME_COURANT,
        "millesimes": donnees.millesimes_axes(axes),
        "debut_evol": debut_evol,
        "pdf_mode": PDF_MODE,
    }


def url_page(terr: str, axes: list[int]) -> str:
    params = [("territoire", terr)] + ([("axe", a) for a in axes] or [("axe", "")])
    return "/?" + urlencode(params)


@app.get("/", response_class=HTMLResponse)
def tableau_de_bord(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None)):
    terr, axes = lire_filtres(territoire, axe)
    return templates.TemplateResponse(request, "dashboard.html", contexte(request, terr, axes))


@app.get("/fragments/contenu", response_class=HTMLResponse)
def fragment_contenu(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None)):
    """Appelé par HTMX à chaque changement de territoire ou de thème."""
    terr, axes = lire_filtres(territoire, axe if axe is not None else [""])
    ctx = contexte(request, terr, axes) | {"fragment": True}
    reponse = templates.TemplateResponse(request, "partials/contenu.html", ctx)
    reponse.headers["HX-Replace-Url"] = url_page(terr, axes)
    return reponse


@app.get("/rapport", response_class=HTMLResponse)
def rapport(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None),
            imprimer: bool = False):
    """Version imprimable de la sélection : convertie en PDF par otd.export_pdf (mode serveur)
    ou imprimée par le navigateur du visiteur (mode navigateur, ?imprimer=1)."""
    terr, axes = lire_filtres(territoire, axe)
    ctx = contexte(request, terr, axes) | {"date_generation": date.today().strftime("%d/%m/%Y"),
                                           "imprimer": imprimer}
    return templates.TemplateResponse(request, "rapport.html", ctx)


# Pages d'authentification : visuelles seulement pour l'instant (pas de comptes).
def _mosaique() -> list[str]:
    """Mosaïque décorative du panneau bleu, identique à la maquette."""
    pal = ["#0B3D91", "#2F62B5", "#6F96D4", "#B3C8EA", "#D4A72C"]
    cases = []
    for i in range(56):
        x, y = i % 14, i // 14
        v = 0.5 + 0.5 * math.sin(x * 0.9 + y * 1.3)
        cases.append(pal[4] if i in (23, 38) else pal[min(3, int(v * 4))])
    return cases


PAGES_AUTH = {
    "/connexion": "auth/connexion.html",
    "/inscription": "auth/inscription.html",
    "/mot-de-passe-oublie": "auth/mot_de_passe.html",
}


def _page_auth(gabarit: str):
    def vue(request: Request):
        return templates.TemplateResponse(request, gabarit, {"mosaique": _mosaique()})
    return vue


for _chemin, _gabarit in PAGES_AUTH.items():
    app.add_api_route(_chemin, _page_auth(_gabarit), methods=["GET"], response_class=HTMLResponse)


@app.get("/api/export.pdf")
def api_export_pdf(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None)):
    if PDF_MODE != "serveur":
        raise HTTPException(404, "Génération serveur désactivée : utiliser /rapport?imprimer=1")
    terr, axes = lire_filtres(territoire, axe)
    if not axes:
        raise HTTPException(400, "Aucun thème sélectionné")
    params = [("territoire", terr)] + [("axe", a) for a in axes]
    url = str(request.base_url).rstrip("/") + "/rapport?" + urlencode(params)
    with tempfile.TemporaryDirectory() as dossier:
        sortie = Path(dossier) / "otd.pdf"
        resultat = subprocess.run([sys.executable, "-m", "otd.export_pdf", url, str(sortie)],
                                  cwd=ICI.parent, capture_output=True, text=True, timeout=120)
        if resultat.returncode != 0 or not sortie.exists():
            raise HTTPException(500, "La génération du PDF a échoué : " + resultat.stderr[-500:])
        contenu = sortie.read_bytes()
    nom = f"otd_{terr}_{date.today().isoformat()}.pdf"
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})


@app.get("/api/carte/{code}")
def api_carte(code: str, territoire: str = TERRITOIRE_DEFAUT):
    if code not in INDICATEUR_PAR_CODE or territoire not in TERRITOIRE_PAR_ID:
        raise HTTPException(404, "Indicateur ou territoire inconnu")
    return JSONResponse(donnees.carte(code, territoire))


@app.get("/api/export.csv")
def api_export_csv(territoire: str | None = None, axe: list[str] | None = Query(None)):
    """Indicateurs des thèmes sélectionnés, par commune et par millésime (format long)."""
    terr, axes = lire_filtres(territoire, axe)
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon, delimiter=";")
    ecrivain.writerow(["territoire", "axe", "code", "indicateur", "unite", "maille", "code_insee",
                       "commune", "millesime", "valeur", "nature"])
    for axe_id in axes:
        axe_obj = AXE_PAR_ID[axe_id]
        for ind in axe_obj.indicateurs:
            nature = "donnee_reelle" if donnees.est_reel(ind.code) else "donnee_fictive_demo"
            for f in donnees.communes(terr):
                p = f["properties"]
                for annee in donnees.annees(ind.code):
                    v = donnees.valeur(ind.code, p["code"], annee)
                    if v is None:  # sans objet pour cette commune
                        continue
                    ecrivain.writerow([terr, axe_obj.nom, ind.code, ind.libelle, ind.unite, "commune", p["code"],
                                       p["nom"], annee, fmt(v, ind.decimales)
                                       .replace(" ", ""), nature])
    nom = f"otd_{terr}_{MILLESIME_COURANT}_indicateurs.csv"
    return Response("﻿" + tampon.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})
