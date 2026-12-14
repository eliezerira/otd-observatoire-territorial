"""Comptes utilisateurs, confiés à Supabase (authentification et table des sélections).

Le navigateur ne parle qu'à notre serveur, jamais à Supabase. La session tient dans deux cookies
illisibles par JavaScript (HttpOnly) : un jeton d'accès d'une heure et un jeton de renouvellement.
Les données de chacun sont protégées dans la base elle-même, par les règles de base/comptes.sql.

Réglages : SUPABASE_URL et SUPABASE_ANON_KEY (clé publique), dans l'environnement ou dans un .env
d'un dossier parent. Sans eux, l'observatoire fonctionne normalement, mais sans comptes.
"""

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request, Response

DELAI_MAX = 8  # secondes accordées à chaque appel
DUREE_LONGUE = 30 * 24 * 3600  # « rester connecté »
COOKIE_ACCES, COOKIE_SUITE = "otd_acces", "otd_renouvellement"
journal = logging.getLogger("otd.comptes")


def _reglage(nom: str) -> str:
    if valeur := os.environ.get(nom):
        return valeur.strip()
    for dossier in Path(__file__).resolve().parents:
        if (dossier / ".env").is_file():
            for ligne in (dossier / ".env").read_text(encoding="utf-8").splitlines():
                cle, egal, valeur = ligne.partition("=")
                if egal and cle.strip() == nom and valeur.strip():
                    return valeur.strip().strip("\"'")
    return ""


URL = _reglage("SUPABASE_URL").rstrip("/")
CLE = _reglage("SUPABASE_ANON_KEY")
ACTIFS = bool(URL and CLE)


class ErreurCompte(Exception):
    """Erreur à montrer telle quelle à l'utilisateur."""

    def __init__(self, message: str, statut: int = 400):
        super().__init__(message)
        self.message, self.statut = message, statut


# Codes d'erreur de Supabase -> (message, statut HTTP)
MESSAGES = {
    "invalid_credentials": ("Adresse e-mail ou mot de passe incorrect.", 401),
    "email_not_confirmed": ("Adresse non confirmée : ouvrez le lien reçu par e-mail, puis reconnectez-vous.", 403),
    "email_address_invalid": ("Cette adresse e-mail n’est pas acceptée.", 400),
    "email_address_not_authorized": ("L’envoi d’e-mails n’est pas encore ouvert à cette adresse.", 503),
    "user_already_exists": ("Un compte existe déjà avec cette adresse.", 409),
    "email_exists": ("Un compte existe déjà avec cette adresse.", 409),
    "weak_password": ("Ce mot de passe est trop simple ou a déjà fuité : choisissez-en un autre.", 400),
    "same_password": ("Choisissez un mot de passe différent de l’ancien.", 400),
    "signup_disabled": ("Les inscriptions sont fermées pour le moment.", 403),
    "over_email_send_rate_limit": ("Trop d’e-mails envoyés : réessayez dans une heure.", 429),
    "over_request_rate_limit": ("Trop de tentatives : réessayez dans quelques minutes.", 429),
    "P0001": ("Vous avez atteint la limite de 50 sélections : supprimez-en une d’abord.", 409),
    "PGRST205": ("L’enregistrement des sélections n’est pas encore ouvert.", 503),
    "PGRST202": ("Cette action n’est pas encore ouverte.", 503),
}
# Appels qui envoient un e-mail : une erreur 5xx y vient presque toujours du service d'envoi
ENVOIS = ("/auth/v1/signup", "/auth/v1/resend", "/auth/v1/recover")
INDISPONIBLE = ErreurCompte("Le service de comptes est indisponible. Réessayez dans un instant.", 503)


def _appel(methode: str, chemin: str, corps: dict | None = None, jeton: str | None = None):
    if not ACTIFS:
        raise ErreurCompte("Les comptes ne sont pas encore ouverts sur ce site.", 503)
    entetes = {"apikey": CLE, "Content-Type": "application/json"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    requete = urllib.request.Request(URL + chemin, method=methode, headers=entetes,
                                     data=None if corps is None else json.dumps(corps).encode())
    try:
        with urllib.request.urlopen(requete, timeout=DELAI_MAX) as reponse:
            contenu = reponse.read()
            return json.loads(contenu) if contenu else None
    except urllib.error.HTTPError as erreur:
        try:
            detail = json.loads(erreur.read())
        except ValueError:
            detail = {}
        code = str(detail.get("error_code") or detail.get("code") or "")
        if code in MESSAGES:
            raise ErreurCompte(*MESSAGES[code]) from None
        # jamais le corps de la requête dans le journal : il peut contenir un mot de passe
        journal.warning("Supabase %s %s : %s %s %s", methode, chemin.split("?")[0], erreur.code, code,
                        str(detail.get("msg") or detail.get("message") or "")[:200])
        if erreur.code >= 500 and chemin.startswith(ENVOIS):
            raise ErreurCompte("L’e-mail n’a pas pu être envoyé. Réessayez plus tard.", 503) from None
        if erreur.code in (401, 403):
            raise ErreurCompte("Session expirée ou lien invalide.", 401) from None
        if erreur.code == 429:
            raise ErreurCompte(*MESSAGES["over_request_rate_limit"]) from None
        raise (INDISPONIBLE if erreur.code >= 500 else ErreurCompte("La demande a été refusée.")) from None
    except (OSError, ValueError) as erreur:
        journal.warning("Supabase injoignable : %r", erreur)
        raise INDISPONIBLE from None


# ---------- Authentification ----------

def inscrire(email: str, mot_de_passe: str, retour: str) -> dict | None:
    """Crée le compte. Renvoie les jetons si l'adresse n'a pas à être confirmée, sinon None."""
    reponse = _appel("POST", "/auth/v1/signup?" + urlencode({"redirect_to": retour}),
                     {"email": email, "password": mot_de_passe})
    return reponse if reponse and reponse.get("access_token") else None


def renvoyer_confirmation(email: str, retour: str) -> None:
    _appel("POST", "/auth/v1/resend?" + urlencode({"redirect_to": retour}), {"type": "signup", "email": email})


def connecter(email: str, mot_de_passe: str) -> dict:
    return _appel("POST", "/auth/v1/token?grant_type=password", {"email": email, "password": mot_de_passe})


def deconnecter(jeton: str, portee: str = "local") -> None:
    _appel("POST", f"/auth/v1/logout?scope={portee}", {}, jeton)


def demander_nouveau_mot_de_passe(email: str, retour: str) -> None:
    _appel("POST", "/auth/v1/recover?" + urlencode({"redirect_to": retour}), {"email": email})


def changer_mot_de_passe(jeton: str, mot_de_passe: str) -> None:
    """`jeton` : celui du lien reçu par e-mail. Ferme ensuite toutes les sessions ouvertes du compte."""
    _appel("PUT", "/auth/v1/user", {"password": mot_de_passe}, jeton)
    try:
        deconnecter(jeton, "global")
    except ErreurCompte:
        pass  # le mot de passe est changé, c'est l'essentiel


def supprimer_compte(jeton: str) -> None:
    _appel("POST", "/rest/v1/rpc/supprimer_mon_compte", {}, jeton)


# ---------- Sélections enregistrées ----------

def lire_selections(jeton: str) -> list[dict]:
    return _appel("GET", "/rest/v1/selections?select=id,nom,territoire,axes,cartes,cree_le&order=cree_le.desc", jeton=jeton)


def ajouter_selection(jeton: str, nom: str, territoire: str, axes: list[int], cartes: list[str]) -> None:
    _appel("POST", "/rest/v1/selections", {"nom": nom, "territoire": territoire, "axes": axes, "cartes": cartes}, jeton)


def supprimer_selection(jeton: str, identifiant: str) -> None:
    _appel("DELETE", f"/rest/v1/selections?id=eq.{identifiant}", jeton=jeton)


# ---------- Session ----------

@dataclass
class Session:
    jeton: str
    email: str
    nouveaux: dict | None = None  # jetons renouvelés pendant la requête, à remettre dans les cookies
    rester: bool = False


def _contenu_jeton(jeton: str) -> dict:
    """Contenu du jeton, sans vérifier sa signature : il ne sert qu'à afficher l'adresse et à prévoir le
    renouvellement. Toute lecture ou écriture passe par Supabase, qui vérifie la signature."""
    try:
        corps = jeton.split(".")[1]
        contenu = json.loads(base64.urlsafe_b64decode(corps + "=" * (-len(corps) % 4)))
        return contenu if isinstance(contenu, dict) else {}
    except (IndexError, ValueError):
        return {}


def lire_session(request: Request) -> Session | None:
    """Session du visiteur, renouvelée si le jeton d'accès arrive à expiration. None s'il n'est pas connecté."""
    if not ACTIFS:
        return None
    jeton = request.cookies.get(COOKIE_ACCES, "")
    contenu = _contenu_jeton(jeton)
    if isinstance(expire := contenu.get("exp"), (int, float)) and expire > time.time() + 30:
        return Session(jeton, str(contenu.get("email", "")))
    rester, _, suite = request.cookies.get(COOKIE_SUITE, "").partition(".")
    if not suite:
        return None
    try:
        nouveaux = _appel("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": suite})
    except ErreurCompte:
        return None  # session fermée ailleurs, ou service indisponible : le site reste consultable
    return Session(nouveaux["access_token"], str(_contenu_jeton(nouveaux["access_token"]).get("email", "")),
                   nouveaux, rester == "1")


def en_https(request: Request) -> bool:
    return "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))


def poser_cookies(request: Request, reponse: Response, jetons: dict, rester: bool) -> None:
    options = {"httponly": True, "samesite": "lax", "secure": en_https(request), "path": "/",
               "max_age": DUREE_LONGUE if rester else None}  # None : jusqu'à la fermeture du navigateur
    reponse.set_cookie(COOKIE_ACCES, jetons["access_token"], **options)
    reponse.set_cookie(COOKIE_SUITE, f"{int(rester)}.{jetons['refresh_token']}", **options)


def effacer_cookies(reponse: Response) -> None:
    reponse.delete_cookie(COOKIE_ACCES, path="/")
    reponse.delete_cookie(COOKIE_SUITE, path="/")


def entretenir(request: Request, reponse: Response, session: Session | None) -> Response:
    """À appeler sur toute réponse qui dépend de la session : cookies renouvelés, jamais de cache partagé."""
    if session and session.nouveaux:
        poser_cookies(request, reponse, session.nouveaux, session.rester)
    reponse.headers["Cache-Control"] = "private, no-store"
    return reponse
