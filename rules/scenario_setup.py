"""Read-only preview of a starting nationality region.

Printed international borders are barriers. The outlined workflow treats
unmarked edges between verified land hexes as open and requires a border.
"""
from collections import deque
from maps.mapping_fields import terrain_component_verified


def preview_national_region(start, terrain, neighbors, *, max_hexes=10000, outlined=False):
    """Neighbors yields (neighbor, side, reverse_side) for the six hexsides."""
    def is_land(key):
        props = terrain.get(key, {})
        return terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")

    if not is_land(start):
        return set(), "Select a terrain-verified land hex."
    region, pending = {start}, deque([start])
    marked_border = False
    while pending:
        key = pending.popleft()
        links = list(neighbors(key))
        if len(links) != 6 or len({side for _, side, _ in links}) != 6:
            return set(), "The region reaches the mapped board edge or an unresolved seam."
        for neighbor, side, reverse in links:
            here = terrain[key].get("hexsides", {}).get(str(side), {}).get("border")
            other = terrain.get(neighbor, {})
            there = other.get("hexsides", {}).get(str(reverse), {}).get("border")
            if "International Border" in (here, there):
                if any(value not in (None, "Unknown", "International Border") for value in (here, there)):
                    return set(), "Two sides disagree about an international border."
                marked_border = True
                continue
            if terrain_component_verified(other) and other.get("surface") == "Water":
                continue
            if not is_land(neighbor) or (not outlined and (here in (None, "Unknown") or there in (None, "Unknown"))):
                return set(), "A neighboring terrain or border entry is unresolved."
            if neighbor not in region:
                region.add(neighbor)
                if len(region) > max_hexes:
                    return set(), "Region exceeds the preview limit. Review the boundary for gaps."
                pending.append(neighbor)
    if outlined and not marked_border:
        return set(), "Mark the international border before assigning starting nationality."
    return region, ""
