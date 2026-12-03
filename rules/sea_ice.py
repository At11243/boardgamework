"""Ground movement and survival on sea ice (R16a 3.B.5.b.v, p17 / PDF p19)."""

ICE_CONDITIONS = {
    "Water": {"full": "Full sea ice with no neighboring unfrozen water",
              "edge": "Full sea ice next to unfrozen water", "open": "Unfrozen water"},
    "Mixed land/water": {"coastal": "Sea ice in this coastal hex", "open": "Unfrozen water in this coastal hex"},
}
FULL_ICE = frozenset(("full", "edge"))
ICE_MOVEMENT_PHASES = ("movement_ground_and_air", "pursuit_movement")


def ice_survives(die):
    """C16 p11 Success Table, with no listed DRM for remaining on ice."""
    if type(die) is not int or not 1 <= die <= 10:
        raise ValueError("Sea-ice survival uses one D10.")
    return die > 6


def coastal_crossings(origin, neighbors, surface, conditions, *, assault=None, evacuating=False):
    """Yield complete paths as (destination, hexside, base ice-entry MP) legs."""
    coast = conditions.get(origin)
    origin_surface = surface(origin)
    def full_ice(key):
        return (conditions.get(key) == "full" and surface(key) == "Water"
                and all(conditions.get(adjacent) != "open" for adjacent, _ in neighbors(key)))

    def landfalls(key, count):
        for destination, side in neighbors(key):
            if destination != origin and (surface(destination) == "Land" or
                    count < 2 and surface(destination) == "Mixed land/water" and conditions.get(destination) == "coastal"):
                yield destination, side, None

    if origin_surface == "Water" and coast in FULL_ICE:
        if evacuating:
            for landfall in landfalls(origin, 1):
                yield (landfall,)
            # A second full hex may be crossed only along the same stretch of coast.
            coastal = {key for key, _, _ in landfalls(origin, 1)}
            coast_reach = coastal | {near for key in coastal for near, _ in neighbors(key)}
            for second, side in neighbors(origin):
                if full_ice(second) and any(key in coast_reach for key, _ in neighbors(second)):
                    for landfall in landfalls(second, 2):
                        yield (second, side, 3), landfall
        return
    if origin_surface != "Land" and (origin_surface != "Mixed land/water" or coast != "coastal"):
        return
    shore_ice = int(origin_surface == "Mixed land/water")
    nearby_shore = {origin, *(key for key, _ in neighbors(origin) if surface(key) == "Land" or
                             (surface(key) == "Mixed land/water" and conditions.get(key) == "coastal"))}
    for first, first_side in neighbors(origin):
        if not full_ice(first):
            continue
        first_leg = (first, first_side, 4)
        if assault and assault(first):
            yield (first_leg,)
        for landfall in landfalls(first, 1 + shore_ice):
            yield first_leg, landfall
        if shore_ice:
            continue
        for second, side in neighbors(first):
            if full_ice(second) and any(key in nearby_shore for key, _ in neighbors(second)):
                if assault and assault(second):
                    yield first_leg, (second, side, 3)
                for landfall in landfalls(second, 2):
                    yield first_leg, (second, side, 3), landfall
