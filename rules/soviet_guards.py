"""Dated Soviet Guards conversions from OB v1.7, printed pp5, 34 and 41."""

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


def soviet_type_id(number):
    return f"vassal:133:{number}"


def guards_due(kind, target):
    if target in GUARDS_JANUARY:
        return (1942, 1, 2)
    if target in ("LaGG-3/4", "IL-2"):
        return (1941, 12, 2)
    return GUARDS_DATES[kind]
