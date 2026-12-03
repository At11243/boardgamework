"""Swedish source sites and reviewed rail crossings on the original Map 5."""

from rules.rail import rail_segment


# R16a 17.C.9.e.iv, printed p155 / PDF p157, names these six distinct places.
SWEDISH_SOURCES = {
    ("Map 5", "FB-OG", 46, 44): "Stockholm",
    ("Map 5", "FB-OG", 47, 44): "Huddinge",
    ("Map 5", "HP-C", 63, 28): "Malmö",
    ("Map 5", "HP-C", 51, 27): "Göteborg",
    ("Map 5", "FB-OG", 45, 37): "Örebro",
    ("Map 5", "FB-OG", 49, 38): "Norrköping",
}

# UICFB p4 and the printed crossings via Södertälje, Flen, Katrineholm and Kumla.
_SOUTHERN_MAIN_LINE = (
    (46, 44), (47, 44), (47, 43), (47, 42), (47, 41),
    (47, 40), (47, 39), (48, 39), (49, 39), (49, 38),
)
_OREBRO_BRANCH = ((47, 39), (46, 39), (46, 38), (46, 37), (45, 37))
_WEST_COAST = (
    (51, 27), (52, 28), (53, 28), (54, 28), (55, 28), (56, 29), (57, 29),
    (58, 29), (59, 28), (60, 28), (60, 29), (60, 30), (60, 31), (61, 30),
    (61, 29), (62, 29), (63, 28),
)
_WESTERN_MAIN_LINE = (
    ("HP-C", 51, 27), ("HP-C", 51, 28), ("HP-C", 51, 29), ("HP-C", 50, 30),
    ("HP-C", 50, 31), ("HP-C", 50, 32), ("HP-C", 49, 32), ("HP-C", 49, 33),
    ("HP-B", 48, 34), ("HP-B", 47, 34), ("HP-B", 46, 35), ("FB-OG", 47, 35),
    ("FB-OG", 46, 36), ("FB-OG", 46, 37), ("FB-OG", 45, 37),
)
SWEDISH_SOURCE_CROSSINGS = {
    rail_segment(("Map 5", "FB-OG", *start), ("Map 5", "FB-OG", *end), "High Capacity Railway"):
    "river" if index == len(route) - 2 else "clear"
    for route in (_SOUTHERN_MAIN_LINE, _OREBRO_BRANCH)
    for index, (start, end) in enumerate(zip(route, route[1:]))
}
SWEDISH_SOURCE_CROSSINGS.update({
    rail_segment(("Map 5", "HP-C", *start), ("Map 5", "HP-C", *end),
                 "Low Capacity Railway" if index < 9 else "High Capacity Railway"):
    "river" if index == 15 else "clear"
    for index, (start, end) in enumerate(zip(_WEST_COAST, _WEST_COAST[1:]))
})
SWEDISH_SOURCE_CROSSINGS.update({
    rail_segment(("Map 5", *start), ("Map 5", *end), "High Capacity Railway"):
    "river" if index == len(_WESTERN_MAIN_LINE) - 2 else "clear"
    for index, (start, end) in enumerate(zip(_WESTERN_MAIN_LINE, _WESTERN_MAIN_LINE[1:]))
})

# R16a 17.C.9.d.i locates the gauge handoff at Tornio. Map 5 shows its
# bridge to Haparanda as the first broad-gauge link out of Sweden.
HAPARANDA = ("Map 5", "FB-PH", 15, 60)
TORNIO = ("Map 5", "FB-PH", 15, 61)
TORNIO_RAIL_TYPE = "Broad Gauge Low Cap RR"
TORNIO_CROSSING = rail_segment(HAPARANDA, TORNIO, TORNIO_RAIL_TYPE)

# Map 5 and UICFB p4. Stockholm–Uppsala is double-line standard gauge.
# The inland route via Gävle, Ockelbo, Ånge, Bräcke, Sollefteå,
# Vännäs and Boden is single-line standard gauge through Haparanda.
_NORTHERN_MAIN_LINE = (
    ("FB-OG", 46, 44), ("FB-OG", 45, 44), ("FB-OG", 44, 44), ("FB-OG", 43, 43),
    ("FB-OG", 42, 44), ("FB-OG", 41, 44), ("FB-OG", 41, 43), ("FB-OG", 40, 44),
    ("FB-OG", 39, 43), ("FB-OG", 38, 43), ("FB-OG", 37, 42), ("FB-OG", 36, 42),
    ("FB-OG", 35, 42), ("FB-OG", 34, 42), ("FB-OG", 33, 41), ("FB-OG", 32, 42),
    ("FB-OG", 31, 41), ("FB-OG", 30, 41), ("FB-OG", 29, 41), ("FB-OG", 28, 41),
    ("FB-OG", 27, 41), ("FB-OG", 26, 42), ("FB-OG", 26, 43), ("FB-OG", 26, 44),
    ("FB-OG", 26, 45), ("FB-OG", 25, 45), ("FB-OG", 25, 46), ("FB-OG", 25, 47),
    ("FB-OG", 25, 48), ("FB-OG", 24, 49),
    ("FB-OG", 23, 49), ("FB-OG", 23, 50), ("FB-PG", 24, 51), ("FB-OG", 22, 51),
    ("FB-PH", 22, 51), ("HP-B", 20, 51), ("FB-PH", 21, 51), ("FB-PH", 20, 52),
    ("FB-PH", 19, 51), ("FB-PH", 18, 52), ("FB-PH", 17, 52), ("FB-PH", 16, 53),
    ("FB-PH", 15, 53), ("FB-PH", 15, 54), ("FB-PH", 14, 55), ("FB-PH", 14, 56),
    ("FB-PH", 13, 56), ("FB-PH", 13, 57), ("FB-PH", 14, 58), ("FB-PH", 13, 58),
    ("FB-PH", 14, 59), ("FB-PH", 14, 60), ("FB-PH", 15, 60),
)
_NORTHERN_HIGH_CAPACITY_LINKS = 3
_NORTHERN_BRIDGES = {23, 25, 39, 43, 45, 49}
SWEDISH_NORTHERN_CROSSINGS = {
    rail_segment(("Map 5", *start), ("Map 5", *end),
                 "High Capacity Railway" if index < _NORTHERN_HIGH_CAPACITY_LINKS else "Low Capacity Railway"):
    "river" if index + 1 in _NORTHERN_BRIDGES else "clear"
    for index, (start, end) in enumerate(zip(_NORTHERN_MAIN_LINE, _NORTHERN_MAIN_LINE[1:]))
}
SWEDISH_NORTHERN_CROSSINGS[rail_segment(("Map 5", "FB-OG", 25, 48), ("Map 5", "FB-OG", 26, 49),
                                      "Low Capacity Railway")] = "clear"
# Count the low-capacity links on the main line and the additional border link.
STOCKHOLM_TORNIO_LOW_RAIL = len(_NORTHERN_MAIN_LINE) - _NORTHERN_HIGH_CAPACITY_LINKS

# Four saved links near Vännäs use a broad-gauge label. Preserve those
# records and their history keys and apply the printed gauge in supply checks.
SWEDISH_SAVED_GAUGE_CONFLICTS = {
    rail_segment(("Map 5", *start), ("Map 5", *end), "Broad Gauge Low Cap RR")
    for start, end in zip(_NORTHERN_MAIN_LINE[30:34], _NORTHERN_MAIN_LINE[31:35])
}
