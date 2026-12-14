"""Indicateurs d'équipements tirés de la Base permanente des équipements 2025 (INSEE) : services publics,
commerces, santé, enseignement, sport, culture. Complète bpe.py, qui calcule les distances et les points.

Sortie : app/otd/indicateurs/equipements.json
    python pipeline/equipements.py
"""

import duckdb

from commun import POPULATION, TOUTES, Jeu, liste_sql, somme_de
from bpe import telecharger_bpe

# code -> types d'équipement de la BPE
NOMBRES = {
    "ACC_04": ["A206", "A207", "A208"],            # bureaux de poste, relais poste, agences postales
    "ACC_05": ["A128"],                            # France services
    "ACC_06": ["A104", "A140"],                    # gendarmerie, police
    "ACC_07": ["A133"],                            # déchèteries
    "COM_09": ["B104", "B105"],                    # hypermarchés, supermarchés
    "COM_11": ["B316"],                            # stations-service
    "SAN_09": ["D108", "D113"],                    # centres de santé, maisons de santé pluridisciplinaires
    "SAN_10": ["D106"],                            # urgences
    "SAN_11": ["D401"],                            # hébergement pour personnes âgées
    "EDU_02": ["C107", "C108", "C109"],            # écoles maternelles, primaires, élémentaires
    "EDU_03": ["C201"],                            # collèges
    "EDU_04": ["C301", "C302", "C303"],            # lycées
    "EDU_05": ["C401", "C402", "C403", "C409", "C410", "C411", "C501", "C502", "C503", "C504", "C505", "C509"],
    "SPO_02": ["F121"],                            # gymnases, salles multisports
    "SPO_03": ["F101"],                            # bassins de natation
    "SPO_04": ["F103"],                            # tennis
    "SPO_05": ["F113"],                            # terrains de grands jeux
    "CUL_02": ["F307"],                            # bibliothèques
    "CUL_03": ["F303"],                            # cinémas
    "CUL_04": ["F315"],                            # arts du spectacle
    "CUL_05": ["F312"],                            # exposition et médiation culturelle
}
POUR_10000 = {
    "ACC_08": ["A203"],                            # banques
    "COM_04": ["B207"],                            # boulangeries
    "COM_05": ["B204"],                            # boucheries
    "COM_06": ["A504"],                            # restaurants
    "COM_07": ["A501"],                            # coiffeurs
    "COM_08": ["B302", "B303", "B304", "B306", "B307", "B310", "B311", "B313", "B318", "B319", "B321", "B322"],
    "COM_10": ["B324", "B325"],                    # librairies, papeteries et presse
    "SAN_01": ["D265"], "SAN_02": ["D281"], "SAN_03": ["D279"], "SAN_04": ["D277"], "SAN_05": ["D307"],
    "SAN_06": ["D278"], "SAN_07": ["D282"], "SAN_08": ["D250"],
    "EDU_01": ["D502", "D509"],                    # établissements d'accueil du jeune enfant, micro-crèches
    "SPO_01": None,                                # tous les équipements sportifs (F1xx)
    "CUL_01": ["F303", "F305", "F307", "F312", "F314", "F315"],
}
SANTE = [("Infirmiers", "D281"), ("Kinés", "D279"), ("Médecins", "D265"), ("Dentistes", "D277"),
         ("Orthophon.", "D282"), ("Sages-femmes", "D278")]


def main() -> None:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW bpe AS SELECT * FROM read_parquet('{telecharger_bpe().as_posix()}')")
    comptes = {}
    for c, t, n in con.execute(f"SELECT DEPCOM, TYPEQU, count(*) FROM bpe WHERE DEPCOM IN ({liste_sql(TOUTES)}) GROUP BY 1, 2").fetchall():
        comptes.setdefault(t, {})[c] = n
    connus = {t for t, in con.execute("SELECT DISTINCT TYPEQU FROM bpe").fetchall()}

    def nombre(types) -> dict:
        types = types or [t for t in connus if t.startswith("F1")]
        if inconnus := set(types) - connus:
            print("  types absents de la BPE :", inconnus)
        return {c: sum(comptes.get(t, {}).get(c, 0) for t in types) for c in TOUTES}

    j = Jeu("equipements", 2025)
    for code, types in NOMBRES.items():
        j.somme(code, nombre(types))
    for code, types in POUR_10000.items():
        j.taux(code, nombre(types), POPULATION, 10000, 1)
    j.graphique("SAN_01", "Professionnels de santé pour 10 000 habitants", "pour 10 000 hab", 1, lambda codes: [
        (lib, 10000 * somme_de(nombre([t]), codes) / somme_de(POPULATION, codes)) for lib, t in SANTE])
    j.graphique("EDU_01", "Établissements d’accueil et d’enseignement", "établissements", 0, lambda codes: [
        (lib, somme_de(nombre(types), codes)) for lib, types in (
            ("Crèches", POUR_10000["EDU_01"]), ("Écoles", NOMBRES["EDU_02"]), ("Collèges", NOMBRES["EDU_03"]),
            ("Lycées", NOMBRES["EDU_04"]), ("Supérieur", NOMBRES["EDU_05"]))])
    j.graphique("SPO_01", "Équipements sportifs et culturels par type", "équipements", 0, lambda codes: [
        (lib, somme_de(nombre(types), codes)) for lib, types in (
            ("Grands terrains", ["F113"]), ("Gymnases", ["F121"]), ("Tennis", ["F103"]), ("Bassins", ["F101"]),
            ("Bibliothèques", ["F307"]), ("Salles de spectacle", ["F315"]))])
    j.ecrire()


if __name__ == "__main__":
    main()
