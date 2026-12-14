"""INSEE : recensement, état civil, revenus, entreprises et tourisme, par l'API Melodi (sans clé).

Sorties : app/otd/indicateurs/{recensement,population,population-evolution,etat-civil,revenus,
etablissements,creations,tourisme}.json
    python pipeline/insee.py
"""

from commun import COMMUNES, PAR_LOT, POPULATION, TOUTES, Jeu, api, plus, somme_de
from otd.referentiel import TERRITOIRES

MELODI = "https://api.insee.fr/melodi/data/"
TOTAUX = ("_T", "Y_GE15", "_Z")  # modalités « ensemble », par préférence, quand une dimension n'est pas précisée


def observations(jeu: str, geos: list[str] | None = None) -> list[tuple[str, dict, float | None]]:
    geos = geos or [f"COM-{c}" for c in TOUTES]
    sortie = []
    for i in range(0, len(geos), PAR_LOT):
        page = 1
        while True:
            d = api(MELODI + jeu, pause=2.2, GEO=geos[i:i + PAR_LOT], maxResult=10000, page=page)
            sortie += [(o["dimensions"]["GEO"].split("-")[-1], o["dimensions"],
                        o["measures"]["OBS_VALUE_NIVEAU"].get("value")) for o in d["observations"]]
            if not d.get("paging", {}).get("next"):
                break
            page += 1
    return sortie


class Cube:
    """Jeu Melodi en mémoire. cube(annee, DIM=valeur) -> commune -> valeur."""

    def __init__(self, jeu: str, geos=None):
        self.jeu, self.obs = jeu, observations(jeu, geos)
        self.modalites = {}
        for _, dims, _ in self.obs:
            for k, v in dims.items():
                self.modalites.setdefault(k, set()).add(v)

    def __call__(self, annee: int, **voulu) -> dict[str, float | None]:
        """Une dimension non précisée est prise à son total. Valeur None : dimension sans contrainte."""
        criteres = {}
        for dim, mods in self.modalites.items():
            if dim in ("GEO", "TIME_PERIOD") or len(mods) == 1 or (dim in voulu and voulu[dim] is None):
                continue
            criteres[dim] = [voulu[dim]] if dim in voulu else [m for m in TOTAUX if m in mods]
        resultat, rangs = {}, {}
        for insee, dims, v in self.obs:
            if dims["TIME_PERIOD"] != str(annee) or any(dims.get(d) not in m for d, m in criteres.items()):
                continue
            rang = sum(m.index(dims[d]) for d, m in criteres.items())
            if insee in rangs and rangs[insee] == rang:
                raise SystemExit(f"{self.jeu} {annee} {voulu} : plusieurs valeurs pour {insee}, {dims}")
            if insee not in rangs or rang < rangs[insee]:
                resultat[insee], rangs[insee] = v, rang
        if not resultat:
            raise SystemExit(f"{self.jeu} {annee} {voulu} : aucune observation")
        return resultat


def recensement() -> None:
    an, av = 2023, 2017
    j = Jeu("recensement", an, av)

    def part(code, cube, num: dict | list[dict], den: dict, facteur=100, dec=1):
        nums = num if isinstance(num, list) else [num]
        j.taux(code, plus(*[cube(an, **n) for n in nums]), cube(an, **den), facteur, dec,
               avant=(plus(*[cube(av, **n) for n in nums]), cube(av, **den)))

    def repartition(code, titre, cube, den: dict, postes, unite="%"):
        tables = [(lib, plus(*[cube(an, **f) for f in (n if isinstance(n, list) else [n])])) for lib, n in postes]
        total = cube(an, **den)
        j.graphique(code, titre, unite, 1, lambda codes: [
            (lib, 100 * somme_de(t, codes) / somme_de(total, codes)) for lib, t in tables])

    pop = Cube("DS_RP_POPULATION_PRINC")
    tous = {}
    part("ADM_03", pop, [{"AGE": "Y_LT15"}, {"AGE": "Y15T24"}], tous)
    part("POP_01", pop, {"AGE": "Y_GE65"}, tous)
    part("POP_02", pop, {"AGE": "Y_GE80"}, tous)
    part("POP_03", pop, {"AGE": "Y_LT15"}, tous)
    part("POP_04", pop, {"AGE": "Y_GE65"}, {"AGE": "Y_LT20"}, 100, 0)
    repartition("POP_01", "Habitants par âge (%)", pop, tous, [
        ("0–14 ans", {"AGE": "Y_LT15"}), ("15–24 ans", {"AGE": "Y15T24"}), ("25–39 ans", {"AGE": "Y25T39"}),
        ("40–54 ans", {"AGE": "Y40T54"}), ("55–64 ans", {"AGE": "Y55T64"}), ("65–79 ans", {"AGE": "Y65T79"}),
        ("80 ans et plus", {"AGE": "Y_GE80"})])

    log = Cube("DS_RP_LOGEMENT_PRINC")
    tout, rp = {"RP_MEASURE": "DWELLINGS", "OCS": "_T"}, {"RP_MEASURE": "DWELLINGS", "OCS": "DW_MAIN"}
    j.taux("POP_05", log(an, RP_MEASURE="DWELLINGS_POPSIZE", OCS="DW_MAIN"), log(an, **rp), 1, 2,
           avant=(log(av, RP_MEASURE="DWELLINGS_POPSIZE", OCS="DW_MAIN"), log(av, **rp)))
    part("LOG_08", log, rp | {"TSH": "100"}, rp)
    part("LOG_09", log, rp | {"TSH": "221"}, rp)
    part("LOG_10", log, rp | {"TSH": "211"}, rp)
    part("LOG_11", log, tout | {"TDW": "2"}, tout)
    part("LOG_12", log, {"RP_MEASURE": "DWELLINGS", "OCS": "DW_SEC_DW_OCC"}, tout)
    part("LOG_13", log, {"RP_MEASURE": "DWELLINGS", "OCS": "DW_VAC"}, tout)
    part("LOG_14", log, rp | {"L_STAY": "Y_LT2"}, rp)
    part("LOG_15", log, rp | {"NOR": "R1"}, rp)
    part("LOG_16", log, rp | {"NOR": "R_GE5"}, rp)
    part("PRE_03", log, rp | {"NRG_SRC": "OIL"}, rp)
    part("PRE_04", log, rp | {"NRG_SRC": "ELC"}, rp)
    part("PRE_05", log, rp | {"NRG_SRC": "TOWN_GAS"}, rp)
    part("MOB_09", log, rp | {"CARS": "C0"}, rp)
    part("MOB_10", log, rp | {"CARS": "C_GE2"}, rp)
    comp = Cube("DS_RP_LOGEMENT_COMP")
    part("LOG_17", comp, [{"OCC_IND": "MOD_OVER_OCC"}, {"OCC_IND": "SEV_OVER_OCC"}], {"OCC_IND": "_T"})

    # Personnes seules : mesure propre, sans ligne « ensemble » par âge
    men = Cube("DS_RP_MENAGES_PRINC")
    ages = ("Y15T24", "Y25T39", "Y40T54", "Y55T64", "Y65T79", "Y_GE80")
    seules = {a: plus(*[men(a, RP_MEASURE="ONEPERS", AGE=x, NOC="P1", OCS="DW_MAIN") for x in ages]) for a in (an, av)}
    j.taux("POP_06", seules[an], log(an, **rp), 100, 1, avant=(seules[av], log(av, **rp)))
    fam = Cube("DS_RP_FAMILLE_COMP")
    part("POP_07", fam, {"TFN": "1"}, {"TFN": "_T"})
    part("POP_08", fam, {"TFN": "22"}, {"TFN": "_T"})
    mig = Cube("DS_RP_MIGRES_PRINC")
    part("POP_09", mig, {"PREV_RES_AREA": "20_30", "AGE": "Y_GE1"}, {"AGE": "Y_GE1"})

    nav = Cube("DS_RP_NAVETTES_PRINC")
    for code, mode in {"MOB_02": "5", "MOB_04": "6", "MOB_05": "3", "MOB_06": "2", "MOB_07": "4", "MOB_08": "1"}.items():
        part(code, nav, {"TRANS": mode}, {"TRANS": "_T"})
    repartition("MOB_02", "Mode de transport pour aller travailler (%)", nav, {"TRANS": "_T"}, [
        ("Voiture", {"TRANS": "5"}), ("Transport en commun", {"TRANS": "6"}), ("Vélo", {"TRANS": "3"}),
        ("Marche", {"TRANS": "2"}), ("Deux-roues motorisé", {"TRANS": "4"}), ("Aucun", {"TRANS": "1"})])

    emp = Cube("DS_RP_EMPLOI_LR_PRINC")
    actifs = {"EMPSTA_ENQ": "1T2", "AGE": "Y15T64"}
    part("EMP_01", emp, {"EMPSTA_ENQ": "2", "AGE": "Y15T64"}, actifs)
    part("EMP_02", emp, {"EMPSTA_ENQ": "2", "AGE": "Y15T24"}, {"EMPSTA_ENQ": "1T2", "AGE": "Y15T24"})
    part("EMP_03", emp, actifs, {"AGE": "Y15T64"})
    part("EMP_04", emp, {"EMPSTA_ENQ": "1", "AGE": "Y15T64"}, {"AGE": "Y15T64"})
    part("EMP_11", emp, {"EMPSTA_ENQ": "31", "AGE": "Y_GE15"}, {"AGE": "Y_GE15"})
    lieu = Cube("DS_RP_EMPLOI_LT_PRINC")
    occupes = {a: emp(a, EMPSTA_ENQ="1", AGE="Y_GE15") for a in (an, av)}
    emplois = {a: lieu(a) for a in (an, av)}
    j.taux("EMP_05", emplois[an], occupes[an], 100, 0, avant=(emplois[av], occupes[av]))
    j.somme("EMP_06", emplois[an], avant=emplois[av])
    act = Cube("DS_RP_ACTIVITE_PRINC")
    part("EMP_07", act, {"EMPFORM": "211", "AGE": "Y_GE15"}, {"EMPFORM": "2", "AGE": "Y_GE15"})
    part("EMP_08", act, {"EMPFORM": "1", "AGE": "Y_GE15"}, {"AGE": "Y_GE15"})
    dip = Cube("DS_RP_DIPLOMES_PRINC")
    part("EMP_09", dip, {"EDUC": "500T702_RP"}, {})
    part("EMP_10", dip, [{"EDUC": "001T100_RP"}, {"EDUC": "200_RP"}], {})
    repartition("EMP_09", "Diplôme le plus élevé des 15 ans et plus sortis de l’école (%)", dip, {}, [
        ("Aucun ou brevet", [{"EDUC": "001T100_RP"}, {"EDUC": "200_RP"}]), ("CAP, BEP", {"EDUC": "300_RP"}),
        ("Bac", {"EDUC": "350T351_RP"}), ("Bac +2", {"EDUC": "500_RP"}), ("Bac +3 ou +4", {"EDUC": "600_RP"}),
        ("Bac +5 ou plus", {"EDUC": "700_RP"})])
    j.ecrire()


def population() -> None:
    cube = Cube("DS_POPULATIONS_HISTORIQUES")
    annees = list(range(2006, 2024))
    pop = {a: cube(a, POPREF_MEASURE="PMUN") for a in annees}
    ecart = [(c, pop[2023].get(c), POPULATION[c]) for c in TOUTES if pop[2023].get(c) != POPULATION[c]]
    if ecart:
        print("  population différente de celle du fond de carte :", ecart)
    surface = {c["code"]: c["surface"] / 100  # hectares -> km²
               for t in TERRITOIRES
               for c in api(f"https://geo.api.gouv.fr/epcis/{t.siren_epci}/communes", fields="code,surface")}
    j = Jeu("population", 2023, 2017)
    j.taux("ADM_01", pop[2023], surface, 1, 0, avant=(pop[2017], surface))
    j.somme("ADM_04", pop[2023], avant=pop[2017])
    j.graphique("ADM_04", "Population municipale", "habitants", 0, lambda codes: [
        (str(a), somme_de(pop[a], codes)) for a in annees if a % 2 or a == 2006])
    j.ecrire()

    def rythme(codes, debut, fin):  # taux annuel moyen, en %
        return 100 * ((somme_de(pop[fin], codes) / somme_de(pop[debut], codes)) ** (1 / (fin - debut)) - 1)

    j = Jeu("population-evolution", 2023, 2017)
    j.direct("ADM_02", {c: rythme([c], 2017, 2023) for c in TOUTES},
             {t: rythme(codes, 2017, 2023) for t, codes in COMMUNES.items()}, decimales=2)
    j.contenu["avant"]["agregats"] = {t: {"ADM_02": round(rythme(codes, 2011, 2017), 2)} for t, codes in COMMUNES.items()}
    j.periode("2017–2023", "ADM_02")
    j.ecrire()

    surfaces = Jeu("surface", 2026)
    surfaces.somme("ADM_05", surface, 1)
    surfaces.ecrire()

    naissances, deces = Cube("DS_ETAT_CIVIL_NAIS_COMMUNES"), Cube("DS_ETAT_CIVIL_DECES_COMMUNES")

    def moyenne(cube, debut, fin):  # moyenne annuelle : les petites communes varient beaucoup d'une année à l'autre
        tables = [cube(a) for a in range(debut, fin + 1)]
        return {c: somme_de({i: t.get(c) for i, t in enumerate(tables)}, range(len(tables))) / len(tables) for c in TOUTES}

    n, d = moyenne(naissances, 2023, 2025), moyenne(deces, 2023, 2025)
    n0, d0 = moyenne(naissances, 2016, 2018), moyenne(deces, 2016, 2018)
    j = Jeu("etat-civil", 2025, 2018)
    j.taux("POP_10", n, pop[2023], 1000, 1, avant=(n0, pop[2017]))
    j.taux("POP_11", d, pop[2023], 1000, 1, avant=(d0, pop[2017]))
    j.taux("POP_12", {c: n[c] - d[c] for c in TOUTES}, pop[2023], 1000, 1,
           avant=({c: n0[c] - d0[c] for c in TOUTES}, pop[2017]))
    j.periode("moyenne 2023–2025", "POP_10", "POP_11", "POP_12")
    tn = {a: naissances(a) for a in range(2012, 2026)}
    j.graphique("POP_10", "Naissances par an", "naissances", 0, lambda codes: [
        (str(a), somme_de(tn[a], codes)) for a in range(2013, 2026, 2)])
    j.ecrire()


def revenus() -> None:
    cube = Cube("DS_FILOSOFI_CC")
    epci = Cube("DS_FILOSOFI_CC", [f"EPCI-{t.siren_epci}" for t in TERRITOIRES])
    annee = max(int(a) for a in cube.modalites["TIME_PERIOD"])
    remplies = {m: sum(v is not None for v in cube(annee, FILOSOFI_MEASURE=m, UNIT_MEASURE=None).values())
                for m in sorted(cube.modalites["FILOSOFI_MEASURE"])}
    print("  communes renseignées par mesure :", {m: n for m, n in remplies.items() if n})
    j = Jeu("revenus", annee)
    for code, mesure, dec in (("REV_01", "MED_SL", 0), ("REV_02", "PR_MD60", 1)):
        valeurs = epci(annee, FILOSOFI_MEASURE=mesure, UNIT_MEASURE=None)
        j.direct(code, cube(annee, FILOSOFI_MEASURE=mesure, UNIT_MEASURE=None),
                 {t.id: valeurs.get(t.siren_epci) for t in TERRITOIRES}, decimales=dec)
    j.ecrire()


SECTEURS = {"BE": "Industrie", "FZ": "Construction", "GI": "Commerce, transports, hôtels-restaurants",
            "JZ": "Information, communication", "KZ": "Finance, assurance", "LZ": "Immobilier",
            "MN": "Services aux entreprises", "OQ": "Public, enseignement, santé", "RU": "Autres services"}


def entreprises() -> None:
    stocks = Cube("DS_SIDE_STOCKS_COM")
    an, av = 2024, 2019
    j = Jeu("etablissements", an, av)
    total, total_av = (stocks(a, SIDE_MEASURE="UNIT_LOC") for a in (an, av))
    j.somme("ECO_01", total, avant=total_av)
    j.taux("ECO_02", total, POPULATION, 1000, 0)
    parts = {"ECO_03": "GI", "ECO_04": "MN", "ECO_05": "JZ", "ECO_06": "OQ", "ECO_07": "FZ", "ECO_08": "BE"}
    for code, secteur in parts.items():
        j.taux(code, stocks(an, SIDE_MEASURE="UNIT_LOC", ACTIVITY=secteur), total, 100, 1,
               avant=(stocks(av, SIDE_MEASURE="UNIT_LOC", ACTIVITY=secteur), total_av))
    tables = {lib: stocks(an, SIDE_MEASURE="UNIT_LOC", ACTIVITY=s) for s, lib in SECTEURS.items()}
    j.graphique("ECO_01", "Établissements par secteur", "établissements", 0, lambda codes: sorted(
        ((lib.split(",")[0], somme_de(t, codes)) for lib, t in tables.items()), key=lambda p: -p[1])[:6])
    j.ecrire()

    crea = Cube("DS_SIDE_CREA_COM")
    an, av = 2025, 2019
    j = Jeu("creations", an, av)
    nb = {a: crea(a, SIDE_MEASURE="UNIT_LOC_BURE") for a in range(2014, an + 1)}
    commerce = {a: crea(a, SIDE_MEASURE="UNIT_LOC_BURE", ACTIVITY="GI") for a in (an, av)}
    j.somme("ECO_09", nb[an], avant=nb[av])
    j.taux("ECO_10", nb[an], POPULATION, 1000, 1)
    j.somme("COM_02", commerce[an], avant=commerce[av])
    j.graphique("ECO_09", "Créations d’établissements par an", "créations", 0, lambda codes: [
        (str(a), somme_de(nb[a], codes)) for a in range(2015, an + 1, 2)])
    j.ecrire()


def tourisme() -> None:
    cube = Cube("DS_TOUR_CAP")

    def capacite(mesure, activite):
        vals = cube(2026, TOUR_MEASURE=mesure, ACTIVITY=activite)
        return {c: vals.get(c) or 0 for c in TOUTES}  # commune absente : aucun établissement

    j = Jeu("tourisme", 2026)
    j.somme("TOU_01", capacite("UNIT_LOC", "I551"))
    j.taux("TOU_02", capacite("PLACE", "I551"), POPULATION, 1000, 1)
    j.somme("TOU_03", capacite("PLACE", "I553"))
    j.somme("TOU_04", capacite("UNIT_LOC", "I552"))
    j.ecrire()


if __name__ == "__main__":
    for etape in (population, revenus, entreprises, tourisme, recensement):
        print(etape.__name__)
        etape()
