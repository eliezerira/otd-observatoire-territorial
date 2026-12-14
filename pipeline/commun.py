"""Outils partagés des scripts de collecte : téléchargements avec cache, API et écriture des jeux.

Le cache est dans donnees_brutes/ (hors dépôt). Pour tout actualiser, vider donnees_brutes/api/.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "app"))
from otd.referentiel import TERRITOIRES  # noqa: E402

BRUT = RACINE / "donnees_brutes"
DATA = RACINE / "app" / "otd" / "static" / "data"
INDICATEURS = RACINE / "app" / "otd" / "indicateurs"

PROPS = {t.id: [f["properties"] for f in json.loads((DATA / t.geojson).read_text(encoding="utf-8"))["features"]]
         for t in TERRITOIRES}
COMMUNES = {t: [p["code"] for p in props] for t, props in PROPS.items()}
TOUTES = [c for codes in COMMUNES.values() for c in codes]
POPULATION = {p["code"]: p["population"] for props in PROPS.values() for p in props}


PAR_LOT = 12  # communes par appel à l'API de l'INSEE


def _ouvrir(url: str, essais: int = 6) -> bytes:
    for essai in range(essais):
        try:
            demande = urllib.request.Request(url, headers={"User-Agent": "observatoire-territorial/1.0"})
            with urllib.request.urlopen(demande, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"{e} {url}\n{e.read(400).decode('utf8', 'replace')}") from e
            cause = e
        except (OSError, TimeoutError) as e:
            cause = e
        time.sleep(5 * (essai + 1))
    raise RuntimeError(f"{cause} {url}")


def api(url: str, pause: float = 0, **params) -> dict:
    """Réponse JSON d'une API, gardée en cache. pause : délai de politesse après un vrai appel."""
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    chemin = BRUT / "api" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".json")
    if not chemin.exists():
        contenu = _ouvrir(url)
        json.loads(contenu)  # ne garde jamais une réponse illisible
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        time.sleep(pause)
    return json.loads(chemin.read_bytes())


def fichier(url: str, nom: str) -> str:
    """Chemin local d'un fichier téléchargé une seule fois, au format attendu par DuckDB."""
    chemin = BRUT / nom
    if not chemin.exists():
        print(f"  téléchargement de {nom}…")
        chemin.parent.mkdir(parents=True, exist_ok=True)
        partiel = chemin.with_name(chemin.name + ".partiel")
        partiel.write_bytes(_ouvrir(url))
        partiel.replace(chemin)
    return chemin.as_posix()


def population(annee: int) -> dict[str, int]:
    """Population municipale d'une année passée, pour ramener un ancien chiffre aux habitants de l'époque."""
    sortie = {}
    for i in range(0, len(TOUTES), PAR_LOT):
        d = api("https://api.insee.fr/melodi/data/DS_POPULATIONS_HISTORIQUES", pause=2.2,
                GEO=[f"COM-{c}" for c in TOUTES[i:i + PAR_LOT]], maxResult=10000, page=1)
        sortie |= {o["dimensions"]["GEO"].split("-")[-1]: o["measures"]["OBS_VALUE_NIVEAU"]["value"]
                   for o in d["observations"] if o["dimensions"]["TIME_PERIOD"] == str(annee)
                   and o["dimensions"]["POPREF_MEASURE"] == "PMUN"}
    return sortie


def liste_sql(codes) -> str:
    return ", ".join(f"'{c}'" for c in codes)


class Jeu:
    """Indicateurs d'une même source et d'un même millésime, écrits dans indicateurs/<nom>.json.

    Les valeurs de territoire se calculent sur les sommes (numérateur / dénominateur), pas en
    moyennant les taux des communes. Une commune sans donnée vaut None : elle est absente des
    deux sommes, et le territoire n'a pas de valeur si elle pèse trop (plus de 10 % des habitants).
    """

    def __init__(self, nom: str, millesime: int, avant: int | None = None):
        self.nom = nom
        self.contenu = {"millesime": millesime, "valeurs": {}, "agregats": {t: {} for t in COMMUNES},
                        "graphiques": {t: {} for t in COMMUNES}, "periodes": {}, "calculs": {}}
        if avant:
            self.contenu["avant"] = {"millesime": avant, "agregats": {t: {} for t in COMMUNES}}

    @staticmethod
    def _rapport(num, den, facteur, decimales):
        return None if num is None or not den else round(facteur * num / den, decimales)

    def _agregat(self, num, den, facteur, decimales, territoire):
        connues = [c for c in COMMUNES[territoire] if num.get(c) is not None and den.get(c)]
        total = sum(POPULATION[c] for c in COMMUNES[territoire])
        if sum(POPULATION[c] for c in connues) < 0.9 * total:
            return None
        return self._rapport(sum(num[c] for c in connues), sum(den[c] for c in connues), facteur, decimales)

    def taux(self, code: str, num: dict, den: dict, facteur: float = 1, decimales: int = 1, avant=None):
        """num / den x facteur. avant : (num, den) de l'année de comparaison."""
        self.contenu["valeurs"][code] = {c: self._rapport(num.get(c), den.get(c), facteur, decimales) for c in TOUTES}
        for t in COMMUNES:
            self.contenu["agregats"][t][code] = self._agregat(num, den, facteur, decimales, t)
            if avant:
                self.contenu["avant"]["agregats"][t][code] = self._agregat(*avant, facteur, decimales, t)

    def somme(self, code: str, vals: dict, decimales: int = 0, avant: dict | None = None):
        """Un nombre : la valeur du territoire est la somme des communes."""
        arrondi = (lambda v: None if v is None else round(v, decimales) if decimales else round(v))
        self.contenu["valeurs"][code] = {c: arrondi(vals.get(c)) for c in TOUTES}
        for t, codes in COMMUNES.items():
            for cible, source in [("agregats", vals)] + ([("avant", avant)] if avant else []):
                manque = any(source.get(c) is None for c in codes)
                v = None if manque else arrondi(sum(source[c] for c in codes))
                (self.contenu["avant"]["agregats"] if cible == "avant" else self.contenu["agregats"])[t][code] = v

    def direct(self, code: str, vals: dict, agregats: dict, calcul: str = "", decimales: int = 1):
        """Valeurs déjà calculées par la source (médianes…), avec leur valeur de territoire."""
        self.contenu["valeurs"][code] = {c: None if vals.get(c) is None else round(vals[c], decimales) for c in TOUTES}
        for t in COMMUNES:
            v = agregats.get(t)
            self.contenu["agregats"][t][code] = None if v is None else round(v, decimales)
        if calcul:
            self.contenu["calculs"][code] = calcul

    def moyenne(self, code: str, vals: dict, decimales: int = 1):
        self.direct(code, vals, {t: sum(vals[c] for c in codes) / len(codes) for t, codes in COMMUNES.items()},
                    "moyenne des communes", decimales)

    def periode(self, texte: str, *codes: str):
        self.contenu["periodes"] |= {c: texte for c in codes}

    def graphique(self, code: str, titre: str, unite: str, decimales: int, points):
        """points : fonction (codes des communes) -> [(libellé, valeur)]."""
        for t, codes in COMMUNES.items():
            self.contenu["graphiques"][t][code] = {
                "titre": titre, "unite": unite, "decimales": decimales,
                "points": [{"libelle": lib, "valeur": round(v, decimales)} for lib, v in points(codes)]}

    def ecrire(self):
        d = self.contenu
        for code, vals in d["valeurs"].items():
            connus = {t: sum(vals[c] is not None for c in codes) for t, codes in COMMUNES.items()}
            if not all(connus.values()):
                raise SystemExit(f"{self.nom}/{code} : aucune commune renseignée, {connus}")
            avant = d.get("avant", {}).get("agregats", {})
            detail = "  ".join(f"{d['agregats'][t][code]} ({connus[t]}/{len(COMMUNES[t])}"
                               + (f", avant {avant[t][code]}" if code in avant.get(t, {}) else "") + ")" for t in COMMUNES)
            print(f"  {code:8} {detail}")
        INDICATEURS.mkdir(exist_ok=True)
        (INDICATEURS / f"{self.nom}.json").write_text(
            json.dumps({k: v for k, v in d.items() if v}, ensure_ascii=False, indent=1), encoding="utf-8")


def somme_de(vals: dict, codes) -> float:
    return sum(vals.get(c) or 0 for c in codes)


def plus(*tables: dict) -> dict:
    """Somme terme à terme de plusieurs tables commune -> valeur."""
    return {c: None if any(t.get(c) is None for t in tables) else sum(t[c] for t in tables) for c in TOUTES}
