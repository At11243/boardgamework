"""Reviewed campaign sea geography, with no assumptions about unreviewed cells."""
import json
from functools import cache
from pathlib import Path

from maps.mapping_fields import details_component_verified, terrain_component_verified


@cache
def sea_geometry():
    path = Path(__file__).resolve().parent.parent / "data" / "sea_zone_geometry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise ValueError("Unsupported reviewed sea-zone geometry format.")
    return data


def reviewed_sea_zone(site, properties):
    if (not terrain_component_verified(properties)
            or properties.get("surface") not in ("Water", "Mixed land/water")
            or properties.get("water_body") == "Inland Lake"):
        return None
    return next((zone for zone in sea_geometry()["zones"]
                 if any(tuple(row["site"]) == site for row in zone["sites"])), None)


def printed_ice_line(site, properties):
    if terrain_component_verified(properties) and properties.get("surface") in ("Water", "Mixed land/water"):
        known = next((row for row in sea_geometry()["ice_lines"] if tuple(row["site"]) == site), None)
        if known:
            return known
        if details_component_verified(properties):
            kinds = {side.get("sea_ice_line") for side in properties.get("hexsides", {}).values()} & {"Winter", "Summer"}
            if len(kinds) == 1:
                return {"type": kinds.pop(), "source": "Reviewed terrain editor hexside."}
    return None
