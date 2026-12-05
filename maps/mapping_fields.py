presence = ["Unknown", "Absent", "Present"]

HEXSIDE_CHOICES = {
    "waterway": ("Unknown", "None", "Major River", "Minor River", "Wadi", "Canal", "Full Lake", "Narrow Strait"),
    "navigation": ("Unknown", "Not navigable", "Navigable"),
    "border": ("Unknown", "None", "Internal Border", "International Border", "Future Border"),
}


MOVEMENT_HEXSIDE_FIELDS = ("waterway", "relief", "escarpment", "coastal_cliff", "high_mountain", "fortification", "higher_ground")
SHARED_HEXSIDE_FIELDS = (*MOVEMENT_HEXSIDE_FIELDS, "navigation", "border", "navigable_straight", "sea_ice_line")


def opposite_hexside_value(field, value):
    if field == "higher_ground":
        return {"This hex": "Neighbor hex", "Neighbor hex": "This hex"}.get(value, value)
    return value


def reconcile_hexsides(forward, reverse, fields=SHARED_HEXSIDE_FIELDS):
    """Return consistent features and conflicting fields, facing from the first hex."""
    edge, conflicts = {}, []
    for field in fields:
        values = {"None" if value == "Absent" else value
                  for value in (forward.get(field), opposite_hexside_value(field, reverse.get(field)))
                  if value not in (None, "Unknown", "")}
        if len(values) == 1:
            edge[field] = values.pop()
        elif values:
            conflicts.append(field)
    return edge, tuple(conflicts)


def details_component_verified(properties):
    return "Verified" in (properties.get("review_status"), properties.get("details_review_status"))


def terrain_component_verified(properties):
    return (properties.get("review_status") == "Verified"
            or properties.get("terrain_review_status") == "Verified")


def verified_arrival_land(properties):
    surface = properties.get("surface")
    if terrain_component_verified(properties):
        return surface in ("Land", "Mixed land/water")
    evidence = properties.get("arrival_land_verification_source")
    return (surface in (None, "Unknown", "Land", "Mixed land/water")
            and isinstance(evidence, str) and bool(evidence.strip()))


def inland_water(properties):
    return (properties.get("water_body") == "Inland Lake"
            or properties.get("water_body", "Unknown") == "Unknown" and set(properties.get("terrain") or ()) == {"Lakes"})


def invalidate_terrain_component(previous, updated):
    """Discard terrain-only evidence when the surface or terrain is edited."""
    if previous.get("surface") != updated.get("surface"):
        updated.pop("arrival_land_verification_source", None)
    if (previous.get("surface") != updated.get("surface") or previous.get("water_body", "Unknown") != updated.get("water_body", "Unknown")
            or set(previous.get("terrain") or ()) != set(updated.get("terrain") or ())):
        updated.pop("terrain_review_status", None)
        updated.pop("terrain_component_verification_source", None)
        if previous.get("tec_ruling") == updated.get("tec_ruling"):
            updated.pop("tec_ruling", None)

hex_options = {
    "water_body": ("Water body type", ("Unknown", "Sea", "Inland Lake")),
    "fortification": ("Printed all-approach fort", ("Unknown", "None", "Unimproved Fort", "Improved Fort")),
    "port_fortification" : (
        "Printed port fortification",
        presence,
    ),
    "rocky_coast" : (
        "Rocky coast",
        presence,
    ),
    "reefs" : (
        "Reefs",
        presence,
    ),
    "restricted_waters": (
        "Restricted waters", 
        presence,
    ),
    "navigation_hazard": (
        "Printed navigation hazard",
        presence,
    ),
}

hex_text_fields = {
    "weather_zone": "Printed weather zone reference",
    "sea_zone" : "Printed sea zone reference",
}

side_options = {
    "sea_ice_line": ("Printed sea ice line", ("Unknown", "None", "Winter", "Summer")),
    "relief": (
        "Hill / mountain hexside",
        [
            "Unknown",
            "None",
            "Hill",
            "Wooded Hill",
            "Mountain",
            "Wooded Mountain",
        ],
    ),
    "higher_ground" : (
        "Higher side of escarpment / cliff",
        [
            "Unknown",
            "Level",
            "This hex",
            "Neighbor hex",
        ],
    ),
    "navigable_straight": (
        "Navigable strait",
        presence,
    ),
}

def validate_extra_fields(properties):
    ruling = properties.get("tec_ruling")
    if ruling is not None and (not isinstance(ruling, dict) or not isinstance(ruling.get("row"), str)
                               or not isinstance(ruling.get("source"), str) or not ruling["source"].strip()):
        raise ValueError("An equivalent terrain row requires reviewed source evidence.")
    if not isinstance(properties.get("starting_nation", ""), str):
        raise ValueError("Invalid starting nationality.")

    for field, (_, options) in hex_options.items():
        if properties.get(field, "Unknown") not in options:
            raise ValueError(f"Invalid map field: {field}")

    for field in hex_text_fields:
        if not isinstance(properties.get(field, ""), str):
            raise ValueError(f"Invalid map text field: {field}")

    for values in properties.get("hexsides", {}).values():
        for field, (_, options) in side_options.items():
            if values.get(field, "Unknown") not in options:
                raise ValueError(f"Invalid hexside field: {field}")
