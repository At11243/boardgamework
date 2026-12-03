presence = ["Unknown", "Absent", "Present"]

HEXSIDE_CHOICES = {
    "waterway": ("Unknown", "None", "Major River", "Minor River", "Wadi", "Canal"),
    "navigation": ("Unknown", "Not navigable", "Navigable"),
    "border": ("Unknown", "None", "Internal Border", "International Border", "Future Border"),
}


def terrain_component_verified(properties):
    return (properties.get("review_status") == "Verified"
            or properties.get("terrain_review_status") == "Verified")


def invalidate_terrain_component(previous, updated):
    """Discard terrain-only evidence when the surface or terrain is edited."""
    if (previous.get("surface") != updated.get("surface")
            or set(previous.get("terrain") or ()) != set(updated.get("terrain") or ())):
        updated.pop("terrain_review_status", None)
        updated.pop("terrain_component_verification_source", None)

hex_options = {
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
