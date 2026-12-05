"""Published arrivals and readiness orders in the Grand Campaign."""
from dataclasses import dataclass, replace

from PySide6.QtWidgets import QInputDialog, QMessageBox

from counters.counter_faces import face_pixmap, identified_face, validate_assignment
from game.action_history import append_event, arrival_counter, counter_changes
from game.air_transfer import AirMission
from game.arrival_supply import ARRIVAL_WINDOWS
from game.arrival_supply_dialog import review_arrival
from game.naval_task_groups import NavalTaskGroups
from game.soviet_naval_maintenance import SovietNavalMaintenance
from maps.mapping_fields import details_component_verified, verified_arrival_land
from game.soviet_recovery import MOSCOW_CORE, MOSCOW_HEXES
from maps.mapping_fields import terrain_component_verified
from rules.artillery_effects import ground_face_type
from rules.foundations import to_fraction
from rules.grand_campaign_arrivals import (
    ARCHANGELSK, LENINGRAD_COMMISSIONS, LENINGRAD_PORT, LENIN_BATTALION, LENIN_DESTINATION, LENIN_LINK, LENIN_REFERENCE, LENIN_SITE,
    JULY_II_CAVALRY_DISBAND, JULY_II_DISBAND_REFERENCE, JULY_II_MECH_REFERENCE, JULY_II_MECH_SOURCES,
    JULY_II_MECH_TARGETS, OB_NAVAL_READINESS, POLYARNY_LABEL,
    NOVEMBER_I_ENGINEER_REFERENCE, NOVEMBER_I_ENGINEERS, NOVEMBER_I_POLICE, NOVEMBER_I_WITHDRAWALS,
    REVERSIBLE_ENGINEERS, SOVIET_JANUARY_I, SOVIET_NOVEMBER_I, SOVIET_NOVEMBER_II, november_withdrawal_source,
    READINESS_ORDERS, SEPARATE_PARA_RIFLE_BRIGADES, SEVASTOPOL, SOVIET_AUGUST_I, SOVIET_JUNE_II,
    SOVIET_JULY_I, SOVIET_JULY_II, URITSKIY_ORDER, ReadinessOrder,
    apply_naval_readiness_order, uritskiy_transfer_status,
)
from rules.national_operations import LENINGRAD_CORE
from rules.movement import ground_unit_is_support
from rules.replacements import (NATIONAL_SRP_POOL, OB_CAVALRY_DISBAND, OB_ENGINEER_CONVERSION, OB_MECH_CONVERSION,
                                OB_NOVEMBER_WITHDRAWAL, chart_cost, retired_ob_types)
from rules.resources import ownership_changes
from rules.sides import nationality_key
from rules.soviet_fuel import BAKU
from rules.soviet_northern_supply import KRONSHTADT
from rules.soviet_politics import ROSTOV_CORE, STALINGRAD_CORE
from rules.soviet_special_units import DOVATOR_COUNTER_ID, verified_soviet_ground
from rules.turn_sequence import current_substep, phasing_side, turn_label, unit_stacking_points


@dataclass(frozen=True)
class GrandCampaignArrival:
    name: str
    type_id: str
    site: tuple | None
    destination: str
    linked_withdrawal: str | None = None
    due: tuple = SOVIET_JUNE_II
    printed_page: int = 24
    face: str = "front"
    rifle_ratings: tuple | None = None
    unit_kind: str = "Infantry"
    unit_size: str = "Division"
    combined_ratings: tuple | None = None
    face_descriptors: tuple = ()
    aa_rating: str | None = None
    city_sites: tuple = ()
    city_scope: str | None = None
    distinct_city: bool = False

    @property
    def label(self):
        if self.linked_withdrawal:
            return f"Withdraw DD Lenin and receive {self.name} · {self.destination}"
        return f"{self.name} · {self.destination}"

    def schedule(self):
        return {"mode": "scheduled", "due": list(self.due),
                "reference": LENIN_REFERENCE if self.linked_withdrawal else
                f"Soviet OB v1.7, printed p. {self.printed_page} / PDF p. {self.printed_page + 1} · {self.label}"}


DUE = SOVIET_JUNE_II
ARRIVALS = (
    GrandCampaignArrival("20A Rifle Corps HQ", "vassal:133:240245", ("Map 8", "FB-QF", 12, 91), "Orel QF:0939"),
    GrandCampaignArrival("28A Rifle Corps HQ", "vassal:133:240252", ARCHANGELSK, "Archangel QH:1301"),
    GrandCampaignArrival("22A Rifle Corps HQ", "vassal:133:240247", ("Map 6", "FB-SG", 46, 51), "Sverdlovsk SG:0825"),
    GrandCampaignArrival("24A Rifle Corps HQ", "vassal:133:240249", ("Map 6", "FB-SG", 56, 72), "Novolshimskoye SG:2915"),
    GrandCampaignArrival("Static Battalion Lenin", LENIN_BATTALION, LENIN_SITE, LENIN_DESTINATION, LENIN_LINK),
)
JULY_I_ARRIVALS = (
    GrandCampaignArrival("29A Rifle Corps HQ", "vassal:133:240253", ("Map 6", "FB-SG", 56, 72), "Novolshimskoye SG:2915",
                         due=SOVIET_JULY_I, printed_page=25),
    GrandCampaignArrival("45A Rifle Corps HQ", "vassal:133:240268", ("Map 12", "FB-RE", 14, 23), "Tbilisi RE:1132",
                         due=SOVIET_JULY_I, printed_page=25),
    GrandCampaignArrival("46A Rifle Corps HQ", "vassal:133:240269", ("Map 12", "FB-RE", 14, 23), "Tbilisi RE:1132",
                         due=SOVIET_JULY_I, printed_page=25),
    GrandCampaignArrival("247 Reduced Rifle Division", "vassal:133:240521", ("Map 6", "FB-QG", 69, 4), "Murom QG:2203",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("251 Reduced Rifle Division", "vassal:133:240525", ("Map 8", "FB-QF", 2, 96), "Kolomna QF:1449",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("246 Reduced Rifle Division", "vassal:133:240520", ("Map 5", "FB-QG", 57, 94), "Rybinsk QG:1315",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("285 Reduced Rifle Division", "vassal:133:240557", ("Map 6", "FB-QG", 58, 2), "Kostroma QG:2014",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("305 Rifle Division", "vassal:133:240575", ("Map 5", "FB-QG", 66, 92), "Dmitrov QG:1106",
                         due=SOVIET_JULY_I, printed_page=25, rifle_ratings=("7", "8", "6")),
    GrandCampaignArrival("250 Reduced Rifle Division", "vassal:133:240524", ("Map 6", "FB-QG", 67, 1), "Vladimir QG:1905",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("262 Reduced Rifle Division", "vassal:133:240535", ("Map 6", "FB-QG", 67, 1), "Vladimir QG:1905",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("252 Reduced Rifle Division", "vassal:133:240526", ("Map 8", "FB-QF", 2, 94), "Serpukhov QF:1249",
                         due=SOVIET_JULY_I, printed_page=25, face="back", rifle_ratings=("3", "4", "6")),
)
JULY_II_CITY_ARRIVALS = (
    GrandCampaignArrival("32A Rifle Corps HQ", "vassal:133:240256", None, "Any Moscow city hex",
                         due=SOVIET_JULY_II, printed_page=27, city_sites=MOSCOW_HEXES),
    GrandCampaignArrival("33A Rifle Corps HQ", "vassal:133:240257", None, "Any Moscow city hex",
                         due=SOVIET_JULY_II, printed_page=27, city_sites=MOSCOW_HEXES),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", None, destination, due=SOVIET_JULY_II,
                           printed_page=page, face=face, rifle_ratings=ratings, unit_kind=kind, city_sites=sites)
      for destination, sites, name, piece, page, face, ratings, kind in (
          ("Any Moscow city hex", MOSCOW_HEXES, "265 Reduced Rifle Division", 240538, 27, "back", ("3", "4", "6"), "Infantry"),
          ("Any Moscow city hex", MOSCOW_HEXES, "291 Reduced Rifle Division", 240563, 27, "back", ("3", "4", "6"), "Infantry"),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "281 Rifle Division", 240553, 27, "front", ("7", "8", "6"), "Infantry"),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "1 Gd Lgd Reserve Division", 241600, 27, "front", ("5", "6", "4"), "Reserve"),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "2 Lgd Reserve Division", 241604, 27, "front", ("5", "6", "4"), "Reserve"),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "1 Leningrad Reserve Division", 241601, 27, "front", ("4", "5", "4"), "Reserve"),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "3 Lgd Reserve Division", 241607, 27, "front", ("4", "5", "4"), "Reserve"),
          ("Any Moscow city hex", MOSCOW_HEXES, "1 Moskva Reserve Division", 241602, 28, "front", ("5", "6", "4"), "Reserve"),
          ("Any Moscow city hex", MOSCOW_HEXES, "2 Moskva Reserve Division", 241605, 28, "front", ("5", "6", "4"), "Reserve"),
          ("Any Moscow city hex", MOSCOW_HEXES, "7 Moskva Reserve Division", 241614, 28, "front", ("5", "6", "4"), "Reserve"),
          ("Any Moscow city hex", MOSCOW_HEXES, "5 Moskva Reserve Division", 241612, 28, "front", ("4", "5", "4"), "Reserve"),
          ("Any Moscow city hex", MOSCOW_HEXES, "8 Moskva Reserve Division", 241615, 28, "front", ("4", "5", "4"), "Reserve"),
      )),
)
JULY_II_ARRIVALS = (
    GrandCampaignArrival("31A Rifle Corps HQ", "vassal:133:240255", ("Map 6", "FB-QG", 64, 9), "Gorky QG:2708",
                         due=SOVIET_JULY_II, printed_page=27),
    GrandCampaignArrival("110t Armour Division", "vassal:133:239844", ("Map 6", "FB-QG", 64, 9), "Gorky QG:2708",
                         due=SOVIET_JULY_II, printed_page=27, unit_kind="Armour", combined_ratings=("9", "16")),
    GrandCampaignArrival("108t Armour Division", "vassal:133:239842", ("Map 8", "FB-QF", 30, 92), "Kharkov West QF:1021",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Armour", combined_ratings=("12", "16")),
    GrandCampaignArrival("102t Armour Division", "vassal:133:239839", ("Map 9", "FB-QE", 53, 2), "Krasnodar QE:2023",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Armour", combined_ratings=("10", "16")),
    GrandCampaignArrival("101t Reduced Armour Division", "vassal:133:239838", ("Map 9", "FB-QF", 42, 3),
                         "Rostov na Donau QF:2009", due=SOVIET_JULY_II, printed_page=28, face="back",
                         unit_kind="Armour", combined_ratings=("6", "16")),
    GrandCampaignArrival("69m Mechanised Division", "vassal:133:240178", ("Map 6", "FB-SG", 41, 72), "Ishim SG:3030",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Mechanised", combined_ratings=("12", "16")),
    GrandCampaignArrival("31A Light AA Battalion", "vassal:133:238954", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("302 Reduced Mountain Rifle Division", "vassal:133:241044", ("Map 9", "FB-QE", 53, 2),
                         "Krasnodar QE:2023", due=SOVIET_JULY_II, printed_page=28, face="back",
                         rifle_ratings=("4", "5", "6"), face_descriptors=("Mountain",)),
    GrandCampaignArrival("276 Georgian Rifle Division", "vassal:133:241659", ("Map 8", "FB-QF", 12, 91), "Orel QF:0939",
                         due=SOVIET_JULY_II, printed_page=28, rifle_ratings=("5", "6", "6")),
    GrandCampaignArrival("236 Reduced Rifle Division", "vassal:133:240511", ("Map 12", "FB-RE", 14, 23), "Tbilisi RE:1132",
                         due=SOVIET_JULY_II, printed_page=28, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("300 Reduced Rifle Division", "vassal:133:240572", ("Map 8", "FB-QF", 33, 89), "Krasnohrad QF:0818",
                         due=SOVIET_JULY_II, printed_page=28, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("Stalino Reserve Division", "vassal:133:241624", ("Map 8", "FB-QF", 39, 96), "Stalino QF:1512",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Reserve", rifle_ratings=("4", "5", "4")),
    GrandCampaignArrival("Dovator Cavalry Group", DOVATOR_COUNTER_ID, ("Map 9", "FB-QE", 53, 2), "Krasnodar QE:2023",
                         due=SOVIET_JULY_II, printed_page=28, unit_kind="Cavalry", combined_ratings=("5", "9")),
    *(GrandCampaignArrival(f"{number} {'Reduced ' if reduced else ''}Rifle Division", f"vassal:133:{piece}",
                           site, destination, due=SOVIET_JULY_II, printed_page=page,
                           face="back" if reduced else "front",
                           rifle_ratings=("3", "4", "6") if reduced else ("7", "8", "6"))
      for number, piece, site, destination, page, reduced in (
          (279, 240551, ("Map 6", "FB-QG", 64, 7), "Dzerzhinsk QG:2508", 27, True),
          (269, 240542, ("Map 8", "FB-QF", 2, 96), "Kolomna QF:1449", 28, False),
          (271, 240544, ("Map 8", "FB-QF", 12, 91), "Orel QF:0939", 28, False),
          (278, 240550, ("Map 8", "FB-QF", 13, 96), "Yelets QF:1538", 28, True),
          (277, 240549, ("Map 8", "FB-QF", 18, 88), "Dmitriyev QF:0633", 28, True),
          (303, 240574, ("Map 8", "FB-QF", 18, 99), "Voronezh QF:1733", 28, True),
          (309, 240579, ("Map 8", "FB-QF", 19, 91), "Kursk QF:1032", 28, False),
          (284, 240556, ("Map 8", "FB-QF", 25, 83), "Romny QF:0226", 28, True),
          (299, 240571, ("Map 8", "FB-QF", 26, 93), "Belgorod QF:1125", 28, True),
          (301, 240573, ("Map 8", "FB-QF", 31, 87), "Poltava QF:0620", 28, False),
          (295, 240567, ("Map 8", "FB-QF", 31, 94), "Chuhiv QF:1320", 28, False),
          (255, 240529, ("Map 8", "FB-QF", 37, 90), "Pavlograd QF:0914", 28, True),
          (273, 240546, ("Map 8", "FB-QF", 37, 87), "Dniprodzerzhynsk QF:0614", 28, True),
          (230, 240506, ("Map 8", "FB-QF", 37, 88), "Dnipropetrovsk QF:0714", 28, True),
          (253, 240527, ("Map 8", "FB-QF", 41, 83), "Krivoi Rog QF:0210", 28, True),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_JULY_II, printed_page=page,
                           unit_kind="Cavalry", unit_size=size, combined_ratings=(strength, "9"))
      for name, piece, site, destination, size, strength, page in (
          ("41K Cavalry Brigade", 240121, ("Map 5", "FB-PG", 59, 79), "Demyansk PG:2813", "Brigade", "2", 27),
          ("29K Cavalry Brigade", 240113, ("Map 5", "FB-QG", 54, 98), "Danilov QG:1718", "Brigade", "2", 27),
          ("27K Cavalry Brigade", 240112, ("Map 5", "FB-QG", 56, 89), "Sonkovo QG:0816", "Brigade", "2", 27),
          ("Gorodovikov Cavalry Group", 240149, ("Map 8", "FB-PF", 15, 75), "Gomel PF:2435", "Division", "5", 27),
          ("31K Cavalry Brigade", 240114, ("Map 8", "FB-QF", 18, 99), "Voronezh QF:1733", "Brigade", "2", 28),
          ("Averkin Cavalry Group", 240147, ("Map 8", "FB-QF", 31, 87), "Poltava QF:0620", "Division", "5", 28),
          ("Bychovsky Cavalry Group", 240148, ("Map 8", "FB-QF", 37, 88), "Dnipropetrovsk QF:0714", "Division", "5", 28),
          ("34K Cavalry Brigade", 240116, ("Map 8", "FB-QF", 42, 92), "Polohy QF:1009", "Brigade", "2", 28),
          ("48K Cavalry Brigade", 240124, ("Map 8", "FB-QE", 53, 93), "Kerch QE:1224", "Brigade", "2", 28),
          ("42K Cavalry Brigade", 240122, ("Map 11", "FB-QE", 0, 85), "Simferopol QE:0422", "Brigade", "2", 28),
          ("40K Cavalry Brigade", 240120, ("Map 11", "FB-QE", 0, 89), "Feodosiya QE:0822", "Brigade", "2", 28),
          ("35K Cavalry Brigade", 240117, ("Map 9", "FB-QF", 42, 3), "Rostov na Donau QF:2009", "Brigade", "2", 28),
          ("38K Cavalry Brigade", 240119, ("Map 9", "FB-QF", 42, 3), "Rostov na Donau QF:2009", "Brigade", "2", 28),
      )),
)
SOVIET_AUGUST_II = (1941, 8, "II")
SOVIET_SEPTEMBER_I = (1941, 9, "I")
SOVIET_SEPTEMBER_II = (1941, 9, "II")
SOVIET_OCTOBER_I = (1941, 10, "I")
SOVIET_OCTOBER_II = (1941, 10, "II")
SOVIET_NOVEMBER_I = (1941, 11, "I")
AUGUST_I_CITY_ARRIVALS = (
    GrandCampaignArrival("42A Rifle Corps HQ", "vassal:133:240265", None, "Any Leningrad city hex",
                         due=SOVIET_AUGUST_I, printed_page=29, city_sites=tuple(sorted(LENINGRAD_CORE))),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", None, destination, due=SOVIET_AUGUST_I,
                           printed_page=page, rifle_ratings=("4", "5", "4"), unit_kind="Reserve", city_sites=sites)
      for destination, sites, name, piece, page in (
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "2 Gd Lgd Reserve Division", 241603, 29),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "4 Lgd Reserve Division", 241609, 29),
          ("Any Leningrad city hex", tuple(sorted(LENINGRAD_CORE)), "5 Lgd Reserve Division", 241611, 29),
          ("Any Moscow city hex", MOSCOW_HEXES, "6 Moskva Reserve Division", 241613, 30),
          ("Any Moscow city hex", MOSCOW_HEXES, "9 Kirov Moskva Reserve Division", 241616, 30),
          ("Any Moscow city hex", MOSCOW_HEXES, "13 Mscw Rstkin Reserve Division", 241617, 30),
          ("Any Moscow city hex", MOSCOW_HEXES, "17 Moskva Reserve Division", 241618, 30),
          ("Any Moscow city hex", MOSCOW_HEXES, "18 Moskva Reserve Division", 241619, 30),
          ("Any Moscow city hex", MOSCOW_HEXES, "21 Moskva Reserve Division", 241620, 30),
      )),
)
AUGUST_I_ARRIVALS = (
    GrandCampaignArrival("48A Rifle Corps HQ", "vassal:133:240271", ("Map 5", "FB-PG", 55, 75), "Novgorod PG:2417",
                         due=SOVIET_AUGUST_I, printed_page=30),
    GrandCampaignArrival("66A Rifle Corps HQ", "vassal:133:240289", ("Map 5", "FB-QG", 69, 91), "Moscow-Kremlin QG:1003",
                         due=SOVIET_AUGUST_I, printed_page=30),
    GrandCampaignArrival("34A Rifle Corps HQ", "vassal:133:240258", ("Map 6", "FB-QG", 64, 9), "Gorky QG:2708",
                         due=SOVIET_AUGUST_I, printed_page=30),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_AUGUST_I, printed_page=30,
                           face=face, rifle_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, face, ratings, kind, size in (
          ("13RB Rifle Regiment", 240877, ("Map 8", "FB-PF", 27, 73), "Kiev PF:2223", "front", ("2", "3", "6"), "Infantry", "Regiment"),
          ("286 Rifle Division", 240558, ("Map 5", "FB-QG", 50, 92), "Cherepovets QG:1122", "front", ("7", "8", "6"), "Infantry", "Division"),
          ("292 Reduced Rifle Division", 240564, ("Map 5", "FB-QG", 59, 84), "Vyshniy-Volochek QG:0313", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("Yaroslav Reserve Division", 241626, ("Map 5", "FB-QG", 58, 97), "Yaroslavl QG:1614", "front", ("4", "5", "4"), "Reserve", "Division"),
          ("211 Reduced Rifle Division", 240491, ("Map 5", "FB-QG", 66, 93), "Zagorsk QG:1206", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("2TB Armour Regiment", 239623, ("Map 6", "FB-QG", 64, 9), "Gorky QG:2708", "front", ("5", "4", "16"), "Armour", "Regiment"),
          ("3TB Armour Regiment", 239625, ("Map 6", "FB-QG", 64, 9), "Gorky QG:2708", "front", ("5", "4", "16"), "Armour", "Regiment"),
          ("287 Reduced Rifle Division", 240559, ("Map 8", "FB-QF", 13, 96), "Yelets QF:1538", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("293 Rifle Division", 240565, ("Map 8", "FB-QF", 24, 87), "Sumy QF:0527", "front", ("7", "8", "6"), "Infantry", "Division"),
          ("324 Reduced Rifle Division", 240591, ("Map 6", "FB-RG", 62, 19), "Cheboksary RG:0609", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("Stalingrad Reserve Division", 241623, ("Map 9", "FB-RF", 30, 17), "Stalingrad RF:0520", "front", ("4", "5", "4"), "Reserve", "Division"),
          ("9 VMF Rifle Regiment", 241725, ("Map 8", "FB-QE", 53, 93), "Kerch QE:1224", "front", ("3", "4", "6"), "Infantry", "Regiment"),
          ("8 VMF Rifle Regiment", 241724, ("Map 11", "FB-QE", 1, 97), "Novorossiysk QE:1621", "front", ("3", "4", "6"), "Infantry", "Regiment"),
          ("263 Reduced Rifle Division", 240536, ARCHANGELSK, "Archangel QH:1301", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("311 Rifle Division", 240580, ("Map 6", "FB-SG", 57, 49), "Zlatoust SG:0714", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("313 Rifle Division", 240581, ("Map 6", "FB-SG", 57, 49), "Zlatoust SG:0714", "back", ("3", "4", "6"), "Infantry", "Division"),
          ("258 Uzbek Rifle Division", 241658, ("Map 9", "FB-SF", 15, 49), "Aktyubinsk SF:0735", "front", ("5", "6", "6"), "Infantry", "Division"),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_AUGUST_I, printed_page=30,
                           combined_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, ratings, kind, size in (
          ("SOR VMF Construction Engineer Regiment", 241776, SEVASTOPOL, "Sevastopol QE:0219", ("0", "4"), "Construction Engineer", "Regiment"),
          ("31 Combat Engineer Battalion", 241060, ("Map 6", "FB-SG", 57, 49), "Zlatoust SG:0714", ("(1)", "6"), "Combat Engineer", "Battalion"),
          ("109t Armour Division", 239843, ("Map 6", "FB-SG", 66, 72), "Oktyabskoe SG:2905", ("11", "16"), "Armour", "Division"),
          ("26 Rifle Division", 240784, ("Map 6", "FB-SG", 66, 72), "Oktyabskoe SG:2905", ("12", "6"), "Infantry", "Division"),
          ("166 Rifle Division", 240740, ("Map 6", "FB-SG", 66, 72), "Oktyabskoe SG:2905", ("10", "6"), "Infantry", "Division"),
      )),
)
KIEV = ("Map 8", "FB-PF", 27, 73)
GORKY = ("Map 6", "FB-QG", 64, 9)
TBILISI = ("Map 12", "FB-RE", 14, 23)
AUGUST_II_ARRIVALS = (
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination,
                           due=SOVIET_AUGUST_II, printed_page=31, unit_kind="Corps HQ", unit_size="Corps")
      for name, piece, site, destination in (
          ("37A Rifle Corps HQ", 240260, KIEV, "Kiev PF:2223"),
          ("40A Rifle Corps HQ", 240263, KIEV, "Kiev PF:2223"),
          ("38A Rifle Corps HQ", 240261, ("Map 8", "FB-PF", 31, 78), "Cherkassy PF:2719"),
          ("49A Rifle Corps HQ", 240272, GORKY, "Gorky QG:2708"),
      )),
    GrandCampaignArrival("Leningrad Army HQ", "vassal:133:240208", None, "Any Leningrad city hex",
                         due=SOVIET_AUGUST_II, printed_page=31, unit_kind="Army HQ", unit_size="Army / Front",
                         city_sites=tuple(sorted(LENINGRAD_CORE))),
    GrandCampaignArrival("Trans-Caucasus Army HQ", "vassal:133:240215", TBILISI, "Tbilisi RE:1132",
                         due=SOVIET_AUGUST_II, printed_page=32, unit_kind="Army HQ", unit_size="Army / Front"),
    GrandCampaignArrival("15 Mortar Battalion", "vassal:133:239370", None, "Any Moscow city hex",
                         due=SOVIET_AUGUST_II, printed_page=31, unit_kind="Mortar", unit_size="Battalion",
                         combined_ratings=("2", "6"), city_sites=MOSCOW_HEXES),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_AUGUST_II,
                           printed_page=page, face=face, rifle_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, page, face, ratings, kind, size in (
          ("5 VMF Rifle Regiment", 241722, KRONSHTADT, "Kronshtadt PG:2125", 31, "front", ("3", "4", "6"), "Infantry", "Regiment"),
          ("23 NKVD Rifle Brigade", 241575, KIEV, "Kiev PF:2223", 31, "front", ("4", "5", "6"), "Infantry", "Brigade"),
          ("360 Reduced Rifle Division", 240624, ("Map 6", "FB-QG", 61, 6), "Chkalovsk QG:2411", 31, "back", ("3", "4", "6"), "Infantry", "Division"),
          ("282 Rifle Division", 240554, ("Map 5", "FB-QG", 64, 98), "Yuryev Polsky QG:1708", 31, "front", ("7", "8", "6"), "Infantry", "Division"),
          ("7TB Armour Regiment", 239628, GORKY, "Gorky QG:2708", 31, "front", ("5", "4", "16"), "Armour", "Regiment"),
          ("283 Rifle Division", 240555, ("Map 8", "FB-QF", 18, 92), "Shchigry QF:1033", 31, "front", ("7", "8", "6"), "Infantry", "Division"),
          ("317 Reduced Kazakh Rifle Division", 241662, BAKU, "Baku RE:2929", 32, "back", ("2", "3", "6"), "Infantry", "Division"),
          ("391 Reduced Rifle Division", 240650, ("Map 9", "FB-SF", 15, 49), "Aktyubinsk SF:0735", 32, "back", ("3", "4", "6"), "Infantry", "Division"),
          ("357 Reduced Rifle Division", 240621, ("Map 6", "FB-SG", 57, 49), "Zlatoust SG:0714", 32, "back", ("3", "4", "6"), "Infantry", "Division"),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_AUGUST_II,
                           printed_page=page, combined_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, page, ratings, kind, size in (
          ("20 Mortar Battalion", 239373, KIEV, "Kiev PF:2223", 31, ("2", "6"), "Mortar", "Battalion"),
          ("26TB Light Armour Battalion", 239920, GORKY, "Gorky QG:2708", 31, ("2", "16"), "Light Armour", "Battalion"),
          ("126TB Light Armour Battalion", 239990, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604", 31, ("2", "16"), "Light Armour", "Battalion"),
          ("128TB Light Armour Battalion", 239992, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203", 31, ("2", "16"), "Light Armour", "Battalion"),
          ("133TB Light Armour Battalion", 239997, ("Map 9", "FB-RF", 30, 17), "Stalingrad RF:0520", 32, ("2", "16"), "Light Armour", "Battalion"),
          ("15TB Light Armour Battalion", 239909, TBILISI, "Tbilisi RE:1132", 32, ("2", "16"), "Light Armour", "Battalion"),
          ("34RB Rifle Regiment", 240901, BAKU, "Baku RE:2929", 32, ("3", "6"), "Infantry", "Regiment"),
          ("21 Perm Rifle Division", 240783, ("Map 6", "FB-SG", 66, 72), "Oktyabskoe SG:2905", 32, ("12", "6"), "Infantry", "Division"),
      )),
)
MURMANSK = ("Map 2", "FB-PH", 74, 78)
OKTYABSKOE = ("Map 6", "FB-SG", 66, 72)
LENINGRAD_CITY = tuple(sorted(LENINGRAD_CORE))
RIGA = ("Map 5", "FB-PG", 62, 57)
RIGA_NKVD_ARRIVAL = GrandCampaignArrival(
    "22 NKVD Rifle Brigade", "vassal:133:241574", RIGA, "Riga PG:0610",
    due=SOVIET_SEPTEMBER_I, printed_page=33, rifle_ratings=("2", "3", "6"), unit_size="Brigade",
)
SEPTEMBER_I_LIGHT_ARMOUR_CHOICES = (
    *(GrandCampaignArrival(f"{number} Light Armour Battalion", f"vassal:133:{piece}", None,
                           "Any Leningrad city hex", due=SOVIET_SEPTEMBER_I, printed_page=32,
                           unit_kind="Light Armour", unit_size="Battalion", combined_ratings=("2", "16"),
                           city_sites=LENINGRAD_CITY)
      for number, piece in (("123TB", 239987), ("124TB", 239988))),
)
SEPTEMBER_I_ARRIVALS = (
    *SEPTEMBER_I_LIGHT_ARMOUR_CHOICES,
    RIGA_NKVD_ARRIVAL,
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_SEPTEMBER_I,
                           printed_page=page, rifle_ratings=ratings, unit_kind=kind, unit_size=size,
                           city_sites=city)
      for name, piece, site, destination, page, ratings, kind, size, city in (
          ("1 NKVD Rifle Division", 241576, None, "Any Leningrad city hex", 32, ("6", "7", "6"), "Infantry", "Division", LENINGRAD_CITY),
          ("9RB Rifle Regiment", 240872, None, "Any Leningrad city hex", 32, ("2", "3", "6"), "Infantry", "Regiment", LENINGRAD_CITY),
          ("122TB Armour Regiment", 239715, None, "Any Leningrad city hex", 32, ("5", "4", "16"), "Armour", "Regiment", LENINGRAD_CITY),
          ("235TB Flamethrower Armour Regiment", 239786, None, "Any Moscow city hex", 33, ("5", "4", "16"), "Flamethrower Tanks", "Regiment", MOSCOW_HEXES),
          ("411 Rifle Division", 240658, ("Map 8", "FB-QF", 31, 94), "Chuhiv QF:1320", 33, ("7", "8", "6"), "Infantry", "Division", ()),
          ("393 Rifle Division", 240651, ("Map 8", "FB-QF", 34, 95), "Slovianogirsk QF:1317", 33, ("7", "8", "6"), "Infantry", "Division", ()),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_SEPTEMBER_I,
                           printed_page=page, combined_ratings=ratings, unit_kind=kind, unit_size=size,
                           city_sites=city)
      for name, piece, site, destination, page, ratings, kind, size, city in (
          ("5RB Rifle Regiment", 240870, MURMANSK, "Murmansk PH:2623", 32, ("3", "6"), "Infantry", "Regiment", ()),
          ("43sd Port Engineer Brigade", 241105, MURMANSK, "Murmansk PH:2623", 32, ("0", "4"), "Port Engineer", "Brigade", ()),
          ("390 Artillery Regiment", 239090, None, "Any Leningrad city hex", 32, ("5", "6"), "Artillery", "Regiment", LENINGRAD_CITY),
          ("11RB Rifle Regiment", 240875, None, "Any Leningrad city hex", 32, ("3", "6"), "Infantry", "Regiment", LENINGRAD_CITY),
          ("16 Mortar Battalion", 239371, None, "Any Leningrad city hex", 33, ("2", "6"), "Mortar", "Battalion", LENINGRAD_CITY),
          ("11 Mortar Battalion", 239368, None, "Any Leningrad city hex", 33, ("2", "6"), "Mortar", "Battalion", LENINGRAD_CITY),
          ("21 NKVD Rifle Brigade", 241573, ("Map 5", "FB-PG", 49, 59), "Tallinn PG:0823", 33, ("3", "6"), "Infantry", "Brigade", ()),
          ("392 Artillery Regiment", 239091, GORKY, "Gorky QG:2708", 33, ("5", "6"), "Artillery", "Regiment", ()),
          ("127TB Light Armour Battalion", 239991, GORKY, "Gorky QG:2708", 33, ("2", "16"), "Light Armour", "Battalion", ()),
          ("142TB Light Armour Battalion", 240003, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604", 33, ("2", "16"), "Light Armour", "Battalion", ()),
          ("143TB Light Armour Battalion", 240004, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203", 33, ("2", "16"), "Light Armour", "Battalion", ()),
          ("42sd Port Engineer Brigade", 241104, ARCHANGELSK, "Archangel QH:1301", 33, ("0", "4"), "Port Engineer", "Brigade", ()),
          ("114 Rifle Division", 240798, OKTYABSKOE, "Oktyabskoe SG:2905", 33, ("12", "6"), "Infantry", "Division", ()),
          ("267 Artillery Regiment", 239072, OKTYABSKOE, "Oktyabskoe SG:2905", 33, ("5", "6"), "Artillery", "Regiment", ()),
      )),
    GrandCampaignArrival("43A Light AA Battalion", "vassal:133:238960", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_SEPTEMBER_I, printed_page=33, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("32 Rifle Division", "vassal:133:240856", OKTYABSKOE, "Oktyabskoe SG:2905",
                         due=SOVIET_SEPTEMBER_I, printed_page=33, combined_ratings=("14", "6"), aa_rating="1"),
)
SEPTEMBER_II_LIGHT_ARMOUR_CHOICES = tuple(
    replace(arrival, destination="Any Soviet Great or Major City", due=SOVIET_SEPTEMBER_II,
            printed_page=33, city_sites=(), city_scope="soviet_major")
    for arrival in SEPTEMBER_I_LIGHT_ARMOUR_CHOICES
)
RIGA_NKVD_FALLBACK = replace(
    RIGA_NKVD_ARRIVAL, site=None, destination="Any Soviet-controlled city on map PG if Riga fell",
    due=SOVIET_SEPTEMBER_II, city_scope="pg",
)
OREL = ("Map 8", "FB-QF", 12, 91)
KRASNODAR = ("Map 9", "FB-QE", 53, 2)
SARATOV = ("Map 9", "FB-RF", 16, 19)
ZLATOUST = ("Map 6", "FB-SG", 57, 49)
SEPARATE_PARA_RIFLE_DESTINATIONS = {
    1: (ZLATOUST, "Zlatoust SG:0714"),
    2: (SARATOV, "Saratov RF:0734"),
    3: (SARATOV, "Saratov RF:0734"),
    4: (KRASNODAR, "Krasnodar QE:2023"),
    5: (KRASNODAR, "Krasnodar QE:2023"),
}
SEPTEMBER_II_ARRIVALS = (
    GrandCampaignArrival("54A Rifle Corps HQ", "vassal:133:240277", None, "Any Leningrad city hex",
                         due=SOVIET_SEPTEMBER_II, printed_page=34, city_sites=LENINGRAD_CITY),
    *(GrandCampaignArrival(f"{number} Sep Para-Rifle Brigade", type_id, site, destination,
                           due=SOVIET_SEPTEMBER_II, printed_page=34, combined_ratings=("2", "6"),
                           unit_size="Brigade", face_descriptors=("Air Droppable",))
      for type_id, number in SEPARATE_PARA_RIFLE_BRIGADES.items()
      for site, destination in (SEPARATE_PARA_RIFLE_DESTINATIONS[number],)),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_SEPTEMBER_II,
                           printed_page=34, rifle_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, ratings, kind, size in (
          ("Arctic Reserve Division", 241621, MURMANSK, "Murmansk PH:2623", ("5", "6", "4"), "Reserve", "Division"),
          ("3 VMF Rifle Regiment", 241720, KRONSHTADT, "Kronshtadt PG:2125", ("3", "4", "6"), "Naval Infantry", "Regiment"),
          ("6 VMF Rifle Regiment", 241723, KRONSHTADT, "Kronshtadt PG:2125", ("3", "4", "6"), "Infantry", "Regiment"),
          ("18RB Rifle Regiment", 240883, OREL, "Orel QF:0939", ("2", "3", "6"), "Infantry", "Regiment"),
          ("339 Rostov Rifle Division", 240686, ("Map 9", "FB-QF", 42, 3), "Rostov na Donau QF:2009", ("8", "9", "6"), "Infantry", "Division"),
          ("343 Rifle Division", 240608, ("Map 9", "FB-QE", 51, 11), "Stavropol (Voroshilovsk) QE:2925", ("7", "8", "6"), "Infantry", "Division"),
          ("388 Armenian Rifle Division", 241666, ("Map 12", "FB-RE", 13, 15), "Kutaisi RE:0333", ("5", "6", "6"), "Infantry", "Division"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", OREL, "Orel QF:0939",
                           due=SOVIET_SEPTEMBER_II, printed_page=34, combined_ratings=("3", "6"),
                           unit_size="Regiment")
      for number, piece in ((17, 240882), (21, 240886))),
    *(GrandCampaignArrival(f"{number} Reduced Rifle Division", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_SEPTEMBER_II, printed_page=34, face="back", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination in (
          (329, 240596, ("Map 8", "FB-QF", 18, 99), "Voronezh QF:1733"),
          (321, 240588, ("Map 11", "FB-QE", 0, 82), "Yevpatoriya QE:0122"),
          (334, 240600, ("Map 6", "FB-RG", 63, 23), "Kazan RG:1108"),
          (336, 240602, ("Map 9", "FB-RF", 1, 23), "Ulyanovsk RF:1149"),
          (344, 240609, ("Map 9", "FB-RF", 7, 18), "Kuznetsk RF:0643"),
          (362, 240625, ("Map 6", "FB-SG", 41, 72), "Ishim SG:3030"),
          (374, 240637, ("Map 6", "FB-SG", 41, 72), "Ishim SG:3030"),
      )),
)
SVERDLOVSK = ("Map 6", "FB-SG", 46, 51)
KHARKOV_WEST = ("Map 8", "FB-QF", 30, 92)
ROSTOV = ("Map 9", "FB-QF", 42, 3)
MOLOTOV = ("Map 6", "FB-RG", 46, 38)
PENZA = ("Map 9", "FB-RF", 7, 14)
ISHIM = ("Map 6", "FB-SG", 41, 72)
OCTOBER_I_ARRIVALS = (
    GrandCampaignArrival("55A Rifle Corps HQ", "vassal:133:240278", None, "Any Leningrad city hex",
                         due=SOVIET_OCTOBER_I, printed_page=35, city_sites=LENINGRAD_CITY),
    GrandCampaignArrival("56A Rifle Corps HQ", "vassal:133:240279", KRASNODAR, "Krasnodar QE:2023",
                         due=SOVIET_OCTOBER_I, printed_page=35),
    GrandCampaignArrival("10GRC Guards Rifle Corps HQ", "vassal:133:241458", TBILISI, "Tbilisi RE:1132",
                         due=SOVIET_OCTOBER_I, printed_page=36, unit_kind="Gds Corps HQ", unit_size="Corps"),
    GrandCampaignArrival("OMSBON-1", "vassal:133:241585", None, "Any Moscow city hex",
                         due=SOVIET_OCTOBER_I, printed_page=35, unit_kind="Commando/Special Forces",
                         unit_size="Regiment", combined_ratings=("1", "6"), city_sites=MOSCOW_HEXES),
    GrandCampaignArrival("54A Light AA Battalion", "vassal:133:238963", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_OCTOBER_I, printed_page=36, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("92 Rifle Division", "vassal:133:240868", OKTYABSKOE, "Oktyabskoe SG:2905",
                         due=SOVIET_OCTOBER_I, printed_page=36, combined_ratings=("15", "6"), aa_rating="1"),
    GrandCampaignArrival("92 Guards Semi-Motorised Artillery Regiment", "vassal:133:241312", TBILISI, "Tbilisi RE:1132",
                         due=SOVIET_OCTOBER_I, printed_page=36, unit_kind="Artillery", unit_size="Regiment",
                         combined_ratings=("4", "12"), face_descriptors=("Semi Motorized",)),
    *(GrandCampaignArrival(f"{number} Artillery Regiment", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_OCTOBER_I, printed_page=35, unit_kind="Artillery", unit_size="Regiment",
                           combined_ratings=("5", "6"), city_scope="major")
      for number, piece in ((542, 239123), (545, 239126), (644, 239139))),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_OCTOBER_I,
                           printed_page=page, rifle_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, ratings, kind, size, page in (
          ("31TB Armour Regiment", 239651, GORKY, "Gorky QG:2708", ("5", "4", "16"), "Armour", "Regiment", 35),
          ("201 Latvian Rifle Division", 240683, ("Map 6", "FB-QG", 67, 1), "Vladimir QG:1905", ("8", "9", "6"), "Infantry", "Division", 35),
          ("25RB Srtv Rifle Regiment", 240890, KHARKOV_WEST, "Kharkov West QF:1021", ("2", "3", "6"), "Infantry", "Regiment", 35),
          ("16RB Rifle Regiment", 240881, ROSTOV, "Rostov na Donau QF:2009", ("2", "3", "6"), "Infantry", "Regiment", 35),
          ("12RB Rifle Regiment", 240876, KRASNODAR, "Krasnodar QE:2023", ("2", "3", "6"), "Infantry", "Regiment", 35),
          ("320 Rifle Division", 240587, ("Map 11", "FB-QE", 0, 89), "Feodosiya QE:0822", ("7", "8", "6"), "Infantry", "Division", 36),
          ("354 Rifle Division", 240618, PENZA, "Penza RF:0243", ("7", "8", "6"), "Infantry", "Division", 36),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_OCTOBER_I,
                           printed_page=page, combined_ratings=ratings, unit_kind=kind, unit_size=size)
      for name, piece, site, destination, ratings, kind, size, page in (
          ("22RB Rifle Regiment", 240887, KHARKOV_WEST, "Kharkov West QF:1021", ("3", "6"), "Infantry", "Regiment", 35),
          ("23RB Rifle Regiment", 240888, KHARKOV_WEST, "Kharkov West QF:1021", ("3", "6"), "Infantry", "Regiment", 35),
          ("24RB Rifle Regiment", 240889, KHARKOV_WEST, "Kharkov West QF:1021", ("3", "6"), "Infantry", "Regiment", 35),
          ("70K Cavalry Brigade", 240128, ("Map 9", "FB-QF", 35, 2), "Voroshilovgrad QF:2016", ("2", "9"), "Cavalry", "Brigade", 35),
          ("68K Cavalry Brigade", 240127, ROSTOV, "Rostov na Donau QF:2009", ("2", "9"), "Cavalry", "Brigade", 35),
          ("66K Cavalry Brigade", 240126, ("Map 9", "FB-QE", 52, 8), "Armavir QE:2624", ("2", "9"), "Cavalry", "Brigade", 35),
          ("62K Kurkin Cavalry Brigade", 240125, KRASNODAR, "Krasnodar QE:2023", ("2", "9"), "Cavalry", "Brigade", 35),
          ("79K Cavalry Brigade", 240129, ("Map 9", "FB-RF", 30, 17), "Stalingrad RF:0520", ("2", "9"), "Cavalry", "Brigade", 36),
          ("58t Armour Division", 239836, OKTYABSKOE, "Oktyabskoe SG:2905", ("15", "16"), "Armour", "Division", 36),
          ("60t Armour Division", 239837, OKTYABSKOE, "Oktyabskoe SG:2905", ("13", "16"), "Armour", "Division", 36),
          ("27 Combat Engineer Battalion", 241058, OKTYABSKOE, "Oktyabskoe SG:2905", ("(1)", "6"), "Combat Engineer", "Battalion", 36),
      )),
    *(GrandCampaignArrival(f"{name} Reduced Rifle Division", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_OCTOBER_I, printed_page=page, face="back", rifle_ratings=ratings)
      for name, piece, site, destination, page, ratings in (
          ("328", 240595, ("Map 5", "FB-QG", 58, 97), "Yaroslavl QG:1614", 35, ("3", "4", "6")),
          ("340", 240605, ("Map 9", "FB-QF", 18, 12), "Balashov QF:2933", 35, ("3", "4", "6")),
          ("347", 240611, KRASNODAR, "Krasnodar QE:2023", 35, ("3", "4", "6")),
          ("353", 240617, KRASNODAR, "Krasnodar QE:2023", 35, ("3", "4", "6")),
          ("359", 240623, MOLOTOV, "Molotov RG:2525", 36, ("3", "4", "6")),
          ("379", 240641, MOLOTOV, "Molotov RG:2525", 36, ("3", "4", "6")),
          ("338", 240604, PENZA, "Penza RF:0243", 36, ("3", "4", "6")),
          ("333", 240599, ("Map 9", "FB-RF", 20, 19), "Kamyshin RF:0730", 36, ("3", "4", "6")),
          ("396 Georgian", 241670, ("Map 12", "FB-RE", 13, 19), "Kashuri RE:0733", 36, ("2", "3", "6")),
          ("386 Armenian", 241665, TBILISI, "Tbilisi RE:1132", 36, ("2", "3", "6")),
          ("224 Georgian", 241655, TBILISI, "Tbilisi RE:1132", 36, ("2", "3", "6")),
          ("363", 240626, SVERDLOVSK, "Sverdlovsk SG:0825", 36, ("3", "4", "6")),
          ("365", 240628, SVERDLOVSK, "Sverdlovsk SG:0825", 36, ("3", "4", "6")),
          ("361 Bashkir", 241664, ("Map 6", "FB-SG", 65, 44), "Ufa SG:0206", 36, ("2", "3", "6")),
          ("364", 240627, ZLATOUST, "Zlatoust SG:0714", 36, ("3", "4", "6")),
          ("366", 240629, ZLATOUST, "Zlatoust SG:0714", 36, ("3", "4", "6")),
          ("381", 240643, ZLATOUST, "Zlatoust SG:0714", 36, ("3", "4", "6")),
          ("376 Kuzbass", 240688, ISHIM, "Ishim SG:3030", 36, ("4", "5", "6")),
          ("384", 240646, ISHIM, "Ishim SG:3030", 36, ("3", "4", "6")),
      )),
)
STALINGRAD = ("Map 9", "FB-RF", 30, 17)
CHELYABINSK = ("Map 6", "FB-SG", 57, 56)
OCTOBER_II_ARRIVALS = (
    GrandCampaignArrival("Kalinin Army HQ", "vassal:133:240206", None, "Any Great or Major City",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_kind="Army HQ", unit_size="Army / Front",
                         city_scope="major"),
    GrandCampaignArrival("57A Rifle Corps HQ", "vassal:133:240280", GORKY, "Gorky QG:2708",
                         due=SOVIET_OCTOBER_II, printed_page=37),
    GrandCampaignArrival("11GRC Guards Rifle Corps HQ", "vassal:133:241459", TBILISI, "Tbilisi RE:1132",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_kind="Gds Corps HQ", unit_size="Corps"),
    GrandCampaignArrival("98 Guards Semi-Motorised Artillery Regiment", "vassal:133:241314", TBILISI, "Tbilisi RE:1132",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_kind="Artillery", unit_size="Regiment",
                         combined_ratings=("4", "12"), face_descriptors=("Semi Motorized",)),
    GrandCampaignArrival("82m Mechanised Division", "vassal:133:240180", ISHIM, "Ishim SG:3030",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_kind="Mechanised",
                         combined_ratings=("9", "16")),
    GrandCampaignArrival("14RB Rifle Regiment", "vassal:133:240879", KRASNODAR, "Krasnodar QE:2023",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_size="Regiment", combined_ratings=("3", "6")),
    GrandCampaignArrival("15RB Rifle Regiment", "vassal:133:240880", KRASNODAR, "Krasnodar QE:2023",
                         due=SOVIET_OCTOBER_II, printed_page=37, unit_size="Regiment", rifle_ratings=("2", "3", "6")),
    GrandCampaignArrival("401 Azerbaijani Rifle Division", "vassal:133:241673", ("Map 12", "FB-RE", 22, 32),
                         "Agdam RE:2024", due=SOVIET_OCTOBER_II, printed_page=37, rifle_ratings=("5", "6", "6")),
    *(GrandCampaignArrival(f"{number} Artillery Regiment", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_OCTOBER_II, printed_page=37, unit_kind="Artillery", unit_size="Regiment",
                           combined_ratings=("5", "6"), city_scope="major")
      for number, piece in ((336, 239084), (488, 239117), (685, 239144))),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", GORKY, "Gorky QG:2708",
                           due=SOVIET_OCTOBER_II, printed_page=37, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for number, piece in ((28, 240894), (29, 240895), (30, 240896), (31, 240897))),
    *(GrandCampaignArrival(f"{name} Rifle Division", f"vassal:133:{piece}", OKTYABSKOE, "Oktyabskoe SG:2905",
                           due=SOVIET_OCTOBER_II, printed_page=38, combined_ratings=(strength, "6"))
      for name, piece, strength in (("78", 240861, "14"), ("93 ES", 240795, "12"))),
    *(GrandCampaignArrival(f"{number} Reduced Rifle Division", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_OCTOBER_II, printed_page=page, face="back", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination, page in (
          (322, 240589, GORKY, "Gorky QG:2708", 37),
          (325, 240592, ("Map 9", "FB-QF", 9, 6), "Morshansk QF:2442", 37),
          (352, 240616, ("Map 6", "FB-RG", 63, 30), "Naberezhnye Chelny RG:1808", 37),
          (346, 240610, ("Map 9", "FB-RF", 12, 23), "Volsk RF:1138", 37),
          (350, 240614, ("Map 9", "FB-RF", 14, 17), "Atkarsk RF:0536", 37),
          (342, 240607, SARATOV, "Saratov RF:0734", 37),
          (335, 240601, STALINGRAD, "Stalingrad RF:0520", 37),
          (341, 240606, STALINGRAD, "Stalingrad RF:0520", 37),
          (337, 240603, ("Map 9", "FB-RF", 43, 29), "Astrakhan RF:1707", 37),
          (371, 240634, SVERDLOVSK, "Sverdlovsk SG:0825", 37),
          (369, 240632, ("Map 6", "FB-SG", 51, 64), "Kurgan SG:2220", 37),
          (367, 240630, CHELYABINSK, "Chelyabinsk SG:1414", 37),
          (373, 240636, CHELYABINSK, "Chelyabinsk SG:1414", 37),
          (368, 240631, ZLATOUST, "Zlatoust SG:0714", 37),
          (377, 240639, ("Map 6", "FB-SG", 59, 54), "Chebarkul SG:1212", 37),
          (380, 240642, ISHIM, "Ishim SG:3030", 38),
          (382, 240644, ISHIM, "Ishim SG:3030", 38),
          (387, 240648, ("Map 9", "FB-SF", 15, 49), "Aktyubinsk SF:0735", 38),
      )),
)
VORONEZH = ("Map 8", "FB-QF", 18, 99)
ASTRAKHAN = ("Map 9", "FB-RF", 43, 29)
AKTYUBINSK = ("Map 9", "FB-SF", 15, 49)
NOVOLSHIMSKOYE = ("Map 6", "FB-SG", 56, 72)
NOVEMBER_I_ARRIVALS = (
    GrandCampaignArrival("67A Rifle Corps HQ", "vassal:133:240290", None, "Any Leningrad city hex",
                         due=SOVIET_NOVEMBER_I, printed_page=38, city_sites=LENINGRAD_CITY),
    GrandCampaignArrival("61A Rifle Corps HQ", "vassal:133:240284", SARATOV, "Saratov RF:0734",
                         due=SOVIET_NOVEMBER_I, printed_page=38),
    *(GrandCampaignArrival(f"{number}A Rifle Corps HQ", f"vassal:133:{piece}", NOVOLSHIMSKOYE,
                           "Novolshimskoye SG:2915", due=SOVIET_NOVEMBER_I, printed_page=39)
      for number, piece in ((58, 240281), (59, 240282))),
    *(GrandCampaignArrival(f"{number} Guards Rocket Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_NOVEMBER_I, printed_page=38,
                           unit_kind="Rocket Artillery", unit_size="Battalion", rifle_ratings=("3", "1", "12"),
                           face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((19, 241321), (22, 241322))),
    *(GrandCampaignArrival(f"{number} M W Reserve Division", f"vassal:133:{piece}", None, "Any Moscow city hex",
                           due=SOVIET_NOVEMBER_I, printed_page=38, unit_kind="Reserve",
                           rifle_ratings=("5", "6", "4"), city_sites=MOSCOW_HEXES)
      for number, piece in ((3, 241608), (4, 241610))),
    *(GrandCampaignArrival(f"{number} VMF Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_NOVEMBER_I, printed_page=38, unit_size="Regiment", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination in (
          ("71RB", 241741, KRONSHTADT, "Kronstadt PG:2125"),
          ("62", 241731, ZLATOUST, "Zlatoust SG:0714"),
          ("64", 241733, ZLATOUST, "Zlatoust SG:0714"),
          ("71", 241740, ISHIM, "Ishim SG:3030"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", SARATOV, "Saratov RF:0734",
                           due=SOVIET_NOVEMBER_I, printed_page=38, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for number, piece in (
          (51, 240919), (52, 240921), (53, 240923), (54, 240924), (55, 240925),
          (56, 240926), (57, 240927), (58, 240928), (59, 240929), (60, 240930),
      )),
    *(GrandCampaignArrival(f"{name} Rifle Regiment", f"vassal:133:{piece}", AKTYUBINSK, "Aktyubinsk SF:0735",
                           due=SOVIET_NOVEMBER_I, printed_page=39, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for name, piece in (
          ("4RB Uzbek", 241633), ("35RB", 240902), ("36RB", 240903), ("37RB", 240904),
          ("38RB", 240905), ("39RB Kazakh", 241634), ("40RB", 240906),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_NOVEMBER_I,
                           printed_page=page, face=face, rifle_ratings=ratings)
      for name, piece, site, destination, page, face, ratings in (
          ("327 Rifle Division", 240594, VORONEZH, "Voronezh QF:1733", 38, "front", ("7", "8", "6")),
          ("351 Reduced Rifle Division", 240615, STALINGRAD, "Stalingrad RF:0520", 38, "back", ("3", "4", "6")),
          ("349 Reduced Rifle Division", 240613, ASTRAKHAN, "Astrakhan RF:1707", 38, "back", ("3", "4", "6")),
          ("398 Reduced Azerbaijani Rifle Division", 241671, ("Map 12", "FB-RE", 18, 29), "Kirovabad RE:1728", 38, "back", ("2", "3", "6")),
          ("375 Reduced Rifle Division", 240638, ("Map 6", "FB-SG", 44, 55), "Kamyshlov SG:1227", 38, "back", ("3", "4", "6")),
          ("239 Rifle Division", 240514, ISHIM, "Ishim SG:3030", 38, "front", ("7", "8", "6")),
          ("370 Reduced Rifle Division", 240633, ISHIM, "Ishim SG:3030", 38, "back", ("3", "4", "6")),
          ("378 Reduced Rifle Division", 240640, ISHIM, "Ishim SG:3030", 38, "back", ("3", "4", "6")),
          ("413 Rifle Division", 240659, ISHIM, "Ishim SG:3030", 39, "front", ("7", "8", "6")),
          ("385 Reduced Rifle Division", 240647, AKTYUBINSK, "Aktyubinsk SF:0735", 39, "back", ("3", "4", "6")),
      )),
    GrandCampaignArrival("112t Armour Division", "vassal:133:239846", OKTYABSKOE, "Oktyabskoe SG:2905",
                         due=SOVIET_NOVEMBER_I, printed_page=39, unit_kind="Armour", combined_ratings=("14", "16")),
    GrandCampaignArrival("65 Rifle Division", "vassal:133:240858", OKTYABSKOE, "Oktyabskoe SG:2905",
                         due=SOVIET_NOVEMBER_I, printed_page=39, combined_ratings=("14", "6")),
)
NOVEMBER_II_ARRIVALS = (
    GrandCampaignArrival("39A Rifle Corps HQ", "vassal:133:240262", ARCHANGELSK, "Archangel QH:1301",
                         due=SOVIET_NOVEMBER_II, printed_page=40),
    GrandCampaignArrival("60A Rifle Corps HQ", "vassal:133:240283", GORKY, "Gorky QG:2708",
                         due=SOVIET_NOVEMBER_II, printed_page=40),
    *(GrandCampaignArrival(f"{number} Guards Rocket Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_NOVEMBER_II, printed_page=39,
                           unit_kind="Rocket Artillery", unit_size="Battalion", rifle_ratings=("3", "1", "12"),
                           face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((25, 241323), (28, 241324))),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_NOVEMBER_II,
                           printed_page=40, face=face, rifle_ratings=ratings)
      for name, piece, site, destination, face, ratings in (
          ("223 Reduced Azerbaijani Rifle Division", 241654, KRASNODAR, "Krasnodar QE:2023", "back", ("2", "3", "6")),
          ("393 Reduced Georgian Rifle Division", 241668, ("Map 12", "FB-RE", 13, 20), "Gori RE:0833", "back", ("2", "3", "6")),
          ("395 Reduced Georgian Rifle Division", 241669, TBILISI, "Tbilisi RE:1132", "back", ("2", "3", "6")),
          ("407 Reduced Georgian Rifle Division", 241676, ("Map 12", "FB-RE", 16, 17), "Akhaltsikhe RE:0530", "back", ("2", "3", "6")),
          ("406 Reduced Georgian Rifle Division", 241675, ("Map 12", "FB-RE", 19, 22), "Kirovakan RE:1027", "back", ("2", "3", "6")),
          ("231 Reduced Rifle Division", 240507, ("Map 6", "FB-RG", 48, 40), "Kungur RG:2723", "back", ("3", "4", "6")),
          ("415 Rifle Division", 240660, ISHIM, "Ishim SG:3030", "front", ("7", "8", "6")),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_NOVEMBER_II, printed_page=40, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for site, destination, first_number, first_piece in ((ISHIM, "Ishim SG:3030", 41, 240908),
                                                           (ZLATOUST, "Zlatoust SG:0714", 46, 240913))
      for number, piece in enumerate(range(first_piece, first_piece + 5), first_number)),
)
SOVIET_DECEMBER_I = (1941, 12, "I")
DECEMBER_I_ARRIVALS = (
    GrandCampaignArrival("1 Anti-Tank Battalion", "vassal:133:239490", GORKY, "Gorky QG:2708",
                         due=SOVIET_DECEMBER_I, printed_page=41, unit_kind="Anti Tank", unit_size="Battalion",
                         combined_ratings=("1", "6")),
    GrandCampaignArrival("86RB Rifle Regiment", "vassal:133:240935", ZLATOUST, "Zlatoust SG:0714",
                         due=SOVIET_DECEMBER_I, printed_page=41, unit_size="Regiment", combined_ratings=("3", "6")),
    *(GrandCampaignArrival(f"{number} Guards Rocket Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_DECEMBER_I, printed_page=41,
                           unit_kind="Rocket Artillery", unit_size="Battalion", rifle_ratings=("3", "1", "12"),
                           face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((31, 241325), (34, 241326), (37, 241327))),
    *(GrandCampaignArrival(f"{number} VMF Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_DECEMBER_I, printed_page=41, unit_size="Regiment", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination in (
          (61, 241730, ZLATOUST, "Zlatoust SG:0714"), (65, 241734, ZLATOUST, "Zlatoust SG:0714"),
          (72, 241742, ISHIM, "Ishim SG:3030"), (73, 241743, ISHIM, "Ishim SG:3030"),
          (154, 241760, MOSCOW_CORE, "Moscow-Kremlin QG:1003"),
      )),
    *(GrandCampaignArrival(name, f"vassal:133:{piece}", site, destination, due=SOVIET_DECEMBER_I,
                           printed_page=41, face=face, rifle_ratings=ratings)
      for name, piece, site, destination, face, ratings in (
          ("345 Chechen Rifle Division", 241663, ("Map 12", "FB-RE", 5, 30), "Makhachkala RE:1841", "front", ("5", "6", "6")),
          ("404 Reduced Azerbaijani Rifle Division", 241674, ("Map 12", "FB-RE", 16, 40), "Sumgait RE:2830", "back", ("2", "3", "6")),
          ("409 Reduced Armenian Rifle Division", 241678, ("Map 12", "FB-RE", 17, 22), "Stepanavan RE:1029", "back", ("2", "3", "6")),
          ("408 Reduced Armenian Rifle Division", 241677, ("Map 12", "FB-RE", 22, 23), "Yerevan RE:1124", "back", ("2", "3", "6")),
      )),
)
SOVIET_DECEMBER_II = (1941, 12, "II")
DECEMBER_II_ARRIVALS = (
    *(GrandCampaignArrival(f"{name} Army HQ", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_DECEMBER_II, printed_page=42, unit_kind="Army HQ", unit_size="Army / Front",
                           city_scope="major")
      for name, piece in (("Bryansk", 240202), ("Volkhov", 240216))),
    GrandCampaignArrival("1SA Rifle Corps HQ", "vassal:133:240224", None, "Any Great or Major City",
                         due=SOVIET_DECEMBER_II, printed_page=42, city_scope="major"),
    GrandCampaignArrival("319 Reduced Rifle Division", "vassal:133:240586", ("Map 6", "FB-QG", 63, 7), "Balakhna QG:2509",
                         due=SOVIET_DECEMBER_II, printed_page=42, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("2 Anti-Tank Battalion", "vassal:133:239491", GORKY, "Gorky QG:2708",
                         due=SOVIET_DECEMBER_II, printed_page=42, unit_kind="Anti Tank", unit_size="Battalion",
                         combined_ratings=("1", "6")),
    *(GrandCampaignArrival(f"{number} Guards Rocket Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_DECEMBER_II, printed_page=42,
                           unit_kind="Rocket Artillery", unit_size="Battalion", rifle_ratings=("3", "1", "12"),
                           face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((40, 241328), (43, 241329), (46, 241330))),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", ARCHANGELSK, "Archangel QH:1301",
                           due=SOVIET_DECEMBER_II, printed_page=42, unit_size="Regiment", combined_ratings=("3", "6"))
      for number, piece in ((32, 240898), (33, 240899))),
    *(GrandCampaignArrival(f"{number} VMF Rifle Regiment", f"vassal:133:{piece}", ("Map 12", "FB-SE", 16, 53), "Krasnovodsk SE:1130",
                           due=SOVIET_DECEMBER_II, printed_page=42, unit_size="Regiment", rifle_ratings=("3", "4", "6"))
      for number, piece in ((74, 241744), (75, 241745))),
)
JANUARY_I_ARRIVALS = (
    GrandCampaignArrival("3 Anti-Tank Battalion", "vassal:133:239492", GORKY, "Gorky QG:2708",
                         due=SOVIET_JANUARY_I, printed_page=43, unit_kind="Anti Tank", unit_size="Battalion",
                         combined_ratings=("1", "6")),
    GrandCampaignArrival("47A Rifle Corps HQ", "vassal:133:240270", ("Map 12", "FB-RE", 22, 23), "Yerevan RE:1124",
                         due=SOVIET_JANUARY_I, printed_page=43),
    GrandCampaignArrival("8 NKVD Semi-Motorised Rifle Brigade", "vassal:133:241580", VORONEZH, "Voronezh QF:1733",
                         due=SOVIET_JANUARY_I, printed_page=43, unit_size="Brigade", rifle_ratings=("2", "3", "12"),
                         face_descriptors=("Semi Motorized",)),
    GrandCampaignArrival("83TB Armour Regiment", "vassal:133:239692", CHELYABINSK, "Chelyabinsk SG:1414",
                         due=SOVIET_JANUARY_I, printed_page=43, unit_kind="Armour", unit_size="Regiment",
                         rifle_ratings=("5", "4", "16")),
    *(GrandCampaignArrival(f"{number}GRC Guards Rifle Corps HQ", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_JANUARY_I, printed_page=43, unit_kind="Gds Corps HQ", unit_size="Corps", city_scope="major")
      for number, piece in ((1, 241446), (2, 241448))),
    *(GrandCampaignArrival(f"{number} Guards Semi-Motorised Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_JANUARY_I, printed_page=43, unit_kind="Artillery",
                           unit_size="Battalion", combined_ratings=("2", "12"), face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((37, 241303), (38, 241304))),
    *(GrandCampaignArrival(f"{number} Guards Rocket Artillery Battalion", f"vassal:133:{piece}", None,
                           "Any Great or Major City", due=SOVIET_JANUARY_I, printed_page=43,
                           unit_kind="Rocket Artillery", unit_size="Battalion", rifle_ratings=("3", "1", "12"),
                           face_descriptors=("Semi Motorized",), city_scope="major")
      for number, piece in ((49, 241331), (52, 241332), (55, 241333), (58, 241334))),
    *(GrandCampaignArrival(f"{number} Reduced Rifle Division", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_JANUARY_I, printed_page=43, face="back", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination in ((410, 240657, ARCHANGELSK, "Archangel QH:1301"),
                                               (397, 240653, ("Map 9", "FB-RF", 14, 17), "Atkarsk RF:0536"))),
    *(GrandCampaignArrival(f"{number} VMF Rifle Regiment", f"vassal:133:{piece}", ("Map 12", "FB-RE", 3, 16), "Pyatigorsk RE:0443",
                           due=SOVIET_JANUARY_I, printed_page=43, unit_size="Regiment", rifle_ratings=("3", "4", "6"))
      for number, piece in ((68, 241737), (89, 241755), (81, 241750))),
    *(GrandCampaignArrival(f"{number} Semi-Motorised Artillery Regiment", f"vassal:133:{piece}", OKTYABSKOE, "Oktyabskoe SG:2905",
                           due=SOVIET_JANUARY_I, printed_page=43, unit_kind="Artillery", unit_size="Regiment",
                           combined_ratings=("5", "12"), face_descriptors=("Semi Motorized",))
      for number, piece in ((42, 239185), (50, 239189))),
)
SOVIET_JANUARY_II = (1942, 1, "II")
JANUARY_II_ARRIVALS = (
    GrandCampaignArrival("4 Anti-Tank Battalion", "vassal:133:239493", GORKY, "Gorky QG:2708",
                         due=SOVIET_JANUARY_II, printed_page=45, unit_kind="Anti Tank", unit_size="Battalion",
                         combined_ratings=("1", "6")),
    GrandCampaignArrival("423 Reduced Rifle Division", "vassal:133:240663", ISHIM, "Ishim SG:3030",
                         due=SOVIET_JANUARY_II, printed_page=45, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("76 Semi-Motorised Artillery Regiment", "vassal:133:239193", OKTYABSKOE, "Oktyabskoe SG:2905",
                         due=SOVIET_JANUARY_II, printed_page=45, unit_kind="Artillery", unit_size="Regiment",
                         combined_ratings=("5", "12"), face_descriptors=("Semi Motorized",)),
)
SOVIET_FEBRUARY_I = (1942, 2, "I")
FEBRUARY_I_ARRIVALS = (
    GrandCampaignArrival("5 Anti-Tank Battalion", "vassal:133:239494", GORKY, "Gorky QG:2708",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Anti Tank", unit_size="Battalion",
                         combined_ratings=("1", "6")),
    GrandCampaignArrival("69A Rifle Corps HQ", "vassal:133:240292", VORONEZH, "Voronezh QF:1733",
                         due=SOVIET_FEBRUARY_I, printed_page=46),
    GrandCampaignArrival("70A Rifle Corps HQ", "vassal:133:240293", SVERDLOVSK, "Sverdlovsk SG:0825",
                         due=SOVIET_FEBRUARY_I, printed_page=46),
    GrandCampaignArrival("Crimea Army HQ", "vassal:133:240204", KRASNODAR, "Krasnodar QE:2023",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Army HQ", unit_size="Army / Front"),
    GrandCampaignArrival("17KC Kuban Kazakh Cavalry Division", "vassal:133:240145", KRASNODAR, "Krasnodar QE:2023",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Cavalry", combined_ratings=("12", "9")),
    GrandCampaignArrival("14KC Reduced Cavalry Division", "vassal:133:240143", ARCHANGELSK, "Archangel QH:1301",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Cavalry", face="back", rifle_ratings=("5", "4", "9")),
    GrandCampaignArrival("84TB Light Armour Battalion", "vassal:133:239967", STALINGRAD, "Stalingrad RF:0520",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Light Armour", unit_size="Battalion",
                         combined_ratings=("2", "16")),
    GrandCampaignArrival("63TB Armour Regiment", "vassal:133:239680", ("Map 12", "FB-RE", 22, 23), "Yerevan RE:1124",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Armour", unit_size="Regiment", combined_ratings=("5", "18")),
    GrandCampaignArrival("86TB Armour Regiment", "vassal:133:239694", CHELYABINSK, "Chelyabinsk SG:1414",
                         due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Armour", unit_size="Regiment", rifle_ratings=("5", "4", "16")),
    *(GrandCampaignArrival(f"{name} Guards Rifle Corps HQ", f"vassal:133:{piece}", None, destination,
                           due=SOVIET_FEBRUARY_I, printed_page=45, unit_kind="Gds Corps HQ", unit_size="Corps", city_scope=scope)
      for name, piece, scope, destination in (("4GRC", 241451, "pg_ph", "Any city in PG or PH"),
                                               ("3GRC", 241450, "major", "Any Great or Major City"))),
    *(GrandCampaignArrival(f"{number} Guards Semi-Motorised Artillery Battalion", f"vassal:133:{piece}", None, destination,
                           due=SOVIET_FEBRUARY_I, printed_page=45, unit_kind="Artillery", unit_size="Battalion",
                           combined_ratings=("2", "12"), face_descriptors=("Semi Motorized",), city_scope=scope)
      for number, piece, scope, destination in ((40, 241306, "pg_ph", "Any city in PG or PH"),
                                                 (39, 241305, "major", "Any Great or Major City"))),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_FEBRUARY_I, printed_page=45, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("2", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((17, 239372), (167, 239383), (603, 239391))),
    *(GrandCampaignArrival(f"{number} VMF Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_FEBRUARY_I, printed_page=46, unit_size="Regiment", rifle_ratings=("3", "4", "6"))
      for number, piece, site, destination in (
          (82, 241751, ("Map 9", "FB-QE", 52, 8), "Armavir QE:2624"),
          (83, 241752, ("Map 9", "FB-QE", 52, 8), "Armavir QE:2624"),
          (142, 241758, STALINGRAD, "Stalingrad RF:0520"),
          (138, 241757, ASTRAKHAN, "Astrakhan RF:1707"),
          (63, 241732, SVERDLOVSK, "Sverdlovsk SG:0825"),
      )),
    *(GrandCampaignArrival(f"{number} Semi-Motorised Artillery Regiment", f"vassal:133:{piece}", OKTYABSKOE, "Oktyabskoe SG:2905",
                           due=SOVIET_FEBRUARY_I, printed_page=46, unit_kind="Artillery", unit_size="Regiment",
                           combined_ratings=("5", "12"), face_descriptors=descriptors)
      for number, piece, descriptors in ((282, 239304, ("Semi Motorized", "Heavy")), (548, 239253, ("Semi Motorized",)))),
)
SOVIET_FEBRUARY_II = (1942, 2, "II")
FEBRUARY_II_ARRIVALS = (
    GrandCampaignArrival("5GRC Guards Rifle Corps HQ", "vassal:133:241452", None, "Any Great or Major City",
                         due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Gds Corps HQ", unit_size="Corps", city_scope="major"),
    GrandCampaignArrival("41 Guards Semi-Motorised Artillery Battalion", "vassal:133:241307", None, "Any Great or Major City",
                         due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Artillery", unit_size="Battalion",
                         combined_ratings=("2", "12"), face_descriptors=("Semi Motorized",), city_scope="major"),
    GrandCampaignArrival("6 Anti-Tank Battalion", "vassal:133:239495", GORKY, "Gorky QG:2708", due=SOVIET_FEBRUARY_II,
                         printed_page=47, unit_kind="Anti Tank", unit_size="Battalion", combined_ratings=("1", "6")),
    GrandCampaignArrival("15K Don Kazakh Cavalry Brigade", "vassal:133:240105", STALINGRAD, "Stalingrad RF:0520",
                         due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Cavalry", unit_size="Brigade", combined_ratings=("3", "9")),
    GrandCampaignArrival("45A Light AA Battalion", "vassal:133:238962", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="4"),
    GrandCampaignArrival("389 Reduced Rifle Division", "vassal:133:240649", AKTYUBINSK, "Aktyubinsk SF:0735",
                         due=SOVIET_FEBRUARY_II, printed_page=47, face="back", rifle_ratings=("3", "4", "6")),
    *(GrandCampaignArrival(f"{number}SA Militia Construction Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Construction Engineer", unit_size="Regiment",
                           combined_ratings=("0", "4"))
      for number, piece, site, destination in ((7, 241627, KRASNODAR, "Krasnodar QE:2023"),
                                               (8, 241628, TBILISI, "Tbilisi RE:1132"))),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("2", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((408, 239390), (164, 239381), (24, 239374))),
    *(GrandCampaignArrival(f"{number}TB Armour Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Armour", unit_size="Regiment", rifle_ratings=("5", "4", "16"))
      for number, piece, site, destination in ((201, 239771, GORKY, "Gorky QG:2708"),
                                               (100, 239700, CHELYABINSK, "Chelyabinsk SG:1414"))),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_FEBRUARY_II, printed_page=47, unit_kind="Light Armour", unit_size="Battalion", combined_ratings=("2", "16"))
      for number, piece, site, destination in ((94, 239972, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203"),
                                               (169, 240021, STALINGRAD, "Stalingrad RF:0520"))),
)
SOVIET_MARCH_I = (1942, 3, "I")
MARCH_I_ARRIVALS = (
    GrandCampaignArrival("7 Anti-Tank Battalion", "vassal:133:239496", GORKY, "Gorky QG:2708", due=SOVIET_MARCH_I,
                         printed_page=48, unit_kind="Anti Tank", unit_size="Battalion", combined_ratings=("1", "6")),
    GrandCampaignArrival("60A Light AA Battalion", "vassal:133:238966", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_MARCH_I, printed_page=48, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="4"),
    GrandCampaignArrival("399 Reduced Rifle Division", "vassal:133:240654", ISHIM, "Ishim SG:3030", due=SOVIET_MARCH_I,
                         printed_page=48, face="back", rifle_ratings=("3", "4", "6")),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_MARCH_I, printed_page=48, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("2", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((51, 239376), (151, 239378), (161, 239379))),
    *(GrandCampaignArrival(f"{number} Georgian Rifle Division", f"vassal:133:{piece}", TBILISI, "Tbilisi RE:1132",
                           due=SOVIET_MARCH_I, printed_page=48, rifle_ratings=("5", "6", "6"))
      for number, piece in ((414, 241679), (417, 241681))),
    *(GrandCampaignArrival(f"{number}TB Armour Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_I, printed_page=48, unit_kind="Armour", unit_size="Regiment", rifle_ratings=("5", "4", "16"))
      for number, piece, site, destination in ((177, 239757, GORKY, "Gorky QG:2708"),
                                               (90, 239696, STALINGRAD, "Stalingrad RF:0520"))),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_I, printed_page=48, unit_kind="Light Armour", unit_size="Battalion", combined_ratings=("2", "16"))
      for number, piece, site, destination in ((184, 240028, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203"),
                                               (176, 240024, STALINGRAD, "Stalingrad RF:0520"))),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_I, printed_page=48, unit_size="Regiment", combined_ratings=("3", "6"))
      for number, piece, site, destination in ((114, 240950, ZLATOUST, "Zlatoust SG:0714"),
                                               (115, 240951, ZLATOUST, "Zlatoust SG:0714"),
                                               (137, 240971, ISHIM, "Ishim SG:3030"),
                                               (140, 240973, ISHIM, "Ishim SG:3030"))),
)
SOVIET_MARCH_II = (1942, 3, "II")
MARCH_II_ARRIVALS = (
    GrandCampaignArrival("8 Anti-Tank Battalion", "vassal:133:239497", GORKY, "Gorky QG:2708", due=SOVIET_MARCH_II,
                         printed_page=49, unit_kind="Anti Tank", unit_size="Battalion", combined_ratings=("1", "6")),
    GrandCampaignArrival("39A Light AA Battalion", "vassal:133:238958", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_MARCH_II, printed_page=50, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("185TB Armour Regiment", "vassal:133:239762", GORKY, "Gorky QG:2708", due=SOVIET_MARCH_II,
                         printed_page=49, unit_kind="Armour", unit_size="Regiment", rifle_ratings=("5", "4", "16")),
    GrandCampaignArrival("101TB Armour Regiment", "vassal:133:239701", ("Map 12", "FB-RE", 22, 23), "Yerevan RE:1124",
                         due=SOVIET_MARCH_II, printed_page=50, unit_kind="Armour", unit_size="Regiment", combined_ratings=("5", "18")),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_MARCH_II, printed_page=49, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("3", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((171, 239386), (172, 239387), (184, 239389))),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_II, printed_page=page, unit_kind="Light Armour", unit_size="Battalion",
                           combined_ratings=("2", "16"))
      for number, piece, site, destination, page in (
          (91, 239971, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604", 49),
          (87, 239969, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203", 50),
          (137, 240000, KRASNODAR, "Krasnodar QE:2023", 50),
          (134, 239998, SARATOV, "Saratov RF:0734", 50), (135, 239999, SARATOV, "Saratov RF:0734", 50),
          (182, 240027, STALINGRAD, "Stalingrad RF:0520", 50),
      )),
    *(GrandCampaignArrival(f"{name} Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_II, printed_page=page, unit_size="Regiment", combined_ratings=("3", "6"))
      for name, piece, site, destination, page in (
          ("157RB", 240988, GORKY, "Gorky QG:2708", 49),
          ("121RB", 240957, SARATOV, "Saratov RF:0734", 50), ("123RB", 240958, SARATOV, "Saratov RF:0734", 50),
          ("116RB", 240952, ZLATOUST, "Zlatoust SG:0714", 50), ("117RB", 240953, ZLATOUST, "Zlatoust SG:0714", 50),
          ("87RB Turkmen", 241635, AKTYUBINSK, "Aktyubinsk SF:0735", 50),
      )),
    *(GrandCampaignArrival(f"{name} Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MARCH_II, printed_page=50, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for name, piece, site, destination in (
          ("130RB", 240965, ZLATOUST, "Zlatoust SG:0714"), ("131RB", 240966, ZLATOUST, "Zlatoust SG:0714"),
          ("89RB Uzbek", 241636, AKTYUBINSK, "Aktyubinsk SF:0735"), ("229RB", 240995, ISHIM, "Ishim SG:3030"),
      )),
)
SOVIET_APRIL_I = (1942, 4, "I")
APRIL_I_ARRIVALS = (
    GrandCampaignArrival("OMSBON-2", "vassal:133:241586", None, "Any Moscow city hex",
                         due=SOVIET_APRIL_I, printed_page=51, unit_kind="Commando/Special Forces",
                         unit_size="Regiment", combined_ratings=("1", "6"), city_sites=MOSCOW_HEXES),
    GrandCampaignArrival("114TB Armour Regiment", "vassal:133:239707", GORKY, "Gorky QG:2708",
                         due=SOVIET_APRIL_I, printed_page=51, unit_kind="Armour", unit_size="Regiment",
                         rifle_ratings=("5", "4", "16")),
    GrandCampaignArrival("13TC Reduced Armour Division", "vassal:133:239869", STALINGRAD, "Stalingrad RF:0520",
                         due=SOVIET_APRIL_I, printed_page=51, unit_kind="Armour", face="back", rifle_ratings=("8", "7", "16")),
    GrandCampaignArrival("44sd Port Engineer Brigade", "vassal:133:241106", BAKU, "Baku RE:2929",
                         due=SOVIET_APRIL_I, printed_page=51, unit_kind="Port Engineer", unit_size="Brigade",
                         combined_ratings=("0", "4")),
    GrandCampaignArrival("41A Light AA Battalion", "vassal:133:238959", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_APRIL_I, printed_page=51, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="4"),
    *(GrandCampaignArrival(f"{number} Anti-Tank Battalion", f"vassal:133:{piece}", GORKY, "Gorky QG:2708",
                           due=SOVIET_APRIL_I, printed_page=51, unit_kind="Anti Tank", unit_size="Battalion",
                           combined_ratings=("1", "6"))
      for number, piece in ((9, 239498), (10, 239499))),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_APRIL_I, printed_page=51, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("3", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((165, 239382), (170, 239385), (175, 239388))),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_I, printed_page=51, unit_kind="Light Armour", unit_size="Battalion",
                           combined_ratings=("2", "16"))
      for number, piece, site, destination in (
          (98, 239973, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203"),
          (193, 240032, SARATOV, "Saratov RF:0734"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_I, printed_page=51, unit_size="Regiment", combined_ratings=("3", "6"))
      for site, destination, regiments in (
          (GORKY, "Gorky QG:2708", ((256, 240999), (257, 241000))),
          (SARATOV, "Saratov RF:0734", ((118, 240954), (119, 240955), (134, 240969), (136, 240970))),
          (ZLATOUST, "Zlatoust SG:0714", ((124, 240959), (125, 240960))),
          (ISHIM, "Ishim SG:3030", ((144, 240976), (145, 240977), (146, 240978), (149, 240981))),
      )
      for number, piece in regiments),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_I, printed_page=51, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for number, piece, site, destination in (
          (161, 240991, GORKY, "Gorky QG:2708"),
          (147, 240979, ISHIM, "Ishim SG:3030"), (148, 240980, ISHIM, "Ishim SG:3030"),
      )),
)
SOVIET_APRIL_II = (1942, 4, "II")
APRIL_II_ARRIVALS = (
    GrandCampaignArrival("1 Anti-Tank Regiment", "vassal:133:239500", GORKY, "Gorky QG:2708",
                         due=SOVIET_APRIL_II, printed_page=52, unit_kind="Anti Tank", unit_size="Regiment",
                         combined_ratings=("3", "6")),
    GrandCampaignArrival("416 Reduced Azerbaijani Rifle Division", "vassal:133:241680", ("Map 12", "FB-RE", 16, 40),
                         "Sumgait RE:2830", due=SOVIET_APRIL_II, printed_page=52, face="back", rifle_ratings=("2", "3", "6")),
    *(GrandCampaignArrival(f"{number}GRC Guards Rifle Corps HQ", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_APRIL_II, printed_page=52, unit_kind="Gds Corps HQ", unit_size="Corps", city_scope="major")
      for number, piece in ((6, 241454), (7, 241455), (8, 241456))),
    *(GrandCampaignArrival(f"{number} Mortar Battalion", f"vassal:133:{piece}", None, "Any Great or Major City",
                           due=SOVIET_APRIL_II, printed_page=52, unit_kind="Mortar", unit_size="Battalion",
                           combined_ratings=("3", "6"), city_scope="major", distinct_city=True)
      for number, piece in ((111, 239377), (162, 239380), (169, 239384))),
    *(GrandCampaignArrival(f"{number}TB Armour Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_II, printed_page=52, unit_kind="Armour", unit_size="Regiment",
                           rifle_ratings=("5", "4", "16"))
      for number, piece, site, destination in (
          (160, 239747, GORKY, "Gorky QG:2708"), (117, 239710, CHELYABINSK, "Chelyabinsk SG:1414"),
      )),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_II, printed_page=52, unit_kind="Light Armour", unit_size="Battalion",
                           combined_ratings=("2", "16"))
      for number, piece, site, destination in (
          (158, 240015, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604"),
          (191, 240031, TBILISI, "Tbilisi RE:1132"),
          (106, 239976, ("Map 6", "FB-SG", 46, 51), "Sverdlovsk SG:0825"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_II, printed_page=52, unit_size="Regiment", combined_ratings=("3", "6"))
      for number, piece, site, destination in (
          (104, 240940, GORKY, "Gorky QG:2708"), (105, 240941, GORKY, "Gorky QG:2708"),
          (126, 240961, SARATOV, "Saratov RF:0734"), (127, 240962, SARATOV, "Saratov RF:0734"),
          (150, 240982, AKTYUBINSK, "Aktyubinsk SF:0735"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_APRIL_II, printed_page=52, unit_size="Regiment", rifle_ratings=("2", "3", "6"))
      for number, piece, site, destination in (
          (103, 240939, KRASNODAR, "Krasnodar QE:2023"), (153, 240985, AKTYUBINSK, "Aktyubinsk SF:0735"),
      )),
)
SOVIET_MAY_I = (1942, 5, "I")
MAY_I_ARRIVALS = (
    GrandCampaignArrival("1bTB Armour Regiment", "vassal:133:239620", ("Map 5", "FB-PG", 47, 73), "Leningrad PG:2225",
                         due=SOVIET_MAY_I, printed_page=53, unit_kind="Armour", unit_size="Regiment",
                         rifle_ratings=("5", "4", "16")),
    GrandCampaignArrival("53A Rifle Corps HQ", "vassal:133:240276", ("Map 12", "FB-RE", 22, 23), "Yerevan RE:1124",
                         due=SOVIET_MAY_I, printed_page=53),
    GrandCampaignArrival("4KC Cavalry Division", "vassal:133:240132", AKTYUBINSK, "Aktyubinsk SF:0735",
                         due=SOVIET_MAY_I, printed_page=53, unit_kind="Cavalry", combined_ratings=("9", "9")),
    GrandCampaignArrival("203 Rifle Division", "vassal:133:240485", ("Map 12", "FB-QE", 2, 6), "Maikop QE:2420",
                         due=SOVIET_MAY_I, printed_page=53, rifle_ratings=("7", "8", "6")),
    GrandCampaignArrival("69A Light AA Battalion", "vassal:133:238967", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_MAY_I, printed_page=53, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("2 Anti-Tank Regiment", "vassal:133:239502", GORKY, "Gorky QG:2708",
                         due=SOVIET_MAY_I, printed_page=53, unit_kind="Anti Tank", unit_size="Regiment",
                         combined_ratings=("3", "6")),
    GrandCampaignArrival("151RB Rifle Regiment", "vassal:133:240983", ZLATOUST, "Zlatoust SG:0714",
                         due=SOVIET_MAY_I, printed_page=53, unit_size="Regiment", rifle_ratings=("2", "3", "6")),
    *(GrandCampaignArrival(f"{number}TB Armour Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MAY_I, printed_page=53, unit_kind="Armour", unit_size="Regiment",
                           rifle_ratings=("5", "4", "16"))
      for number, piece, site, destination in (
          (170, 239754, GORKY, "Gorky QG:2708"), (118, 239711, CHELYABINSK, "Chelyabinsk SG:1414"),
      )),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MAY_I, printed_page=53, unit_kind="Light Armour", unit_size="Battalion",
                           combined_ratings=("2", "16"))
      for number, piece, site, destination in (
          (179, 240026, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604"),
          (159, 240016, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203"),
          (140, 240001, KRASNODAR, "Krasnodar QE:2023"),
          (153, 240012, SARATOV, "Saratov RF:0734"), (151, 240010, TBILISI, "Tbilisi RE:1132"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MAY_I, printed_page=53, unit_size="Regiment", combined_ratings=("3", "6"))
      for site, destination, regiments in (
          (GORKY, "Gorky QG:2708", ((106, 240942), (109, 240945))),
          (SARATOV, "Saratov RF:0734", ((120, 240956),)),
          (TBILISI, "Tbilisi RE:1132", ((9, 240873), (11, 240875), (155, 240986))),
          (ZLATOUST, "Zlatoust SG:0714", ((128, 240963), (129, 240964), (152, 240984))),
      )
      for number, piece in regiments),
)
SOVIET_MAY_II = (1942, 5, "II")
MAY_II_ARRIVALS = (
    GrandCampaignArrival("96 Reduced Rifle Division", "vassal:133:240392", ("Map 9", "FB-QF", 42, 3), "Rostov QF:2009",
                         due=SOVIET_MAY_II, printed_page=54, face="back", rifle_ratings=("3", "4", "6")),
    GrandCampaignArrival("70A Light AA Battalion", "vassal:133:238968", ("Map 6", "FB-RG", 55, 31), "Izhevsk RG:1916",
                         due=SOVIET_MAY_II, printed_page=54, unit_kind="Light Antiaircraft", unit_size="Battalion",
                         combined_ratings=("1", "12"), face_descriptors=("Semi Motorized",), aa_rating="1"),
    GrandCampaignArrival("180TB Armour Regiment", "vassal:133:239759", STALINGRAD, "Stalingrad RF:0520",
                         due=SOVIET_MAY_II, printed_page=54, unit_kind="Armour", unit_size="Regiment",
                         rifle_ratings=("5", "4", "16")),
    GrandCampaignArrival("3 Anti-Tank Regiment", "vassal:133:239504", GORKY, "Gorky QG:2708",
                         due=SOVIET_MAY_II, printed_page=54, unit_kind="Anti Tank", unit_size="Regiment",
                         combined_ratings=("3", "6")),
    GrandCampaignArrival("41A Rifle Corps HQ", "vassal:133:240264", ("Map 6", "FB-SG", 56, 72), "Novolshimskoye SG:2915",
                         due=SOVIET_MAY_II, printed_page=55),
    GrandCampaignArrival("109RB Kazakh Rifle Regiment", "vassal:133:241642", AKTYUBINSK, "Aktyubinsk SF:0735",
                         due=SOVIET_MAY_II, printed_page=55, unit_size="Regiment", combined_ratings=("3", "6")),
    *(GrandCampaignArrival(f"{number}TB Light Armour Battalion", f"vassal:133:{piece}", site, destination,
                           due=SOVIET_MAY_II, printed_page=54, unit_kind="Light Armour", unit_size="Battalion",
                           combined_ratings=("2", "16"))
      for number, piece, site, destination in (
          (196, 240034, ("Map 5", "FB-QG", 68, 97), "Orekhovo-Zuyevo QG:1604"),
          (156, 240014, ("Map 5", "FB-QG", 69, 93), "Balashikha QG:1203"),
      )),
    *(GrandCampaignArrival(f"{number}RB Rifle Regiment", f"vassal:133:{piece}", GORKY, "Gorky QG:2708",
                           due=SOVIET_MAY_II, printed_page=54, unit_size="Regiment", combined_ratings=("3", "6"))
      for number, piece in ((110, 240946), (112, 240948), (113, 240949))),
)
ARRIVALS_BY_DATE = {DUE: ARRIVALS, SOVIET_JULY_I: JULY_I_ARRIVALS,
                    SOVIET_JULY_II: (*JULY_II_ARRIVALS, *JULY_II_CITY_ARRIVALS),
                    SOVIET_AUGUST_I: (*AUGUST_I_ARRIVALS, *AUGUST_I_CITY_ARRIVALS),
                    SOVIET_AUGUST_II: AUGUST_II_ARRIVALS,
                    SOVIET_SEPTEMBER_I: SEPTEMBER_I_ARRIVALS,
                    SOVIET_SEPTEMBER_II: (*SEPTEMBER_II_ARRIVALS, *SEPTEMBER_II_LIGHT_ARMOUR_CHOICES, RIGA_NKVD_FALLBACK),
                    SOVIET_OCTOBER_I: OCTOBER_I_ARRIVALS,
                    SOVIET_OCTOBER_II: OCTOBER_II_ARRIVALS,
                    SOVIET_NOVEMBER_I: NOVEMBER_I_ARRIVALS,
                    SOVIET_NOVEMBER_II: NOVEMBER_II_ARRIVALS,
                    SOVIET_DECEMBER_I: DECEMBER_I_ARRIVALS,
                    SOVIET_DECEMBER_II: DECEMBER_II_ARRIVALS,
                    SOVIET_JANUARY_I: JANUARY_I_ARRIVALS,
                    SOVIET_JANUARY_II: JANUARY_II_ARRIVALS,
                    SOVIET_FEBRUARY_I: FEBRUARY_I_ARRIVALS,
                    SOVIET_FEBRUARY_II: FEBRUARY_II_ARRIVALS,
                    SOVIET_MARCH_I: MARCH_I_ARRIVALS,
                    SOVIET_MARCH_II: MARCH_II_ARRIVALS,
                    SOVIET_APRIL_I: APRIL_I_ARRIVALS,
                    SOVIET_APRIL_II: APRIL_II_ARRIVALS,
                    SOVIET_MAY_I: MAY_I_ARRIVALS,
                    SOVIET_MAY_II: MAY_II_ARRIVALS}


def grand_campaign_play(view):
    return (
        bool(view.board_records) and not view.history_blocked()
        and not view.campaign_metadata.get("scenario_title")
        and view.campaign_metadata.get("opening_setup", {}).get("stage") == "complete"
    )


def soviet_initial_phase(view):
    return (grand_campaign_play(view) and phasing_side(view.turn_state) == "allied"
            and view.movement_window()[2] in ARRIVAL_WINDOWS)


def current_date(view):
    turn = view.turn_state
    return turn["year"], turn["month"], turn["half"]


def available(view):
    return soviet_initial_phase(view) and current_date(view) == DUE


def riga_axis_control_at_arrival_cutoff(view, entries):
    """Recover Riga's control at the transition out of the September I Soviet Initial Phase."""
    owner = view.hexes.get(RIGA, {}).get("owner_side")
    units = {uid: unit for uid, unit in view.units.items() if unit.get("hex_key") == RIGA}
    for entry in reversed(entries):
        if entry["kind"] == "turn_advance":
            before = entry["payload"]["before_turn"]
            after = entry["payload"]["after_turn"]
            phase = current_substep(before)["substep_id"]
            if ((before["year"], before["month"], before["half"]) == SOVIET_SEPTEMBER_I
                    and phasing_side(before) == "allied" and phase in ARRIVAL_WINDOWS
                    and current_substep(after)["substep_id"] not in ARRIVAL_WINDOWS):
                if owner not in ("axis", "allied"):
                    return False
                controller, claimant = view.assess_hex_occupation(
                    RIGA, units_by_id=units, owner_override=owner,
                    window=[before["game_turn"], before["player_turn_index"], phase],
                )
                return (controller or claimant or owner) == "axis"
        for change in ownership_changes(entry):
            if tuple(change["key"]) == RIGA:
                owner = change["before"]
        for change in counter_changes(entry):
            before = change["before"]
            if before and tuple(before.get("hex_key") or ()) == RIGA:
                units[change["unit_id"]] = {**before, "hex_key": RIGA}
            else:
                units.pop(change["unit_id"], None)
    return False


def pending_arrivals(view):
    if not soviet_initial_phase(view):
        return ()
    due = ARRIVALS_BY_DATE.get(current_date(view), ())
    if not due:
        return ()
    history = view.action_history
    entries = history["entries"][:history["cursor"]]
    used = {unit["type_id"] for unit in view.units.values()}
    for entry in entries:
        if entry["kind"] == "turn_advance":
            used.update(loss["type_id"] for loss in entry["payload"].get("lost_reinforcements", ()))
        if entry["kind"] == "reinforcement_arrival":
            row = entry["payload"]
            arrived = arrival_counter(row, row["counter_changes"][0])
            if arrived:
                used.add(arrived["type_id"])
    return tuple(arrival for arrival in due if arrival.type_id not in used
                 and (arrival != RIGA_NKVD_FALLBACK or riga_axis_control_at_arrival_cutoff(view, entries)))


def fixed_ground_arrival_losses(view, after):
    """R16a 16.A.1.a. An unplaced fixed arrival cannot appear in enemy-owned territory."""
    if not soviet_initial_phase(view) or current_substep(after)["substep_id"] in ARRIVAL_WINDOWS:
        return []
    date = current_date(view)
    alternatives = {arrival.type_id for due, arrivals in ARRIVALS_BY_DATE.items() if due > date for arrival in arrivals}
    definitions = view.load_unit_definitions_lookup()
    losses = []
    for arrival in pending_arrivals(view):
        definition = definitions.get(arrival.type_id, {})
        if (not arrival.site or arrival.linked_withdrawal or arrival.city_sites or arrival.city_scope
                or arrival.type_id in alternatives or definition.get("review_status") != "Verified"
                or definition.get("counter_category") != "Ground unit"
                or view.hexes.get(arrival.site, {}).get("owner_side") != "axis"):
            continue
        losses.append({"type_id": arrival.type_id, "name": arrival.name, "site": list(arrival.site),
                       "reference": arrival.schedule()["reference"]})
    return losses


def pending_readiness(view):
    if not soviet_initial_phase(view):
        return ()
    history = view.action_history
    recorded = {(entry["payload"]["opening_id"], tuple(entry["payload"]["due"]))
                for entry in history["entries"][:history["cursor"]]
                if entry["kind"] == OB_NAVAL_READINESS}
    return tuple(order for order in READINESS_ORDERS
                 if order.due == current_date(view) and order.history_key not in recorded)


def due_cavalry_disbands(view):
    if (not soviet_initial_phase(view) or current_date(view) != SOVIET_JULY_II
            or view.movement_window()[2] != "initial_administration"):
        return set()
    history = view.action_history
    return JULY_II_CAVALRY_DISBAND.keys() - retired_ob_types(history["entries"][:history["cursor"]])


def pending_cavalry_disbands(view):
    due = due_cavalry_disbands(view)
    return {uid: f"Permanently disband {JULY_II_CAVALRY_DISBAND[unit['type_id']]} · receive 1½ Inf and ½ Arm SRP"
            for uid, unit in view.units.items() if unit["type_id"] in due and unit.get("hex_key") is not None}


def pending_absent_cavalry(view):
    due = due_cavalry_disbands(view)
    present = {unit["type_id"] for unit in view.units.values()}
    return {f"Retire absent {name} · no SRP award": type_id for type_id, name in JULY_II_CAVALRY_DISBAND.items()
            if type_id in due and type_id not in present}


def cavalry_disband_record(view, type_id):
    return {"side": "allied", "nation": "soviet union", "service": "red army", "type_id": type_id,
            "date": list(SOVIET_JULY_II), "player_turn": view.movement_window()[:2],
            "reference": JULY_II_DISBAND_REFERENCE, "ruling": JULY_II_DISBAND_REFERENCE}


def retire_absent_cavalry(view, type_id):
    if type_id not in pending_absent_cavalry(view).values():
        raise ValueError("Choose an absent 6K or 36K brigade in the Soviet July II Initial Administration.")
    append_event(view.action_history, OB_CAVALRY_DISBAND, cavalry_disband_record(view, type_id),
                 f"Absent {JULY_II_CAVALRY_DISBAND[type_id]} retired · no SRP award")
    view.history_changed.emit()


def disband_cavalry(view, uid, theatre):
    if uid not in pending_cavalry_disbands(view):
        raise ValueError("Choose an in-play 6K or 36K cavalry counter in the Soviet July II Initial Administration.")
    before = view.units[uid]
    definition = view.load_unit_definitions_lookup().get(before["type_id"], {})
    if (definition.get("review_status") != "Verified" or definition.get("unit_type") != "Cavalry"
            or definition.get("unit_size") != "Brigade" or nationality_key(definition.get("nationality") or "") != "soviet union"
            or view.campaign_unit_side(definition) != "allied" or before.get("naval_cargo") or before.get("mission")):
        raise ValueError("Disband the verified Soviet cavalry brigade when it has no active mission or cargo assignment.")
    if sum(unit["type_id"] == before["type_id"] for unit in view.units.values()) != 1:
        raise ValueError("Review duplicate instances of this cavalry brigade before disbanding it.")
    theatre = nationality_key(theatre)
    if not theatre or theatre == NATIONAL_SRP_POOL:
        raise ValueError("Enter the theatre replacement pool receiving the disbanded brigade's SRPs.")
    change = {"unit_id": uid, "before": before, "after": None}
    append_event(view.action_history, OB_CAVALRY_DISBAND, {
        **cavalry_disband_record(view, before["type_id"]), "theatre": theatre, "counter_change": change,
    }, f"{JULY_II_CAVALRY_DISBAND[before['type_id']]} disbanded · 1½ Infantry and ½ Armour SRP")
    view.apply_combat_counter_snapshots([change], "after", {})
    view.stack_changed.emit()
    view.history_changed.emit()


def pending_november_withdrawals(view):
    if (not soviet_initial_phase(view) or current_date(view) != SOVIET_NOVEMBER_I
            or view.movement_window()[2] != "initial_administration"):
        return {}
    history = view.action_history
    retired = retired_ob_types(history["entries"][:history["cursor"]])
    present = {unit["type_id"] for unit in view.units.values()}
    choices = {}
    for uid, unit in view.units.items():
        type_id = unit["type_id"]
        if type_id not in NOVEMBER_I_WITHDRAWALS or type_id in retired or unit.get("hex_key") is None:
            continue
        name = NOVEMBER_I_WITHDRAWALS[type_id]
        label = (f"Disband {name} NKVD Police · receive 1½ Infantry SRP"
                 if type_id in NOVEMBER_I_POLICE else f"Remove {name} from play")
        choices[label] = type_id, uid
    for type_id, name in NOVEMBER_I_WITHDRAWALS.items():
        if type_id not in present and type_id not in retired:
            choices[f"Retire absent {name} · no SRP award"] = type_id, None
    return choices


def apply_november_withdrawal(view, type_id, uid, theatre=None):
    choices = pending_november_withdrawals(view)
    label = next((label for label, choice in choices.items() if choice == (type_id, uid)), None)
    if label is None:
        raise ValueError("Choose a listed withdrawal in the Soviet November I Initial Administration.")
    service, reference = november_withdrawal_source(type_id)
    record = {"side": "allied", "nation": "soviet union", "service": service, "type_id": type_id,
              "date": list(SOVIET_NOVEMBER_I), "player_turn": view.movement_window()[:2],
              "reference": reference, "ruling": reference}
    if uid is not None:
        before = view.units[uid]
        definition = view.load_unit_definitions_lookup().get(type_id, {})
        unit_type = "Security" if type_id in NOVEMBER_I_POLICE else "Construction Engineer"
        if (not verified_soviet_ground(definition) or definition.get("unit_type") != unit_type
                or definition.get("unit_size") != "Regiment"
                or nationality_key(definition.get("service") or "") != service
                or view.campaign_unit_side(definition) != "allied" or before.get("naval_cargo") or before.get("mission")):
            raise ValueError("Withdraw the verified Soviet regiment when it has no active mission or cargo assignment.")
        if sum(unit["type_id"] == type_id for unit in view.units.values()) != 1:
            raise ValueError("Review duplicate instances of this regiment before withdrawing it.")
        record["counter_change"] = {"unit_id": uid, "before": before, "after": None}
        if type_id in NOVEMBER_I_POLICE:
            record["theatre"] = nationality_key(theatre or "")
    append_event(view.action_history, OB_NOVEMBER_WITHDRAWAL, record, label)
    if uid is not None:
        view.apply_combat_counter_snapshots([record["counter_change"]], "after", {})
        view.stack_changed.emit()
    view.history_changed.emit()


def pending_mech_conversions(view):
    if (not soviet_initial_phase(view) or current_date(view) < SOVIET_JULY_II
            or view.movement_window()[2] != "initial_administration"):
        return {}
    return {f"Convert {JULY_II_MECH_SOURCES[unit['type_id']]} Mechanised Division": uid
            for uid, unit in view.units.items() if unit["type_id"] in JULY_II_MECH_SOURCES and unit.get("hex_key") is not None}


def mech_conversion_targets(view):
    history = view.action_history
    used = {unit["type_id"] for unit in view.units.values()}
    used.update(entry["payload"]["counter_change"]["after"]["type_id"]
                for entry in history["entries"][:history["cursor"]] if entry["kind"] == OB_MECH_CONVERSION)
    return {f"{number} Semi-Motorised Rifle Regiment": type_id for type_id, number in JULY_II_MECH_TARGETS.items()
            if type_id not in used}


def on_map_conversion_zoi(view, uid, site, definitions):
    before = view.units[uid]
    terrain = view.map_definitions.get(site, {})
    if (view.ground_supply_status(before) not in ("General", "Offensive") or not AirMission(view).friendly_owned(site, "allied")
            or not terrain_component_verified(terrain) or terrain.get("surface") not in ("Land", "Mixed land/water")
            or any(before.get(field) for field in ("entrained", "mission", "naval_cargo"))):
        raise ValueError("Convert a free-to-operate unit in supply on verified friendly terrain.")
    level = view.get_hex_ezoi_level(site, "allied")
    if level == "None":
        return {}
    if level not in ("Full", "Reduced"):
        raise ValueError("Review the hex's enemy ZOI before converting the unit.")
    other_units = []
    for other_id, unit in view.units.items():
        if other_id == uid or unit.get("hex_key") != site or unit.get("entrained"):
            continue
        definition = definitions.get(unit["type_id"], {})
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
                or view.campaign_unit_side(definition, unit) != "allied"):
            continue
        try:
            face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
            if ground_unit_is_support(ground_face_type(definition, face)):
                continue
            faces = definition.get("faces", {})
            status = faces.get(face, {}).get("status")
            if status not in ("Full strength", "Reduced"):
                continue
            full = next((key for key, profile in faces.items() if profile.get("status") == "Full strength"), None)
            if full is None:
                continue
            cost = chart_cost(definition, full, view.combat_stacking_points(definition, full, unit["name"]))
        except ValueError:
            continue
        if cost:
            srp = sum(cost.values()) / (2 if status == "Reduced" else 1)
            if srp > 0:
                other_units.append({"unit_id": other_id, "srp": str(srp)})
    if sum(to_fraction(row["srp"]) for row in other_units) < 2:
        raise ValueError("In enemy ZOI, verify at least 2 SRP of other friendly non-support units in the conversion hex.")
    return {"level": level, "other_units": other_units}


def convert_mech(view, uid, target_id, theatre, ruling):
    if uid not in pending_mech_conversions(view).values() or target_id not in mech_conversion_targets(view).values():
        raise ValueError("Choose an eligible Soviet conversion and an unused rifle regiment during Initial Administration.")
    before = view.units[uid]
    site = before["hex_key"]
    definitions = view.load_unit_definitions_lookup()
    source, target = definitions.get(before["type_id"], {}), definitions.get(target_id, {})
    face = identified_face(before, before.get("face_assignment") or source, view.counter_project_dir)
    source_face = source.get("faces", {}).get(face, {})
    source_ratings = source.get("ground", {}).get(face, {})
    target_face = target.get("faces", {}).get("front", {})
    target_ratings = target.get("ground", {}).get("front", {})
    if (not verified_soviet_ground(source) or source.get("unit_type") != "Mechanised" or source.get("unit_size") != "Division"
            or source_face.get("status") != "Reduced" or "Semi Motorized" not in (source_face.get("descriptors") or ())
            or (source_ratings.get("combat_strength"), source_ratings.get("movement")) != ("6", "12")):
        raise ValueError("Use the verified reduced 6–12 semi-motorised Mechanised Division face listed in the OB.")
    if (not verified_soviet_ground(target) or target.get("unit_type") != "Infantry" or target.get("unit_size") != "Regiment"
            or target_face.get("status") != "Full strength" or "Semi Motorized" not in (target_face.get("descriptors") or ())
            or tuple(target_ratings.get(key) for key in ("attack", "defense", "movement")) != ("2", "3", "12")):
        raise ValueError("Use the verified 2–3–12 semi-motorised Rifle Regiment face listed in the OB.")
    zoi = on_map_conversion_zoi(view, uid, site, definitions)
    theatre = nationality_key(theatre)
    if not theatre or theatre == NATIONAL_SRP_POOL or not ruling.strip():
        raise ValueError("Record the theatre pool and the reviewed line of supply to a replacement source.")
    assignment = {key: target.get(key) for key in ("front_image", "back_image", "back_appearance", "blank_back_color")}
    validate_assignment(assignment)
    name = f"{JULY_II_MECH_TARGETS[target_id]} Semi-Motorised Rifle Regiment"
    after = {**before, "type_id": target_id, "name": name, "active_face": "front",
             "face_assignment": assignment, "image_path": assignment["front_image"]}
    pixmap = face_pixmap(after, view.counter_project_dir)
    change = {"unit_id": uid, "before": before, "after": after}
    append_event(view.action_history, OB_MECH_CONVERSION, {
        "side": "allied", "nation": "soviet union", "service": "red army", "theatre": theatre,
        "date": list(current_date(view)), "player_turn": view.movement_window()[:2],
        "reference": JULY_II_MECH_REFERENCE, "ruling": ruling.strip(), "counter_change": change,
        **({"zoi": zoi} if zoi else {}),
    }, f"{before['name']} converted to {name} · ½ Armour SRP next Soviet Initial Administration")
    view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()


def pending_engineer_conversions(view):
    if (not soviet_initial_phase(view) or current_date(view) < SOVIET_NOVEMBER_I
            or view.movement_window()[2] != "initial_administration"):
        return {}
    history = view.action_history
    retired = retired_ob_types(history["entries"][:history["cursor"]])
    definitions = view.load_unit_definitions_lookup()
    choices = {}
    for uid, unit in view.units.items():
        type_id = unit["type_id"]
        battalion = REVERSIBLE_ENGINEERS.get(type_id, type_id)
        if battalion not in NOVEMBER_I_ENGINEERS or battalion in retired or unit.get("hex_key") is None:
            continue
        definition = definitions.get(type_id, {})
        try:
            face = identified_face(unit, unit.get("face_assignment") or definition, view.counter_project_dir)
        except ValueError:
            continue
        if face == ("front" if battalion == type_id else "back"):
            number, _ = NOVEMBER_I_ENGINEERS[battalion]
            choices[f"Convert {number} Combat Engineer Battalion · spend ½ Infantry SRP"] = uid
    return choices


def convert_engineer(view, uid, theatre, ruling):
    if uid not in pending_engineer_conversions(view).values():
        raise ValueError("Choose a listed engineer battalion in Soviet Initial Administration from November I onward.")
    before = view.units[uid]
    type_id = before["type_id"]
    battalion = REVERSIBLE_ENGINEERS.get(type_id, type_id)
    number, target_id = NOVEMBER_I_ENGINEERS[battalion]
    definitions = view.load_unit_definitions_lookup()
    source, target = definitions.get(type_id, {}), definitions.get(target_id, {})
    face = "front" if type_id == battalion else "back"
    for definition, side, strength, size in ((source, face, "(1)", "II"), (target, "front", "1", "III")):
        ratings = definition.get("ground", {}).get(side, {})
        printed_size = definition.get("faces", {}).get(side, {}).get("printed_size_status") or ""
        if (not verified_soviet_ground(definition) or ground_face_type(definition, side) != "Combat Engineer"
                or definition.get("service") != "Red Army" or printed_size.strip("[]") != size
                or (ratings.get("combat_strength"), ratings.get("movement")) != (strength, "6")):
            raise ValueError("Review the listed (1)–6 battalion and 1–6 regiment faces in Unit Editor.")
    if sum(unit["type_id"] in (battalion, target_id) for unit in view.units.values()) != 1:
        raise ValueError("Review the duplicate engineer formation before converting it.")
    site = before["hex_key"]
    zoi = on_map_conversion_zoi(view, uid, site, definitions)
    theatre, ruling = nationality_key(theatre), ruling.strip()
    if theatre in ("", "unknown", NATIONAL_SRP_POOL) or not ruling:
        raise ValueError("Record the theatre pool and the reviewed line of supply to a replacement source.")
    assignment = {key: target.get(key) for key in ("front_image", "back_image", "back_appearance", "blank_back_color")}
    validate_assignment(assignment)
    name = f"{number} Combat Engineer Regiment"
    after = {**before, "type_id": target_id, "name": name, "active_face": "front",
             "face_assignment": assignment, "image_path": assignment["front_image"]}
    pixmap = face_pixmap(after, view.counter_project_dir)
    change = {"unit_id": uid, "before": before, "after": after}
    append_event(view.action_history, OB_ENGINEER_CONVERSION, {
        "side": "allied", "nation": "soviet union", "service": "red army", "theatre": theatre,
        "date": list(current_date(view)), "player_turn": view.movement_window()[:2], "battalion_type": battalion,
        "reference": NOVEMBER_I_ENGINEER_REFERENCE, "ruling": ruling, "counter_change": change,
        **({"zoi": zoi} if zoi else {}),
    }, f"{before['name']} converted to {name} · spent ½ Infantry SRP")
    view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()


def pending_naval_commission(view, type_id):
    order = LENINGRAD_COMMISSIONS.get(type_id)
    if (not order or not soviet_initial_phase(view) or tuple(order[1]["due"]) != current_date(view)
            or any(unit["type_id"] == type_id for unit in view.units.values())):
        return False
    history = view.action_history
    return not any(
        entry["kind"] == "reinforcement_arrival"
        and arrival_counter(entry["payload"], entry["payload"]["counter_changes"][0])["type_id"] == type_id
        for entry in history["entries"][:history["cursor"]]
    )


def commission_naval_arrival(view, type_id, parent):
    if not pending_naval_commission(view, type_id):
        raise ValueError("Choose a pending ship during its published Soviet Initial Phase.")
    name, commission = LENINGRAD_COMMISSIONS[type_id]
    if not NavalTaskGroups(view).verified_port(LENINGRAD_PORT, "allied"):
        raise ValueError(f"Commission {name} at the verified friendly Leningrad port.")
    definition = view.load_unit_definitions_lookup().get(type_id, {})
    front = definition.get("front_image")
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
            or view.campaign_unit_side(definition) != "allied"
            or (definition.get("naval", {}).get("front", {}).get("ship_type"),
                definition.get("naval", {}).get("front", {}).get("capacity_code")) != ("DD", "M")
            or not front or front == definition.get("back_image")):
        raise ValueError("Review the published Code M destroyer's front face.")
    area = view.campaign_hex_display_area(LENINGRAD_PORT)
    if area is None:
        raise ValueError("Cannot locate the published Leningrad arrival port.")
    review = review_arrival(view, LENINGRAD_PORT, "allied", "Naval unit", parent)
    if review is None:
        return None
    if not view.select_campaign_point(area.center()) or view.selected_hex_key != LENINGRAD_PORT:
        raise ValueError("Cannot select the published Leningrad arrival port.")
    return view.place_counter({"type_id": type_id, "image_path": front, "name": name},
                              reinforcement={**review, "naval_commission": commission})


def apply_readiness_order(view, order):
    if order not in pending_readiness(view):
        raise ValueError("Choose a pending readiness order during its scheduled Soviet Initial Phase.")
    ships = [ship for ship in view.units.values() if ship.get("opening_entry_id") == order.opening_id]
    if len(ships) != 1:
        raise ValueError("The order needs exactly one copy of the matching at-start destroyer.")
    before = ships[0]
    after = apply_naval_readiness_order(before, order)
    definition = view.load_unit_definitions_lookup().get(order.type_id, {})
    if (definition.get("counter_category") != "Naval unit" or definition.get("review_status") != "Verified"
            or view.campaign_unit_side(definition, before) != "allied"):
        raise ValueError("The order requires a verified Soviet naval counter on the Allied side.")
    if not NavalTaskGroups(view).verified_port(order.site, "allied"):
        raise ValueError(f"{order.port_label} must be a verified, accessible Allied port for this order.")
    uid = before["unit_id"]
    if order.resulting_readiness and SovietNavalMaintenance(view).ledger.ships.get(uid, {}).get("refit"):
        raise ValueError("Complete the destroyer's active gun-lining refit before recording this order.")
    change = {"unit_id": uid, "before": before, "after": after}
    pixmap = face_pixmap(after, view.counter_project_dir)
    append_event(view.action_history, OB_NAVAL_READINESS, {
        "window": view.movement_window(), "site": list(order.site), "side": "allied",
        "due": list(order.due), "opening_id": order.opening_id, "ruling": order.reference,
        "counter_changes": [change],
    }, order.label)
    view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()


URITSKIY_STATUS_LABEL = "Review DD Uritskiy’s transfer to Polyarny"


def show_uritskiy_transfer(parent, status):
    detail = {
        "pending": ("Refit complete at Archangelsk QH:1301. During Naval Movement, choose Hex Stack → Naval Task Groups, "
                    "form or join a group with Uritskiy and sail a reviewed route. Enter FB-PH:2724 for Polyarny."),
        "departed": f"Departure from Archangelsk recorded. Continue sailing to {POLYARNY_LABEL}.",
        "arrived": f"Arrival at {POLYARNY_LABEL} recorded during the scheduled Game Turn.",
        "arrived_late": f"Arrival at {POLYARNY_LABEL} recorded after the scheduled Game Turn.",
    }[status]
    QMessageBox.information(parent, "DD Uritskiy · June II 1941 transfer",
                            f"{detail}\n\nSoviet OB v1.7, printed p. 24 / PDF p. 25")


def arrival_city_name(view, site):
    site = tuple(site)
    for name, core in (("leningrad", LENINGRAD_CORE), ("moscow", MOSCOW_HEXES), ("rostov", ROSTOV_CORE),
                       ("stalingrad", STALINGRAD_CORE)):
        if site in core:
            return name
    return ((view.map_definitions.get(site, {}).get("settlement") or {}).get("name") or "").strip().casefold()


def distinct_arrival_cities(view, arrival):
    history = view.action_history
    cohort = {order.type_id for order in ARRIVALS_BY_DATE[arrival.due] if order.distinct_city}
    used = set()
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] == "reinforcement_arrival":
            row = entry["payload"]
            if row.get("ground_schedule", {}).get("due") != list(arrival.due):
                continue
            counter = arrival_counter(row, row["counter_changes"][0])
            if counter and counter["type_id"] in cohort:
                used.add(arrival_city_name(view, counter["hex_key"]))
    return used


def eligible_arrival_sites(view, arrival):
    air = AirMission(view)
    sites = arrival.city_sites or (arrival.site,)
    if arrival.city_scope in ("major", "soviet_major"):
        sites = sorted(site for site, properties in view.map_definitions.items()
                       if details_component_verified(properties)
                       and (arrival.city_scope == "major"
                            or nationality_key(properties.get("starting_nation") or "") == "soviet union")
                       and (properties.get("settlement") or {}).get("type") in ("Great City", "Major City"))
    elif arrival.city_scope in ("pg", "pg_ph"):
        regions = ("FB-PG", "FB-PH") if arrival.city_scope == "pg_ph" else ("FB-PG",)
        sites = sorted(site for site, properties in view.map_definitions.items()
                       if site[1] in regions and details_component_verified(properties)
                       and (properties.get("settlement") or {}).get("type") in ("Great City", "Major City", "Small City"))
    if arrival.distinct_city:
        used = distinct_arrival_cities(view, arrival) | {""}
        sites = [site for site in sites if arrival_city_name(view, site) not in used]
    return tuple(site for site in sites
                 if view.canonical_hex_key(site) == site and verified_arrival_land(view.map_definitions.get(site, {}))
                 and air.friendly_owned(site, "allied"))


def place_arrival(view, arrival, parent=None, *, site=None):
    if arrival not in pending_arrivals(view):
        raise ValueError("Choose a pending Grand Campaign arrival during its printed Soviet Initial Phase.")
    site = arrival.site if site is None else site
    if site not in eligible_arrival_sites(view, arrival):
        raise ValueError(f"{arrival.destination} must be verified friendly land for this arrival.")
    definition = view.load_unit_definitions_lookup().get(arrival.type_id, {})
    face = arrival.face
    image = definition.get(f"{face}_image")
    opposite = definition.get("back_image" if face == "front" else "front_image")
    rating = definition.get("ground", {}).get(face, {})
    printed_face = definition.get("faces", {}).get(face, {})
    if arrival.rifle_ratings or arrival.combined_ratings:
        kind, size = arrival.unit_kind, arrival.unit_size
        fields = ("attack", "defense", "movement") if arrival.rifle_ratings else ("combat_strength", "movement")
        expected_status = "Reduced" if face == "back" else "Other" if kind == "Port Engineer" else "Full strength"
        matches = (tuple(rating.get(field) for field in fields) == (arrival.rifle_ratings or arrival.combined_ratings)
                   and (face == "front" or definition.get("back_appearance") == "Printed image")
                   and printed_face.get("status") == expected_status
                   and all(item in (printed_face.get("descriptors") or ()) for item in arrival.face_descriptors)
                   and (arrival.aa_rating is None or rating.get("antiaircraft") == arrival.aa_rating))
    elif arrival.linked_withdrawal:
        kind, size = "Static", "Battalion"
        matches = (rating.get("combat_strength"), rating.get("movement")) == ("(1)", "4")
    else:
        kind, size = (arrival.unit_kind, arrival.unit_size) if arrival.unit_kind.endswith(" HQ") else ("Corps HQ", "Corps")
        points = unit_stacking_points(definition, active_face=face)
        matches = points["status"] == "allowed" and to_fraction(points["value"]) == 0
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
            or definition.get("unit_type") != kind or definition.get("unit_size") != size
            or view.campaign_unit_side(definition) != "allied" or not matches
            or not isinstance(image, str) or not image.strip() or image == opposite
            or not (view.counter_project_dir / image).is_file()):
        raise ValueError(f"Review the printed {face} face and installed artwork of {arrival.name}.")
    if arrival.linked_withdrawal:
        view.lenin_withdrawal_snapshot()
    area = view.campaign_hex_display_area(site)
    if area is None:
        raise ValueError(f"Cannot locate {arrival.destination} on the current map.")
    review = review_arrival(view, site, "allied", "Ground unit", parent, type_id=arrival.type_id,
                            published_ground=arrival.schedule())
    if review is None:
        return None
    if not view.select_campaign_point(area.center()) or view.selected_hex_key != site:
        raise ValueError(f"Cannot select the published destination {arrival.destination}.")
    if arrival.linked_withdrawal:
        review["linked_withdrawal"] = arrival.linked_withdrawal
    return view.place_counter({"type_id": arrival.type_id, "image_path": image, "name": arrival.name},
                              reinforcement=review)


def choose_grand_campaign_arrival(view, parent):
    if not grand_campaign_play(view):
        raise ValueError("Use the Grand Campaign arrivals and readiness orders during the Soviet Initial Phase, after opening setup.")
    history = view.action_history
    status = uritskiy_transfer_status(history["entries"][:history["cursor"]])
    choices = {order.label: order for order in (*pending_arrivals(view), *pending_readiness(view))}
    disbands = {label: uid for uid, label in pending_cavalry_disbands(view).items()}
    absent = pending_absent_cavalry(view)
    conversions = pending_mech_conversions(view)
    engineers = pending_engineer_conversions(view)
    withdrawals = pending_november_withdrawals(view)
    choices.update(dict.fromkeys(disbands))
    choices.update(dict.fromkeys(absent))
    choices.update(dict.fromkeys(conversions))
    choices.update(dict.fromkeys(engineers))
    choices.update(dict.fromkeys(withdrawals))
    commissions = {f"Commission {name} · Leningrad": type_id
                   for type_id, (name, _) in LENINGRAD_COMMISSIONS.items() if pending_naval_commission(view, type_id)}
    choices.update(dict.fromkeys(commissions))
    if status:
        choices[URITSKIY_STATUS_LABEL] = None
    if not choices:
        if not soviet_initial_phase(view):
            raise ValueError("Use the Grand Campaign arrivals and readiness orders during the Soviet Initial Phase.")
        raise ValueError("There are no pending reviewed Soviet orders in this Initial Phase.")
    label, accepted = QInputDialog.getItem(parent, "Grand Campaign Arrivals", f"Soviet · {turn_label(view.turn_state)}",
                                           list(choices), editable=False)
    if accepted:
        order = choices[label]
        if label == URITSKIY_STATUS_LABEL:
            show_uritskiy_transfer(parent, status)
        elif label in commissions:
            commission_naval_arrival(view, commissions[label], parent)
        elif label in disbands:
            theatre, accepted = QInputDialog.getText(parent, "Cavalry disbanding", "Receiving Red Army theatre pool")
            if accepted:
                disband_cavalry(view, disbands[label], theatre)
        elif label in absent:
            retire_absent_cavalry(view, absent[label])
        elif label in withdrawals:
            type_id, uid = withdrawals[label]
            theatre = None
            if uid is not None and type_id in NOVEMBER_I_POLICE:
                theatre, accepted = QInputDialog.getText(parent, "Police disbanding", "Receiving NKVD theatre pool")
                if not accepted:
                    return
            apply_november_withdrawal(view, type_id, uid, theatre)
        elif label in conversions:
            targets = mech_conversion_targets(view)
            if not targets:
                raise ValueError("There are no unused rifle regiments for this conversion.")
            target, accepted = QInputDialog.getItem(parent, label, "Resulting regiment", list(targets), editable=False)
            if accepted:
                theatre, accepted = QInputDialog.getText(parent, label, "Receiving Red Army theatre pool")
            if accepted:
                ruling, accepted = QInputDialog.getText(parent, label, "Reviewed supply line to a replacement source")
            if accepted:
                convert_mech(view, conversions[label], targets[target], theatre, ruling)
        elif label in engineers:
            theatre, accepted = QInputDialog.getText(parent, label, "Paying Red Army theatre pool")
            if accepted:
                ruling, accepted = QInputDialog.getText(parent, label, "Reviewed supply line to a replacement source")
            if accepted:
                convert_engineer(view, engineers[label], theatre, ruling)
        elif isinstance(order, ReadinessOrder):
            apply_readiness_order(view, order)
            if order == URITSKIY_ORDER:
                show_uritskiy_transfer(parent, "pending")
        else:
            site = order.site
            if order.city_sites or order.city_scope:
                sites = {view.mapped_hex_reference(key): key for key in eligible_arrival_sites(view, order)}
                if not sites:
                    raise ValueError(f"No verified friendly city hex is available for {order.name}.")
                destination, accepted = QInputDialog.getItem(parent, order.name, "Choose a city hex",
                                                              list(sites), editable=False)
                if not accepted:
                    return
                site = sites[destination]
            place_arrival(view, order, parent, site=site)
