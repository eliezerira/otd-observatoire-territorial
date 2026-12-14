"""Référentiel de l'observatoire : territoires, axes et indicateurs.

Ce module reproduit en Python ce que la base contiendra plus tard
(ref.territoire_observe et indic.definition). Le front ne lit que ces
structures : quand PostGIS sera en place, seule la source changera.
"""

from dataclasses import dataclass, field, replace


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
    decimales: int = 1
    plage: tuple[float, float] = (0, 0)  # valeurs plausibles, pour les seuls indicateurs encore fictifs
    pivot: float = 0  # valeur de part et d'autre de laquelle la carte change de teinte
    modalites: tuple[str, ...] = ()  # libellés des valeurs 1, 2, 3… d'un indicateur en catégories

    @property
    def quantite(self) -> bool:
        """Vrai pour un nombre qui s'additionne d'une commune à l'autre : cartographié en cercles."""
        if self.unite in ("nb", "km"):
            return " pour 1" not in self.libelle and self.code not in NON_ADDITIFS
        return self.unite in UNITES_QUANTITE

    @property
    def unite_legende(self) -> str:
        """Unité en toutes lettres, en tête de la légende."""
        return UNITES_LEGENDE.get(self.unite, self.unite)


UNITES_QUANTITE = {"étab.", "emplois", "créations", "créations/an", "habitants", "ha", "ha/an", "km²", "MW", "DPE"}
UNITES_LEGENDE = {
    "%": "En %", "‰": "Pour 1 000 (‰)", "nb": "Nombre", "étab.": "Nombre d’établissements", "emplois": "Nombre d’emplois",
    "m": "En mètres", "km": "En kilomètres", "pers.": "Personnes par ménage", "créations": "Nombre de créations",
    "créations/an": "Créations par an", "habitants": "Nombre d’habitants", "hab/km²": "Habitants par km²",
    "ha": "En hectares", "ha/an": "Hectares par an", "km²": "En km²", "%/an": "En % par an", "€": "En euros",
    "€/m²": "En euros par m²", "€/hab": "En euros par habitant", "% des familles": "En % des familles",
    "% des salariés": "En % des salariés", "% des actifs occupés": "En % des actifs occupés",
    "% des non scolarisés": "En % des 15 ans et plus non scolarisés", "% des votants": "En % des votants",
    "pour 100": "Pour 100", "arrêtés": "Nombre d’arrêtés", "sur 3": "Catégorie", "par km²": "Composteurs par km²",
    "MWh/hab": "En MWh par habitant", "MWh/site": "En MWh par point de livraison", "kWc": "En kWc",
    "MW": "En mégawatts", "DPE": "Nombre de diagnostics",
}
NON_ADDITIFS = {"RIS_05"}  # une même famille de risques concerne plusieurs communes


@dataclass(frozen=True)
class Axe:
    id: int
    pilier: str
    nom: str
    question: str
    sources: str
    indicateurs: list[Indicateur] = field(default_factory=list)
    note: str = ""  # précaution de lecture affichée sous les cartes
    cartes: tuple[str, ...] = ()  # indicateurs cartographiés à l'ouverture, la carte principale en premier


PILIERS = ["Population & économie", "Cadre de vie & services", "Foncier & habitat", "Mobilités",
           "Environnement & risques", "Administratif", "Énergies"]

# Les indicateurs qui ont une plage sont encore fictifs : ils sont masqués (voir AFFICHER_FICTIFS).
I = Indicateur

AXES = [
    Axe(17, "Population & économie", "Population et ménages",
        "Qui habite le territoire et comment les ménages évoluent-ils ?",
        "Recensement 2023 et état civil 2023-2025 (INSEE)", [
            I("POP_01", "Part des 65 ans et plus", "%"),
            I("POP_02", "Part des 80 ans et plus", "%"),
            I("POP_03", "Part des moins de 15 ans", "%"),
            I("POP_04", "Indice de vieillissement (65 ans et plus pour 100 jeunes de moins de 20 ans)", "pour 100", 0),
            I("POP_05", "Taille moyenne des ménages", "pers.", 2),
            I("POP_06", "Ménages d’une seule personne", "%"),
            I("POP_07", "Familles monoparentales", "% des familles"),
            I("POP_08", "Couples avec enfants", "% des familles"),
            I("POP_09", "Habitants arrivés d’une autre commune depuis un an", "%"),
            I("POP_10", "Naissances pour 1 000 habitants", "‰"),
            I("POP_11", "Décès pour 1 000 habitants", "‰"),
            I("POP_12", "Solde naturel (naissances moins décès) pour 1 000 habitants", "‰"),
        ], cartes=("POP_01", "POP_12", "POP_06")),
    Axe(18, "Population & économie", "Revenus, emploi et formation",
        "Le niveau de vie et l’accès à l’emploi sont-ils homogènes sur le territoire ?",
        "Filosofi 2023 et recensement 2023 (INSEE)", [
            I("REV_01", "Niveau de vie médian annuel", "€", 0),
            I("REV_02", "Taux de pauvreté (seuil à 60 % du niveau de vie médian)", "%"),
            I("EMP_01", "Taux de chômage des 15-64 ans, au sens du recensement", "%"),
            I("EMP_02", "Taux de chômage des 15-24 ans, au sens du recensement", "%"),
            I("EMP_03", "Taux d’activité des 15-64 ans", "%"),
            I("EMP_04", "Taux d’emploi des 15-64 ans", "%"),
            I("EMP_05", "Emplois sur place pour 100 actifs occupés résidents", "pour 100", 0, pivot=100),
            I("EMP_06", "Emplois situés sur le territoire", "emplois", 0),
            I("EMP_07", "Salariés en emploi stable (CDI, fonction publique)", "% des salariés"),
            I("EMP_08", "Travailleurs indépendants", "% des actifs occupés"),
            I("EMP_09", "Diplômés de l’enseignement supérieur", "% des non scolarisés"),
            I("EMP_10", "Sans diplôme ou brevet des collèges", "% des non scolarisés"),
            I("EMP_11", "Retraités parmi les 15 ans et plus", "%"),
        ], cartes=("REV_01", "EMP_01", "EMP_05"),
        note="Le chômage au sens du recensement est déclaré par les habitants : il est plus élevé que le taux "
                "officiel du Bureau international du travail."),
    Axe(19, "Population & économie", "Entreprises et tourisme",
        "Quels secteurs font vivre l’économie locale ?",
        "SIDE (établissements 2024, créations 2025) et capacité touristique 2026 (INSEE)", [
            I("ECO_01", "Établissements actifs", "étab.", 0),
            I("ECO_02", "Établissements pour 1 000 habitants", "nb", 0),
            I("ECO_09", "Établissements créés dans l’année", "créations", 0),
            I("ECO_10", "Créations d’établissements pour 1 000 habitants", "nb"),
            I("ECO_03", "Part du commerce, des transports, de l’hébergement et de la restauration", "%"),
            I("ECO_04", "Part des services aux entreprises (conseil, technique, soutien)", "%"),
            I("ECO_05", "Part de l’information et de la communication", "%"),
            I("ECO_06", "Part du public, de l’enseignement, de la santé et de l’action sociale", "%"),
            I("ECO_07", "Part de la construction", "%"),
            I("ECO_08", "Part de l’industrie", "%"),
            I("TOU_01", "Hôtels", "nb", 0),
            I("TOU_02", "Chambres d’hôtel pour 1 000 habitants", "nb"),
            I("TOU_03", "Emplacements de camping", "nb", 0),
            I("TOU_04", "Résidences de tourisme, villages vacances et auberges de jeunesse", "nb", 0),
        ], cartes=("ECO_01", "ECO_10", "ECO_08")),
    Axe(1, "Cadre de vie & services", "Accessibilité aux équipements",
        "Tous les habitants ont-ils un accès équitable aux services essentiels ?",
        "BPE 2025 et accès aux équipements 2025 (INSEE)", [
            I("ACC_01", "Distance moyenne au médecin généraliste le plus proche", "m", 0),
            I("ACC_02", "Population à plus de 1 km d’une école élémentaire", "%"),
            I("ACC_03", "Équipements et services pour 1 000 habitants", "nb"),
            I("ACC_04", "Bureaux de poste, relais et agences postales", "nb", 0),
            I("ACC_05", "Espaces France services", "nb", 0),
            I("ACC_06", "Commissariats et gendarmeries", "nb", 0),
            I("ACC_07", "Déchèteries", "nb", 0),
            I("ACC_08", "Agences bancaires pour 10 000 habitants", "nb"),
        ], cartes=("ACC_01", "ACC_02", "ACC_03")),
    Axe(20, "Cadre de vie & services", "Santé",
        "L’offre de soins de proximité est-elle suffisante ?",
        "BPE 2025 (INSEE)", [
            I("SAN_01", "Médecins généralistes pour 10 000 habitants", "nb"),
            I("SAN_02", "Infirmiers pour 10 000 habitants", "nb"),
            I("SAN_03", "Masseurs-kinésithérapeutes pour 10 000 habitants", "nb"),
            I("SAN_04", "Chirurgiens-dentistes pour 10 000 habitants", "nb"),
            I("SAN_05", "Pharmacies pour 10 000 habitants", "nb"),
            I("SAN_06", "Sages-femmes pour 10 000 habitants", "nb"),
            I("SAN_07", "Orthophonistes pour 10 000 habitants", "nb"),
            I("SAN_08", "Psychologues pour 10 000 habitants", "nb"),
            I("SAN_09", "Centres de santé et maisons de santé", "nb", 0),
            I("SAN_10", "Services d’urgences", "nb", 0),
            I("SAN_11", "Établissements d’hébergement pour personnes âgées", "nb", 0),
        ], cartes=("SAN_01", "SAN_04", "SAN_11")),
    Axe(21, "Cadre de vie & services", "Petite enfance et enseignement",
        "Où les enfants et les jeunes sont-ils accueillis ?",
        "BPE 2025 (INSEE)", [
            I("EDU_01", "Crèches et micro-crèches pour 10 000 habitants", "nb"),
            I("EDU_02", "Écoles maternelles et élémentaires", "nb", 0),
            I("EDU_03", "Collèges", "nb", 0),
            I("EDU_04", "Lycées", "nb", 0),
            I("EDU_05", "Lieux d’enseignement supérieur", "nb", 0),
        ], cartes=("EDU_01", "EDU_02", "EDU_03")),
    Axe(22, "Cadre de vie & services", "Sport et culture",
        "L’offre sportive et culturelle couvre-t-elle toutes les communes ?",
        "BPE 2025 (INSEE)", [
            I("SPO_01", "Équipements sportifs pour 10 000 habitants", "nb"),
            I("SPO_02", "Gymnases et salles multisports", "nb", 0),
            I("SPO_03", "Bassins de natation", "nb", 0),
            I("SPO_04", "Tennis", "nb", 0),
            I("SPO_05", "Terrains de grands jeux (football, rugby…)", "nb", 0),
            I("CUL_01", "Lieux culturels pour 10 000 habitants", "nb"),
            I("CUL_02", "Bibliothèques", "nb", 0),
            I("CUL_03", "Cinémas", "nb", 0),
            I("CUL_04", "Lieux de spectacle", "nb", 0),
            I("CUL_05", "Lieux d’exposition et de médiation culturelle", "nb", 0),
        ], cartes=("SPO_01", "CUL_01", "SPO_02")),
    Axe(6, "Cadre de vie & services", "Commerces de proximité",
        "Quels secteurs perdent leur offre commerciale ?",
        "BPE 2025, accès aux équipements 2025 et SIDE 2025 (INSEE)", [
            I("COM_01", "Commerces alimentaires de proximité pour 1 000 habitants", "nb", 2),
            I("COM_03", "Distance moyenne à l’épicerie ou au supermarché le plus proche", "m", 0),
            I("COM_04", "Boulangeries pour 10 000 habitants", "nb"),
            I("COM_05", "Boucheries pour 10 000 habitants", "nb"),
            I("COM_06", "Restaurants pour 10 000 habitants", "nb"),
            I("COM_07", "Salons de coiffure pour 10 000 habitants", "nb"),
            I("COM_08", "Magasins d’équipement (habillement, maison, loisirs) pour 10 000 habitants", "nb"),
            I("COM_10", "Librairies, papeteries et presse pour 10 000 habitants", "nb"),
            I("COM_09", "Hypermarchés et supermarchés", "nb", 0),
            I("COM_11", "Stations-service", "nb", 0),
            I("COM_02", "Créations dans le commerce, les transports, l’hébergement et la restauration", "créations/an", 0),
        ], cartes=("COM_01", "COM_03", "COM_06")),
    Axe(25, "Cadre de vie & services", "Sécurité",
        "Quels faits de délinquance sont enregistrés dans les communes ?",
        "Bases communales de la délinquance enregistrée 2025 (SSMSI, ministère de l’Intérieur)", [
            I("SEC_01", "Cambriolages pour 1 000 logements", "‰"),
            I("SEC_02", "Vols sans violence contre des personnes pour 1 000 habitants", "‰"),
            I("SEC_03", "Vols de véhicule pour 1 000 habitants", "‰"),
            I("SEC_04", "Vols dans les véhicules pour 1 000 habitants", "‰"),
            I("SEC_05", "Destructions et dégradations pour 1 000 habitants", "‰"),
            I("SEC_10", "Escroqueries et fraudes aux moyens de paiement pour 1 000 habitants", "‰"),
            I("SEC_06", "Violences physiques hors cadre familial pour 1 000 habitants", "‰"),
            I("SEC_07", "Violences physiques intrafamiliales pour 1 000 habitants", "‰"),
            I("SEC_08", "Violences sexuelles pour 1 000 habitants", "‰"),
            I("SEC_09", "Usage de stupéfiants pour 1 000 habitants", "‰"),
        ], cartes=("SEC_01", "SEC_05", "SEC_10"),
        note="Faits enregistrés par la police et la gendarmerie, à la commune où ils ont été commis : ils dépendent "
                "aussi des dépôts de plainte et de l’activité des services. Les communes où les faits sont trop peu "
                "nombreux ne sont pas diffusées (hachures)."),
    Axe(8, "Cadre de vie & services", "Espaces verts et nature en ville",
        "Les habitants ont-ils un accès satisfaisant aux espaces verts ?",
        "OpenStreetMap, OCS GE (IGN), INSEE", [
            I("EVE_01", "Surface d’espaces verts publics par habitant", "m²/hab", 0, (5, 80)),
            I("EVE_02", "Population à moins de 300 m d’un espace vert", "%", 1, (40, 100)),
            I("EVE_03", "Taux de couverture végétale", "%", 1, (10, 70)),
        ], cartes=("EVE_01", "EVE_02", "EVE_03")),
    Axe(2, "Foncier & habitat", "Urbanisation et consommation foncière",
        "Quels espaces sont progressivement urbanisés ?",
        "Consommation d’espaces 2011-2024, fichiers fonciers (Cerema)", [
            I("URB_01", "Consommation d’espaces naturels, agricoles et forestiers", "ha/an"),
            I("URB_04", "Part du territoire consommée en cinq ans", "%", 2),
            I("URB_05", "Espaces consommés depuis 2011", "ha", 0),
            I("URB_06", "Part de la consommation destinée à l’habitat", "%", 0),
            I("URB_07", "Part de la consommation destinée à l’activité économique", "%", 0),
            I("URB_02", "Surface artificialisée", "%", 1, (10, 80)),
            I("URB_03", "Urbanisation nouvelle à moins de 500 m d’un arrêt TC", "%", 1, (20, 90)),
        ], cartes=("URB_04", "URB_05", "URB_06")),
    Axe(3, "Foncier & habitat", "Logement et pression immobilière",
        "Où la tension immobilière est-elle la plus forte ?",
        "DVF 2025 (DGFiP), LOVAC (Cerema), recensement 2023 (INSEE)", [
            I("LOG_01", "Prix médian au m² des appartements", "€/m²", 0),
            I("LOG_04", "Prix médian au m² des maisons", "€/m²", 0),
            I("LOG_05", "Prix médian d’une maison", "€", 0),
            I("LOG_06", "Ventes de logements pour 1 000 habitants", "‰"),
            I("LOG_02", "Logements privés vacants depuis plus de deux ans", "%"),
            I("LOG_13", "Logements vacants au recensement", "%"),
            I("LOG_12", "Résidences secondaires et logements occasionnels", "%"),
            I("LOG_08", "Ménages propriétaires de leur logement", "%"),
            I("LOG_10", "Ménages locataires du parc privé", "%"),
            I("LOG_09", "Ménages locataires du parc social", "%"),
            I("LOG_11", "Part des appartements", "%"),
            I("LOG_15", "Résidences principales d’une seule pièce", "%"),
            I("LOG_16", "Résidences principales de cinq pièces ou plus", "%"),
            I("LOG_17", "Résidences principales suroccupées (hors studios d’une personne)", "%"),
            I("LOG_14", "Ménages installés depuis moins de deux ans", "%"),
            I("LOG_03", "Logements autorisés pour 1 000 habitants", "‰", 1, (2, 15)),
        ], cartes=("LOG_04", "LOG_01", "LOG_09"),
        note="Prix calculés sur les ventes portant sur un seul logement, sans les programmes neufs vendus sur plan. "
                "Les communes avec moins de dix ventes sont hachurées."),
    Axe(9, "Foncier & habitat", "Zones d’activité économique",
        "Quelle capacité d’accueil reste-t-il dans les zones d’activité ?",
        "SIRENE, cadastre, OCS GE", [
            I("ZAE_01", "Surface disponible dans les ZAE", "ha", 1, (0, 40)),
            I("ZAE_02", "Établissements par hectare de ZAE", "nb/ha", 1, (2, 30)),
            I("ZAE_03", "Parcelles de ZAE sans établissement actif", "%", 1, (0, 40)),
        ], cartes=("ZAE_01", "ZAE_02", "ZAE_03")),
    Axe(4, "Mobilités", "Mobilités domicile-travail",
        "Quelles dépendances entre communes pour aller travailler ?",
        "Recensement 2023 et flux domicile-travail 2023 (INSEE)", [
            I("MOB_01", "Actifs travaillant hors de leur commune", "%"),
            I("MOB_03", "Actifs travaillant dans le premier pôle d’emploi hors de leur commune", "%"),
            I("MOB_02", "Actifs allant travailler en voiture", "%"),
            I("MOB_04", "Actifs allant travailler en transport en commun", "%"),
            I("MOB_05", "Actifs allant travailler à vélo", "%"),
            I("MOB_06", "Actifs allant travailler à pied", "%"),
            I("MOB_07", "Actifs allant travailler en deux-roues motorisé", "%"),
            I("MOB_08", "Actifs sans déplacement pour travailler", "%"),
            I("MOB_09", "Ménages sans voiture", "%"),
            I("MOB_10", "Ménages avec deux voitures ou plus", "%"),
        ], cartes=("MOB_01", "MOB_02", "MOB_05")),
    Axe(23, "Mobilités", "Vélo, transports en commun et covoiturage",
        "Quelles alternatives à la voiture individuelle ?",
        "Aménagements et stationnements cyclables, arrêts et lieux de covoiturage 2026 (data.gouv.fr, ODbL)", [
            I("VEL_01", "Aménagements cyclables pour 1 000 habitants", "km", 2),
            I("VEL_02", "Longueur des aménagements cyclables", "km", 0),
            I("VEL_03", "Part des pistes cyclables et voies vertes dans les aménagements", "%", 0),
            I("VEL_04", "Places de stationnement vélo pour 1 000 habitants", "nb"),
            I("VEL_05", "Arrêts de transport en commun pour 1 000 habitants", "nb", 2),
            I("VEL_06", "Lieux de covoiturage", "nb", 0),
        ], cartes=("VEL_01", "VEL_05", "VEL_02"),
        note="Données cyclables issues des contributions d’OpenStreetMap et des collectivités : un chiffre bas peut "
                "venir d’un recensement incomplet."),
    # Thème ajouté le 2026-12-14
    Axe(15, "Mobilités", "Voitures et recharge électrique",
        "Le territoire est-il bien équipé pour rouler en voiture électrique ?",
        "Base nationale des IRVE et parc de véhicules au 1er janvier 2026 (data.gouv.fr)", [
            I("REC_01", "Points de recharge pour 1 000 habitants", "nb", 2),
            I("REC_02", "Part des points de recharge rapide (50 kW ou plus)", "%"),
            I("REC_03", "Lieux équipés en bornes de recharge", "nb", 0),
            I("REC_04", "Voitures électriques dans le parc", "%"),
            I("REC_05", "Voitures hybrides rechargeables dans le parc", "%"),
            I("REC_06", "Voitures diesel dans le parc", "%"),
            I("REC_07", "Voitures en circulation pour 1 000 habitants", "nb", 0),
        ], cartes=("REC_01", "REC_04", "REC_07")),
    Axe(24, "Mobilités", "Sécurité routière",
        "Où les accidents de la route sont-ils les plus fréquents ?",
        "Accidents corporels de la circulation 2023-2025 (ONISR)", [
            I("ROU_01", "Accidents corporels par an pour 10 000 habitants", "nb"),
            I("ROU_02", "Accidents corporels", "nb", 0),
            I("ROU_03", "Blessés hospitalisés", "nb", 0),
            I("ROU_04", "Personnes tuées", "nb", 0),
            I("ROU_05", "Piétons blessés ou tués", "nb", 0),
        ], cartes=("ROU_01", "ROU_02", "ROU_05"),
        note="Accidents rapportés au lieu où ils se produisent : une petite commune traversée par un axe à fort trafic "
                "peut avoir un taux élevé."),
    Axe(5, "Environnement & risques", "Îlots de chaleur urbains",
        "Quels quartiers sont les plus exposés et vulnérables à la chaleur ?",
        "Landsat 8/9, Sentinel-2, INSEE", [
            I("ICU_01", "Température de surface estivale moyenne", "°C", 1, (26, 38)),
            I("ICU_02", "Indice de végétation moyen (NDVI)", "indice", 2, (0.1, 0.7)),
            I("ICU_03", "75 ans et plus en zone de chaleur forte", "%", 1, (0, 25)),
        ], cartes=("ICU_01", "ICU_02", "ICU_03")),
    Axe(7, "Environnement & risques", "Risques naturels et industriels",
        "Quels enjeux sont exposés aux risques ?",
        "Géorisques (ministère de la Transition écologique, BRGM)", [
            I("RIS_04", "Arrêtés de catastrophe naturelle par commune", "arrêtés"),
            I("RIS_05", "Familles de risques recensées par commune", "nb"),
            I("RIS_06", "Installations classées (autorisation ou enregistrement)", "nb", 0),
            I("RIS_07", "Sites Seveso", "nb", 0),
            I("RIS_08", "Potentiel radon de la commune (de 1 faible à 3 élevé)", "sur 3", 0,
              modalites=("1, faible", "2, faible avec facteurs aggravants", "3, significatif")),
            I("RIS_09", "Cavités souterraines recensées", "nb", 0),
            I("RIS_10", "Mouvements de terrain recensés", "nb", 0),
            I("RIS_01", "Population résidant en zone inondable", "%", 1, (0, 30)),
            I("RIS_02", "Établissements sensibles en zone de risque", "nb", 0, (0, 12)),
            I("RIS_03", "Indice multicritère de vulnérabilité", "score", 0, (10, 90)),
        ], cartes=("RIS_04", "RIS_06", "RIS_08")),
    # Thème ajouté le 2026-12-14, premier alimenté en direct par API
    Axe(16, "Environnement & risques", "Compostage partagé",
        "Où les habitants peuvent-ils composter près de chez eux ?",
        "Compostri et Nantes Métropole, Rennes Métropole (API open data, licence ODbL)", [
            I("COP_01", "Composteurs partagés pour 10 000 habitants", "nb"),
            I("COP_02", "Composteurs partagés recensés", "nb", 0),
            I("COP_03", "Composteurs partagés au km²", "par km²", 2),
        ], cartes=("COP_01", "COP_02", "COP_03"),
        note="Les deux métropoles ne recensent pas la même chose : Nantes compte les composteurs de quartier, "
                "de résidence, d’école et de jardin, Rennes seulement ceux d’immeuble ou de lotissement, réservés "
                "à leurs habitants. Les chiffres ne sont donc pas comparables entre les deux."),
    # Piliers ajoutés le 2026-12-08 (hors des 9 axes du cadrage initial)
    Axe(10, "Administratif", "Découpage et institutions",
        "Comment le territoire est-il organisé et comment sa population évolue-t-elle ?",
        "Populations légales et recensement 2023 (INSEE), Admin Express (IGN)", [
            I("ADM_04", "Population municipale", "habitants", 0),
            I("ADM_01", "Densité de population", "hab/km²", 0),
            I("ADM_02", "Taux de variation annuel de la population", "%/an", 2),
            I("ADM_03", "Part des moins de 25 ans", "%"),
            I("ADM_05", "Superficie", "km²"),
        ], cartes=("ADM_04", "ADM_01", "ADM_02")),
    Axe(11, "Administratif", "Fiscalité et finances locales",
        "Quelles marges de manœuvre financières pour les communes ?",
        "Comptes des communes 2025 (OFGL, DGFiP) et fiscalité locale 2025 (DGFiP)", [
            I("FIN_01", "Encours de la dette par habitant", "€/hab", 0),
            I("FIN_02", "Dépenses d’équipement par habitant", "€/hab", 0),
            I("FIN_04", "Recettes de fonctionnement par habitant", "€/hab", 0),
            I("FIN_05", "Dépenses de fonctionnement par habitant", "€/hab", 0),
            I("FIN_06", "Frais de personnel par habitant", "€/hab", 0),
            I("FIN_10", "Part du personnel dans les dépenses de fonctionnement", "%"),
            I("FIN_07", "Épargne brute par habitant", "€/hab", 0),
            I("FIN_11", "Taux d’épargne brute", "%"),
            I("FIN_08", "Impôts locaux par habitant", "€/hab", 0),
            I("FIN_09", "Dotation globale de fonctionnement par habitant", "€/hab", 0),
            I("FIN_03", "Taux communal de taxe foncière sur le bâti", "%", 2),
            I("FIN_12", "Taux global de taxe foncière sur le bâti", "%", 2),
            I("FIN_13", "Taux de la taxe d’enlèvement des ordures ménagères", "%", 2),
            I("FIN_14", "Taux communal de taxe d’habitation (résidences secondaires)", "%", 2),
        ], cartes=("FIN_01", "FIN_02", "FIN_11"),
        note="Budgets des seules communes : les dépenses et la dette de la métropole, qui gère par exemple la voirie "
                "et les transports, ne sont pas comptées."),
    Axe(26, "Administratif", "Participation électorale",
        "Les habitants votent-ils autant d’une commune à l’autre ?",
        "Résultats des élections (ministère de l’Intérieur)", [
            I("ELE_01", "Participation aux municipales 2026, premier tour", "%"),
            I("ELE_02", "Participation aux législatives 2024, premier tour", "%"),
            I("ELE_03", "Participation aux européennes 2024", "%"),
            I("ELE_04", "Participation à la présidentielle 2022, premier tour", "%"),
            I("ELE_05", "Votes blancs et nuls aux municipales 2026, premier tour", "% des votants"),
        ], cartes=("ELE_01", "ELE_02", "ELE_03")),
    Axe(12, "Énergies", "Consommation d’énergie",
        "Quels territoires et quels secteurs consomment le plus d’énergie ?",
        "Consommations annuelles d’électricité et de gaz par commune 2025 (Agence ORE)", [
            I("ENE_01", "Consommation d’électricité et de gaz par habitant", "MWh/hab"),
            I("ENE_04", "Consommation d’électricité par habitant", "MWh/hab"),
            I("ENE_05", "Consommation de gaz par habitant", "MWh/hab"),
            I("ENE_02", "Part du résidentiel dans la consommation", "%"),
            I("ENE_06", "Part du tertiaire dans la consommation", "%"),
            I("ENE_07", "Part de l’industrie dans la consommation", "%"),
            I("ENE_03", "Consommation électrique résidentielle par point de livraison", "MWh/site"),
        ], cartes=("ENE_01", "ENE_02", "ENE_03"),
        note="Énergie livrée par les réseaux d’électricité et de gaz : les carburants, le fioul, le bois et les "
                "réseaux de chaleur ne sont pas comptés."),
    Axe(13, "Énergies", "Production d’énergies renouvelables",
        "Quelle part de l’électricité consommée est produite localement par des sources renouvelables ?",
        "Registre national des installations de production 2026 (ODRÉ), Agence ORE", [
            I("ENR_01", "Puissance photovoltaïque installée pour 1 000 habitants", "kWc", 0),
            I("ENR_04", "Installations photovoltaïques pour 1 000 habitants", "nb"),
            I("ENR_02", "Électricité renouvelable injectée, rapportée à l’électricité consommée", "%"),
            I("ENR_03", "Installations de production renouvelable", "nb", 0),
            I("ENR_05", "Puissance électrique renouvelable installée", "MW"),
        ], cartes=("ENR_01", "ENR_02", "ENR_05")),
    Axe(14, "Énergies", "Précarité énergétique et performance des logements",
        "Quels ménages sont les plus exposés au coût de l’énergie ?",
        "DPE des logements existants (ADEME), recensement 2023 (INSEE)", [
            I("PRE_02", "Logements diagnostiqués classés F ou G au DPE", "%"),
            I("PRE_06", "Logements diagnostiqués classés A ou B au DPE", "%"),
            I("PRE_07", "Logements diagnostiqués classés F ou G pour les émissions de gaz à effet de serre", "%"),
            I("PRE_08", "Diagnostics réalisés depuis juillet 2021", "DPE", 0),
            I("PRE_03", "Résidences principales chauffées au fioul", "%"),
            I("PRE_04", "Résidences principales chauffées à l’électricité", "%"),
            I("PRE_05", "Résidences principales chauffées au gaz de ville ou par réseau de chaleur", "%"),
            I("PRE_01", "Ménages en précarité énergétique (logement)", "%", 1, (5, 25)),
        ], cartes=("PRE_02", "PRE_06", "PRE_03"),
        note="Le DPE n’est fait qu’à la vente, à la location ou volontairement : les logements diagnostiqués ne "
                "représentent pas tout le parc."),
]
# Indicateurs sans source collectée : gardés ci-dessus comme feuille de route, mais absents du site.
# Dès qu'une source est branchée, retirer la plage de l'indicateur suffit à l'afficher.
AFFICHER_FICTIFS = False
if not AFFICHER_FICTIFS:
    AXES = [replace(a, indicateurs=[i for i in a.indicateurs if i.plage == (0, 0)]) for a in AXES]
    AXES = [a for a in AXES if a.indicateurs]  # un thème entièrement fictif disparaît du menu

AXE_PAR_ID = {a.id: a for a in AXES}
AXES_DEFAUT = [3, 1]
NB_CARTES_MIN = 3  # cartes affichées d'office dans chaque thème
INDICATEUR_PAR_CODE = {i.code: i for a in AXES for i in a.indicateurs}

MILLESIMES = list(range(2016, 2026))
MILLESIME_COURANT = MILLESIMES[-1]
