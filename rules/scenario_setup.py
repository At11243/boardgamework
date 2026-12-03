"""Read-only preview of a starting nationality region.

Printed international borders are barriers. The outlined workflow treats
unmarked edges between verified land hexes as open and requires a border.
"""
from collections import deque
from maps.mapping_fields import terrain_component_verified
from rules.sides import nationality_key


def enclosed_water_nation(key, terrain, neighbors):
    """Use a complete ring of painted neighbors, without propagating inferred values."""
    water = terrain.get(key, {})
    if water.get("starting_nation") or water.get("surface") != "Water" or not terrain_component_verified(water):
        return None
    ring = list(neighbors(key))
    if len(ring) != 6 or {side for _, side in ring} != set(range(6)) or len({site for site, _ in ring}) != 6:
        return None
    nations = [terrain.get(site, {}).get("starting_nation", "").strip() for site, _ in ring]
    if nations[0] and all(nationality_key(nation) == nationality_key(nations[0]) for nation in nations):
        return nations[0]
    return None


def preview_national_region(start, terrain, neighbors, *, max_hexes=10000, outlined=False,
                            allow_coast_only=False, through_water=False, painted_boundary=False,
                            report_edge=None, report_unverified=None):
    """Trace six-sided neighbors. An enclave preview can report skipped hexes after verifying closure."""
    def is_land(key):
        props = terrain.get(key, {})
        return terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")

    def verified_surface(key):
        props = terrain.get(key, {})
        return terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water", "Water")

    if not painted_boundary and not through_water and not is_land(start):
        return set(), "Select a terrain-verified land hex."
    if painted_boundary and terrain.get(start, {}).get("starting_nation"):
        return set(), "Click an unassigned hex inside the painted boundary."
    region, pending = {start}, deque([start])
    unverified = {}
    if through_water and not verified_surface(start):
        unverified[start] = (start, None, None)
    marked_border = reached_water = False

    def blocked(key, side, neighbor, reason):
        if report_edge is not None:
            reason += report_edge(key, side, neighbor)
        return set(), reason

    while pending:
        key = pending.popleft()
        links = list(neighbors(key))
        sides = {side for _, side, _ in links}
        if len(links) != 6 or len(sides) != 6:
            missing = next(iter(sorted(set(range(6)) - sides)), None)
            return blocked(key, missing, None, "The region reaches the mapped board edge or an unresolved seam.")
        for neighbor, side, reverse in links:
            other = terrain.get(neighbor, {})
            if painted_boundary:
                if other.get("starting_nation"):
                    marked_border = True
                    continue
            else:
                here = terrain.get(key, {}).get("hexsides", {}).get(str(side), {}).get("border")
                there = other.get("hexsides", {}).get(str(reverse), {}).get("border")
                if "International Border" in (here, there):
                    if any(value not in (None, "Unknown", "International Border") for value in (here, there)):
                        return blocked(key, side, neighbor, "The two hexes disagree about the international border.")
                    marked_border = True
                    continue
                if not through_water and terrain_component_verified(other) and other.get("surface") == "Water":
                    reached_water = True
                    continue
                if not through_water and not is_land(neighbor):
                    return blocked(key, side, neighbor, "The neighboring hex has unresolved land or water terrain.")
                if not outlined and (here in (None, "Unknown") or there in (None, "Unknown")):
                    return blocked(key, side, neighbor, "The neighboring border entry is unresolved.")
            if neighbor not in region:
                if through_water and not verified_surface(neighbor):
                    unverified[neighbor] = (key, side, neighbor)
                region.add(neighbor)
                if len(region) > max_hexes:
                    return set(), (
                        "The painted area is open or too large. Check for gaps in the assigned outline."
                        if painted_boundary else
                        "The enclave outline is open or too large. Check the marked international border for gaps."
                        if through_water else "Region exceeds the preview limit. Review the boundary for gaps."
                    )
                pending.append(neighbor)
    if painted_boundary:
        return (region, "") if marked_border else (set(), "Enclose the blank area with assigned hexes.")
    if through_water:
        if not marked_border:
            return set(), "Mark the international border around the enclave."
        if unverified:
            first = next(iter(unverified.values()))
            if report_unverified is None:
                return blocked(*first, "The enclosed region includes an unverified land or water hex.")
            report_unverified(tuple(unverified))
            if report_edge is not None:
                report_edge(*first)
        land = {key for key in region if is_land(key)}
        if not land and unverified:
            return set(), "The enclosure has no verified land hexes to assign yet."
        return (land, "") if land else (set(), "The enclosure contains water only.")
    if outlined and not marked_border and not (allow_coast_only and reached_water):
        return set(), "Mark an international border or enable coastline-only fills for islands."
    return region, ""
