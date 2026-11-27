"""Audit opening placements against reviewed map locations without placing units."""
from collections import defaultdict

from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import printed_hex_number


def review_opening(opening, records):
    by_name, by_reference = defaultdict(list), defaultdict(list)
    verified = set()
    for record in records:
        props = record["properties"]
        key = record["key"]
        if props.get("review_status") == "Verified":
            verified.add(tuple(key))
        settlement = props.get("settlement") or {}
        name = settlement.get("name", "").strip().casefold()
        if name:
            by_name[name].append(key)
        region = next((r for r in barbarossa_grids.get(key[0], {}).get("regions", [])
                       if r["name"] == key[1]), None)
        if region:
            sector = key[1].split("-")[-1]
            reference = f"{sector}:{printed_hex_number(region, key[2], key[3])}"
            by_reference[reference.casefold()].append(key)

    report = []
    for row in opening["placements"]:
        name = row.get("place", "").strip().casefold()
        by_place = by_name.get(name, []) if name else []
        by_hex = by_reference.get(row.get("printed_hex", "").casefold(), [])
        common = [key for key in by_place if key in by_hex]
        if name and row.get("printed_hex"):
            status = "matched" if len(common) == 1 else "review"
        else:
            common = by_place or by_hex
            status = "matched" if len(common) == 1 else "review"
        if status == "matched" and tuple(common[0]) not in verified:
            status = "review"
        if row.get("approximate") or row.get("placement_choice"):
            status = "review"
        report.append({"id": row["id"], "location_status": status,
                       "name_candidates": by_place, "reference_candidates": by_hex,
                       "matched_hex": common[0] if status == "matched" else None})
    return report
