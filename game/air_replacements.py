"""Theatre and model-based aircraft loss postings and rebuilding."""
from copy import deepcopy

from counters.counter_faces import face_pixmap, flipped_instance, validate_assignment
from game.action_history import append_event, air_replacement_history, counter_changes
from game.air_transfer import AirMission
from rules.air_replacements import air_steps, arp_spend, rebuild_step_cost
from rules.foundations import format_fraction, to_fraction
from rules.sides import nationality_key
from rules.romanian_defection import ROMANIAN_DEFECTION, ROMANIAN_NAMES


class AirReplacements:
    def __init__(self, view):
        self.view = view

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def available(self):
        return (self.view.movement_window()[2] == "initial_air_and_naval_coop" and not self.view.history_blocked()
                and bool(self.view.board_records))

    def ledger(self):
        return air_replacement_history(self.entries(), self.view.movement_window()[:2])

    def casualties(self, side):
        definitions = self.view.load_unit_definitions_lookup()
        window = self.view.movement_window()[:2]
        romanian_side = "axis" if any(entry["kind"] == ROMANIAN_DEFECTION and entry["payload"].get("result") == "defected"
                                      for entry in self.entries()) else None
        for entry in self.entries():
            if entry["kind"] == ROMANIAN_DEFECTION and entry["payload"].get("result") == "defected":
                romanian_side = "allied"
            if entry["kind"] not in ("air_supply", "airbase_operation", "close_air_support", "airbase_strike", "infrastructure_strike", "strategic_strike"):
                continue
            row = entry["payload"]
            if row["window"][:2] >= window:
                continue
            for change in counter_changes(entry):
                before, after = change["before"], change["after"]
                definition = definitions.get((before or {}).get("type_id"), {})
                nation = nationality_key(definition.get("nationality") or "")
                affiliation = romanian_side if romanian_side and nation in ROMANIAN_NAMES else self.view.campaign_unit_side(definition)
                if affiliation != side or definition.get("counter_category") != "Air unit":
                    continue
                old = air_steps(definition, self.view.effective_unit_face(before))
                new = air_steps(definition, self.view.effective_unit_face(after)) if after else 0
                if old is not None and new is not None and old > new:
                    key = entry["action_id"], change["unit_id"]
                    yield key, {"before": before, "after": after, "steps": old - new,
                                "nation": "romania" if nation in ROMANIAN_NAMES else nation,
                                "service": nationality_key(definition.get("service") or ""),
                                "model": definition.get("designation") or before["name"],
                                "disposition": "EFT" if entry["kind"] == "airbase_operation" else None}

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

    def administration_scope(self, side, nation, service, theatre, ruling):
        nation = nationality_key(nation)
        if not self.available() or not any(self.view.campaign_unit_side({"nationality": row["name"]}) == side
                                           and nationality_key(row["name"]) == nation
                                           for row in self.view.player_setup["nations"]):
            raise ValueError("Choose a campaign nation during Air Pool Balancing.")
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

    def record_allowance(self, side, nation, service, theatre, wings, ruling):
        row = self.administration_scope(side, nation, service, theatre, ruling)
        scope = tuple(row[field] for field in ("side", "nation", "service", "theatre"))
        if any(key[:3] == scope[:3] and key != scope for key in self.ledger()[4]):
            raise ValueError("Record one on-map theatre allowance per service in this campaign.")
        steps = to_fraction(wings) * 2
        if steps.denominator != 1:
            raise ValueError("Enter the Wing Allowance in whole or half wings.")
        append_event(self.view.action_history, "air_wing_allowance", {**row, "limit_steps": int(steps)}, "Recorded Wing Allowance")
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

    def rebuild(self, key, face, *, standard_t=False, ruling):
        view = self.view
        _, posts, restored, specialist, allowances = self.ledger()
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
            after.pop("last_air_mission", None)
        rate = rebuild_step_cost(definition, face, standard_t)
        scope = tuple(posted[field] for field in ("side", "nation", "service", "theatre", "model"))
        specialist_used, ordinary = arp_spend(new - old, rate, specialist.get(scope, 0))
        cost = specialist_used + ordinary
        allowance = {}
        if scope[:4] in allowances:
            allowance["wing_steps_before"] = self.active_steps(scope[:4])
        change = {"unit_id": key[1], "before": before, "after": after}
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "air_rebuild", {
            "source_id": key[0], "unit_id": key[1], "side": posted["side"], "nation": posted["nation"],
            "service": posted["service"], "theatre": posted["theatre"], "model": posted["model"],
            "steps": new - old, "rate": rate, "cost": str(cost), "specialist_used": str(specialist_used),
            "site": list(site), **allowance,
            "window": view.movement_window(), "ruling": ruling.strip(), "counter_changes": [change],
        }, f"Rebuilt {after['name']} for {format_fraction(cost)} ARP")
        view.apply_combat_counter_snapshots([change], "after", {key[1]: pixmap})
        view.stack_changed.emit()
        view.history_changed.emit()
