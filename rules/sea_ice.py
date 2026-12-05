"""Ground movement and survival on sea ice (R16a 3.B.5.b.v, p17 / PDF p19)."""

ICE_CONDITIONS = {
    "Water": {"full": "Full sea ice with no neighboring unfrozen water",
              "edge": "Full sea ice next to unfrozen water", "open": "Unfrozen water"},
    "Mixed land/water": {"coastal": "Sea ice in this coastal hex", "open": "Unfrozen water in this coastal hex"},
}
FULL_ICE = frozenset(("full", "edge"))
ICE_MOVEMENT_PHASES = ("movement_ground_and_air", "pursuit_movement")
REGIONAL_ICE_NAMES = {
    "arctic": "Arctic Ocean", "baltic": "Baltic Sea", "azov": "Taganrog Gulf", "caspian": "Caspian Sea",
}


def seasonal_ice_eligibility(region, direction, month, half, weather, *, previously_advanced=False,
                             previously_retreated=False, arctic_entry_confirmed=False, arctic_entry=None):
    """Check the dated and climatic triggers, R16a 3.B.5.c–f and i–j."""
    if region not in REGIONAL_ICE_NAMES or direction not in ("advance", "retreat"):
        raise ValueError("Choose a Barbarossa sea ice region and an operation.")
    if weather.get("temperature") not in ("H", "C", "F") or "snow" not in weather:
        raise ValueError("Confirm the weather in the climate zone on the printed ice boundary.")
    if direction == "retreat":
        if region == "arctic":
            if not 4 <= month <= 10 or (weather["snow"] and not previously_retreated):
                raise ValueError("Arctic retreat starts in the first snow-free turn after March.")
        elif not 3 <= month <= 11 or (weather["temperature"] == "F" and not previously_retreated):
            raise ValueError("Regional retreat starts in the first non-freezing turn after February.")
        return
    if previously_retreated:
        raise ValueError("Advance cannot restart after this season's retreat.")
    if region == "arctic":
        if month not in (10, 11, 12, 1, 2, 3, 4):
            raise ValueError("Arctic ice advances from October through April.")
        if arctic_entry not in (None, "on_map", "off_map"):
            raise ValueError("Review whether the Arctic ice enters from a boundary on or off the displayed map.")
        if previously_advanced:
            return
        early = month in (10, 11, 12)
        if (arctic_entry == "on_map" or arctic_entry is None and early) and not weather["snow"]:
            raise ValueError("The Arctic advance requires snow at the reviewed boundary.")
        if arctic_entry != "on_map" and early and not arctic_entry_confirmed:
            raise ValueError("Early off-map arrival requires confirmation that ice first reached the Barents winter line last Game Turn.")
    elif month == 10 or (month == 11 and half != "II") or weather["temperature"] != "F":
        raise ValueError("Advance starts no earlier than November II and requires Freezing at the winter ice boundary.")


def seasonal_ice_dice(region):
    return "2D10" if region == "baltic" else "1D10"


def seasonal_ice_allowance(region, direction, month, result):
    """Return allowance and its printed unit. Arctic fronts use reviewed rows."""
    if region == "baltic":
        return result, "markers"
    if region != "arctic":
        return result // 2, "markers"
    if direction == "advance":
        if month in (10, 11):
            return (0 if result <= 3 else 1 if result <= 7 else 2), "rows"
        return (0 if result == 1 else 1 if result == 2 else 2 if result <= 6 else 3), "rows"
    if month in (4, 5):
        return (1, "rows") if result <= 3 else (2, "markers")
    return (1, "rows") if result == 1 else (2 if result <= 4 else 3, "markers")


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
