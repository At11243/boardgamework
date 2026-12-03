"""National supply evidence from the original Map 8 and Map 11 artwork."""

from rules.rail import rail_segment


# R16a 15.Q.1 and UICFB p4. Cities spanning multiple hexes
# share their source identity. This is a supported set, not an exhaustive
# national roster except for the two Bulgarian Major Cities.
AXIS_SOURCE_CITIES = {
    "germany": {
        ("Map 8", "FB-OF", 23, 38): ("Gleiwitz", "Major City"),
        ("Map 8", "FB-OF", 23, 39): ("Hindenburg", "Major City"),
        ("Map 8", "FB-OF", 22, 40): ("Bytom", "Major City"),
    },
    "hungary": {
        ("Map 8", "FB-OF", 38, 37): ("Budapest", "Great City"),
        ("Map 8", "FB-OF", 38, 38): ("Budapest", "Great City"),
        ("Map 8", "FB-OF", 42, 40): ("Kecskemet", "Major City"),
        ("Map 8", "FB-OF", 45, 40): ("Szeged", "Major City"),
    },
    "romania": {
        ("Map 11", "FB-PE", 4, 59): ("Bucharest", "Great City"),
        ("Map 11", "FB-PE", 3, 58): ("Bucharest", "Great City"),
        ("Map 11", "FB-PE", 3, 59): ("Bucharest", "Great City"),
        ("Map 8", "FB-PE", 52, 65): ("Galati", "Major City"),
        ("Map 8", "FB-PF", 43, 64): ("Iasi", "Major City"),
    },
    "bulgaria": {
        ("Map 11", "MN-OE", 11, 48): ("Sofia", "Major City"),
        ("Map 11", "FB-PE", 15, 53): ("Plovdiv", "Major City"),
    },
}

# Bytom remained in pre-invasion Germany. Subotica was occupied Yugoslav
# territory in June 1941. These city identities supersede the tile's
# starting nationality only for national source eligibility.
CITY_HOMELAND_OVERRIDES = {
    ("Map 8", "FB-OF", 22, 40): "germany",
    ("Map 8", "FB-OF", 46, 39): "yugoslavia",
}


def _reviewed_route(sites, *, low=(), rivers=()):
    return {
        rail_segment(a, b, "Low Capacity Railway" if index in low else "High Capacity Railway"):
        "river" if index in rivers else "clear"
        for index, (a, b) in enumerate(zip(sites, sites[1:]))
    }


AXIS_SOURCE_CROSSINGS = {
    # Gleiwitz–Bytom through Katowice.
    **_reviewed_route((
        ("Map 8", "FB-OF", 23, 38),
        ("Map 8", "FB-OF", 23, 39),
        ("Map 8", "FB-OF", 23, 40),
        ("Map 8", "FB-OF", 22, 40),
    ), rivers=(2,)),
    # Budapest–Kecskemet through Cegled.
    **_reviewed_route((
        ("Map 8", "FB-OF", 38, 37),
        ("Map 8", "FB-OF", 38, 38),
        ("Map 8", "FB-OF", 38, 39),
        ("Map 8", "FB-OF", 39, 39),
        ("Map 8", "FB-OF", 40, 40),
        ("Map 8", "FB-OF", 41, 39),
        ("Map 8", "FB-OF", 42, 40),
    ), low=(4, 5), rivers=(0, 1)),
    # Kecskemet–Szeged through Subotica.
    **_reviewed_route((
        ("Map 8", "FB-OF", 42, 40),
        ("Map 8", "FB-OF", 43, 39),
        ("Map 8", "FB-OF", 44, 39),
        ("Map 8", "FB-OF", 45, 38),
        ("Map 8", "FB-OF", 46, 39),
        ("Map 8", "FB-OF", 45, 39),
        ("Map 8", "FB-OF", 45, 40),
    ), low=(0, 1, 2, 3, 4, 5)),
    # Bucharest–Galati through Ploesti and Tecuci.
    **_reviewed_route((
        ("Map 11", "FB-PE", 4, 59),
        ("Map 11", "FB-PE", 3, 58),
        ("Map 11", "FB-PE", 2, 58),
        ("Map 11", "FB-PE", 1, 58),
        ("Map 11", "FB-PE", 0, 59),
        ("Map 11", "FB-PE", 0, 60),
        ("Map 11", "FB-PE", 0, 61),
        ("Map 8", "FB-PE", 53, 61),
        ("Map 8", "FB-PE", 52, 62),
        ("Map 8", "FB-PE", 51, 62),
        ("Map 8", "FB-PF", 50, 63),
        ("Map 8", "FB-PF", 50, 64),
        ("Map 8", "FB-PE", 51, 64),
        ("Map 8", "FB-PE", 52, 65),
    ), low=(0,), rivers=(1, 2, 8, 10)),
    # Tecuci–Iasi through Barlad.
    **_reviewed_route((
        ("Map 8", "FB-PF", 50, 64),
        ("Map 8", "FB-PF", 49, 63),
        ("Map 8", "FB-PF", 48, 64),
        ("Map 8", "FB-PF", 47, 64),
        ("Map 8", "FB-PF", 46, 65),
        ("Map 8", "FB-PF", 45, 64),
        ("Map 8", "FB-PF", 44, 64),
        ("Map 8", "FB-PF", 43, 64),
    ), rivers=(6,)),
    # Bucharest east branch.
    **_reviewed_route((
        ("Map 11", "FB-PE", 3, 58),
        ("Map 11", "FB-PE", 3, 59),
    )),
    # Sofia–Plovdiv through Belovo.
    **_reviewed_route((
        ("Map 11", "MN-OE", 11, 48),
        ("Map 11", "MN-OE", 11, 49),
        ("Map 11", "MN-OE", 12, 50),
        ("Map 11", "MN-OE", 13, 50),
        ("Map 11", "FB-PE", 14, 51),
        ("Map 11", "FB-PE", 15, 51),
        ("Map 11", "FB-PE", 15, 52),
        ("Map 11", "FB-PE", 15, 53),
    ), rivers=(0, 3, 6)),
}
