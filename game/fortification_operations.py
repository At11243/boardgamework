"""Campaign condition reviews for coastal defenses and port forts."""

from fractions import Fraction

from counters.counter_faces import face_pixmap
from counters.counter_state import stack_ids
from game.action_history import append_event, counter_changes
from game.engineering_work import EngineeringWork
from maps.mapping_fields import details_component_verified
from rules.fortification_state import FORT_STATUS, FortificationLedger, bombing_hits
from rules.foundations import to_fraction
from rules.rail import RailState
from rules.coastal_defence import coastal_land_defence, coastal_range_exception
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side, unit_stacking_points


def fortification_records(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def port_fort_intact(view, site, *, entries=None, definitions=None):
    props = view.map_definitions.get(site, {})
    if not details_component_verified(props) or props.get("port_fortification") != "Present":
        return False
    entries = fortification_records(view) if entries is None else entries
    definitions = view.load_unit_definitions_lookup() if definitions is None else definitions
    identified = next((entry["payload"]["battery_id"] for entry in reversed(entries)
                       if entry["kind"] == FORT_STATUS and entry["payload"]["operation"] == "port_supply"
                       and tuple(entry["payload"]["site"]) == site), None)
    live = False
    if identified is None:
        for uid in stack_ids(view.units, site):
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            if definition.get("ground", {}).get(view.effective_unit_face(unit), {}).get("format") == "Coastal defense":
                live = True
                break
    for entry in reversed(entries):
        if entry["kind"] not in (FORT_STATUS, "ground_overrun", "combat_retreat", "combat_decisive", "combat_stavka"):
            continue
        for change in counter_changes(entry):
            unit = change["before"]
            if change["after"] is not None or not unit or unit.get("hex_key") != site:
                continue
            definition = definitions.get(unit["type_id"], {})
            ratings = definition.get("ground", {}).get(view.effective_unit_face(unit), {})
            if (definition.get("review_status") == "Verified" and ratings.get("format") == "Coastal defense"
                    and (unit["unit_id"] == identified or identified is None and not live)):
                return False
    return True


def coastal_ground_rating(view, site, definition, face, *, amphibious=False):
    ratings = definition.get("ground", {}).get(face, {})
    if definition.get("review_status") != "Verified" or ratings.get("format") != "Coastal defense":
        return None
    try:
        level = to_fraction(ratings.get("cd_level"))
    except ValueError:
        return None
    if level < 1 or level.denominator != 1:
        return None
    nation = nationality_key(definition.get("nationality") or "")
    props = view.map_definitions.get(site, {})
    if props.get("surface") == "Mixed land/water" and (
            not details_component_verified(props) or props.get("port_fortification") in (None, "Unknown")) and not amphibious:
        return None
    port_fort = port_fort_intact(view, site)
    return level if amphibious else coastal_land_defence(level, port_fort=port_fort,
                                                        soviet=nation in ("soviet union", "ussr", "soviet"),
                                                        finnish=nation in ("finland", "finnish"))


def port_fort_supply(view, unit):
    window = view.movement_window()
    site = unit.get("hex_key")
    if site is None or view.hexes.get(site, {}).get("owner_side") not in ("axis", "allied"):
        return None
    for entry in reversed(fortification_records(view)):
        if entry["kind"] != FORT_STATUS:
            continue
        row = entry["payload"]
        if (row["operation"] != "port_supply" or tuple(row["site"]) != site or row["window"][0] > window[0]
                or row["side"] != view.hexes[site]["owner_side"] or row["battery_id"] not in view.units):
            continue
        if row["isolated"] and window[0] >= row["isolated_since"] + 6:
            return "U3"
        if row["window"][0] == window[0] and unit["unit_id"] in row["allocations"]:
            return "General"
        return None
    return None


class FortificationOperations:
    def __init__(self, view, site=None):
        self.view = view
        self.site = view.selected_hex_key if site is None else site

    def batteries(self):
        view = self.view
        if self.site not in view.hexes:
            return {}
        definitions = view.load_unit_definitions_lookup()
        result = {}
        for uid in stack_ids(view.units, self.site):
            unit = view.units[uid]
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            ratings = definition.get("ground", {}).get(face, {})
            if definition.get("review_status") != "Verified" or ratings.get("format") != "Coastal defense":
                continue
            try:
                level = to_fraction(ratings.get("cd_level"))
            except ValueError:
                continue
            if level.denominator == 1 and (level >= 1 or
                    level == 0 and coastal_range_exception(unit["type_id"], face) is not None):
                result[uid] = unit, definition, int(level)
        return result

    def condition(self, uid):
        view = self.view
        candidate = self.batteries().get(uid)
        if not candidate:
            return None
        unit, _, level = candidate
        exception = coastal_range_exception(unit["type_id"], view.effective_unit_face(unit))
        if exception is not None:
            level = exception.short
        entries = fortification_records(view)
        ledger = FortificationLedger(entries)
        starts = RailState(entries, view.turn_state).turn_starts
        window = view.movement_window()
        damage = ledger.damage(uid, window, active_starts=starts)
        naval, _, _ = ledger.naval_profile(uid, window, level, 0, active_starts=starts)
        return damage, naval, ledger.ports.get(uid, {}).get("isolated_since")

    def record(self, operation, uid, *, ruling, amount=0, mission=None, engineer=None, isolated=False,
               use_special=True, allocations=(), all_full=False, attacked_by_b=False, adverse=False, manual_faces=None):
        view, site = self.view, self.site
        window = view.movement_window()
        if (view.history_blocked() or uid not in self.batteries() or not ruling.strip()
                or view.turn_state["at_game_turn_start"]):
            raise ValueError("Select a verified battery on the map and record the supporting evidence.")
        unit, definition, level = self.batteries()[uid]
        side = view.campaign_unit_side(definition)
        phasing = phasing_side(view.turn_state)
        owner = view.hexes.get(site, {}).get("owner_side")
        entries = fortification_records(view)
        ledger = FortificationLedger(entries)
        row = {"operation": operation, "battery_id": uid, "site": list(site), "side": side,
               "window": window, "ruling": ruling.strip(), "counter_changes": []}
        if operation == "naval_hits":
            if window[2] not in ("movement_naval_segments", "pursuit_movement"):
                raise ValueError("Record an opposing bombardment in its naval operating segment.")
            row["hits"] = amount
        elif operation == "bombing":
            if window[2] != "movement_ground_and_air":
                raise ValueError("Record the opposing operational or strategic sortie during Non-CAS Air Missions.")
            row.update(mission=mission, delivered=str(amount), bombing_hits=bombing_hits(mission, amount))
        elif operation == "repair":
            if side != phasing or side != owner or window[2] != "movement_ground_and_air":
                raise ValueError("Repair a friendly battery during the owning Ground Movement phase.")
            rail = RailState(entries, view.turn_state)
            if not ledger.damage(uid, window, active_starts=rail.turn_starts):
                raise ValueError("This battery has no unrepaired bombardment hits.")
            workers = EngineeringWork(view).builders([site])
            if engineer not in workers or workers[engineer][1] not in ("Construction Engineer", "Combat Engineer"):
                raise ValueError("Choose an eligible construction-capable engineer at the battery.")
            worker, _, _, available = workers[engineer]
            weather = view.evaluate_hex_weather(site).get("value") or {}
            if weather.get("weather") not in ("G", "P", "S") or type(weather.get("mud")) is not bool:
                raise ValueError("Review the current weather and mud for rail-equivalent repair costs.")
            cost = Fraction(1, 2) * (2 if weather["weather"] == "S" else 1) * (2 if weather["mud"] else 1)
            if available < cost:
                raise ValueError("The engineer has insufficient Tactical MPs for the repair.")
            movement = {**(view.committed_movement(worker) or {}), "window": window, "mode": "Tactical",
                        "spent": str(view.movement_points_spent(worker) + cost)}
            row.update(mp=str(cost), weather=weather["weather"], mud=weather["mud"], counter_changes=[{
                "unit_id": engineer, "before": worker, "after": {**worker, "ground_movement": movement}}])
        elif operation == "port_supply":
            props = view.map_definitions.get(site, {})
            if (side != phasing or owner != side or window[2] not in ("initial_supply_and_events", "initial_administration")
                    or not details_component_verified(props) or props.get("port_fortification") != "Present"):
                raise ValueError("Select a verified friendly port fort during the owner's Initial Phase.")
            self.port_review(row, uid, isolated, use_special, allocations, all_full, attacked_by_b, adverse, manual_faces, ledger)
        elif operation == "capture":
            definitions = view.load_unit_definitions_lookup()
            occupiers = []
            for member in stack_ids(view.units, site):
                resident = view.units[member]
                profile = definitions.get(resident["type_id"], {})
                resident_side = view.campaign_unit_side(profile)
                face = view.regular_occupation_face(resident, profile)
                if self.is_capture_unit(profile, face) and resident_side in ("axis", "allied") and resident_side != side:
                    occupiers.append((member, resident_side))
            if not occupiers:
                raise ValueError("A verified opposing non-support ground counter of at least 1 SP must occupy the battery hex.")
            member, conqueror = occupiers[0]
            projected = {key: resident for key, resident in view.units.items() if key != uid}
            _, claimant = view.assess_hex_occupation(site, units_by_id=projected)
            if site in view.enemy_ground_hexes(conqueror, definitions, units=projected) or (
                    claimant != conqueror and owner != conqueror):
                raise ValueError("Resolve any other defenders and confirm enemy control of the battery hex.")
            row.update(occupier=member, counter_changes=[{"unit_id": uid, "before": unit, "after": None}])
            if claimant and owner != claimant:
                row["ownership_changes"] = [{"key": list(site), "before": owner, "after": claimant}]
        else:
            raise ValueError("Choose a fortification operation.")
        changes = row["counter_changes"]
        pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                   for change in changes if change["after"]}
        append_event(view.action_history, FORT_STATUS, row, f"{unit['name']} · {operation.replace('_', ' ')}")
        view.apply_combat_counter_snapshots(changes, "after", pixmaps)
        view.apply_hex_ownership(row.get("ownership_changes", ()), "after")
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    @staticmethod
    def is_capture_unit(definition, face):
        if not face:
            return False
        stacking = unit_stacking_points(definition, active_face=face)
        return stacking["status"] == "allowed" and to_fraction(stacking["value"]["sp"]) >= 1

    def port_review(self, row, uid, isolated, use_special, allocations, all_full, attacked_by_b, adverse, manual_faces, ledger):
        view, site = self.view, self.site
        definitions = view.load_unit_definitions_lookup()
        turn = row["window"][0]
        start = (ledger.ports.get(uid, {}).get("isolated_since") or turn) if isolated else None
        allocation = {}
        grace = isolated and use_special and turn < start + 6
        if grace:
            allocation[uid] = "0"
        for member in allocations:
            unit = view.units.get(member, {})
            definition = definitions.get(unit.get("type_id"), {})
            if (not allocation or member in allocation or unit.get("hex_key") != site
                    or definition.get("counter_category") != "Ground unit"
                    or view.campaign_unit_side(definition) != row["side"]):
                raise ValueError("Allocate special General Supply to up to 2 SP of friendly ground units at the port fort.")
            stacking = unit_stacking_points(definition, active_face=view.effective_unit_face(unit))
            points = (stacking.get("value") or {}).get("sp") if isinstance(stacking.get("value"), dict) else None
            if points is None or to_fraction(points) <= 0:
                raise ValueError("Review the receiving counter's positive stacking points.")
            allocation[member] = points
        if sum(map(to_fraction, allocation.values())) > 2:
            raise ValueError("A port fort supplies at most 2 SP in addition to itself.")
        row.update(isolated=isolated, isolated_since=start, special_supply=bool(grace), allocations=allocation)
        if not isolated:
            return
        # The fort has its own General Supply while the six-turn allowance lasts.
        if grace:
            return
        roll = view.dice_service.roll("1D10", purpose="Isolated port fort surrender", manual_faces=manual_faces)
        surrender = all_full and roll["value"] + int(attacked_by_b) + int(adverse) >= 7
        row.update(all_full=all_full, code_b=attacked_by_b, adverse=adverse, roll=roll, surrender=surrender)
        if surrender:
            row["counter_changes"] = [{"unit_id": member, "before": view.units[member], "after": None}
                                      for member in stack_ids(view.units, site)
                                      if view.campaign_unit_side(definitions.get(view.units[member]["type_id"], {})) == row["side"]]
