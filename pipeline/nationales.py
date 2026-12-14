"""Données nationales hors INSEE : finances, énergie, DPE, risques, logement, sols, sécurité, mobilités, élections.

Chaque fonction lit une source publique (API ou fichier, sans clé) et écrit ses jeux dans
app/otd/indicateurs/. Relancer une seule source : python pipeline/nationales.py dvf lovac
    python pipeline/nationales.py
"""

import os
import sys

import duckdb

from commun import COMMUNES, POPULATION, RACINE, TOUTES, Jeu, api, fichier, liste_sql, plus, population, somme_de

STATIC = "https://static.data.gouv.fr/resources/"
CODES = liste_sql(TOUTES)
con = duckdb.connect()


def table(sql: str) -> dict:
    """Résultat d'une requête à deux colonnes (commune, valeur)."""
    return dict(con.execute(sql).fetchall())


def zeros(vals: dict) -> dict:
    """Source exhaustive : une commune absente vaut zéro."""
    return {c: vals.get(c) or 0 for c in TOUTES}


# ---------- Finances locales ----------

def ofgl() -> None:
    """Comptes des communes (OFGL). Plusieurs lignes par commune (budgets) : on additionne les montants."""
    base = "https://data.ofgl.fr/api/explore/v2.1/catalog/datasets/ofgl-base-communes/exports/json"
    an, av = 2025, 2019
    lignes = []
    for i in range(0, len(TOUTES), 20):
        lot = ", ".join(f'"{c}"' for c in TOUTES[i:i + 20])
        lignes += api(base, where=f"insee in ({lot}) and (year(exer)={an} or year(exer)={av})",
                      select="exer,insee,agregat,montant,ptot", limit=-1)
    tables, habitants = {}, {}
    for x in lignes:
        cle, c = (int(x["exer"][:4]), x["agregat"]), x["insee"]
        tables.setdefault(cle, {})[c] = tables.get(cle, {}).get(c, 0) + (x["montant"] or 0)
        habitants.setdefault(cle[0], {})[c] = x["ptot"]
    print("  communes par année :", {a: len(h) for a, h in habitants.items()})
    j = Jeu("finances", an, av)

    def m(annee, agregat):
        return {c: tables[(annee, agregat)].get(c, 0) if c in habitants[annee] else None for c in TOUTES}

    for code, agregat in {"FIN_01": "Encours de dette", "FIN_02": "Dépenses d'équipement",
                          "FIN_04": "Recettes de fonctionnement", "FIN_05": "Dépenses de fonctionnement",
                          "FIN_06": "Frais de personnel", "FIN_07": "Epargne brute",
                          "FIN_08": "Impôts locaux", "FIN_09": "Dotation globale de fonctionnement"}.items():
        j.taux(code, m(an, agregat), habitants[an], 1, 0, avant=(m(av, agregat), habitants[av]))
    j.taux("FIN_10", m(an, "Frais de personnel"), m(an, "Dépenses de fonctionnement"), 100, 1,
           avant=(m(av, "Frais de personnel"), m(av, "Dépenses de fonctionnement")))
    j.taux("FIN_11", m(an, "Epargne brute"), m(an, "Recettes de fonctionnement"), 100, 1,
           avant=(m(av, "Epargne brute"), m(av, "Recettes de fonctionnement")))
    j.graphique("FIN_01", "Budget des communes par habitant (€)", "€/hab", 0, lambda codes: [
        (lib, somme_de(m(an, a), codes) / somme_de(habitants[an], codes)) for lib, a in (
            ("Recettes de fonct.", "Recettes de fonctionnement"), ("Dépenses de fonct.", "Dépenses de fonctionnement"),
            ("Personnel", "Frais de personnel"), ("Équipement", "Dépenses d'équipement"), ("Dette", "Encours de dette"))])
    j.ecrire()


def fiscalite() -> None:
    """Taux votés (DGFiP). Valeur de territoire : moyenne des communes pondérée par la population."""
    base = ("https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
            "fiscalite-locale-des-particuliers/exports/json")
    champs = {"FIN_03": "e12vote", "FIN_12": "taux_global_tfb", "FIN_13": "taux_plein_teom", "FIN_14": "h12vote"}
    lignes = []
    for i in range(0, len(TOUTES), 20):
        lot = ", ".join(f'"{c}"' for c in TOUTES[i:i + 20])
        lignes += api(base, where=f"insee_com in ({lot})", limit=-1, select="insee_com,exercice," + ",".join(champs.values()))
    an, av = 2025, 2021
    t = {a: {x["insee_com"]: x for x in lignes if str(x["exercice"])[:4] == str(a)} for a in (an, av)}
    j = Jeu("fiscalite", an, av)

    def pondere(annee, champ):
        v = {c: t[annee].get(c, {}).get(champ) for c in TOUTES}
        return {c: None if v[c] is None else float(v[c]) * POPULATION[c] for c in TOUTES}

    for code, champ in champs.items():
        if all(v is None for v in pondere(an, champ).values()):
            print("  champ vide :", champ)
            continue
        j.taux(code, pondere(an, champ), POPULATION, 1, 2, avant=(pondere(av, champ), POPULATION))
        j.contenu["calculs"][code] = "moyenne pondérée par la population"
    j.ecrire()


# ---------- Énergie ----------

def energie() -> None:
    """Électricité et gaz livrés (Agence ORE), puis production renouvelable raccordée (ODRÉ)."""
    base = "https://opendata.agenceore.fr/data-fair/api/v1/datasets/noxwlxv702-ohfyt76f-a3y9/values_agg"
    an, av = 2025, 2019

    def lire(annee, champ):
        sortie = {}
        for codes in COMMUNES.values():
            d = api(base, pause=0.5, field="code_commune;filiere;code_grand_secteur", metric="sum", metric_field=champ,
                    qs=f"annee:{annee} AND code_commune:({' OR '.join(codes)})", agg_size="60;5;10")
            for commune in d["aggs"]:
                for filiere in commune["aggs"]:
                    for s in filiere["aggs"]:
                        sortie.setdefault((filiere["value"], s["value"]), {})[commune["value"]] = s["metric"] or 0
        return sortie

    e = {a: lire(a, "conso_totale_mwh") for a in (an, av)}
    sites = {a: lire(a, "nb_sites") for a in (an, av)}

    def conso(a, filieres=("Electricité", "Gaz"), secteur=None):
        choisies = [t for (f, s), t in e[a].items() if f in filieres and secteur in (None, s)]
        return {c: sum(t.get(c, 0) for t in choisies) for c in TOUTES}

    j = Jeu("energie", an, av)
    tout, tout_av = conso(an), conso(av)
    j.taux("ENE_01", tout, POPULATION, 1, 1, avant=(tout_av, population(av)))
    for code, secteur in {"ENE_02": "RESIDENTIEL", "ENE_06": "TERTIAIRE", "ENE_07": "INDUSTRIE"}.items():
        j.taux(code, conso(an, secteur=secteur), tout, 100, 1, avant=(conso(av, secteur=secteur), tout_av))
    elec_res = ("Electricité", "RESIDENTIEL")
    j.taux("ENE_03", e[an][elec_res], sites[an][elec_res], 1, 1, avant=(e[av][elec_res], sites[av][elec_res]))
    j.taux("ENE_04", conso(an, ("Electricité",)), POPULATION, 1, 1, avant=(conso(av, ("Electricité",)), population(av)))
    j.taux("ENE_05", conso(an, ("Gaz",)), POPULATION, 1, 1, avant=(conso(av, ("Gaz",)), population(av)))
    j.graphique("ENE_01", "Électricité et gaz consommés par secteur (GWh)", "GWh", 0, lambda codes: [
        (lib, somme_de(conso(an, secteur=s), codes) / 1000) for lib, s in (
            ("Résidentiel", "RESIDENTIEL"), ("Tertiaire", "TERTIAIRE"), ("Industrie", "INDUSTRIE"),
            ("Agriculture", "AGRICULTURE"), ("Non précisé", "INCONNU"))])
    j.ecrire()

    base = ("https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
            "registre-national-installation-production-stockage-electricite-agrege")
    registre = {}
    for i in range(0, len(TOUTES), 15):
        lot = ", ".join(f'"{c}"' for c in TOUTES[i:i + 15])
        d = api(base + "/records", where=f"codeinseecommune in ({lot})",
                select="codeinseecommune,filiere,regime,sum(puismaxinstallee) as p,sum(nbinstallations) as n,"
                       "sum(energieannuelleglissanteinjectee) as e", group_by="codeinseecommune,filiere,regime", limit=100)
        if len(d["results"]) >= 100:
            raise RuntimeError("registre ODRÉ tronqué : réduire la taille des lots")
        for x in d["results"]:
            if x["regime"] in (None, "En service"):
                for mesure in "pne":
                    t = registre.setdefault((x["filiere"], mesure), {})
                    t[x["codeinseecommune"]] = t.get(x["codeinseecommune"], 0) + (x[mesure] or 0)
    filieres = sorted({f for f, _ in registre})
    print("  filières :", filieres, "· registre du", api(base)["metas"]["default"].get("data_processed"))
    renouvelables = [f for f in filieres if f in ("Solaire", "Eolien", "Hydraulique", "Bioénergies", "Géothermie")]

    def enr(mesure, liste):
        return plus(*[zeros(registre[(f, mesure)]) for f in liste])

    j = Jeu("renouvelables", 2026)
    j.taux("ENR_01", enr("p", ["Solaire"]), POPULATION, 1000, 0)
    j.taux("ENR_02", enr("e", renouvelables), {c: 1000 * v for c, v in conso(an, ("Electricité",)).items()}, 100, 1)
    j.somme("ENR_03", enr("n", renouvelables))
    j.taux("ENR_04", enr("n", ["Solaire"]), POPULATION, 1000, 1)
    j.somme("ENR_05", {c: v / 1000 for c, v in enr("p", renouvelables).items()}, 1)
    j.graphique("ENR_01", "Puissance renouvelable installée par filière (MW)", "MW", 1, lambda codes: [
        (f.replace("Eolien", "Éolien"), somme_de(registre[(f, "p")], codes) / 1000) for f in renouvelables])
    j.ecrire()


def dpe() -> None:
    """Diagnostics de performance énergétique des logements existants (ADEME, depuis juillet 2021)."""
    base = "https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/values_agg"

    def compter(champ):
        sortie = {}
        for codes in COMMUNES.values():
            d = api(base, pause=0.5, field=f"code_insee_ban;{champ}",
                    qs=f"code_insee_ban:({' OR '.join(codes)})", agg_size="60;10")
            for commune in d["aggs"]:
                for x in commune["aggs"]:
                    sortie.setdefault(x["value"], {})[commune["value"]] = x["total"]
        return {k: zeros(v) for k, v in sortie.items()}

    classes, ges = compter("etiquette_dpe"), compter("etiquette_ges")
    total, total_ges = plus(*(classes[x] for x in "ABCDEFG")), plus(*(ges[x] for x in "ABCDEFG"))
    j = Jeu("dpe", 2026)
    j.taux("PRE_02", plus(classes["F"], classes["G"]), total, 100, 1)
    j.taux("PRE_06", plus(classes["A"], classes["B"]), total, 100, 1)
    j.taux("PRE_07", plus(ges["F"], ges["G"]), total_ges, 100, 1)
    j.somme("PRE_08", total)
    j.graphique("PRE_02", "Logements diagnostiqués par classe DPE (%)", "%", 1, lambda codes: [
        (x, 100 * somme_de(classes[x], codes) / somme_de(total, codes)) for x in "ABCDEFG"])
    j.ecrire()


# ---------- Risques ----------

def georisques() -> None:
    base = "https://www.georisques.gouv.fr/api/v1/"
    cat, risques, icpe, seveso, radon, cavites, mvt = ({} for _ in range(7))

    def lire(chemin, c, page=1, taille=1):
        return api(base + chemin, pause=0.2, code_insee=c, page=page, page_size=taille)

    for c in TOUTES:
        cat[c] = lire("gaspar/catnat", c)["results"]
        d = lire("gaspar/risques", c, taille=10)["data"]
        # les codes à deux chiffres sont les familles de risques, les plus longs leurs subdivisions
        risques[c] = len({r["num_risque"][:2] for x in d for r in x["risques_detail"]})
        page, installations = 1, []
        while True:
            d = lire("installations_classees", c, page, 100)
            installations += d["data"]
            if page >= (d.get("total_pages") or 1):
                break
            page += 1
        # la base contient aussi d'anciens sites et des installations sous les seuils : on garde les deux
        # régimes contrôlés par l'État, hors sites en fin d'exploitation
        actives = [x for x in installations if x.get("regime") in ("Autorisation", "Enregistrement")
                   and "fin d" not in (x.get("etatActivite") or "").lower()]
        icpe[c] = len(actives)
        seveso[c] = sum((x.get("statutSeveso") or "").lower().startswith("seveso") for x in actives)
        r = lire("radon", c)["data"]
        radon[c] = int(r[0]["classe_potentiel"]) if r else None
        cavites[c] = lire("cavites", c)["results"]
        mvt[c] = lire("mvt", c)["results"]
    j = Jeu("georisques", 2026)
    j.moyenne("RIS_04", cat)
    j.moyenne("RIS_05", risques)
    j.somme("RIS_06", icpe)
    j.somme("RIS_07", seveso)
    j.moyenne("RIS_08", radon)
    j.somme("RIS_09", cavites)
    j.somme("RIS_10", mvt)
    j.periode("depuis 1982", "RIS_04")
    j.ecrire()


# ---------- Logement et sols ----------

def dvf() -> None:
    """Prix médians : ventes d'un seul logement (hors lots, VEFA et prix au m² aberrants)."""
    an, av = 2025, 2021
    for annee in (an, av):
        for c in TOUTES:
            fichier(f"https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/communes/{c[:2]}/{c}.csv", f"dvf/{annee}/{c}.csv")
        logement = "FILTER (WHERE type_local IN ('Maison', 'Appartement'))"
        con.execute(f"""
            CREATE OR REPLACE TABLE ventes_{annee} AS
            SELECT id_mutation, any_value(code_commune) AS insee, any_value(type_local) {logement} AS type,
                   any_value(valeur_fonciere::DOUBLE) AS prix, max(surface_reelle_bati::DOUBLE) {logement} AS surface,
                   -- une même vente est répétée par nature de culture : on compte les logements distincts
                   count(DISTINCT id_parcelle || coalesce(lot1_numero, '') || type_local || coalesce(surface_reelle_bati, ''))
                       {logement} AS logements,
                   count(*) FILTER (WHERE type_local LIKE 'Local industriel%') AS locaux
            FROM read_csv('donnees_brutes/dvf/{annee}/*.csv', all_varchar=true, union_by_name=true)
            WHERE nature_mutation = 'Vente' GROUP BY id_mutation""")
        con.execute(f"""DELETE FROM ventes_{annee} WHERE logements <> 1 OR locaux > 0 OR surface IS NULL OR surface < 9
                        OR prix IS NULL OR prix / surface NOT BETWEEN 500 AND 15000""")

    def mediane(annee, type_, mesure="prix / surface", mini=10):
        par_commune = table(f"""SELECT insee, median({mesure}) FROM ventes_{annee} WHERE type = '{type_}'
                                GROUP BY 1 HAVING count(*) >= {mini}""")
        par_territoire = {t: con.execute(f"""SELECT median({mesure}) FROM ventes_{annee}
            WHERE type = '{type_}' AND insee IN ({liste_sql(codes)})""").fetchone()[0] for t, codes in COMMUNES.items()}
        return par_commune, par_territoire

    j = Jeu("dvf", an, av)
    for code, type_, mesure in (("LOG_01", "Appartement", "prix / surface"), ("LOG_04", "Maison", "prix / surface"),
                                ("LOG_05", "Maison", "prix")):
        j.direct(code, *mediane(an, type_, mesure), decimales=0)
        for t, v in mediane(av, type_, mesure)[1].items():
            j.contenu["avant"]["agregats"][t][code] = round(v)
    nb = {a: zeros(table(f"SELECT insee, count(*) FROM ventes_{a} GROUP BY 1")) for a in (an, av)}
    j.taux("LOG_06", nb[an], POPULATION, 1000, 1, avant=(nb[av], population(av)))
    tranches = [("< 2 500", 0, 2500), ("2 500–3 000", 2500, 3000), ("3 000–3 500", 3000, 3500),
                ("3 500–4 000", 3500, 4000), ("4 000–5 000", 4000, 5000), ("> 5 000", 5000, 1e9)]
    j.graphique("LOG_01", "Appartements vendus par prix au m² (%)", "%", 1, lambda codes: [
        (lib, con.execute(f"""SELECT 100.0 * count(*) FILTER (WHERE prix / surface >= {a} AND prix / surface < {b}) / count(*)
                              FROM ventes_{an} WHERE type = 'Appartement' AND insee IN ({liste_sql(codes)})""").fetchone()[0])
        for lib, a, b in tranches])
    j.ecrire()


def lovac() -> None:
    """Vacance de plus de deux ans du parc privé. « s » : moins de 11 logements, secret statistique."""
    chemin = fichier(STATIC + "logements-vacants-du-parc-prive-par-commune-departement-region-france/20260625-163627/"
                     "lovac-opendata-communes26.csv", "lovac-2026.csv")
    con.execute(f"CREATE OR REPLACE TABLE lovac AS SELECT * FROM read_csv('{chemin}', delim=';', all_varchar=true, "
                f"encoding='latin-1') WHERE CODGEO_26 IN ({CODES})")

    def col(nom):
        return table(f"SELECT CODGEO_26, try_cast(replace({nom}, ' ', '') AS INT) FROM lovac")

    # Dernière année où vacants et parc total portent sur la même date (1er janvier 2024). Pas de comparaison
    # avec les années précédentes : la source a changé en 2023 (fin de la taxe d'habitation).
    j = Jeu("lovac", 2024)
    j.taux("LOG_02", col("pp_vacant_plus_2ans_25"), col("ff_pp_total_25"), 100, 1)
    j.ecrire()


def enaf() -> None:
    """Consommation d'espaces naturels, agricoles et forestiers 2011-2024 (Cerema, fichiers fonciers), en m²."""
    chemin = fichier(STATIC + "consommation-despaces-naturels-agricoles-et-forestiers-du-1er-janvier-2011-au-1er-janvier-2025/"
                     "20260724-142909/conso-com.csv", "enaf-2011-2025.csv")
    con.execute(f"CREATE OR REPLACE TABLE enaf AS SELECT * FROM read_csv('{chemin}', all_varchar=true) WHERE idcom IN ({CODES})")

    def flux(debut, fin, poste=None):  # du 1er janvier de début au 1er janvier de fin
        noms = [f"art{a}{poste}{a + 1}" if poste else f"naf{a}art{a + 1}" for a in range(debut, fin)]
        return table(f"SELECT idcom, {' + '.join(f'{n}::DOUBLE' for n in noms)} FROM enaf")

    surface = table("SELECT idcom, surfcom2025::DOUBLE FROM enaf")
    j = Jeu("sols", 2024, 2015)
    recent, ancien = flux(20, 25), flux(11, 16)
    j.somme("URB_01", {c: v / 5 / 1e4 for c, v in recent.items()}, 1, avant={c: v / 5 / 1e4 for c, v in ancien.items()})
    j.taux("URB_04", recent, surface, 100, 2, avant=(ancien, surface))
    j.taux("URB_06", flux(20, 25, "hab"), recent, 100, 0, avant=(flux(11, 16, "hab"), ancien))
    j.taux("URB_07", flux(20, 25, "act"), recent, 100, 0, avant=(flux(11, 16, "act"), ancien))
    j.periode("2020–2024", "URB_01", "URB_04", "URB_06", "URB_07")
    j.graphique("URB_01", "Espaces consommés par an (ha)", "ha", 0, lambda codes: [
        (f"20{a}", somme_de(flux(a, a + 1), codes) / 1e4) for a in range(12, 25, 2)])
    j.ecrire()
    total = Jeu("sols-2011-2024", 2024)
    total.somme("URB_05", {c: v / 1e4 for c, v in flux(11, 25).items()}, 1)
    total.periode("2011–2024", "URB_05")
    total.ecrire()


# ---------- Sécurité ----------

def delinquance() -> None:
    """Infractions enregistrées (SSMSI). Sous le seuil de diffusion, la commune n'a pas de valeur ; le total du
    territoire utilise alors l'estimation fournie par le SSMSI (complement_info_nombre)."""
    chemin = fichier(STATIC + "bases-statistiques-communale-departementale-et-regionale-de-la-delinquance-enregistree-par-la-"
                     "police-et-la-gendarmerie-nationales/20260709-120017/donnee-comm-data.gouv-parquet-2025-"
                     "geographie2026-produit-le2026-06-25.parquet", "delinquance-2025.parquet")
    an, av = 2025, 2019
    lignes = con.execute(f"""SELECT CODGEO_2026, annee, indicateur, CASE WHEN est_diffuse = 'diff' THEN nombre END,
        complement_info_nombre, insee_pop, insee_log FROM '{chemin}'
        WHERE CODGEO_2026 IN ({CODES}) AND annee IN ({an}, {av})""").fetchall()
    d = {(a, i, c): (n, estime, pop, logements) for c, a, i, n, estime, pop, logements in lignes}
    j = Jeu("securite", an, av)
    noms = {"SEC_01": "Cambriolages de logement", "SEC_02": "Vols sans violence contre des personnes",
            "SEC_03": "Vols de véhicule", "SEC_04": "Vols dans les véhicules",
            "SEC_05": "Destructions et dégradations volontaires", "SEC_06": "Violences physiques hors cadre familial",
            "SEC_07": "Violences physiques intrafamiliales", "SEC_08": "Violences sexuelles",
            "SEC_09": "Usage de stupéfiants", "SEC_10": "Escroqueries et fraudes aux moyens de paiement"}

    def volume(annee, codes, nom):  # faits diffusés + estimation du SSMSI pour les communes sous le seuil
        return sum(v[0] if (v := d[(annee, nom, c)])[0] is not None else v[1] or 0 for c in codes)

    estimations = []
    for code, nom in noms.items():
        base = 3 if code == "SEC_01" else 2  # pour 1 000 logements, sinon pour 1 000 habitants

        def total(annee, codes):
            return 1000 * volume(annee, codes, nom) / sum(d[(annee, nom, c)][base] for c in codes)

        vals = {c: None if (x := d[(an, nom, c)])[0] is None else 1000 * x[0] / x[base] for c in TOUTES}
        j.direct(code, vals, {t: total(an, codes) for t, codes in COMMUNES.items()})
        for t, codes in COMMUNES.items():
            j.contenu["avant"]["agregats"][t][code] = round(total(av, codes), 1)
            estime = sum(v[1] or 0 for c in codes if (v := d[(an, nom, c)])[0] is None)
            estimations.append((round(100 * estime / volume(an, codes, nom), 1), code, t))
    print("  part estimée la plus forte (%) :", max(estimations))
    courts = {"SEC_02": "Vols sans violence", "SEC_10": "Escroqueries", "SEC_05": "Dégradations",
              "SEC_04": "Vols dans véhicules", "SEC_01": "Cambriolages", "SEC_03": "Vols de véhicule"}
    j.graphique("SEC_01", "Faits enregistrés, atteintes aux biens", "faits", 0, lambda codes: [
        (court, volume(an, codes, noms[c])) for c, court in courts.items()])
    j.ecrire()


BAAC = "bases-de-donnees-annuelles-des-accidents-corporels-de-la-circulation-routiere-annees-de-2005-a-"
ACCIDENTS = {  # année -> (caractéristiques, usagers)
    2023: (BAAC + "2023/20241028-103125/caract-2023.csv", BAAC + "2023/20241023-153328/usagers-2023.csv"),
    2024: (BAAC + "2024/20251021-115900/caract-2024.csv", BAAC + "2024/20251021-115506/usagers-2024.csv"),
    2025: (BAAC + "2025/20261030-141517/caract-2025.csv", BAAC + "2025/20261030-141441/usagers-2025.csv"),
}


def accidents() -> None:
    """Accidents corporels de la route, cumulés sur trois ans (une année seule est trop peu stable par commune)."""
    morceaux = []
    lire = "read_csv('{}', delim=';', all_varchar=true, quote='\"')"
    for a, (carac, usagers) in ACCIDENTS.items():
        c, u = fichier(STATIC + carac, f"baac/caract-{a}.csv"), fichier(STATIC + usagers, f"baac/usagers-{a}.csv")
        morceaux.append(f"SELECT c.Num_Acc AS id, c.com AS insee, trim(u.grav) AS grav, trim(u.catu) AS catu "
                        f"FROM {lire.format(c)} c JOIN {lire.format(u)} u ON u.Num_Acc = c.Num_Acc WHERE c.com IN ({CODES})")
    con.execute("CREATE OR REPLACE TABLE accidents AS " + " UNION ALL ".join(morceaux))

    def compter(condition, quoi="*"):
        return zeros(table(f"SELECT insee, count({quoi}) FROM accidents WHERE {condition} GROUP BY 1"))

    nb = compter("true", "DISTINCT id")
    j = Jeu("accidents", 2025)
    j.taux("ROU_01", nb, POPULATION, 10000 / 3, 1)
    j.somme("ROU_02", nb)
    j.somme("ROU_03", compter("grav = '3'"))
    j.somme("ROU_04", compter("grav = '2'"))
    j.somme("ROU_05", compter("catu = '3' AND grav IN ('2', '3', '4')"))
    j.periode("2023–2025", "ROU_01", "ROU_02", "ROU_03", "ROU_04", "ROU_05")
    j.graphique("ROU_01", "Usagers impliqués selon la gravité, 2023–2025", "personnes", 0, lambda codes: [
        (lib, somme_de(compter(f"grav = '{g}'"), codes))
        for lib, g in (("Indemnes", "1"), ("Blessés légers", "4"), ("Blessés hospitalisés", "3"), ("Tués", "2"))])
    j.ecrire()


# ---------- Mobilités (séries communales publiées sur data.gouv.fr, ODbL) ----------

def mobilites() -> None:
    sources = {
        "velo-lineaire.csv": "lineaire-cyclable-pour-1000-habitants/20261104-150223/lineaire-cyclable-pour-1000-habitants-commune.csv",
        "velo-places.csv": "nombre-de-places-de-stationnement-velo-pour-1000-habitants/20261104-151453/"
                           "nombre-de-places-de-stationnement-velo-pour-1000-habitants-commune.csv",
        "tc-stations.csv": "nombre-de-stations-de-transports-en-commun-pour-1000-habitants/2a1b349d-4d96-4bd5-8b83-bf8e501fb96b/"
                           "20261207-103037/nombre-de-stations-de-transports-en-commun-pour-1000-habitants-commune.csv",
        "covoiturage.csv": "lieux-de-covoiturage-selon-la-typologie/20261104-151128/lieux-de-covoiturage-selon-la-typologie-commune.csv",
        "voitures.csv.gz": "part-de-voitures-particulieres-vp-en-circulation-par-carburant/20261104-083044/"
                           "part-de-voitures-particulieres-vp-en-circulation-par-carburant-commune.csv.gz",
    }
    for nom, chemin in sources.items():  # la 5e colonne (type, carburant…) change de nom d'un fichier à l'autre
        vue = nom.split(".")[0].replace("-", "_")
        lecture = f"read_csv('{fichier(STATIC + chemin, nom)}', all_varchar=true)"
        modalite = con.execute(f"DESCRIBE SELECT * FROM {lecture}").fetchall()[4][0]
        con.execute(f'CREATE OR REPLACE TABLE {vue} AS SELECT *, "{modalite}" AS modalite FROM {lecture} '
                    f"WHERE geocode_commune IN ({CODES})")

    def nb(vue, annee, *modalites, champ="numerateur"):
        condition = f"AND modalite IN ({liste_sql(modalites)})" if modalites else ""
        return table(f"SELECT geocode_commune, sum({champ}::DOUBLE) FROM {vue} WHERE annee = '{annee}' {condition} GROUP BY 1")

    # Pas de comparaison dans le temps : ces relevés s'enrichissent d'année en année, une hausse peut venir
    # d'un meilleur recensement et non d'un nouvel aménagement.
    j = Jeu("velo", 2026)
    lin = nb("velo_lineaire", 2026)
    j.taux("VEL_01", lin, POPULATION, 1000, 2)
    j.somme("VEL_02", lin)
    j.taux("VEL_03", nb("velo_lineaire", 2026, "pistes cyclables", "voies vertes"), lin, 100, 0)
    j.taux("VEL_04", nb("velo_places", 2026), POPULATION, 1000, 1)
    j.taux("VEL_05", nb("tc_stations", 2026), POPULATION, 1000, 2)
    j.somme("VEL_06", nb("covoiturage", 2026, champ="valeur"))
    j.graphique("VEL_01", "Aménagements cyclables par type (km)", "km", 0, lambda codes: [
        (lib, somme_de(nb("velo_lineaire", 2026, t), codes)) for lib, t in (
            ("Pistes", "pistes cyclables"), ("Voies vertes", "voies vertes"), ("Bandes", "bandes cyclables"),
            ("Double-sens", "double-sens cyclables"), ("Voies bus", "voies bus partagées"), ("Mixtes", "aménagements mixtes"))])
    j.ecrire()

    j = Jeu("voitures", 2026, 2022)
    tout, tout_av = nb("voitures", 2026), nb("voitures", 2022)
    for code, types in {"REC_04": ["Électrique"], "REC_05": ["Hybride rechargeable"],
                        "REC_06": ["Diesel - thermique", "Diesel - hybride NR"]}.items():
        j.taux(code, nb("voitures", 2026, *types), tout, 100, 1, avant=(nb("voitures", 2022, *types), tout_av))
    j.taux("REC_07", tout, POPULATION, 1000, 0, avant=(tout_av, population(2022)))
    j.ecrire()


# ---------- Élections ----------

def elections() -> None:
    chemin = fichier("https://data-pipeline-open.s3.sbg.io.cloud.ovh.net/elections/general_results.parquet",
                     "elections-generaux.parquet")

    def votes(scrutin, champ):
        return table(f"SELECT code_commune, sum({champ}) FROM '{chemin}' WHERE id_election = '{scrutin}' "
                     f"AND code_commune IN ({CODES}) GROUP BY 1")

    scrutins = {"ELE_04": ("Présidentielle", 2022, 2017, "pres_t1"), "ELE_03": ("Européennes", 2024, 2019, "euro_t1"),
                "ELE_02": ("Législatives", 2024, 2022, "legi_t1"), "ELE_01": ("Municipales", 2026, 2020, "muni_t1")}
    parts = []
    for code, (nom, an, av, suffixe) in scrutins.items():
        j = Jeu(f"elections-{suffixe[:4]}", an, av)
        v = {a: {champ: votes(f"{a}_{suffixe}", champ) for champ in ("votants", "inscrits", "blancs", "nuls")} for a in (an, av)}
        j.taux(code, v[an]["votants"], v[an]["inscrits"], 100, 1, avant=(v[av]["votants"], v[av]["inscrits"]))
        parts.append((f"{nom} {an}", v[an]))
        if code == "ELE_01":  # dernier scrutin : il porte aussi le graphique comparatif
            j.taux("ELE_05", plus(v[an]["blancs"], v[an]["nuls"]), v[an]["votants"], 100, 1,
                   avant=(plus(v[av]["blancs"], v[av]["nuls"]), v[av]["votants"]))
            j.graphique("ELE_01", "Participation au premier tour par scrutin (%)", "%", 1, lambda codes: [
                (lib, 100 * somme_de(x["votants"], codes) / somme_de(x["inscrits"], codes)) for lib, x in parts])
        j.ecrire()


ETAPES = [ofgl, fiscalite, energie, dpe, georisques, dvf, lovac, enaf, delinquance, accidents, mobilites, elections]

if __name__ == "__main__":
    os.chdir(RACINE)
    choix = sys.argv[1:] or [e.__name__ for e in ETAPES]
    echecs = []
    for etape in ETAPES:
        if etape.__name__ in choix:
            print(etape.__name__)
            try:
                etape()
            except (Exception, SystemExit) as e:  # une source en panne n'empêche pas les autres
                echecs.append(etape.__name__)
                print(f"  ÉCHEC {type(e).__name__} : {str(e)[:600]}")
    if echecs:
        raise SystemExit(f"Sources en échec : {echecs}")
