"""Application web de l'Observatoire territorial dynamique (front V1).

Pages Jinja2 servies par FastAPI, mises à jour partielles avec HTMX.
Lancement : uvicorn otd.main:app --reload (depuis le dossier app/)
"""

import csv
import hashlib
import io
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

from . import cartographie, comptes, donnees
from .referentiel import (
    AXE_PAR_ID, AXES, INDICATEUR_PAR_CODE, MILLESIME_COURANT, PILIERS, TERRITOIRE_DEFAUT, TERRITOIRE_PAR_ID, TERRITOIRES,
)
from .routes_comptes import creer_routeur
from .selection import lire_cartes, lire_filtres, url_page

ICI = Path(__file__).parent

# Mode du dossier PDF :
#  - "serveur" : Playwright génère le PDF (local, ou hébergeur avec Chromium) ;
#  - "navigateur" : la page /rapport s'ouvre et lance l'impression du navigateur.
# Sur Vercel (variable VERCEL définie), Chromium ne tient pas dans une fonction : mode navigateur.
PDF_MODE = os.environ.get("OTD_PDF_MODE") or ("navigateur" if os.environ.get("VERCEL") else "serveur")
app = FastAPI(title="Observatoire territorial dynamique")
app.mount("/static", StaticFiles(directory=ICI / "static"), name="static")
templates = Jinja2Templates(directory=ICI / "templates")


def fmt(v: float | None, decimales: int = 1) -> str:
    """Nombre au format français : espace fine pour les milliers, virgule décimale."""
    if v is None:
        return "n.d."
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


AXE_PAR_INDICATEUR = {i.code: a for a in AXES for i in a.indicateurs}


def fiche_carte(code: str, terr: str) -> dict:
    """Tout ce qu'affiche l'encadré d'une carte (les valeurs arrivent ensuite par /api/carte)."""
    return {
        "ind": INDICATEUR_PAR_CODE[code],
        "axe": AXE_PAR_INDICATEUR[code],
        "date": donnees.date_valeur(code, terr),
        "reel": donnees.est_reel(code),
        "points": donnees.legende_points(code, terr),
        "flux": donnees.legende_flux(code),
    }


def fiche(ind, terr: str) -> dict:
    """Tout ce qu'affiche la vignette d'un indicateur."""
    v = donnees.agregat(ind.code, terr)
    if donnees.est_reel(ind.code):
        depuis, avant = donnees.comparaison(ind.code, terr) or (None, None)
    else:
        depuis = MILLESIME_COURANT - 5
        avant = donnees.agregat(ind.code, terr, depuis)
    return {
        "ind": ind,
        "valeur": v,
        "reel": donnees.est_reel(ind.code),
        "date": donnees.date_valeur(ind.code, terr),
        "maj": donnees.mise_a_jour(ind.code, terr),
        "calcul": donnees.calcul_territoire(ind.code, terr),
        "depuis": depuis,
        "evolution": None if avant is None or v is None else evolution(ind.unite, avant, v, ind.decimales),
    }


def contexte(request: Request, terr: str, axes: list[int], cartes: dict[int, list[str]]) -> dict:
    sections = []
    for num, axe_id in enumerate(axes, start=1):
        axe = AXE_PAR_ID[axe_id]
        principal = INDICATEUR_PAR_CODE[cartes[axe_id][0]]
        sections.append({
            "num": num,
            "axe": axe,
            "principal": principal,
            "cartes": [fiche_carte(c, terr) for c in cartes[axe_id]],
            "indicateurs": [fiche(ind, terr) for ind in axe.indicateurs],
            "nature": donnees.nature_axes([axe_id]),
            "graphique": donnees.graphique(principal.code, terr),
            "date": donnees.date_valeur(principal.code, terr),
        })
    return {
        "request": request,
        "territoire": TERRITOIRE_PAR_ID[terr],
        "territoires": TERRITOIRES,
        "communes": [f["properties"] for f in donnees.communes(terr)],
        "piliers": [(p, [a for a in AXES if a.pilier == p]) for p in PILIERS],
        "selection": axes,
        "sections": sections,
        "nb_cartes": sum(len(s["cartes"]) for s in sections),
        "nb_indicateurs": sum(len(s["indicateurs"]) for s in sections),
        "nature": donnees.nature_axes(axes),
        "millesime": MILLESIME_COURANT,
        "millesimes": donnees.millesimes_axes(axes, terr),
        "pdf_mode": PDF_MODE,
    }


@app.get("/", response_class=HTMLResponse)
def tableau_de_bord(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None),
                    carte: list[str] | None = Query(None)):
    terr, axes = lire_filtres(territoire, axe)
    session = comptes.lire_session(request)
    ctx = contexte(request, terr, axes, lire_cartes(carte)) | {"session": session}
    return comptes.entretenir(request, templates.TemplateResponse(request, "dashboard.html", ctx), session)


@app.get("/fragments/contenu", response_class=HTMLResponse)
def fragment_contenu(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None),
                     carte: list[str] | None = Query(None)):
    """Appelé par HTMX à chaque changement de territoire ou de thème."""
    terr, axes = lire_filtres(territoire, axe if axe is not None else [""])
    cartes = lire_cartes(carte)
    ctx = contexte(request, terr, axes, cartes) | {"fragment": True}
    reponse = templates.TemplateResponse(request, "partials/contenu.html", ctx)
    reponse.headers["HX-Replace-Url"] = url_page(terr, axes, cartes)
    return reponse


@app.get("/fragments/carte/{code}", response_class=HTMLResponse)
def fragment_carte(request: Request, code: str, territoire: str = TERRITOIRE_DEFAUT):
    """Encadré d'une carte que le visiteur ajoute à un thème."""
    if code not in INDICATEUR_PAR_CODE or territoire not in TERRITOIRE_PAR_ID:
        raise HTTPException(404, "Indicateur ou territoire inconnu")
    return templates.TemplateResponse(request, "partials/carte.html",
                                      {"c": fiche_carte(code, territoire), "territoire": TERRITOIRE_PAR_ID[territoire]})


@app.get("/rapport", response_class=HTMLResponse)
def rapport(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None),
            carte: list[str] | None = Query(None), imprimer: bool = False):
    """Version imprimable de la sélection : convertie en PDF par otd.export_pdf (mode serveur)
    ou imprimée par le navigateur du visiteur (mode navigateur, ?imprimer=1)."""
    terr, axes = lire_filtres(territoire, axe)
    ctx = contexte(request, terr, axes, lire_cartes(carte)) | {"date_generation": date.today().strftime("%d/%m/%Y"),
                                           "imprimer": imprimer}
    return templates.TemplateResponse(request, "rapport.html", ctx)


app.include_router(creer_routeur(templates))


@app.get("/api/export.pdf")
def api_export_pdf(request: Request, territoire: str | None = None, axe: list[str] | None = Query(None),
                   carte: list[str] | None = Query(None)):
    if PDF_MODE != "serveur":
        raise HTTPException(404, "Génération serveur désactivée : utiliser /rapport?imprimer=1")
    terr, axes = lire_filtres(territoire, axe)
    if not axes:
        raise HTTPException(400, "Aucun thème sélectionné")
    params = [("territoire", terr)] + [("axe", a) for a in axes] + [
        ("carte", c) for a, codes in lire_cartes(carte).items() if a in axes for c in codes]
    url = str(request.base_url).rstrip("/") + "/rapport?" + urlencode(params)
    with tempfile.TemporaryDirectory() as dossier:
        sortie = Path(dossier) / "otd.pdf"
        resultat = subprocess.run([sys.executable, "-m", "otd.export_pdf", url, str(sortie)],
                                  cwd=ICI.parent, capture_output=True, text=True, timeout=300)
        if resultat.returncode != 0 or not sortie.exists():
            raise HTTPException(500, "La génération du PDF a échoué : " + resultat.stderr[-500:])
        contenu = sortie.read_bytes()
    nom = f"otd_{terr}_{date.today().isoformat()}.pdf"
    return Response(contenu, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})


@app.get("/api/contours/{territoire}")
def api_contours(territoire: str):
    """Communes et limite de la métropole, communes à toutes les cartes."""
    if territoire not in TERRITOIRE_PAR_ID:
        raise HTTPException(404, "Territoire inconnu")
    return JSONResponse(cartographie.contours(territoire), headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/carte/{code}")
def api_carte(code: str, territoire: str = TERRITOIRE_DEFAUT):
    if code not in INDICATEUR_PAR_CODE or territoire not in TERRITOIRE_PAR_ID:
        raise HTTPException(404, "Indicateur ou territoire inconnu")
    ind = INDICATEUR_PAR_CODE[code]
    return JSONResponse(donnees.carte(code, territoire) | {
        "indicateur": {"code": code, "titre": f"{ind.libelle} ({ind.unite})", "unite": ind.unite,
                       "decimales": ind.decimales, "reel": donnees.est_reel(code),
                       "date": donnees.date_valeur(code, territoire)},
        "graphique": donnees.graphique(code, territoire),
    })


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
                for annee in donnees.annees(ind.code, terr):
                    v = donnees.valeur(ind.code, p["code"], annee)
                    if v is None:  # sans objet pour cette commune
                        continue
                    ecrivain.writerow([terr, axe_obj.nom, ind.code, ind.libelle, ind.unite, "commune", p["code"],
                                       p["nom"], annee, fmt(v, ind.decimales)
                                       .replace(" ", ""), nature])
    nom = f"otd_{terr}_{MILLESIME_COURANT}_indicateurs.csv"
    return Response("﻿" + tampon.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})
