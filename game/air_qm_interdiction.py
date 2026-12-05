"""Enemy area AA against a recorded Air Quartermaster delivery, R16a 15.L.4.f."""

from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.air_quartermaster import assigned_lift, assignment_for
from game.cas_defense import damaged_aircraft
from game.target_aa import land_fire
from rules.air_operations import aircraft_wing_size
from rules.air_quartermaster import (AA_INTERRUPTED_SUPPLY, AIR_QM_INTERDICTION, area_aa_blocks, area_aa_losses,
                                     assignment_ratings, current_supply_matches, held_by, interdicted_supply_status,
                                     offensive_supply_snapshots, same_air_qm_flight)
from rules.foundations import to_fraction
from rules.supply import assess_supply_marker, supply_marker_status
from rules.supply_profiles import SUPPLY_USE


class AirQMInterdiction:
    def __init__(self, view, site):
        self.view, self.site = view, site
        self.definitions = view.load_unit_definitions_lookup()

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def recipients(self):
        view = self.view
        window = view.movement_window()[:2]
        units = {uid: unit for uid, unit in view.units.items() if unit["hex_key"] == self.site}
        if not units:
            return
        entries = self.entries()
        deliveries, commitments = {}, {}
        for entry in entries:
            row = entry.get("payload", {})
            if entry["kind"] == SUPPLY_USE and row["window"][:2] == window and row["unit_id"] in units:
                deliveries[row["unit_id"], row["status"] == "Offensive"] = entry
            for change in offensive_supply_snapshots(entry, window):
                if change["unit_id"] in units:
                    commitments[change["unit_id"]] = entry, change
        for uid, unit in units.items():
            current = view.ground_supply_status(unit)
            basis = deliveries.get((uid, False))
            offensive = deliveries.get((uid, True))
            candidates = []
            if current == "Offensive":
                commitment, change = commitments.get(uid, (None, None))
                if not change or not current_supply_matches(unit, change["after"]):
                    continue
                if (basis and basis["payload"]["status"] in ("General", "E1")
                        and current_supply_matches(change["before"], basis["payload"]["counter_changes"][0]["after"])):
                    candidates.append(({**basis, "offensive_id": commitment["action_id"]}, {}))
                before = change["before"].get("ground_supply", {})
                if (offensive and commitment["action_id"] == offensive["action_id"]
                        and before.get("player_turn") == window and before.get("status") in ("General", "E1")):
                    candidates.append((offensive, basis["payload"] if candidates else {}))
            elif basis and current in AA_INTERRUPTED_SUPPLY and current == basis["payload"]["status"] and current_supply_matches(
                    unit, basis["payload"]["counter_changes"][0]["after"]):
                candidates.append((basis, {}))
            for delivery, ordinary in candidates:
                row = delivery["payload"]
                if tuple(row["counter_changes"][0]["after"]["hex_key"] or ()) != self.site:
                    continue
                for marker in row.get("air_qm_legs", {}):
                    if same_air_qm_flight(row, ordinary, marker):
                        continue
                    if marker in view.units and (assignment := assignment_for(view, marker)) and assigned_lift(view, marker, assignment):
                        yield marker, uid, delivery

    def firing_sources(self, side):
        view = self.view
        window = view.movement_window()[:2]
        spent = {uid for entry in self.entries()
                 if entry["kind"] == AIR_QM_INTERDICTION and entry["payload"]["window"][:2] == window
                 for uid in entry["payload"]["sources"]}
        for site in view.hex_distances({self.site}, 3):
            for source in land_fire(view, site, side, "Operational bombing")["sources"]:
                uid = source["id"]
                if source["class"] == "organic" or uid in spent:
                    continue
                points, heavy = map(to_fraction, (source["points"], source["heavy"]))
                if points > 0:
                    yield uid, {"site": list(site), "light": str(points - heavy), "heavy": str(heavy)}

    def aircraft(self, marker):
        row = assignment_for(self.view, marker)
        if not row:
            return {}
        return {uid: unit for uid in row["lift"] if held_by(unit := self.view.units.get(uid, {}), marker)}

    def transport_roster(self, marker, aircraft_order):
        held = self.aircraft(marker)
        if len(aircraft_order) != len(held) or set(aircraft_order) != held.keys():
            raise ValueError("Order the complete roster of assigned transports for any step losses.")
        sizes = {uid: aircraft_wing_size(self.definitions[unit["type_id"]], self.view.effective_unit_face(unit))
                 for uid, unit in held.items()}
        if any(wings is None for wings in sizes.values()):
            raise ValueError("Review the wing or squadron sizes of all assigned transports.")
        return held, sizes

    def record(self, marker, *, firing, affected, aircraft_order, ruling, manual_faces=None):
        view = self.view
        window = view.movement_window()
        recipients = self.area_recipients(marker)
        if view.history_blocked() or not ruling.strip() or not recipients:
            raise ValueError("Select a current Air Quartermaster supply delivery and review the enemy fire.")
        side = next(iter(recipients.values()))["payload"]["side"]
        available = dict(self.firing_sources(side))
        if len(set(firing)) != len(firing) or any(uid not in available for uid in firing):
            raise ValueError("Choose distinct enemy AA counters within three hexes that have not already fired at an Air Quartermaster.")
        sources = {uid: available[uid] for uid in firing}
        hits = area_aa_blocks(sources)
        if not hits:
            raise ValueError("Air Quartermaster interdiction requires a complete block of ten adjusted AA points.")
        if len(set(affected)) != len(affected) or any(uid not in recipients for uid in affected):
            raise ValueError("Choose only recipients of the recorded Air Quartermaster supply at this hex.")
        affected_sp = sum(to_fraction(recipients[uid]["payload"]["sp"]) for uid in affected)
        if affected_sp > hits or any(to_fraction(entry["payload"]["sp"]) <= hits - affected_sp
                                    for uid, entry in recipients.items() if uid not in affected):
            raise ValueError("Assign the interdiction hits to whole recipient counters up to the available SP.")
        held, sizes = self.transport_roster(marker, aircraft_order)
        if manual_faces is not None and len(manual_faces) != hits:
            raise ValueError("Enter one D10 result per complete AA block.")
        rolls = [view.dice_service.roll("1D10", purpose="Air Quartermaster area AA (R16a 15.L.4.f)",
                                       manual_faces=[manual_faces[index]] if manual_faces is not None else None)
                 for index in range(hits)]
        steps = area_aa_losses(rolls, len(held), hits)
        return self.post(marker, recipients, affected, aircraft_order, held, sizes, hits, steps, ruling,
                         AIR_QM_INTERDICTION, {"sources": sources, "rolls": rolls}, "Air Quartermaster area AA")

    def post(self, marker, recipients, affected, aircraft_order, held, sizes, hits, steps, ruling, kind, evidence, label,
             flight_changes=()):
        view = self.view
        changes, losses, deliveries = list(flight_changes), {}, {}
        for uid in affected:
            unit = view.units[uid]
            entry = recipients[uid]
            previous = entry["payload"]["status"]
            status = interdicted_supply_status(entry["payload"])
            if previous == "Offensive":
                basis = entry["payload"]["counter_changes"][0]["before"]
                after = {**unit, "ground_supply": basis["ground_supply"]}
                if "supply_marker" in basis:
                    after["supply_marker"] = basis["supply_marker"]
            else:
                after = view._ground_supply_assessment(unit, status)
                marker_state = assess_supply_marker(unit.get("supply_marker"), "Isolated", view.turn_state, legacy_status=status)
                if status == "U2" and supply_marker_status(marker_state) == "U3":
                    # R16a 15.L.4.e–f puts the recipient at U2 before the next ordinary aging review.
                    marker_state = {**marker_state, "initial_level": 2, "onset_game_turn": marker_state["aged_through"]}
                after["supply_marker"] = marker_state
            changes.append({"unit_id": uid, "before": unit, "after": after})
            deliveries[uid] = {"id": entry["action_id"], "sp": entry["payload"]["sp"],
                               "before": view.ground_supply_status(unit), "after": status}
            if "offensive_id" in entry:
                deliveries[uid]["offensive_id"] = entry["offensive_id"]
        for uid in aircraft_order:
            if not steps:
                break
            unit = held[uid]
            definition = self.definitions[unit["type_id"]]
            lost = min(steps, int(2 * sizes[uid]))
            after = damaged_aircraft(view, definition, unit, lost)
            lift = assignment_ratings(definition, view.effective_unit_face(after))[1] if after else 0
            losses[uid] = {"steps": lost, "lift": str(lift)}
            changes.append({"unit_id": uid, "before": unit, "after": after})
            steps -= lost
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"] and change["after"]["hex_key"] is not None}
        delivery = next(iter(recipients.values()))
        payload = {"window": view.movement_window(), "site": list(self.site), "side": delivery["payload"]["side"], "marker": marker,
                   "delivery_id": delivery["action_id"], **evidence, "aircraft": list(aircraft_order), "hits": hits,
                   "recipients": deliveries, "losses": losses, "unapplied_steps": steps,
                   "counter_changes": changes, "ruling": ruling.strip()}
        append_event(view.action_history, kind, payload,
                     f"{label} · {hits} SP interdicted · {sum(loss['steps'] for loss in losses.values())} transport steps lost")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return payload

    def area_recipients(self, marker):
        selected = {}
        for qm, uid, entry in self.recipients():
            if qm == marker:
                selected.setdefault(uid, entry)
        return selected
