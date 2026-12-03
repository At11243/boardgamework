"""Match a Soviet Offensive Supply recipient to a verified headquarters."""

from rules.soviet_hq import hq_supply_lanes, hq_supply_scope
from rules.soviet_special_units import is_dovator
from game.soviet_politics import politics_history, soviet_ground


def soviet_hq_supply_assignment(view, unit, preferred=None):
    if unit["hex_key"] is None or view.campaign_metadata.get("opening_setup", {}).get("stage") != "complete":
        return None
    scope = hq_supply_scope(view.turn_state)
    if not scope:
        return None
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(unit["type_id"], {})
    if not soviet_ground(view, definition):
        return None
    # R16a 17.C.10.l.vi.3.d puts Dovator in Offensive Supply independently.
    if is_dovator(definition):
        return None
    site = unit["hex_key"]
    adjacent_sites = {key for key, _ in view.movement_neighbors(site, {})} if scope == "one_adjacent_hex" else set()
    candidates = []
    for uid, hq in view.units.items():
        location = hq["hex_key"]
        if location != site and location not in adjacent_sites:
            continue
        hq_def = definitions.get(hq["type_id"], {})
        if hq.get("entrained") or hq.get("naval_cargo") or not soviet_ground(view, hq_def):
            continue
        face = view.effective_unit_face(hq)
        role = (hq_def.get("ground", {}).get(face, {}).get("unit_type_override") or hq_def.get("unit_type") or "")
        if role in ("Army Group HQ", "Army HQ") or role.endswith("Corps HQ"):
            candidates.append((location != site, uid != preferred, uid))
    window = view.movement_window()[:2]
    used = hq_supply_lanes(politics_history(view), window) if any(away for away, _, _ in candidates) else {}
    for away, _, uid in sorted(candidates):
        if not away or used.get((tuple(window), uid), site) == site:
            return {"hq_id": uid, "site": list(site), "adjacent": away}
    if scope == "same_hex":
        raise ValueError("Until November 1942, a Soviet recipient must stack with an eligible HQ to enter Offensive Supply.")
    raise ValueError("The Soviet recipient needs a stacked HQ or that HQ's single adjacent Offensive Supply hex for this Player Turn.")
