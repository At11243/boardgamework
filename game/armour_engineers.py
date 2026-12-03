"""Ground odds preview contributions from reviewed faces and supported terrain."""
from fractions import Fraction
from rules.armour_engineers import (ARMOUR, ENGINEERS, INFANTRY, SUPPLIED, antitank_effect, armour_shock,
                                    attack_supply_scale, combat_points, engineer_drm, engineer_points)
from rules.foundations import format_fraction, to_fraction
from rules.turn_sequence import non_phasing_side, unit_stacking_points
from rules.sides import nationality_key


def special_combat_effects(view, attack, definitions, edges, props, terrain, weather, fort, retreated):
    target = tuple(attack["target_hex"])
    state = view.turn_state
    half = 2 if state.get("half") in ("II", 2) else 1
    calendar = state["year"], state["month"], half
    settlement = (props.get("settlement") or {}).get("type")
    city = settlement in ("Small City", "Major City", "Great City")
    sides = props.get("hexsides", {})
    edges_reviewed = edges is not None and all(str(side) in sides for side in edges.values())
    fortified = bool(edges_reviewed and any(sides[str(side)].get("fortification") not in (None, "None", "Absent")
                                           for side in edges.values()))
    eligible_terrain = terrain in ("Clear", "Steppe", "Hills/Desert Hills") and weather in ("G", "P", "S")
    open_approaches = (edges_reviewed and all(all(sides[str(side)].get(field) in ("Absent", "None")
                                                  for field in ("waterway", "fortification", "escarpment", "coastal_cliff", "high_mountain"))
                                              and sides[str(side)].get("relief") in (None, "Absent", "None")
                                              for side in edges.values()))
    armour_supported = eligible_terrain and open_approaches and not city and not fort
    special_types = set(ARMOUR) | INFANTRY | {"Anti Tank", "Anti-Tank"}
    armour, modified_armour, at, engineering, ade, defensive_sp = (Fraction(),) * 6
    river = {}
    attack_penalty, defence_penalty, review = False, False, False
    assault_strength = set()
    involved = [(uid, True) for uid in attack["attacker_ids"]] + [
        (uid, False) for uid, unit in view.units.items() if unit["hex_key"] == target and uid not in retreated]
    for uid, attacking in involved:
        unit = view.units.get(uid, {})
        definition = definitions.get(unit.get("type_id"), {})
        if not unit or definition.get("counter_category") != "Ground unit":
            continue
        if not attacking and view.campaign_unit_side(definition) != non_phasing_side(state):
            continue
        face = view.effective_unit_face(unit)
        rating = definition.get("ground", {}).get(face, {})
        kind = rating.get("unit_type_override") or definition.get("unit_type") or ""
        if kind.endswith("HQ"):
            continue
        finding = unit_stacking_points(definition, active_face=face)
        if definition.get("review_status") != "Verified" or finding["status"] != "allowed":
            review |= kind in special_types or kind in ENGINEERS or not kind or kind == "Unknown"
            continue
        points = finding["value"]
        sp = to_fraction(points["sp"] if isinstance(points, dict) else points)
        status = view.ground_supply_status(unit)
        descriptors = set(rating.get("descriptors") or definition.get("faces", {}).get(face, {}).get("descriptors", ()))
        ap, atp = combat_points(kind, "Heavy" in descriptors, sp, calendar)
        if kind in special_types | ENGINEERS and status not in SUPPLIED:
            review = True
            status = None
        if attacking:
            armour += ap
            modified_armour += ap * attack_supply_scale(status)
            attack_penalty |= bool(ap and status in ("E1", "U1"))
            if kind in ENGINEERS and status in ("Offensive", "General", "E1", "U1"):
                scale = attack_supply_scale(status)
                if city or fortified or fort:
                    engineering += engineer_points(kind, sp, city=city, fort=fortified, field=bool(fort)) * scale
                    if kind == "Assault Engineer":
                        assault_strength.add(uid)
                if edges_reviewed and kind == "Combat Engineer" and uid in edges:
                    approach = edges[uid]
                    river[approach] = river.get(approach, 0) + sp * scale
        elif status in ("Offensive", "General", "E1", "U1"):
            at += atp
            defence_penalty |= bool(atp and status == "U1")
            info = points if isinstance(points, dict) else {}
            if not info.get("support") and "Support" not in descriptors:
                defensive_sp += sp
            nation = nationality_key(definition.get("nationality") or "")
            if kind in ("Armour", "Light Armour", "Armoured Cavalry") and status in ("Offensive", "General") and (
                    nation == "germany" and calendar >= (1940, 10, 1)
                    or nation == "soviet union" and calendar >= (1943, 6, 2)):
                ade += sp
    river_sides = {side for side in (edges or {}).values() if sides.get(str(side), {}).get("waterway") in ("Minor River", "Major River")}
    mods = engineer_drm(engineering, [river.get(side, 0) for side in river_sides])
    notes = []
    if armour_supported and not review:
        shock = max(0, armour_shock(modified_armour) - attack_penalty)
        antitank = min(0, antitank_effect(armour, at) + defence_penalty)
        if shock:
            mods.append(("armour shock", shock))
        if antitank:
            mods.append(("anti-tank", antitank))
        elif ade > 1 or ade == 1 and defensive_sp - ade >= 1:
            mods.append(("armour defence", -1))
        notes.append(f"Armour {format_fraction(armour)} printed / {format_fraction(modified_armour)} adjusted · AT {format_fraction(at)}.")
    elif armour or at or review:
        notes.append("Review armour and anti-tank effects for unresolved supply, special terrain, crossings, or national exceptions.")
    return mods, notes, assault_strength
