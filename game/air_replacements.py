"""Theatre and model-based aircraft loss postings and rebuilding."""
from copy import deepcopy

from counters.counter_faces import face_pixmap, flipped_instance, validate_assignment
from game.action_history import append_event, air_replacement_history, counter_changes
from game.air_transfer import AirMission
from rules.air_operations import airbase_loss_disposition
from rules.air_quartermaster import AIR_QM_ASSIGNMENT, AIR_QM_COMBAT
from rules.air_engagement import formation_loss_disposition
from rules.airlift_aa import airlift_loss_disposition
from rules.airlift_interception import airlift_atac_disposition
from rules.air_replacements import (
    AIR_DEAD_TRANSFER, ARP_INFANTRY_CONVERSION, air_steps, arp_spend, rebuild_step_cost,
    transfer_wing_steps, wing_steps,
)
from rules.initial_phase import INITIAL_TASKS
from game.factory_replacements import stage_factory_draws
from rules.foundations import format_fraction, to_fraction
from rules.sides import nationality_key
from rules.national_defection import defection_sides, update_defection_sides, FINNISH_NAMES
from rules.national_surrender import finnish_internment
from rules.naval_air_strike import NAVAL_AIR_STRIKE, carrier_strike_loss_disposition
from rules.romanian_defection import ROMANIAN_NAMES
from rules.turn_sequence import phasing_side
from rules.turn_handoff import AIR_LOSS_SOURCES, AIR_RECOVERY


class AirReplacements:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def available(self):
        return (self.view.movement_window()[2] == "initial_air_and_naval_coop" and not self.view.history_blocked()
                and bool(self.view.board_records))

    def conversion_available(self):
        return (self.view.movement_window()[2] in INITIAL_TASKS and not self.view.history_blocked()
                and bool(self.view.board_records))

    def ledger(self):
        return air_replacement_history(self.entries(), self.view.movement_window()[:2])

    def casualties(self, side, *, include_current=False):
        definitions = self.view.load_unit_definitions_lookup()
        window = self.view.movement_window()[:2]
        entries = self.entries()
        political_sides = defection_sides(entries)
        for entry in entries:
            update_defection_sides(political_sides, entry)
            if entry["kind"] not in AIR_LOSS_SOURCES and not finnish_internment(entry):
                continue
            row = entry["payload"]
            if row["window"][:2] > window or row["window"][:2] == window and not include_current:
                continue
            for change in counter_changes(entry):
                before, after = change["before"], change["after"]
                definition = definitions.get((before or {}).get("type_id"), {})
                nation = nationality_key(definition.get("nationality") or "")
                affiliation = political_sides.get(nation) or self.view.campaign_unit_side(definition)
                if affiliation != side or definition.get("counter_category") != "Air unit":
                    continue
                old = air_steps(definition, self.view.effective_unit_face(before))
                new = air_steps(definition, self.view.effective_unit_face(after)) if after else 0
                known_loss = old is not None and new is not None and old > new
                pending_loss = (include_current and (old is None or new is None)
                                and (after is None or before.get("active_face") != after.get("active_face")))
                if known_loss or pending_loss:
                    key = entry["action_id"], change["unit_id"]
                    yield key, {"before": before, "after": after, "steps": old - new if known_loss else None,
                                "nation": "romania" if nation in ROMANIAN_NAMES else "finland" if nation in FINNISH_NAMES else nation,
                                "service": nationality_key(definition.get("service") or ""),
                                "model": definition.get("designation") or before["name"],
                                "window": row["window"][:2],
                                "disposition": ("interned" if finnish_internment(entry) else
                                                "EFT" if entry["kind"] == AIR_QM_ASSIGNMENT else
                                                row.get("fighter_losses", {}).get(change["unit_id"], {}).get("disposition", "EHT")
                                                if entry["kind"] in AIR_QM_COMBAT else
                                                "EHT" if entry["kind"] == "airborne_drop" and row.get("crash_capture") else
                                                airbase_loss_disposition(row, change["unit_id"]) if entry["kind"] == "airbase_operation" else
                                                carrier_strike_loss_disposition(row) if entry["kind"] == NAVAL_AIR_STRIKE else
                                                (airlift_atac_disposition(row, change["unit_id"])
                                                 or airlift_loss_disposition(row, change["unit_id"])) if entry["kind"] == "air_transport" else
                                                row.get("disposition") if entry["kind"] == AIR_RECOVERY else
                                                formation_loss_disposition(row, change["unit_id"]))}

    def record_credit(self, side, key, theatre, model, disposition, ruling):
        if not self.available():
            raise ValueError("Post aircraft losses during Initial Phase Air Pool Balancing.")
        loss = dict(self.casualties(side)).get(key)
        if loss is None or (loss["disposition"] and disposition != loss["disposition"]):
            raise ValueError("Choose a prior aircraft casualty with the applicable territory disposition.")
        append_event(self.view.action_history, "air_arp_post", {
            "source_id": key[0], "unit_id": key[1], "side": side, "nation": loss["nation"], "service": loss["service"],
            "theatre": nationality_key(theatre), "model": nationality_key(model), "steps": loss["steps"],
            "disposition": disposition, "player_turn": self.view.movement_window()[:2], "ruling": ruling.strip(),
        }, f"Posted {loss['before']['name']} aircraft loss")
        self.view.history_changed.emit()

    def administration_scope(self, side, nation, service, theatre, ruling, *, conversion=False):
        nation = nationality_key(nation)
        available = self.conversion_available() if conversion else self.available()
        if not available or not any(self.view.campaign_unit_side({"nationality": row["name"]}) == side
                                    and nationality_key(row["name"]) == nation for row in self.view.player_setup["nations"]):
            raise ValueError("Choose a campaign nation during the Initial Phase." if conversion
                             else "Choose a campaign nation during Air Pool Balancing.")
        return {
            "side": side, "nation": nation, "service": nationality_key(service), "theatre": nationality_key(theatre),
            "player_turn": self.view.movement_window()[:2], "ruling": ruling.strip(),
        }

    def record_receipt(self, side, nation, service, theatre, model, amount, ruling, *, specialist=False, due=None, source_ref=""):
        row = self.administration_scope(side, nation, service, theatre, ruling)
        row.update(model=nationality_key(model), amount=str(to_fraction(amount)), specialist=specialist)
        if due is not None:
            row.update(due=list(due), source_ref=source_ref.strip())
        kind = "air_arp_schedule" if due is not None else "air_arp_receipt"
        append_event(self.view.action_history, kind, row, f"{'Scheduled' if due is not None else 'Recorded'} ARP receipt for {model.strip()}")
        self.view.history_changed.emit()

    def transfer_points(self, side, nation, service, origin, theatre, model, amount, ruling, *, reference, specialist):
        if side != phasing_side(self.view.turn_state):
            raise ValueError("Transfer aircraft replacements during the owning Air Pool Balancing substep.")
        row = self.administration_scope(side, nation, service, theatre, ruling)
        row.update(from_theatre=nationality_key(origin), model=nationality_key(model),
                   amount=str(to_fraction(amount)), specialist=specialist, reference=reference.strip())
        append_event(self.view.action_history, "air_arp_transfer", row, f"Transferred ARPs for {model.strip()}")
        self.view.history_changed.emit()

    def dead_pool_candidates(self, side):
        _, posted, restored, _, _ = self.ledger()
        return {key: (loss["before"]["name"], posted[key]) for key, loss in self.casualties(side)
                if key in posted and not restored.get(key) and loss["after"] is None and key[1] not in self.view.units}

    def transfer_dead_aircraft(self, side, key, theatre, ruling):
        if not self.available() or side != phasing_side(self.view.turn_state):
            raise ValueError("Move an eliminated aircraft between dead pools during the owning Air Pool Balancing.")
        candidate = self.dead_pool_candidates(side).get(key)
        if not candidate:
            raise ValueError("Choose a posted eliminated aircraft for the dead-pool transfer.")
        name, posted = candidate
        row = self.administration_scope(side, posted["nation"], posted["service"], theatre, ruling)
        row.update(source_id=key[0], unit_id=key[1], model=posted["model"], from_theatre=posted["theatre"])
        append_event(self.view.action_history, AIR_DEAD_TRANSFER, row, f"Transferred {name} to theatre dead pool")
        self.view.history_changed.emit()

    def off_map_allowances(self):
        return {tuple(row[field] for field in ("side", "nation", "service", "theatre"))
                for entry in self.entries() if entry["kind"] == "air_wing_allowance"
                and (row := entry["payload"]).get("off_map")}

    def record_allowance(self, side, nation, service, theatre, wings, ruling, *, off_map=False):
        row = self.administration_scope(side, nation, service, theatre, ruling)
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        allowances = self.ledger()[4]
        external = self.off_map_allowances()
        if off_map:
            if side != phasing_side(self.view.turn_state) or scope in allowances:
                raise ValueError("Record a new off-map allowance during the owning Air Pool Balancing substep.")
            row["off_map"] = True
        elif scope in external or any(key[:3] == scope[:3] and key != scope and key not in external
                                      for key in allowances):
            raise ValueError("Record one on-map theatre allowance per service in this campaign.")
        append_event(self.view.action_history, "air_wing_allowance", {**row, "limit_steps": wing_steps(wings)},
                     "Recorded off-map Wing Allowance" if off_map else "Recorded Wing Allowance")
        self.view.history_changed.emit()

    def transfer_allowance(self, side, nation, service, origin, theatre, wings, ruling, *, reference, active_origin=None):
        if side != phasing_side(self.view.turn_state):
            raise ValueError("Transfer Wing Allowance during the owning Air Pool Balancing substep.")
        row = self.administration_scope(side, nation, service, theatre, ruling)
        destination = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        origin = (*destination[:3], nationality_key(origin))
        allowances = self.ledger()[4]
        external = self.off_map_allowances()
        if (origin not in allowances or destination not in allowances
                or (origin in external) == (destination in external)):
            raise ValueError("Choose a recorded on-map and a recorded off-map theatre for the same service.")
        if origin in external:
            if active_origin in (None, ""):
                raise ValueError("Review the active off-map wings remaining in the originating theatre.")
            active = wing_steps(active_origin)
        else:
            active = self.active_steps(origin)
        steps = wing_steps(wings)
        if not steps:
            raise ValueError("Transfer a positive Wing Allowance.")
        _, limit = transfer_wing_steps(allowances[origin], allowances[destination], steps, active)
        row.update(limit_steps=limit, transfer={"origin": origin[-1], "steps": steps, "active_steps": active,
                                                "reference": reference.strip()})
        append_event(self.view.action_history, "air_wing_allowance", row, "Transferred Wing Allowance")
        self.view.history_changed.emit()

    def purchase_allowance(self, side, nation, service, theatre, wings, ruling, *, origin, payment, specialist=False):
        if side != phasing_side(self.view.turn_state):
            raise ValueError("Buy Wing Allowance during the owning Air Pool Balancing substep.")
        row = self.administration_scope(side, nation, service, theatre, ruling)
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        prior = self.ledger()[4].get(scope)
        if prior is None or scope in self.off_map_allowances():
            raise ValueError("Record this air service's on-map Wing Allowance before adding to it.")
        wings = to_fraction(wings)
        if wings.denominator != 1 or wings <= 0:
            raise ValueError("Buy a positive whole number of Wing Allowance points.")
        payment = self.arp_payment(origin, payment, specialist)
        row.update(limit_steps=prior + 2 * int(wings), purchase={**payment, "wings": int(wings)})
        append_event(self.view.action_history, "air_wing_allowance", row, "Purchased Wing Allowance")
        self.view.history_changed.emit()

    @staticmethod
    def arp_payment(origin, payment, specialist):
        models = {nationality_key(model): str(to_fraction(amount)) for model, amount in payment.items()}
        if len(models) != len(payment):
            raise ValueError("List each aircraft model only once in the payment.")
        return {"origin": nationality_key(origin), "models": models, "specialist": specialist}

    def convert_to_infantry(self, side, nation, service, theatre, ground_service, srp, ruling, *, origin,
                            payment, specialist=False):
        if side != phasing_side(self.view.turn_state):
            raise ValueError("Convert ARPs during the owning Initial Phase.")
        row = self.administration_scope(side, nation, service, theatre, ruling, conversion=True)
        srp = to_fraction(srp)
        if srp.denominator != 1 or srp <= 0:
            raise ValueError("Convert ARPs to a positive whole number of Infantry SRPs.")
        row.update(initial_phase=self.view.movement_window()[2], infantry_srp=int(srp),
                   ground_service=nationality_key(ground_service), payment=self.arp_payment(origin, payment, specialist))
        append_event(self.view.action_history, ARP_INFANTRY_CONVERSION, row, "Converted ARPs to Infantry SRPs")
        self.view.history_changed.emit()

    def active_steps(self, scope):
        side, nation, service, _ = scope
        definitions = self.view.load_unit_definitions_lookup()
        total = 0
        for unit in self.view.units.values():
            definition = definitions.get(unit["type_id"], {})
            if (unit["hex_key"] is None or definition.get("counter_category") != "Air unit"
                    or self.view.campaign_unit_side(definition) != side
                    or nationality_key(definition.get("nationality") or "") != nation
                    or nationality_key(definition.get("service") or "") != service):
                continue
            steps = air_steps(definition, self.view.effective_unit_face(unit))
            if steps is None:
                raise ValueError(f"Review the Wing or Squadron strength of {unit['name']} before checking the allowance.")
            total += steps
        return total

    def waiting_gliders(self, side):
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        for uid, unit in view.units.items():
            if unit.get("glider_recovery_turn", 0) <= view.movement_window()[0]:
                continue
            definition = definitions.get(unit["type_id"], {})
            face = view.effective_unit_face(unit)
            if (unit.get("air_base") and view.campaign_unit_side(definition) == side
                    and definition.get("aircraft", {}).get(face, {}).get("aircraft_type_code") == "G"
                    and air_steps(definition, face) is not None):
                yield uid, unit, definition, air_steps(definition, face)

    def replace_gliders(self, uid, theatre, ruling):
        view = self.view
        side = view.turn_state["side_order"][view.turn_state["player_turn_index"]]
        candidate = next((item for item in self.waiting_gliders(side) if item[0] == uid), None)
        if not self.available() or not candidate or not theatre.strip() or not ruling.strip():
            raise ValueError("Choose a waiting glider and record its replacement pool in Initial Air Pool Balancing.")
        _, unit, definition, cost = candidate
        if not AirMission(view).can_land(unit["hex_key"], side):
            raise ValueError("Replace gliders at a friendly usable airbase.")
        window = view.movement_window()
        after = {**unit, "glider_recovery_turn": window[0]}
        row = {"window": window, "side": side, "nation": nationality_key(definition.get("nationality") or ""),
               "service": nationality_key(definition.get("service") or ""), "theatre": nationality_key(theatre),
               "model": nationality_key(definition.get("designation") or unit["name"]), "squadrons": cost,
               "ruling": ruling.strip(), "counter_changes": [{"unit_id": uid, "before": unit, "after": after}]}
        append_event(view.action_history, "glider_arp_replace", row, f"{unit['name']} · replaced using {cost} ARP")
        view.apply_combat_counter_snapshots(row["counter_changes"], "after", {uid: face_pixmap(after, view.counter_project_dir)})
        view.history_changed.emit()

    def rebuild(self, key, face, *, standard_t=False, ruling, arrival=None, use_local_factory=False):
        view = self.view
        balances, posts, restored, specialist, allowances = self.ledger()
        posted = posts.get(key)
        rebuilt_steps = restored.get(key, 0)
        if not self.available() or posted is None or rebuilt_steps >= posted["steps"]:
            raise ValueError("Choose a posted aircraft loss with unrestored steps during Air Pool Balancing.")
        loss = dict(self.casualties(posted["side"])).get(key)
        site = view.selected_hex_key
        base = AirMission(view).airbases().get(site)
        if loss is None or base is None or not AirMission(view).can_land(site, posted["side"]):
            raise ValueError("Select a friendly usable airbase and confirm its supply and Wing Allowance.")
        before = view.units.get(key[1])
        if (loss["after"] is None and rebuilt_steps == 0) != (before is None) or (before and before["hex_key"] != site):
            raise ValueError("A surviving squadron must be present at this airbase to rebuild it.")
        source = before or loss["before"]
        definition = view.load_unit_definitions_lookup().get(source["type_id"], {})
        old = air_steps(definition, view.effective_unit_face(source)) if before else 0
        new = air_steps(definition, face)
        if old is None or new is None or not 0 < new - old <= posted["steps"] - rebuilt_steps:
            raise ValueError("Choose a verified stronger aircraft face.")
        after = deepcopy(source)
        if view.effective_unit_face(source) != face:
            assignment = source.get("face_assignment") or {field: definition.get(field) for field in (
                "front_image", "back_image", "back_appearance", "blank_back_color")}
            validate_assignment(assignment)
            after["face_assignment"] = assignment
            after["active_face"] = view.effective_unit_face(source)
            after, _ = flipped_instance(after, view.counter_project_dir)
        after.update(hex_key=site, air_base=deepcopy(base), mission=None)
        if before is None:
            after["stack_order"] = max((unit["stack_order"] for unit in view.units.values()
                                       if unit["hex_key"] == site), default=-1) + 1
            for field in ("last_air_mission", "naval_air_home", "deck_partner", "deck_transport", "deck_ready"):
                after.pop(field, None)
        rate = rebuild_step_cost(definition, face, standard_t)
        scope = tuple(posted[field] for field in ("side", "nation", "service", "theatre", "model"))
        specialist_used, ordinary = arp_spend(new - old, rate, specialist.get(scope, 0))
        cost = specialist_used + ordinary
        factory_spending = {}
        if use_local_factory:
            review = {**posted, "site": list(site), "window": view.movement_window()}
            remaining, factory_spending["local_factory_draws"] = stage_factory_draws(
                view, self.entries(), review, {"arp": ordinary}, air=True)
            ordinary = remaining["arp"]
        allowance = {}
        if scope[:4] in self.off_map_allowances():
            raise ValueError("Transfer the aircraft and replacement points to their on-map theatre before rebuilding.")
        if scope[:4] in allowances:
            allowance["wing_steps_before"] = self.active_steps(scope[:4])
            if allowance["wing_steps_before"] + new - old > allowances[scope[:4]]:
                raise ValueError("The rebuild would exceed the recorded Wing Allowance.")
        if ordinary > balances.get(scope, 0):
            raise ValueError("Aircraft rebuilding needs sufficient ARPs in its pool.")
        description = f"Rebuilt {after['name']} for {format_fraction(cost)} ARP"
        supply = {}
        if before is None:
            from game.arrival_supply import stage_arrival

            review, after, pixmap, note = stage_arrival(view, after, posted["side"], "Air unit",
                                                       **(arrival or {"ruling": ruling}))
            supply["arrival_supply"] = review
            description += f" · {note}"
        else:
            pixmap = face_pixmap(after, view.counter_project_dir)
        change = {"unit_id": key[1], "before": before, "after": after}
        append_event(view.action_history, "air_rebuild", {
            "source_id": key[0], "unit_id": key[1], "side": posted["side"], "nation": posted["nation"],
            "service": posted["service"], "theatre": posted["theatre"], "model": posted["model"],
            "steps": new - old, "rate": rate, "cost": str(cost), "specialist_used": str(specialist_used),
            "site": list(site), **allowance, **supply, **factory_spending,
            "window": view.movement_window(), "ruling": ruling.strip(), "counter_changes": [change],
        }, description)
        view.apply_combat_counter_snapshots([change], "after", {key[1]: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
