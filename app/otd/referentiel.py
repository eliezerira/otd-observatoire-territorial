"""Référentiel de l'observatoire : territoires, axes et indicateurs.

Ce module reproduit en Python ce que la base contiendra plus tard
(ref.territoire_observe et indic.definition). Le front ne lit que ces
structures : quand PostGIS sera en place, seule la source changera.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Territoire:
    id: str
    nom: str
    type: str
    siren_epci: str
    geojson: str  # fichier de contours des communes, dans static/data


TERRITOIRES = [
    Territoire("nantes-metropole", "Nantes Métropole", "metropole", "244400404", "nantes-metropole.geojson"),
    Territoire("rennes-metropole", "Rennes Métropole", "metropole", "243500139", "rennes-metropole.geojson"),
]
TERRITOIRE_PAR_ID = {t.id: t for t in TERRITOIRES}
TERRITOIRE_DEFAUT = TERRITOIRES[0].id


@dataclass(frozen=True)
class Indicateur:
    code: str
    libelle: str
    unite: str
    mini: float  # plage plausible, utilisée par les données de démonstration
    maxi: float
    decimales: int = 1


@dataclass(frozen=True)
class Axe:
    id: int
    pilier: str
    nom: str
    question: str
    sources: str
    indicateurs: list[Indicateur] = field(default_factory=list)


PILIERS = ["Cadre de vie & services", "Foncier & habitat", "Mobilités", "Environnement & risques",
           "Administratif", "Énergies"]

AXES = [
    Axe(1, "Cadre de vie & services", "Accessibilité aux équipements",
        "Tous les habitants ont-ils un accès équitable aux services essentiels ?",
        "BPE 2025 et accès aux équipements 2025 (INSEE)", [
            Indicateur("ACC_01", "Distance moyenne au médecin généraliste le plus proche", "m", 100, 3000, 0),
            Indicateur("ACC_02", "Population à plus de 1 km d’une école élémentaire", "%", 0, 40),
            Indicateur("ACC_03", "Équipements et services pour 1 000 habitants", "nb", 5, 60),
        ]),
    Axe(6, "Cadre de vie & services", "Commerces de proximité",
        "Quels secteurs perdent leur offre commerciale ?",
        "BPE 2025 et accès aux équipements 2025 (INSEE), SIRENE", [
            Indicateur("COM_01", "Commerces alimentaires de proximité pour 1 000 habitants", "nb", 0, 5, 2),
            Indicateur("COM_02", "Solde créations – fermetures de commerces", "nb/an", -20, 30, 0),
            Indicateur("COM_03", "Distance moyenne à l’épicerie ou au supermarché le plus proche", "m", 100, 2000, 0),
        ]),
    Axe(8, "Cadre de vie & services", "Espaces verts et nature en ville",
        "Les habitants ont-ils un accès satisfaisant aux espaces verts ?",
        "OpenStreetMap, OCS GE (IGN), INSEE", [
            Indicateur("EVE_01", "Surface d’espaces verts publics par habitant", "m²/hab", 5, 80, 0),
            Indicateur("EVE_02", "Population à moins de 300 m d’un espace vert", "%", 40, 100),
            Indicateur("EVE_03", "Taux de couverture végétale", "%", 10, 70),
        ]),
    Axe(2, "Foncier & habitat", "Urbanisation et consommation foncière",
        "Quels espaces sont progressivement urbanisés ?",
        "OCS GE (IGN), Cerema", [
            Indicateur("URB_01", "Consommation d’espaces naturels, agricoles et forestiers", "ha/an", 1, 30),
            Indicateur("URB_02", "Surface artificialisée", "%", 10, 80),
            Indicateur("URB_03", "Urbanisation nouvelle à moins de 500 m d’un arrêt TC", "%", 20, 90),
        ]),
    Axe(3, "Foncier & habitat", "Logement et pression immobilière",
        "Où la tension immobilière est-elle la plus forte ?",
        "DVF (DGFiP), LOVAC (Cerema), Sitadel", [
            Indicateur("LOG_01", "Prix médian au m² des appartements", "€/m²", 2000, 5500, 0),
            Indicateur("LOG_02", "Vacance structurelle du parc privé", "%", 1, 6),
            Indicateur("LOG_03", "Logements autorisés pour 1 000 habitants", "‰", 2, 15),
        ]),
    Axe(9, "Foncier & habitat", "Zones d’activité économique",
        "Quelle capacité d’accueil reste-t-il dans les zones d’activité ?",
        "SIRENE, cadastre, OCS GE", [
            Indicateur("ZAE_01", "Surface disponible dans les ZAE", "ha", 0, 40),
            Indicateur("ZAE_02", "Établissements par hectare de ZAE", "nb/ha", 2, 30),
            Indicateur("ZAE_03", "Parcelles de ZAE sans établissement actif", "%", 0, 40),
        ]),
    Axe(4, "Mobilités", "Mobilités domicile-travail",
        "Quelles dépendances entre communes pour aller travailler ?",
        "Recensement 2023, flux domicile-travail (INSEE)", [
            Indicateur("MOB_01", "Actifs travaillant hors de leur commune", "%", 40, 90),
            Indicateur("MOB_02", "Part modale de la voiture", "%", 40, 85),
            Indicateur("MOB_03", "Actifs travaillant dans le premier pôle d’emploi hors de leur commune", "%", 20, 70),
        ]),
    # Thème ajouté le 2026-12-14
    Axe(15, "Mobilités", "Bornes de recharge électrique",
        "Le territoire est-il bien équipé pour recharger une voiture électrique ?",
        "Base nationale des IRVE (data.gouv.fr)", [
            Indicateur("REC_01", "Points de recharge pour 1 000 habitants", "nb", 0, 5, 2),
            Indicateur("REC_02", "Part des points de recharge rapide (50 kW ou plus)", "%", 0, 50),
            Indicateur("REC_03", "Lieux équipés en bornes de recharge", "nb", 0, 200, 0),
        ]),
    Axe(5, "Environnement & risques", "Îlots de chaleur urbains",
        "Quels quartiers sont les plus exposés et vulnérables à la chaleur ?",
        "Landsat 8/9, Sentinel-2, INSEE", [
            Indicateur("ICU_01", "Température de surface estivale moyenne", "°C", 26, 38),
            Indicateur("ICU_02", "Indice de végétation moyen (NDVI)", "indice", 0.1, 0.7, 2),
            Indicateur("ICU_03", "75 ans et plus en zone de chaleur forte", "%", 0, 25),
        ]),
    Axe(7, "Environnement & risques", "Risques naturels",
        "Quels enjeux sont exposés aux risques naturels ?",
        "Géorisques, BD TOPO (IGN), INSEE", [
            Indicateur("RIS_01", "Population résidant en zone inondable", "%", 0, 30),
            Indicateur("RIS_02", "Établissements sensibles en zone de risque", "nb", 0, 12, 0),
            Indicateur("RIS_03", "Indice multicritère de vulnérabilité", "score", 10, 90, 0),
        ]),
    # Piliers ajoutés le 2026-12-08 (hors des 9 axes du cadrage initial)
    Axe(10, "Administratif", "Découpage et institutions",
        "Comment le territoire est-il organisé et comment sa population évolue-t-elle ?",
        "Admin Express (IGN), BANATIC, INSEE (recensement)", [
            Indicateur("ADM_01", "Densité de population", "hab/km²", 100, 4500, 0),
            Indicateur("ADM_02", "Taux de variation annuel de la population", "%/an", -0.5, 2.5, 2),
            Indicateur("ADM_03", "Part des moins de 25 ans", "%", 20, 40),
        ]),
    Axe(11, "Administratif", "Fiscalité et finances locales",
        "Quelles marges de manœuvre financières pour les communes ?",
        "DGFiP (comptes des collectivités), OFGL", [
            Indicateur("FIN_01", "Encours de la dette par habitant", "€/hab", 200, 2000, 0),
            Indicateur("FIN_02", "Dépenses d’équipement par habitant", "€/hab", 100, 900, 0),
            Indicateur("FIN_03", "Taux communal de taxe foncière sur le bâti", "%", 30, 55),
        ]),
    Axe(12, "Énergies", "Consommation d’énergie",
        "Quels territoires et quels secteurs consomment le plus d’énergie ?",
        "SDES (données locales de consommation), Enedis, GRDF", [
            Indicateur("ENE_01", "Consommation d’énergie finale par habitant", "MWh/hab", 10, 40),
            Indicateur("ENE_02", "Part du résidentiel dans la consommation", "%", 20, 50),
            Indicateur("ENE_03", "Consommation électrique résidentielle par logement", "MWh/log", 3, 8),
        ]),
    Axe(13, "Énergies", "Production d’énergies renouvelables",
        "Quelle part de l’énergie consommée est produite localement par des sources renouvelables ?",
        "ODRÉ (registre national des installations), SDES", [
            Indicateur("ENR_01", "Puissance photovoltaïque installée", "kWc/1 000 hab", 20, 400, 0),
            Indicateur("ENR_02", "Taux de couverture de la consommation par les EnR", "%", 2, 40),
            Indicateur("ENR_03", "Installations de production renouvelable", "nb", 10, 900, 0),
        ]),
    Axe(14, "Énergies", "Précarité énergétique",
        "Quels ménages sont les plus exposés au coût de l’énergie ?",
        "ONPE (Géodip), ADEME (DPE), INSEE Filosofi", [
            Indicateur("PRE_01", "Ménages en précarité énergétique (logement)", "%", 5, 25),
            Indicateur("PRE_02", "Logements classés F ou G au DPE", "%", 5, 30),
            Indicateur("PRE_03", "Résidences principales chauffées au fioul", "%", 0, 15),
        ]),
]
AXE_PAR_ID = {a.id: a for a in AXES}
AXES_DEFAUT = [3, 1]
INDICATEUR_PAR_CODE = {i.code: i for a in AXES for i in a.indicateurs}

MILLESIMES = list(range(2016, 2026))
MILLESIME_COURANT = MILLESIMES[-1]
