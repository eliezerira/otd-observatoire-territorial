"""Pages et actions des comptes : inscription, connexion, mot de passe oublié, espace personnel."""

import math
import re
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from . import comptes
from .comptes import ErreurCompte
from .referentiel import AXE_PAR_ID, TERRITOIRE_PAR_ID
from .selection import lire_cartes, lire_filtres, url_page

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


# ---------- Contrôles ----------

def meme_site(request: Request) -> None:
    """Refuse les actions déclenchées depuis un autre site (en plus des cookies SameSite)."""
    provenance = request.headers.get("sec-fetch-site")
    origine = request.headers.get("origin")
    if provenance not in (None, "same-origin") or (origine and urlsplit(origine).netloc != request.headers.get("host")):
        raise HTTPException(403, "Requête refusée")


def adresse(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise ErreurCompte("Cette adresse e-mail ne semble pas valide.")
    return email


def mot_de_passe_valide(m: str) -> str:
    if len(m) < 12 or not (re.search(r"[A-Z]", m) and re.search(r"\d", m) and re.search(r"[^A-Za-z0-9]", m)):
        raise ErreurCompte("Le mot de passe ne respecte pas les règles indiquées.")
    if len(m.encode()) > 72:  # au-delà, l'algorithme de hachage ignorerait la fin
        raise ErreurCompte("Le mot de passe est trop long (72 caractères au plus).")
    return m


def chemin_local(suite: str | None) -> str:
    """Page où revenir après connexion : uniquement une page de ce site."""
    return suite if suite and re.fullmatch(r"/(?![/\\])[^\\\x00-\x20]*", suite) else "/"


class Identifiants(BaseModel):
    email: str = Field(max_length=254)
    mot_de_passe: str = Field(max_length=200)
    rester_connecte: bool = False
    suite: str | None = Field(None, max_length=8000)


class Adresse(BaseModel):
    email: str = Field(max_length=254)


class NouveauMotDePasse(BaseModel):
    jeton: str = Field(max_length=5000)
    mot_de_passe: str = Field(max_length=200)


class NouvelleSelection(BaseModel):
    nom: str = Field(max_length=80)
    territoire: str = Field(max_length=60)
    axes: list[str] = Field(max_length=60)
    cartes: list[str] = Field([], max_length=400)


class Suppression(BaseModel):
    mot_de_passe: str = Field(max_length=200)


def _mosaique() -> list[str]:
    """Mosaïque décorative du panneau bleu, identique à la maquette."""
    pal = ["#0B3D91", "#2F62B5", "#6F96D4", "#B3C8EA", "#D4A72C"]
    cases = []
    for i in range(56):
        x, y = i % 14, i // 14
        v = 0.5 + 0.5 * math.sin(x * 0.9 + y * 1.3)
        cases.append(pal[4] if i in (23, 38) else pal[min(3, int(v * 4))])
    return cases


def creer_routeur(templates: Jinja2Templates) -> APIRouter:
    routeur = APIRouter()
    action = {"dependencies": [Depends(meme_site)]}

    def page(request: Request, gabarit: str, **ctx):
        reponse = templates.TemplateResponse(request, f"auth/{gabarit}.html",
                                             {"mosaique": _mosaique(), "comptes_actifs": comptes.ACTIFS, **ctx})
        reponse.headers["Referrer-Policy"] = "no-referrer"  # l'adresse peut contenir un jeton (/auth/retour)
        return reponse

    def url_retour(request: Request) -> str:
        return f"{'https' if comptes.en_https(request) else 'http'}://{request.headers['host']}/auth/retour"

    def session_requise(request: Request) -> comptes.Session:
        session = comptes.lire_session(request)
        if not session:
            raise ErreurCompte("Connectez-vous pour continuer.", 401)
        return session

    def agir(request: Request, tache) -> JSONResponse:
        """Exécute une action et traduit les erreurs en message lisible."""
        try:
            return tache()
        except ErreurCompte as erreur:
            return JSONResponse({"erreur": erreur.message}, erreur.statut)

    # ---------- Pages ----------

    @routeur.get("/connexion", response_class=HTMLResponse)
    def connexion(request: Request, suite: str | None = None):
        session = comptes.lire_session(request)
        if session:
            return comptes.entretenir(request, RedirectResponse(chemin_local(suite), 303), session)
        return page(request, "connexion", suite=chemin_local(suite))

    @routeur.get("/inscription", response_class=HTMLResponse)
    def inscription(request: Request, suite: str | None = None):
        return page(request, "inscription", suite=chemin_local(suite))

    @routeur.get("/mot-de-passe-oublie", response_class=HTMLResponse)
    def oubli(request: Request):
        return page(request, "mot_de_passe")

    @routeur.get("/auth/retour", response_class=HTMLResponse)
    def retour(request: Request):
        """Arrivée depuis un lien reçu par e-mail : confirmation d'adresse ou nouveau mot de passe."""
        return page(request, "retour")

    @routeur.get("/confidentialite", response_class=HTMLResponse)
    def confidentialite(request: Request):
        return page(request, "confidentialite")

    @routeur.get("/compte", response_class=HTMLResponse)
    def compte(request: Request):
        session = comptes.lire_session(request)
        if not session:
            return RedirectResponse("/connexion?suite=/compte", 303)
        selections, erreur = [], None
        try:
            for s in comptes.lire_selections(session.jeton):
                terr, axes = lire_filtres(s["territoire"], [str(a) for a in s["axes"]])
                cartes = lire_cartes(s["cartes"])
                selections.append({
                    "id": s["id"], "nom": s["nom"], "territoire": TERRITOIRE_PAR_ID[terr].nom,
                    "themes": [AXE_PAR_ID[a].nom for a in axes], "nb_cartes": sum(len(cartes[a]) for a in axes),
                    "date": datetime.fromisoformat(s["cree_le"]).strftime("%d/%m/%Y"),
                    "url": url_page(terr, axes, cartes)})
        except ErreurCompte as e:
            erreur = e.message
        return comptes.entretenir(request, page(request, "compte", session=session, selections=selections, erreur=erreur), session)

    # ---------- Actions (appelées par auth.js et otd.js) ----------

    @routeur.post("/compte/connexion", **action)
    def faire_connexion(request: Request, d: Identifiants):
        def tache():
            jetons = comptes.connecter(adresse(d.email), d.mot_de_passe)
            reponse = JSONResponse({"aller": chemin_local(d.suite)})
            comptes.poser_cookies(request, reponse, jetons, d.rester_connecte)
            return reponse
        return agir(request, tache)

    @routeur.post("/compte/inscription", **action)
    def faire_inscription(request: Request, d: Identifiants):
        def tache():
            jetons = comptes.inscrire(adresse(d.email), mot_de_passe_valide(d.mot_de_passe), url_retour(request))
            if not jetons:
                return JSONResponse({"etape": "envoye"})
            reponse = JSONResponse({"aller": chemin_local(d.suite)})
            comptes.poser_cookies(request, reponse, jetons, False)
            return reponse
        return agir(request, tache)

    @routeur.post("/compte/renvoi", **action)
    def faire_renvoi(request: Request, d: Adresse):
        def tache():
            comptes.renvoyer_confirmation(adresse(d.email), url_retour(request))
            return JSONResponse({"fait": True})
        return agir(request, tache)

    @routeur.post("/compte/oubli", **action)
    def faire_oubli(request: Request, d: Adresse):
        def tache():
            comptes.demander_nouveau_mot_de_passe(adresse(d.email), url_retour(request))
            return JSONResponse({"etape": "envoye"})  # même réponse que le compte existe ou non
        return agir(request, tache)

    @routeur.post("/compte/mot-de-passe", **action)
    def faire_mot_de_passe(request: Request, d: NouveauMotDePasse):
        def tache():
            comptes.changer_mot_de_passe(d.jeton, mot_de_passe_valide(d.mot_de_passe))
            reponse = JSONResponse({"etape": "change"})
            comptes.effacer_cookies(reponse)
            return reponse
        return agir(request, tache)

    @routeur.post("/compte/deconnexion", **action)
    def faire_deconnexion(request: Request):
        session = comptes.lire_session(request)
        if session:
            try:
                comptes.deconnecter(session.jeton)
            except ErreurCompte:
                pass  # les cookies sont effacés de toute façon
        reponse = JSONResponse({"aller": "/"})
        comptes.effacer_cookies(reponse)
        return reponse

    @routeur.post("/compte/selections", **action)
    def faire_selection(request: Request, d: NouvelleSelection):
        def tache():
            session = session_requise(request)
            terr, axes = lire_filtres(d.territoire, d.axes)
            if not d.nom.strip() or not axes:
                raise ErreurCompte("Donnez un nom à une sélection d’au moins un thème.")
            cartes = lire_cartes(d.cartes)
            comptes.ajouter_selection(session.jeton, d.nom.strip(), terr, axes, [c for a in axes for c in cartes[a]])
            return comptes.entretenir(request, JSONResponse({"fait": True}, 201), session)
        return agir(request, tache)

    @routeur.delete("/compte/selections/{identifiant}", **action)
    def retirer_selection(request: Request, identifiant: UUID):
        def tache():
            session = session_requise(request)
            comptes.supprimer_selection(session.jeton, str(identifiant))
            return comptes.entretenir(request, JSONResponse({"fait": True}), session)
        return agir(request, tache)

    @routeur.post("/compte/suppression", **action)
    def faire_suppression(request: Request, d: Suppression):
        """Le mot de passe est redemandé : un ordinateur laissé ouvert ne suffit pas à supprimer un compte."""
        def tache():
            jetons = comptes.connecter(session_requise(request).email, d.mot_de_passe)
            comptes.supprimer_compte(jetons["access_token"])
            reponse = JSONResponse({"aller": "/"})
            comptes.effacer_cookies(reponse)
            return reponse
        return agir(request, tache)

    return routeur
