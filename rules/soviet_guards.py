"""Dated Soviet conversions and formations from OB v1.7."""

from rules.soviet_politics import VORONEZH_CORE

GUARDS_CONVERSION = "soviet_guards_conversion"
GUARDS_FORMATION = "soviet_guards_formation"
MOSKVA_GUARDS = ("vassal:133:240170", "vassal:133:241559")
GUARDS_RIFLE = {
    "1": ("vassal:133:241468", "100"), "2": ("vassal:133:241469", "127"),
    "3": ("vassal:133:241470", "153"), "4": ("vassal:133:241471", "161"),
}
GUARDS_AIR = {
    "Yak-1PFA": ("vassal:133:238831", "vassal:133:238908", "F"),
    "Pe-2": ("vassal:133:238854", "vassal:133:238912", "A"),
    "LaGG-3/4": ("vassal:133:238818", "vassal:133:238905", "F"),
    "IL-2": ("vassal:133:238842", "vassal:133:238910", "A"),
}
GUARDS_AIR_COSTS = {"LaGG-3/4": 1}
# Soviet OB v1.7, Jan II 1942, printed p44 / PDF p45.
GUARDS_JANUARY = {
    "13": ("vassal:133:240384", "vassal:133:241480", "back", "87 Rifle Division", None),
    "14": ("vassal:133:241040", "vassal:133:241481", "back", "96 Mountain Division", "FB-QE:2023"),
    "2M": ("vassal:133:240182", "vassal:133:241560", "front", "107m Mechanised Division", None),
}
# Soviet OB v1.7, April I 1942, printed p51 / PDF p52.
GUARDS_APRIL = {
    "24": ("vassal:133:240404", "vassal:133:241491", "back", "111 Rifle Division", None),
}
# Soviet OB v1.7, May II 1942, printed p54 / PDF p55.
GUARDS_MAY = {
    "31": ("vassal:133:240595", "vassal:133:241498", "back", "328 Rifle Division", None),
}
GUARDS_FIXED_RIFLE = {**GUARDS_JANUARY, **GUARDS_APRIL, **GUARDS_MAY}
GUARDS_FIXED_RIFLE_SCHEDULE = {
    **dict.fromkeys(GUARDS_JANUARY, ((1942, 1, 2), 44)),
    **dict.fromkeys(GUARDS_APRIL, ((1942, 4, 1), 51)),
    **dict.fromkeys(GUARDS_MAY, ((1942, 5, 2), 54)),
}
GUARDS_DATES = {"ground": (1941, 9, 2), "air": (1941, 12, 1)}
GUARDS_PHASES = {"ground": "initial_administration", "air": "initial_air_and_naval_coop"}

# Soviet OB v1.7, printed pp42, 43 and 50 / PDF pp43, 44 and 51.
GUARDS_FORMATIONS = {
    "3gkc-formation": {"label": "Form 3rd Guards Cavalry Corps", "date": (1941, 12, 2), "page": 42,
                       "sources": ("240099", "240104"), "extra_cavalry": 2, "targets": ("241431",), "artillery": "0"},
    "2tb-3tb": {"label": "Convert 8TB and 9TB to Guards 2TB and 3TB", "date": (1942, 1, 1), "page": 43,
                "sources": ("239630", "239629"), "extra_cavalry": 0, "targets": ("241398", "241399"), "artillery": "0"},
}
for number, source in ((1, 241425), (2, 241428), (3, 241431)):
    GUARDS_FORMATIONS[f"{number}gkc-artillery"] = {
        "label": f"Add artillery to {number} Guards Cavalry Corps", "date": (1942, 4, 1), "page": 50,
        "sources": (str(source),), "extra_cavalry": 0, "targets": (str(source + 1),), "artillery": "1/2",
    }

# Soviet OB v1.7, April I 1942, printed p51 / PDF p52.
TANK_CORPS_FORMATIONS = {
    "2tc-formation": {
        "label": "Form reduced 2nd Tank Corps at Balashikha", "date": (1942, 4, 1), "page": 51,
        "site": ("Map 5", "FB-QG", 69, 93), "sources": ("239640",),
        "armour_face_aliases": ("239913",), "extra_cavalry": 0, "targets": ("239851",),
        "infantry": "1/2", "target_face": "back", "target_ratings": ("8", "7", "16"),
    },
    "4tc-formation": {
        "label": "Form 4th Tank Corps at Voronezh", "date": (1942, 4, 1), "page": 51,
        "site": VORONEZH_CORE[0], "sources": ("239665", "239667"),
        "armour_face_aliases": ("239939", "239941"), "extra_cavalry": 0, "targets": ("239856",),
        "infantry": "1",
    },
    "22tc-formation": {
        "label": "Form 22nd Tank Corps in a QF city", "date": (1942, 4, 1), "page": 51,
        "city_sheet": "FB-QF", "sources": ("239634", "239656", "239726"),
        "armour_face_aliases": (None, "239930", None), "extra_cavalry": 0, "targets": ("239883",),
        "infantry": "1",
    },
    "23tc-formation": {
        "label": "Form 23rd Tank Corps in a QF city", "date": (1942, 4, 1), "page": 51,
        "city_sheet": "FB-QF", "sources": ("239627", "239723", "239724"),
        "armour_face_aliases": ("239900", "239994", "239995"), "extra_cavalry": 0, "targets": ("239884",),
        "infantry": "1",
    },
    # Soviet OB v1.7, May II 1942, printed p54 / PDF p55.
    "6tc-formation": {
        "label": "Form 6th Tank Corps at Gorky", "date": (1942, 5, 2), "page": 54,
        "site": ("Map 6", "FB-QG", 64, 9), "sources": ("239643", "239700"),
        "armour_face_aliases": ("239916", None), "extra_cavalry": 0, "targets": ("239859",),
        "infantry": "1",
    },
}
# Soviet OB v1.7, printed pp51–55 / PDF pp52–56.
ROCKET_FORMATIONS = {}
for date, page, battalions in (
        ((1942, 4, 1), 51, ((25, 241323), (28, 241324))),
        ((1942, 4, 2), 52, ((31, 241325),)),
        ((1942, 5, 1), 53, ((37, 241327), (40, 241328))),
        ((1942, 5, 2), 54, ((43, 241329), (46, 241330))),
        ((1942, 6, 1), 55, ((49, 241331), (52, 241332), (55, 241333))),
):
    for number, piece in battalions:
        ROCKET_FORMATIONS[f"rocket-{number}"] = {
            "label": f"Expand {number} Guards Rocket Battalion to {number}+ Regiment",
            "date": date, "page": page, "sources": (str(piece),), "targets": (str(piece),), "extra_cavalry": 0,
            "rocket_faces": {f"vassal:133:{piece}": "back", f"vassal:133:{piece + 20}": "front"},
        }
ROCKET_FORMATION_TYPES = frozenset(type_id for spec in ROCKET_FORMATIONS.values() for type_id in spec["rocket_faces"])
SOVIET_FORMATIONS = {**GUARDS_FORMATIONS, **TANK_CORPS_FORMATIONS, **ROCKET_FORMATIONS}


def soviet_type_id(number):
    return f"vassal:133:{number}"


def formation_source_matches(spec, index, unit):
    if faces := spec.get("rocket_faces"):
        face = "back" if unit.get("active_face") == "back" else "front"
        return unit["type_id"] in faces and face != faces[unit["type_id"]]
    primary = unit["type_id"] == soviet_type_id(spec["sources"][index])
    aliases = spec.get("armour_face_aliases")
    if not aliases:
        return primary
    alias = aliases[index]
    return ((primary and unit.get("active_face") != "back")
            or (alias is not None and unit["type_id"] == soviet_type_id(alias) and unit.get("active_face") == "back"))


def formation_target(spec, index, source):
    if faces := spec.get("rocket_faces"):
        return source["type_id"], faces[source["type_id"]]
    return soviet_type_id(spec["targets"][index]), spec.get("target_face", "front")


def guards_due(kind, target):
    if target in GUARDS_FIXED_RIFLE_SCHEDULE:
        return GUARDS_FIXED_RIFLE_SCHEDULE[target][0]
    if target in ("LaGG-3/4", "IL-2"):
        return (1941, 12, 2)
    return GUARDS_DATES[kind]
