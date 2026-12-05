"""Ground odds preview contributions from reviewed faces and supported terrain."""
from fractions import Fraction
from rules.armour_engineers import (ARMOUR, ASE_FACTORS, ENGINEERS, HEAVY_AA, INFANTRY_AT, SUPPLIED,
                                    antitank_effect, armour_defence_eligibility, armour_shock, attack_supply_scale, combat_points,
                                    crossing_ase_factor, engineer_drm, engineer_points, soviet_combat_points, target_ase_factor)
from rules.foundations import format_fraction, to_fraction
from rules.movement import classify_ground_unit_movement
from rules.turn_sequence import non_phasing_side, unit_stacking_points
from rules.sides import nationality_key


def german_division_reductions(view, definitions):
    """Count verified full-to-reduced combat transitions in the applied history."""
    from game.action_history import counter_changes

    history = view.action_history
    count = 0
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] not in ("combat_losses", "combat_retreat", "combat_decisive", "combat_stavka", "ground_overrun"):
            continue
        for change in counter_changes(entry):
            before, after = change.get("before"), change.get("after")
            if not before or not after:
                continue
            definition = definitions.get(before["type_id"], {})
            if (definition.get("review_status") != "Verified"
                    or nationality_key(definition.get("nationality") or "") != "germany"):
                continue
            face = view.effective_unit_face(before)
            new_face = view.effective_unit_face(after)
            faces = definition.get("faces", {})
            printed = faces.get(face, {})
            if (printed.get("status") != "Full strength" or faces.get(new_face, {}).get("status") != "Reduced"
                    or (printed.get("unit_size_override") or definition.get("unit_size")) != "Division"):
                continue
            kind = definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type")
            movement = classify_ground_unit_movement(definition, active_face=face).get("value") or {}
            if kind in ARMOUR or movement.get("is_motorised"):
                count += 1
    return count


def special_combat_effects(view, attack, definitions, edges, props, terrain, weather, fort, retreated, *,
                           supply_status=None, settlement=None, work_levels=(), port_fort=False,
                           frozen=False, heavy_aa=(), ade_ready=(), defending_ids=None, at_terrain_scale=None,
                           works_review=False, mud=False):
    target = tuple(attack["target_hex"])
    state = view.turn_state
    half = 2 if state.get("half") in ("II", 2) else 1
    calendar = state["year"], state["month"], half
    city = settlement in ("Small City", "Major City", "Great City")
    sides = props.get("hexsides", {})
    target_scale = target_ase_factor(terrain, settlement)
    if port_fort:
        target_scale = 0
    elif works_review:
        target_scale = None
    if target_scale is not None:
        for level in work_levels:
            target_scale *= ASE_FACTORS[level]
    supply_status = supply_status or view.ground_supply_status
    special_types = set(ARMOUR) | INFANTRY_AT | {"Anti Tank", "Anti-Tank"} | HEAVY_AA
    armour, modified_armour, unrestricted_armour, at, unrestricted_at, engineering, ade, ade_sp, defensive_sp = (Fraction(),) * 9
    river = {}
    approach_scales, deployed = [], []
    attack_penalty, defence_penalty, armour_review, at_review, engineer_review = (False,) * 5
    assault_strength = set()
    defending_ids = defending_ids if defending_ids is not None else [
        uid for uid, unit in view.units.items() if unit["hex_key"] == target and uid not in retreated]
    involved = [(uid, True) for uid in attack["attacker_ids"]] + [
        (uid, False) for uid in defending_ids]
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
        if kind.endswith("HQ") or kind == "Commando/Special Forces":
            continue
        descriptors = set(rating.get("descriptors") or definition.get("faces", {}).get(face, {}).get("descriptors", ()))
        aa_at = not attacking and uid in heavy_aa
        nation = nationality_key(definition.get("nationality") or "")
        size = definition.get("faces", {}).get(face, {}).get("unit_size_override") or definition.get("unit_size")
        if attacking:
            approach = (edges or {}).get(uid)
            edge = sides.get(str(approach), {})
            crossing = (1 if terrain == "Sea Ice" or unit["hex_key"] == target
                        else crossing_ase_factor(edge, weather, frozen=frozen))
            approach_scales.append(crossing)
        finding = unit_stacking_points(definition, active_face=face)
        if definition.get("review_status") != "Verified" or finding["status"] != "allowed":
            armour_review |= attacking and (kind in ARMOUR or not kind or kind == "Unknown")
            at_review |= not attacking and (kind in special_types or not kind or kind == "Unknown")
            engineer_review |= attacking and (kind in ENGINEERS or not kind or kind == "Unknown")
            continue
        points = finding["value"]
        sp = to_fraction(points["sp"] if isinstance(points, dict) else points)
        status = supply_status(unit)
        ap, atp = combat_points(kind, "Heavy" in descriptors, sp, calendar)
        if aa_at and (kind in HEAVY_AA or kind == "Light Antiaircraft" and "Heavy" in descriptors):
            atp = sp
            deployed.append((uid, unit["name"]))
        if nation in ("soviet union", "ussr", "soviet"):
            designation = definition.get("designation") or ""
            if not any(role in kind for role in ("Engineer", "Artillery", "Mortar", "Rocket")) and kind != "Coastal Defense":
                ap, atp = soviet_combat_points(kind, size, descriptors, designation, sp, calendar, ap, atp)
        if status not in SUPPLIED:
            armour_review |= attacking and bool(ap)
            at_review |= not attacking and bool(atp)
            engineer_review |= attacking and kind in ENGINEERS
        if attacking:
            armour += ap
            if ap and crossing is None:
                armour_review = True
            ase_scale = (crossing or 0) * (target_scale or 0)
            if mud:
                # R16a 3.A.8.d.iii.2.b (printed p15 / PDF p17) drops one ASE level.
                ase_scale = max(0, ase_scale - Fraction(1, 2))
            points = ap * attack_supply_scale(status) * ase_scale
            modified_armour += points
            if status in ("E1", "U1"):
                attack_penalty |= bool(points)
            else:
                unrestricted_armour += points
            if kind in ENGINEERS and status in ("Offensive", "General", "E1", "U1"):
                scale = attack_supply_scale(status)
                edge_fort = edge.get("fortification")
                crosses_works = edge_fort in ("Fortifications", "Major Fortifications")
                major = edge_fort == "Major Fortifications" or any(level in ("quarter", "none") for level in work_levels)
                if city or port_fort or crosses_works or fort or work_levels:
                    engineering += engineer_points(kind, sp, city=city, fort=port_fort or major,
                                                    field=bool(fort or work_levels or crosses_works)) * scale
                    if kind == "Assault Engineer":
                        assault_strength.add(uid)
                if kind == "Combat Engineer" and edge.get("waterway") in ("Minor River", "Major River"):
                    river[approach] = river.get(approach, 0) + sp * scale
        elif status in ("Offensive", "General", "E1", "U1"):
            at += atp
            if status == "U1":
                defence_penalty |= bool(atp)
            else:
                unrestricted_at += atp
            info = points if isinstance(points, dict) else {}
            if not info.get("support") and "Support" not in descriptors:
                defensive_sp += sp
            eligibility = armour_defence_eligibility(nation, kind, definition.get("designation") or "", calendar)
            if eligibility == "ready" or eligibility == "review" and uid in ade_ready:
                ade += sp * (2 if kind == "Armour" and "Heavy" in descriptors else 1)
                if not info.get("support") and "Support" not in descriptors:
                    ade_sp += sp
    river_sides = {side for side in (edges or {}).values()
                   if sides.get(str(side), {}).get("waterway") in ("Minor River", "Major River")}
    mods = engineer_drm(engineering, [river.get(side, 0) for side in river_sides] if not frozen else ())
    notes = [f"{name}: deployed as anti-tank (R16a 10.L.1.a.vii.2)." for _, name in deployed]
    if armour and mud:
        notes.append("Eastern Front mud reduces Armour Shock Effects by one level (R16a 3.A.8.d.iii.2.b).")
    if armour and (armour_review or target_scale is None):
        notes.append("Review the armour points affected by unresolved terrain, crossing or supply evidence.")
    elif shock := max(armour_shock(unrestricted_armour), armour_shock(modified_armour) - attack_penalty):
        mods.append(("armour shock", shock))
    # The C16 terrain scales apply to ASE. Use full defending AT unless
    # an applicable rule provides a separate AT terrain factor.
    if armour and at_review:
        notes.append("Review unresolved defending anti-tank eligibility or supply.")
    else:
        at_scale = at_terrain_scale if at_terrain_scale is not None else 1
        baseline_at = antitank_effect(armour, at * at_scale)
        if antitank := min(antitank_effect(armour, unrestricted_at * at_scale), baseline_at + defence_penalty, 0):
            mods.append(("anti-tank", antitank))
        elif not baseline_at and target_scale and any(approach_scales) and (ade > 1 or ade == 1 and defensive_sp - ade_sp >= 1):
            mods.append(("armour defence", -1))
    if engineer_review:
        notes.append("Review engineer SP and supply before applying the full engineer effect.")
    if armour or at:
        notes.append(f"Armour {format_fraction(armour)} before terrain and supply / {format_fraction(modified_armour)} adjusted · "
                     f"AT {format_fraction(at)} (R16a 10.L.1, C16 p12).")
    return mods, notes, assault_strength
