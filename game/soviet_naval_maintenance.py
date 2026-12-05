"""Review fleet routes and Soviet heavy-ship maintenance in campaign history."""

from game.action_history import append_event
from game.naval_task_groups import NavalTaskGroups
from rules.national_operations import LENINGRAD_CORE
from rules.sides import nationality_key
from rules.soviet_naval_maintenance import (
    FLEET_ROUTES, REFIT_PORTS, SOVIET_NAVAL_MAINTENANCE, SovietNavalMaintenanceLedger, naval_wear_limit,
)
from rules.soviet_special_units import SOVIET_NAMES
from rules.turn_sequence import phasing_side


# Printed port hexes reviewed in the campaign setup and Soviet OB v1.7.
REFIT_PORT_REFERENCES = {
    "FB-QH:1301": "archangel", "FB-QH:1200": "molotovsk", "FB-PF:2303": "odessa",
    "FB-QE:0219": "sevastopol", "FB-QE:2216": "sochi", "FB-RE:0032": "poti",
}


def port_name(value):
    return nationality_key(value).removesuffix(" port")


class SovietNavalMaintenance:
    def __init__(self, view):
        self.view = view
        history = view.action_history
        self.ledger = SovietNavalMaintenanceLedger(history["entries"][:history["cursor"]])

    def ships(self):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
                    or nationality_key(definition.get("nationality") or "") not in SOVIET_NAMES
                    or view.campaign_unit_side(definition) != "allied"):
                continue
            profile = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
            code = (profile.get("ship_type") or "").strip().upper()
            if naval_wear_limit(code):
                yield uid, unit, code

    def require_assigned(self, ids):
        for uid, unit, _ in self.ships():
            if uid not in ids or uid in self.ledger.ships:
                continue
            base = port_name((unit.get("naval_start_location") or {}).get("name") or "")
            if any(base in names for names in REFIT_PORTS.values()):
                raise ValueError(f"Assign {unit['name']} to its fleet in Soviet Naval Maintenance before combat.")

    def arsenals(self):
        from game.soviet_rail import SovietRailOperations

        factories = SovietRailOperations(self.view).operating_factories(("Artillery Arsenal",))
        return {uid: unit for uid, (unit, _) in factories.items() if unit["hex_key"] in LENINGRAD_CORE}

    def record(self, operation, fleet, *, ruling, uid=None, used=0, linked=None, arsenal_id=None):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or fleet not in FLEET_ROUTES or not ruling.strip()):
            raise ValueError("Record the fleet's reviewed maintenance evidence during a Player Turn.")
        row = {"operation": operation, "fleet": fleet, "window": window, "ruling": ruling.strip()}
        if operation == "access":
            if type(linked) is not bool:
                raise ValueError("Review whether the fleet route to Leningrad is open.")
            if linked:
                reviewed = self.ledger.arsenal
                selected = arsenal_id or (reviewed["unit_id"] if reviewed else None)
                if selected:
                    arsenal = self.arsenals().get(selected)
                    if not arsenal:
                        raise ValueError("Choose the operating Leningrad arsenal with the reviewed naval-gun (N) mark.")
                    row["arsenal"] = {"unit_id": selected, "site": list(arsenal["hex_key"])}
                elif any(view.hexes.get(view.canonical_hex_key(key), {}).get("owner_side") != "allied"
                         for key in LENINGRAD_CORE):
                    raise ValueError("A working route needs Soviet ownership of the reviewed Leningrad core and a confirmed route.")
            row["linked"] = linked
            label = f"{FLEET_ROUTES[fleet]} link {'available' if linked else 'cut'}"
        else:
            ships = {key: (unit, code) for key, unit, code in self.ships()}
            if uid not in ships:
                raise ValueError("Choose a verified Soviet capital ship or major combatant.")
            unit, code = ships[uid]
            row.update(unit_id=uid, code=code)
            if operation == "assign":
                base = port_name((unit.get("naval_start_location") or {}).get("name") or "")
                printed_fleet = next((candidate for candidate, names in REFIT_PORTS.items() if base in names), None)
                if printed_fleet and printed_fleet != fleet:
                    raise ValueError("Use the fleet that matches the ship's recorded starting port.")
                row["used"] = used
                label = f"{unit['name']} assigned · {used} prior restricted actions"
            else:
                if operation not in ("start", "finish") or phasing_side(view.turn_state) != "allied" or window[2] != "initial_administration":
                    raise ValueError("Start or finish gun-lining refit in Soviet Initial Administration.")
                groups = NavalTaskGroups(view)
                site = unit["hex_key"]
                current = groups.states().get(unit.get("naval_task_group"))
                if (site is None or not groups.verified_port(site, "allied") or unit.get("naval_port_work") or unit.get("naval_readiness")
                        or current and not current["port"]):
                    raise ValueError("The ship must be at a verified friendly port and available for refit.")
                props = view.map_definitions[site]
                mapped = REFIT_PORT_REFERENCES.get(view.mapped_hex_reference(site))
                port = mapped or port_name((props.get("port") or {}).get("name") or (props.get("settlement") or {}).get("name") or "")
                row.update(site=list(site), port=port)
                label = f"{unit['name']} · {'refit started' if operation == 'start' else 'refit completed'}"
        append_event(view.action_history, SOVIET_NAVAL_MAINTENANCE, row, f"Soviet naval maintenance · {label}")
        view.history_changed.emit()
        view.stack_changed.emit()
        return row
