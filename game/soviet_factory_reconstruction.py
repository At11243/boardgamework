"""Plan, supply, and emplace a replacement Soviet factory."""

from uuid import uuid4

from counters.counter_faces import face_pixmap, identified_face
from game.action_history import append_event
from game.soviet_rail import SovietRailOperations
from rules.air_replacements import SOVIET_ENGINE_FACTORIES
from rules.foundations import to_fraction
from rules.sides import nationality_key
from rules.soviet_factory_reconstruction import FACTORY_RECONSTRUCTION, FactoryReconstructionLedger, factory_duration, factory_lead_time
from rules.soviet_rail import FACTORY_COMMISSION_PHASE, assigned_factory_engineers, interior_factory_location
from rules.turn_sequence import phasing_side


class SovietFactoryReconstruction:
    def __init__(self, view):
        self.view = view
        self.rail = SovietRailOperations(view)

    def ledger(self):
        history = self.view.action_history
        return FactoryReconstructionLedger(history["entries"][:history["cursor"]])

    def require_window(self, ruling):
        view = self.view
        window = view.movement_window()
        if (not view.board_records or view.history_blocked() or view.turn_state["at_game_turn_start"]
                or phasing_side(view.turn_state) != "allied" or window[2] != FACTORY_COMMISSION_PHASE or not ruling.strip()):
            raise ValueError("Record reconstruction during Soviet Initial Administration with reviewed evidence.")
        return window

    def lost_factory(self, loss):
        view = self.view
        old = loss["counter_changes"][0]["before"]
        definition = view.load_unit_definitions_lookup().get(old["type_id"], {})
        current = view.units.get(old["unit_id"])
        if current and (current["hex_key"] is None or view.hexes.get(current["hex_key"], {}).get("owner_side") == "allied"):
            raise ValueError("This factory has been recovered. Use its existing counter.")
        if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Marker"
                or definition.get("unit_type") != loss["factory_type"] or view.campaign_unit_side(definition) != "allied"
                or nationality_key(definition.get("designation") or "") in SOVIET_ENGINE_FACTORIES):
            raise ValueError("Review a lost factory with an applicable printed SRP or ARP capacity.")
        return old, definition

    def check_city(self, site):
        view = self.view
        props = view.map_definitions.get(site, {})
        if (view.hexes.get(site, {}).get("owner_side") != "allied"
                or "Verified" not in (props.get("review_status"), props.get("details_review_status"))
                or (props.get("settlement") or {}).get("type") not in ("Small City", "Major City", "Great City")):
            raise ValueError("Select a verified Soviet-held city for reconstruction.")

    def credit(self, *, gcp, gulag, ruling):
        window = self.require_window(ruling)
        gcp, gulag = to_fraction(gcp), to_fraction(gulag)
        if min(gcp, gulag) < 0 or not (gcp or gulag):
            raise ValueError("Enter a reviewed Lend-Lease general CP receipt, Gulag worker allocation, or both.")
        row = {"operation": "credit", "window": window, "gcp": str(gcp), "gulag": str(gulag),
               "ruling": ruling.strip(), "counter_changes": []}
        return self.commit(row, f"Reconstruction resources · {gcp} Lend-Lease CP and {gulag} Gulag points")

    def plan(self, loss_id, *, capacity, site=None, interior_city="", ruling, manual_faces=None):
        window = self.require_window(ruling)
        ledger = self.ledger()
        if loss_id not in ledger.losses or loss_id in ledger.projects:
            raise ValueError("Select a Soviet factory loss without a reconstruction plan.")
        lost = ledger.losses[loss_id]
        old, definition = self.lost_factory(lost)
        capacity = to_fraction(capacity)
        duration = factory_duration(capacity)
        if definition["unit_type"] == "Aircraft Factory":
            face = identified_face(old, old.get("face_assignment") or definition, self.view.counter_project_dir)
            printed = (definition.get("factory", {}).get(face, {}).get("capacity_status") or "").casefold()
            if (printed, str(capacity)) not in (("full capacity", "1/2"), ("half capacity", "1/4")):
                raise ValueError("Enter the reviewed ARP output of the lost aircraft factory's playable capacity face.")
        city = interior_city.strip()
        if city and site is not None:
            raise ValueError("Choose either an on-map city or a named city in the Soviet interior.")
        if not city:
            self.check_city(site)
        roll = self.view.dice_service.roll("1D10", manual_faces=manual_faces, purpose="Soviet factory reconstruction lead time")
        ready = lost["window"][0] + factory_lead_time(roll["value"])
        row = {"operation": "plan", "window": window, "loss_id": loss_id, "capacity": str(capacity), "roll": roll,
               "site": list(site) if site is not None else None, "ruling": ruling.strip(), "ready": ready,
               "counter_changes": []}
        if city:
            location = interior_factory_location(city)
            location["source"].update(printed_page=159, pdf_page=161)
            row["off_map_location"] = location
        return self.commit(row, f"{old['name']} reconstruction · work from Game Turn {ready} · {duration} funded turns")

    def engineers(self, project):
        view = self.view
        ledger = self.ledger()
        assigned = assigned_factory_engineers(view.units)
        turn = view.turn_state["game_turn"]
        site = tuple(project["site"]) if project["site"] is not None else None
        if site is not None:
            candidates = self.rail.commissioning_engineers(site)
        else:
            name = nationality_key(project["off_map_location"]["name"])
            candidates = {}
            for uid, unit, definition in self.rail.soviet_counters("Ground unit"):
                face = view.effective_unit_face(unit)
                kind = (definition.get("ground", {}).get(face, {}).get("unit_type_override") or definition.get("unit_type"))
                if (unit["hex_key"] is None and kind in ("Construction Engineer", "Combat Engineer")
                        and nationality_key((unit.get("off_map_location") or {}).get("name") or "") == name):
                    candidates[uid] = view.combat_stacking_points(definition, face, unit["name"])
        return {uid: points for uid, points in candidates.items() if uid not in assigned and (turn, uid) not in ledger.engineers}

    def work(self, loss_id, *, labour, engineers=(), ruling):
        window = self.require_window(ruling)
        ledger = self.ledger()
        project = ledger.projects.get(loss_id)
        if not project or project["completed"] or window[0] < project["ready"]:
            raise ValueError("Select a reconstruction project whose lead time has elapsed.")
        old, _ = self.lost_factory(ledger.losses[loss_id])
        site = tuple(project["site"]) if project["site"] is not None else None
        if site is not None:
            self.check_city(site)
        assigned = self.engineers(project) if labour == "engineers" else {}
        engineers = sorted(engineers)
        if labour not in ("engineers", "gulag") or any(uid not in assigned for uid in engineers):
            raise ValueError("Choose Gulag labour or construction-capable engineers at the reviewed site.")
        sp = sum(assigned[uid] for uid in engineers)
        if labour == "engineers" and sp < 4:
            raise ValueError("Construction requires 4 co-located and unassigned engineer SP this turn.")
        changes, pixmaps = [], {}
        if project["elapsed"] + 1 == factory_duration(project["capacity"]):
            uid = uuid4().hex
            after = {key: old[key] for key in ("type_id", "name", "image_path", "active_face", "face_assignment") if key in old}
            after.update(unit_id=uid, hex_key=site, stack_order=self.rail.next_order(site),
                         factory_reconstructed_capacity=project["capacity"])
            if site is None:
                after["off_map_location"] = project["off_map_location"]
            changes.append({"unit_id": uid, "before": None, "after": after})
            pixmaps[uid] = face_pixmap(after, self.view.counter_project_dir)
        row = {"operation": "work", "window": window, "loss_id": loss_id, "labour": labour,
               "engineers": engineers, "engineer_sp": str(sp), "ruling": ruling.strip(), "counter_changes": changes}
        label = f"{old['name']} · {'reconstructed' if changes else 'one funded reconstruction turn'}"
        return self.commit(row, label, pixmaps)

    def commit(self, row, label, pixmaps=None):
        view = self.view
        append_event(view.action_history, FACTORY_RECONSTRUCTION, row, label)
        view.apply_combat_counter_snapshots(row["counter_changes"], "after", pixmaps or {})
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
