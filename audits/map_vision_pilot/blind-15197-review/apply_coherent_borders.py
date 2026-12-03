"""Save individually read terrain, ordinary borders and empty transport."""
import argparse
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PySide6.QtGui import QImage, QImageReader
from apply_sample_transport import ROOT, atomic, editor_neighbor, encoded
from apply_woods_borders import INTERNAL, INTERNATIONAL, border_profiles, border_widths, future_border_pattern
from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.review_training import edge_id
from audit_tools.terrain import crop_hex, region_for, rgb_array
from maps.artwork_symbols import blue_ink, components
from maps.hex_model import hex_center, hex_vertices
from maps.mapping_fields import validate_extra_fields
from rapid_map_reviewer import canonical_hex_key


SOURCE = "native_coherent_border_20261128"
MANIFEST = ROOT / "border-coherent-manifest.json"
FUTURE = "Future Border"
BATCH_STEM = "campaign-review-20261127-blind-15197-"
BACKUP_STEM = "before-blind-15197-"
WATERWAYS = {"Wadi", "Minor River", "Major River", "Canal"}


def water_widths(pixels, key, panel):
    grid = region_for(key)["grid"]
    center = np.array(hex_center(grid, *key[2:]))
    vertices = np.array(hex_vertices(grid, *center)) - center
    origin = np.array((((panel - 1) % 8) * 170 + 85, ((panel - 1) // 8) * 205 + 88))
    widths = []
    for start, end in zip(vertices, np.roll(vertices, -1, axis=0)):
        delta = end - start
        perpendicular = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
        samples = origin + start + np.linspace(.18, .82, 19)[None, :, None] * delta
        samples = samples + np.arange(-19, 20)[:, None, None] * perpendicular
        x, y = np.rint(samples).astype(int).transpose(2, 0, 1)
        rgb = pixels[y, x]
        teal = np.abs(rgb.astype(np.int16) - (110, 144, 122)).max(axis=2) <= 10
        blue = blue_ink(rgb) & (rgb[:, :, 0] < 110)
        widths.append((int(np.median(teal.sum(axis=0))), int(np.median(blue.sum(axis=0)))))
    return widths


def longest_blue_bank_spans(pixels, key, panel):
    """Measure connected blue ink along each side to distinguish isolated dots."""
    grid = region_for(key)["grid"]
    center = np.array(hex_center(grid, *key[2:]))
    origin = np.array((((panel - 1) % 8) * 170 + 85, ((panel - 1) // 8) * 205 + 88))
    vertices = np.array(hex_vertices(grid, *center)) - center + origin
    spans = []
    for a, b in zip(vertices, np.roll(vertices, -1, axis=0)):
        delta = b - a
        unit = delta / np.linalg.norm(delta)
        normal = np.array((-unit[1], unit[0]))
        x0, y0 = np.floor(np.minimum(a,b) - 21).astype(int)
        x1, y1 = np.ceil(np.maximum(a,b) + 21).astype(int)
        left, top = ((panel - 1) % 8) * 170, ((panel - 1) // 8) * 205
        x0, y0 = max(x0,left+3), max(y0,top)
        x1, y1 = min(x1,left+167), min(y1,top+176)
        y, x = np.ogrid[y0:y1, x0:x1]
        along = (x-a[0])*unit[0] + (y-a[1])*unit[1]
        across = (x-a[0])*normal[0] + (y-a[1])*normal[1]
        strip = pixels[y0:y1,x0:x1]
        blue = blue_ink(strip) & (strip[...,0] < 110)
        blue &= (along >= 1) & (along <= np.linalg.norm(delta)-1) & (np.abs(across) <= 18)
        spans.append(max((float(np.ptp(along[points[:,0],points[:,1]]))
                          for points in components(blue)), default=0))
    return spans


def high_mountain_sides(pixels, key, panel):
    grid = region_for(key)["grid"]
    center = np.array(hex_center(grid, *key[2:]))
    origin = np.array((((panel - 1) % 8) * 170 + 85, ((panel - 1) // 8) * 205 + 88))
    vertices = np.array(hex_vertices(grid, *center)) - center + origin
    result = set()
    for side, (start, end) in enumerate(zip(vertices, np.roll(vertices, -1, axis=0))):
        delta = end - start
        normal = np.array((-delta[1], delta[0])) / np.linalg.norm(delta)
        samples = start + np.linspace(.15, .85, 27)[None, :, None] * delta
        samples = samples + np.arange(-13, 14)[:, None, None] * normal
        x, y = np.rint(samples).astype(int).transpose(2, 0, 1)
        rgb = pixels[y, x]
        brown = (rgb == (83, 71, 46)).all(axis=2) | (rgb == (75, 62, 37)).all(axis=2)
        widths = brown.sum(axis=0)
        if np.median(widths) >= 9 and np.mean(widths >= 5) >= .7:
            result.add(side)
    return result


def visible_campaign_rim(image, key):
    crop, _, geometry = crop_hex(image, key, padding=3)
    if crop is None:
        return False
    cx, cy = hex_center(region_for(key)["grid"], *key[2:])
    vertices = geometry["vertices"]
    missing = [side for side in range(6) if editor_neighbor(key, side) is None]
    if not missing:
        return False
    for side in missing:
        ax, ay = vertices[side]
        bx, by = vertices[(side + 1) % 6]
        x, y = ax + bx - cx, ay + by - cy
        if 0 <= x < image.width() and 0 <= y < image.height():
            return False
    return True


def reviewed_weather_absences(key, selected, selections, cells, current, provenance):
    """Resolve only a visually signed false river on a shared weather-band edge."""
    errors, observations = [], []
    for side in selected.get("weather_false_river_sides", ()):
        pair = editor_neighbor(key, side)
        if pair is None or pair[0] not in cells:
            errors.append(f"Side {side}: no reciprocal playable weather-band endpoint.")
            continue
        neighbor, reverse = pair
        if reverse in selections.get(neighbor, {}).get("waterways", {}):
            errors.append(f"Side {side}: opposite artwork has a waterway.")
            continue
        widths = selected["water_widths"][side]
        if widths[0] >= 3 or widths[1] >= 3:
            errors.append(f"Side {side}: native ink does not support an empty weather-band edge.")
            continue
        target = current.get(key, {})
        opposite = current.get(neighbor, {})
        before = target.get("hexsides", {}).get(str(side), {}).get("waterway")
        other_before = opposite.get("hexsides", {}).get(str(reverse), {}).get("waterway")
        if (not provenance(key, target, side, artwork=True)
                or other_before != "None" and not provenance(neighbor, opposite, reverse, artwork=False)):
            errors.append(f"Side {side}: weather-band removal lacks exact provenance at both endpoints.")
            continue
        observations.append(dict(side=side, neighbor_key=neighbor, neighbor_side=reverse,
                                 field="waterway", value="None", chart_observation="Weather zone only",
                                 previous_endpoint_values=[before, other_before]))
    return errors, observations


def main(*, legacy_suggestion_check=None, legacy_side_check=None, legacy_surface_check=None,
         weather_false_river_check=None, reviewed_ports=None, reviewed_legacy_waterways=None,
         reviewed_directional_fortifications=None, reviewed_navigation_hazards=None,
         reviewed_coastal_waterway_absences=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    signoffs = json.loads(args.decisions.read_bytes())
    manifest_path = ROOT / signoffs["manifest"] if "manifest" in signoffs else MANIFEST
    manifest = json.loads(manifest_path.read_bytes())
    terrain, transport = Path("map_terrain.json"), Path("map_transport.json")
    raw, links = terrain.read_bytes(), transport.read_bytes()
    old, graph = json.loads(raw), json.loads(links)
    current = {tuple(r["key"]): r["properties"] for r in old["hexes"]}
    occupied = {canonical_hex_key(c[f"{end}_key"])
                for c in graph["connections"] for end in ("source", "target")}
    cells = set(campaign_cells(Path("assets/maps")))
    selections, deferred = {}, []
    rim_images = {}
    checked_artwork = set()
    QImageReader.setAllocationLimit(2048)
    for sheet, selected in signoffs["sheets"].items():
        path = ROOT / sheet
        image_bytes = path.read_bytes()
        sheet_digest = sha256(image_bytes).hexdigest()
        pixels = rgb_array(QImage(str(path)))
        for panel, tags, surface, internal, international, *future in selected:
            row = manifest["sheets"][sheet][panel - 1]
            key = tuple(row["key"])
            artwork = manifest["source_artwork"][key[0]]
            if key[0] not in checked_artwork:
                assert sha256(Path(artwork["file"]).read_bytes()).hexdigest() == artwork["sha256"]
                checked_artwork.add(key[0])
            assert key not in selections and row["panel"] == panel and key in cells
            rim = row["clipped"]
            if rim:
                assert panel in signoffs.get("visible_campaign_rim", {}).get(sheet, [])
                if key[0] not in rim_images:
                    rim_images[key[0]] = QImage(artwork["file"])
                assert visible_campaign_rim(rim_images[key[0]], key)
            borders = {**dict.fromkeys(map(int, internal), INTERNAL),
                       **dict.fromkeys(map(int, international), INTERNATIONAL),
                       **dict.fromkeys(map(int, future[0] if future else ""), FUTURE)}
            segmented = (border_profiles(pixels, key, panel, segmented=True)
                         if signoffs.get("check_future_border") else [])
            waterways = {int(side): label for side, label in
                         signoffs.get("waterways", {}).get(sheet, {}).get(str(panel), {}).items()}
            assert set(waterways) <= set(range(6)) and set(waterways.values()) <= WATERWAYS
            relief = list(map(int, signoffs.get("high_mountains", {}).get(sheet, {}).get(str(panel), "")))
            assert set(relief) <= set(range(6)) and len(relief) == len(set(relief))
            lake_dots = panel in signoffs.get("compact_lake_panels", {}).get(sheet, [])
            assert not lake_dots or "Lakes" in tags
            selections[key] = dict(key=key, panel=panel, sheet=sheet, artwork=artwork,
                                   sheet_sha256=sheet_digest, terrain=tags, surface=surface,
                                   borders=borders, widths=border_widths(pixels, key, panel),
                                   visible_campaign_rim=rim,
                                   segmented=[future_border_pattern(p) for p in segmented],
                                   waterways=waterways,
                                   water_widths=water_widths(pixels, key, panel) if signoffs.get("waterways") else [],
                                   compact_lake_spans=longest_blue_bank_spans(pixels, key, panel) if lake_dots else [],
                                   high_mountains=relief,
                                   high_band_check=sorted(high_mountain_sides(pixels, key, panel)) if relief else [],
                                   settlement=signoffs.get("settlements", {}).get(sheet, {}).get(str(panel)))
            if reviewed_ports and key in reviewed_ports:
                selections[key]["reviewed_port"] = reviewed_ports[key]
            if reviewed_directional_fortifications and key in reviewed_directional_fortifications:
                selections[key]["reviewed_directional_fortifications"] = reviewed_directional_fortifications[key]
            if reviewed_navigation_hazards and key in reviewed_navigation_hazards:
                selections[key]["reviewed_navigation_hazard"] = reviewed_navigation_hazards[key]
            weather_sides = signoffs.get("weather_false_river_sides", {}).get(sheet, {}).get(str(panel))
            if weather_sides:
                weather_sides = list(map(int, weather_sides))
                assert (weather_false_river_check and not rim and signoffs.get("waterways")
                        and surface == "Land" and len(set(weather_sides)) == len(weather_sides)
                        and set(weather_sides) <= set(range(6)) - set(waterways))
                selections[key]["weather_false_river_sides"] = weather_sides
    accepted = {}
    for key, selected in selections.items():
        props = current.get(key, {})
        pending = pending_components(props)
        reasons, pairs = [], []
        if not pending["details"] or not any(pending.values()):
            reasons.append("Target has already completed the applicable review.")
        if (props.get("terrain") not in (None, [], selected["terrain"])
                and not (signoffs.get("correct_legacy_suggestions") and legacy_suggestion_check
                         and pending["terrain"] and not pending["transport"]
                         and legacy_suggestion_check(key, props))):
            reasons.append("Existing terrain differs from the artwork interpretation.")
        if (props.get("surface") not in (None, "", "Unknown", selected["surface"])
                and not (legacy_surface_check and pending["terrain"] and not pending["transport"]
                         and legacy_surface_check(key, props, selected["surface"]))):
            reasons.append("Existing surface differs from the artwork interpretation.")
        other_details = deepcopy(props)
        old_deferral = other_details.get("details_review_deferred_reason", "")
        resolved_border_deferral = (signoffs.get("resolve_border_deferrals", False)
                                    and old_deferral.startswith("Printed border or boundary outline"))
        if resolved_border_deferral:
            other_details.pop("details_review_deferred_reason")
        if signoffs.get("check_future_border"):
            for side, label in selected["borders"].items():
                edge = other_details.get("hexsides", {}).get(str(side), {})
                if edge.get("border") == label:
                    edge.pop("border")
        legacy_waterway_evidence = {}
        for side, label in selected["waterways"].items():
            edge = other_details.get("hexsides", {}).get(str(side), {})
            if edge.get("waterway") == label:
                edge.pop("waterway")
            proof = (reviewed_legacy_waterways or {}).get((key, side))
            if proof is None:
                continue
            neighbor = editor_neighbor(key, side)
            assert neighbor and proof["class"] == label
            assert proof["endpoint_keys"] == [list(key), list(neighbor[0])]
            replacements = {}
            for patch in proof["original_machine_fields"]:
                endpoint, direction = tuple(patch["key"]), patch["side"]
                assert (endpoint, direction) in {(key, side), neighbor}
                before = current.get(endpoint, {})
                fields = before.get("hexsides", {}).get(str(direction), {})
                assert before.get("review_status") == "Suggested" and not before.get("details_verification_source")
                assert fields == patch["before_hexside"]
                assert fields["waterway"] in ("Minor River", "Major River") and fields["waterway"] != label
                replacements[(endpoint, direction)] = fields["waterway"]
            assert replacements
            if (key, side) in replacements:
                edge.pop("waterway")
            legacy_waterway_evidence[side] = (proof, replacements)
        for side in selected["high_mountains"]:
            edge = other_details.get("hexsides", {}).get(str(side), {})
            if edge.get("high_mountain") == "Present":
                edge.pop("high_mountain")
        if selected["settlement"]:
            name, kind = selected["settlement"]
            existing = other_details.get("settlement") or {}
            if existing.get("name") == name and existing.get("type") == kind:
                existing.pop("name")
                existing.pop("type")
        if selected.get("reviewed_port"):
            existing = other_details.get("port") or {}
            imported_default = selected["reviewed_port"].get("legacy_empty_port_before") == existing
            for field, value in selected["reviewed_port"]["fields"].items():
                current_value = existing.get(field)
                old_default_flag = imported_default and field in ("facilities", "anchorage") and current_value == "Absent"
                if old_default_flag or current_value in (None, "", "None", "Unknown") or current_value == value:
                    existing.pop(field, None)
                else:
                    reasons.append(f"Saved port {field} conflicts with the reviewed native anchor.")
        if selected.get("reviewed_navigation_hazard"):
            if selected["surface"] not in ("Water", "Mixed land/water") or props.get("navigation_hazard") not in (
                None, "Unknown", "Present"
            ):
                reasons.append("The printed navigation hazard conflicts with the saved classification or surface.")
            else:
                other_details.pop("navigation_hazard", None)
        for side, proof in selected.get("reviewed_directional_fortifications", {}).items():
            assert side in range(6) and proof["value"] in ("Fortifications", "Major Fortifications")
            sides = other_details.get("hexsides", {})
            values = sides.get(str(side), {})
            if values.get("fortification") not in (None, "Unknown", proof["value"]):
                reasons.append(f"Side {side}: saved directional fortification differs from the artwork.")
            else:
                values.pop("fortification", None)
        observations = []
        if selected.get("weather_false_river_sides"):
            weather_errors, observations = reviewed_weather_absences(
                key, selected, selections, cells, current, weather_false_river_check)
            reasons.extend(weather_errors)
            for edge in observations:
                other_details["hexsides"][str(edge["side"])].pop("waterway")
        for side, proof in (reviewed_coastal_waterway_absences or {}).get(key, {}).items():
            pair = editor_neighbor(key, side)
            assert pair and pair[0] in cells and selected["surface"] == "Mixed land/water"
            neighbor, reverse = pair
            assert side not in selected["waterways"]
            if reverse in selections.get(neighbor, {}).get("waterways", {}):
                reasons.append(f"Side {side}: opposite artwork has a waterway.")
                continue
            if max(selected["water_widths"][side]) >= 3:
                reasons.append(f"Side {side}: native ink does not support a coastline without a river.")
                continue
            replaced = set()
            for patch in proof["original_machine_fields"]:
                endpoint, direction = tuple(patch["key"]), patch["side"]
                assert (endpoint, direction) in ((key, side), pair)
                before = current[endpoint]
                assert before.get("review_status") == "Suggested" and not before.get("details_verification_source")
                fields = before.get("hexsides", {}).get(str(direction), {})
                assert fields == patch["before_hexside"] and fields["waterway"] in ("Minor River", "Major River")
                replaced.add((endpoint, direction))
            assert replaced
            if (key, side) in replaced:
                other_details["hexsides"][str(side)].pop("waterway")
            observations.append(dict(side=side, neighbor_key=neighbor, neighbor_side=reverse,
                                     field="waterway", value="None", coastal_legacy_absence=proof))
        if has_positive_details(other_details) or (pending["transport"] and key in occupied):
            reasons.append("Saved positive detail or route requires separate reconciliation.")
        if signoffs.get("transport_already_verified") and pending["transport"]:
            reasons.append("Artwork transport review is still pending.")
        for side, width in enumerate(selected["widths"]):
            label = selected["borders"].get(side)
            segmented = selected["segmented"]
            if (label == INTERNAL and not 6 <= width <= 10
                    or label == INTERNATIONAL and not 11 <= width <= 16
                    or label is None and width >= 6
                    or segmented and (label == FUTURE) != segmented[side]):
                reasons.append(f"Side {side}: ink-width check flags the artwork interpretation.")
            if not label:
                continue
            pair = editor_neighbor(key, side)
            if pair is None or pair[0] not in cells:
                reasons.append(f"Side {side}: no reciprocal playable endpoint.")
                continue
            neighbor, reverse = pair
            if neighbor in selections and selections[neighbor]["borders"].get(reverse) != label:
                reasons.append(f"Side {side}: reviewed opposite endpoint disagrees.")
            for endpoint, s in ((key, side), pair):
                other = current.get(endpoint, {})
                existing = other.get("hexsides", {}).get(str(s), {}).get("border")
                if existing not in (None, "None", "Unknown", label):
                    reasons.append(f"Side {side}: opposite has protected border {existing!r}.")
                if other.get("review_status") == "Verified" and existing != label:
                    reasons.append(f"Side {side}: opposite has verified details but lacks the border.")
            pairs.append(dict(side=side, neighbor_key=neighbor, neighbor_side=reverse, label=label))
        if sorted(selected["high_mountains"]) != selected["high_band_check"]:
            reasons.append("The native brown band does not support the same set of High Mountain sides.")
        for side in selected["high_mountains"]:
            pair = editor_neighbor(key, side)
            if pair is None or pair[0] not in cells:
                reasons.append(f"Side {side}: no reciprocal playable endpoint for High Mountain.")
                continue
            neighbor, reverse = pair
            if neighbor in selections and reverse not in selections[neighbor]["high_mountains"]:
                reasons.append(f"Side {side}: opposite artwork High Mountain decision disagrees.")
            for endpoint, edge in ((key, side), pair):
                other = current.get(endpoint, {})
                existing = other.get("hexsides", {}).get(str(edge), {}).get("high_mountain")
                if existing not in (None, "Unknown", "Present"):
                    reasons.append(f"Side {side}: a protected High Mountain value is {existing!r}.")
                if other.get("review_status") == "Verified" and existing != "Present":
                    reasons.append(f"Side {side}: a verified endpoint lacks High Mountain.")
            observations.append(dict(side=side, neighbor_key=neighbor, neighbor_side=reverse,
                                     field="high_mountain", value="Present"))
        for side, (teal, blue) in enumerate(selected["water_widths"]):
            waterway = selected["waterways"].get(side)
            disconnected_dots = (selected["compact_lake_spans"]
                                 and selected["compact_lake_spans"][side] <= 23)
            strict_width = signoffs.get("match_river_legend_width")
            if (waterway == "Wadi" and teal < 2
                    or waterway in ("Minor River", "Major River", "Canal") and blue < 2
                    or strict_width and waterway == "Minor River" and not 4 <= blue <= 10
                    or strict_width and waterway == "Major River" and not 12 <= blue <= 19
                    or waterway is None and (teal >= 3 or blue >= 3 and not disconnected_dots)):
                reasons.append(f"Side {side}: continuous water ink needs a supported artwork interpretation.")
            if not waterway:
                continue
            pair = editor_neighbor(key, side)
            if pair is None or pair[0] not in cells:
                reasons.append(f"Side {side}: no reciprocal playable endpoint for the waterway.")
                continue
            neighbor, reverse = pair
            if neighbor in selections and selections[neighbor]["waterways"].get(reverse) != waterway:
                reasons.append(f"Side {side}: opposite artwork waterway disagrees.")
            for endpoint, edge in ((key, side), pair):
                other = current.get(endpoint, {})
                existing = other.get("hexsides", {}).get(str(edge), {}).get("waterway")
                unchanged_legacy_absence = (signoffs.get("correct_legacy_waterway_defaults")
                                            and legacy_side_check and existing == "None"
                                            and legacy_side_check(endpoint, other, edge, "waterway"))
                corrections = legacy_waterway_evidence.get(side, (None, {}))[1]
                supported_legacy_change = (endpoint, edge) in corrections
                if (existing not in (None, "Unknown", waterway) and not unchanged_legacy_absence
                        and not supported_legacy_change):
                    reasons.append(f"Side {side}: a protected waterway value is {existing!r}.")
                if other.get("review_status") == "Verified" and existing != waterway:
                    reasons.append(f"Side {side}: a verified endpoint lacks {waterway}.")
            observations.append(dict(side=side, neighbor_key=neighbor, neighbor_side=reverse,
                                     field="waterway", value=waterway))
        if reasons:
            deferred.append(dict(**selected, reasons=reasons))
        else:
            accepted[key] = dict(**selected, paired=pairs, observations=observations, pending=pending,
                                 resolved_border_deferral=resolved_border_deferral)
            if legacy_waterway_evidence:
                accepted[key]["legacy_waterway_corrections"] = [proof for proof, _ in legacy_waterway_evidence.values()]

    updated = deepcopy(old)
    table = {tuple(r["key"]): r["properties"] for r in updated["hexes"]}
    touched = set()

    def properties(key):
        touched.add(key)
        if key not in table:
            table[key] = {}
            updated["hexes"].append(dict(key=list(key), properties=table[key]))
        return table[key]

    for key, review in accepted.items():
        props = properties(key)
        if review["pending"]["terrain"]:
            props.update(surface=review["surface"], terrain=review["terrain"], terrain_review_status="Verified",
                         terrain_component_verification_source=SOURCE)
        if review["pending"]["transport"]:
            props.update(transport_review_status="Verified", transport_verification_source=SOURCE)
        props.update(review_status="Verified", details_verification_source=SOURCE)
        if review["resolved_border_deferral"]:
            props.pop("details_review_deferred_reason")
        if review["settlement"]:
            label, kind = review["settlement"]
            old_settlement = props.get("settlement") or {}
            props["settlement"] = {**old_settlement, "name": label, "type": kind}
        if review.get("reviewed_port"):
            props["port"] = {**(props.get("port") or {}), **review["reviewed_port"]["fields"]}
        if review.get("reviewed_navigation_hazard"):
            props["navigation_hazard"] = "Present"
        for side, proof in review.get("reviewed_directional_fortifications", {}).items():
            values = props.setdefault("hexsides", {}).setdefault(str(side), {})
            values["fortification"] = proof["value"]
        for edge in review["paired"]:
            for endpoint, side in ((key, edge["side"]), (edge["neighbor_key"], edge["neighbor_side"])):
                properties(endpoint).setdefault("hexsides", {}).setdefault(str(side), {})["border"] = edge["label"]
        for edge in review["observations"]:
            for endpoint, side in ((key, edge["side"]), (edge["neighbor_key"], edge["neighbor_side"])):
                if (absence := edge.get("coastal_legacy_absence")) and not any(
                    (tuple(patch["key"]), patch["side"]) == (endpoint, side)
                    for patch in absence["original_machine_fields"]
                ):
                    continue
                fields = properties(endpoint).setdefault("hexsides", {}).setdefault(str(side), {})
                fields[edge["field"]] = edge["value"]
    edits = []
    for key in sorted(touched):
        validate_extra_fields(table[key])
        edits.append(dict(key=key, before=current.get(key, {}), after=table[key], new_record=key not in current,
                          scope="Reviewed target" if key in accepted else "Paired border endpoint only"))
    before, after = counts(old, cells), counts(updated, cells)
    assert after["fully_verified"] - before["fully_verified"] == len(accepted)
    name = signoffs["batch"]
    assert name.isidentifier()
    backup = Path(f"mapping_backups/{BACKUP_STEM}{name}-20261128.zip")
    batch = Path(f"map_batches/{BATCH_STEM}{name}.json")
    preview = ROOT / f"{name}-preview.json"
    report = dict(source=SOURCE, references=["UICFB PDF page 4"], review_notes=signoffs["notes"],
                  manifest=str(manifest_path),
                  before=before, after=after, backup=str(backup), deferred=deferred, edits=edits,
                  approvals=list(accepted.values()),
                  terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    if signoffs.get("expanded_sources"):
        report["reviews"] = []
        for source in signoffs["expanded_sources"]:
            file = ROOT / source["sheet"]
            assert sha256(file.read_bytes()).hexdigest() == source["sha256"]
            report["reviews"].append(dict(sheet=source["sheet"], image_sha256=source["sha256"]))
    if args.apply:
        assert accepted and not batch.exists() and preview.read_bytes() == encoded(report)
        save_mapping_with_backup(updated, terrain, transport, backup, raw, links)
        assert json.loads(terrain.read_bytes()) == updated and transport.read_bytes() == links
        with ZipFile(backup) as archive:
            assert archive.testzip() is None and archive.read(terrain.name) == raw
            assert archive.read(transport.name) == links
        atomic(batch, encoded(report))
    else:
        atomic(preview, encoded(report))
    print(json.dumps(dict(newly_complete=len(accepted), after=after,
                          deferred=[(r["key"], r["reasons"]) for r in deferred])))


if __name__ == "__main__":
    main()
