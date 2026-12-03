"""Administration of coastal battery ammunition under R16a 4.A.3.a.vi."""
from game.action_history import append_event
from maps.mapping_fields import terrain_component_verified
from rules.coastal_artillery import COASTAL_EMPLACEMENT_PHASE
from rules.coastal_defence import COASTAL_SUPPLY_OPERATIONS, CoastalSupplyLedger
from rules.logistics import supply_balances
from rules.turn_sequence import phasing_side


def coastal_profile(view, unit, definition):
    if definition.get("review_status") != "Verified" or view.counter_housed(unit):
        return None
    if unit.get("coastal_emplacement", {}).get("state") in ("emplacing", "unemplacing"):
        return None
    profile = definition.get("ground", {}).get(view.effective_unit_face(unit), {})
    props = view.map_definitions.get(unit["hex_key"], {})
    if (profile.get("format") == "Coastal defense" and profile.get("cd_level")
            and props.get("surface") == "Mixed land/water" and terrain_component_verified(props)):
        return profile
    return None


class CoastalSupply:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def ledger(self):
        return CoastalSupplyLedger(self.entries())

    def available_nations(self, uid):
        site = self.view.units[uid]["hex_key"]
        side = phasing_side(self.view.turn_state)
        return sorted(nation for (owner, nation, key), (_, gsp) in supply_balances(self.entries()).items()
                      if key == site and owner == side and gsp >= 1)

    def record(self, uid, operation, *, ruling, nation=None):
        view = self.view
        unit = view.units.get(uid)
        window = view.movement_window()
        if not unit or view.history_blocked() or window[2] != COASTAL_EMPLACEMENT_PHASE:
            raise ValueError("Use Coastal Battery Supply in friendly Initial Administration.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        site = unit["hex_key"]
        side = phasing_side(view.turn_state)
        if (not coastal_profile(view, unit, definition) or view.campaign_unit_side(definition) != side
                or view.hexes.get(site, {}).get("owner_side") != side):
            raise ValueError("Select a reviewed friendly battery in a controlled coastal hex.")
        if operation not in COASTAL_SUPPLY_OPERATIONS or not ruling.strip():
            raise ValueError("Record the ammunition expenditure, supply route or GSP evidence.")
        payload = {"window": window, "site": list(site), "side": side, "battery_id": uid,
                   "operation": operation, "ruling": ruling.strip(), "counter_changes": []}
        if operation == "gsp":
            if nation not in self.available_nations(uid):
                raise ValueError("Choose a friendly stockpile with at least one GSP at this hex.")
            payload["nation"] = nation
        append_event(view.action_history, "coastal_supply", payload, f"{unit['name']} · {COASTAL_SUPPLY_OPERATIONS[operation]}")
        view.stack_changed.emit()
        view.history_changed.emit()
        return self.ledger().state(uid)
