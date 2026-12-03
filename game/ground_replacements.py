"""Apply reviewed ground replacements to a campaign's existing counters and history."""

from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap, identified_face, validate_assignment
from counters.counter_state import stack_ids
from game.action_history import append_event, counter_changes, replacement_history
from maps.mapping_fields import terrain_component_verified
from rules.foundations import to_fraction
from rules.national_operations import political_rebuild_priority
from rules.replacements import CARRIED_REDUCED, LOSS_ACTIONS, cargo_replacement_losses, casualty_window, chart_cost, loss_disposition, serialized
from rules.ground_reconnaissance import GROUND_RECCE
from rules.sides import nationality_key
from rules.romanian_defection import ROMANIAN_DEFECTION, ROMANIAN_NAMES
from rules.turn_sequence import non_phasing_side, phasing_side
from rules.amphibious_evacuation import EVACUATION


class GroundReplacements:
    def __init__(self, view):
        self.view = view

    def available(self):
        return (bool(self.view.board_records) and not self.view.history_blocked()
                and self.view.movement_window()[2] == "initial_administration")

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def ledger(self):
        return replacement_history(self.entries())

    def friendly_nations(self):
        side = phasing_side(self.view.turn_state)
        return {nationality_key(row["name"]): row["name"] for row in self.view.player_setup["nations"]
                if self.view.campaign_unit_side({"nationality": row["name"]}) == side}

    def motor_pools(self, unit):
        view = self.view
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        if (not self.available() or phasing_side(view.turn_state) != "axis" or not unit.get("demotorised")
                or view.campaign_unit_side(definition) != "axis" or not unit.get("hex_key")):
            return {}
        identity = "axis", nationality_key(definition.get("nationality") or ""), nationality_key(definition.get("service") or "")
        pools, _, _ = self.ledger()
        return {scope: amounts["armour"] for scope, amounts in pools.items()
                if scope[:3] == identity and amounts["armour"] > 0}

    def restore_motorisation(self, uid, scope, armour_value, *, ruling):
        view = self.view
        unit = view.units[uid]
        pools = self.motor_pools(unit)
        value = to_fraction(armour_value)
        if scope not in pools or value <= 0 or not ruling.strip():
            raise ValueError("Confirm this Axis counter's theatre pool and its positive Armour SRP value.")
        if pools[scope] < value / 2:
            raise ValueError("The selected theatre pool has insufficient Armour SRPs.")
        side, nation, service, theatre = scope
        after = {key: item for key, item in unit.items() if key != "demotorised"}
        append_event(view.action_history, "motor_restore", {
            "side": side, "nation": nation, "service": service, "theatre": theatre,
            "unit_id": uid, "player_turn": view.movement_window()[:2], "armour_value": str(value),
            "ruling": ruling.strip(), "counter_change": {"unit_id": uid, "before": unit, "after": after},
        }, f"Restored motorisation for {unit['name']} for {value / 2} Armour SRP")
        view.units[uid] = after
        view.stack_changed.emit()
        view.history_changed.emit()

    def donate(self, scope, *, recipient, service, basis, ruling):
        view = self.view
        side, nation, donor_service, theatre = scope
        friendly = self.friendly_nations()
        if (not self.available() or side != phasing_side(view.turn_state) or nation not in friendly
                or recipient not in friendly or scope not in self.ledger()[0]):
            raise ValueError("Donate from a phasing-side theatre pool to a friendly nation during Initial Phase administration.")
        if nationality_key(service) in ("", "unknown"):
            raise ValueError("Confirm the recipient service pool.")
        payload = {"side": side, "nation": nation, "service": donor_service, "theatre": theatre,
                   "recipient_nation": recipient, "recipient_service": nationality_key(service),
                   "player_turn": view.movement_window()[:2], "basis": basis, "ruling": ruling.strip()}
        append_event(view.action_history, "replacement_donation", payload,
                     f"Ground SRP donation: {friendly[nation]} to {friendly[recipient]}")
        view.history_changed.emit()

    def losses(self):
        view = self.view
        current = view.movement_window()[:2]
        side = phasing_side(view.turn_state)
        definitions = view.load_unit_definitions_lookup()
        losses = {}
        arrivals = {entry["payload"]["reference"] for entry in self.entries()
                    if entry["kind"] == EVACUATION and entry["payload"]["operation"] == "arrive"}
        romanian_side = "axis" if any(entry["kind"] == ROMANIAN_DEFECTION and entry["payload"].get("result") == "defected"
                                      for entry in self.entries()) else None
        for entry in self.entries():
            if entry["kind"] == ROMANIAN_DEFECTION and entry["payload"].get("result") == "defected":
                romanian_side = "allied"
            embarked = cargo_replacement_losses(entry)
            payload = entry["payload"] if entry["kind"] == EVACUATION else entry.get("payload", {})
            evacuated = entry["kind"] == EVACUATION and payload["operation"] == "embark" and payload["reference"] in arrivals
            if entry["kind"] not in LOSS_ACTIONS and not embarked and not evacuated:
                continue
            payload = entry["payload"]
            turn = payload.get("before_turn", {})
            window = casualty_window(entry)
            if window >= current:
                continue
            attack = next((attack for attack in turn.get("declared_attacks", ())
                           if attack["attack_id"] == payload.get("attack_id")), {})
            attackers = payload.get("attackers", attack.get("attacker_ids", ()))
            partisans = {uid for group in payload["groups"] for uid in group["partisans"]} if entry["kind"] == GROUND_RECCE else set()
            for change in counter_changes(entry):
                before, after = change["before"], change["after"]
                if after and all(before.get(field) == after.get(field) for field in ("active_face", "image_path")):
                    continue
                definition = definitions.get(before["type_id"], {})
                category = definition.get("counter_category")
                if category not in (None, "", "Unknown", "Ground unit"):
                    continue
                uid = change["unit_id"]
                if uid in partisans or (embarked and uid not in embarked):
                    continue
                actor_index = window[1] if uid in attackers else 1 - window[1]
                if turn:
                    historic_side = turn["side_order"][actor_index]
                elif evacuated:
                    historic_side = payload["side"]
                elif entry["kind"] == "convoy_engagement":
                    historic_side = next((form["payload"]["side"] for form in self.entries()
                                          if form["kind"] == "naval_task_group"
                                          and form["payload"]["group_id"] == payload["groups"][1]), None)
                else:
                    historic_side = "axis"
                label = nationality_key(definition.get("nationality") or "")
                affiliation = romanian_side if romanian_side and label in ROMANIAN_NAMES else view.campaign_unit_side(definition)
                if (affiliation or historic_side) != side:
                    continue
                evidence = next((row for row in (*payload.get("replacement_losses", []), *payload.get("casualties", []))
                                 if row["unit_id"] == uid), change)
                nation = next((row["name"] for row in view.player_setup["nations"]
                               if any(nationality_key(name) == label for name in (row["name"], *row.get("aliases", [])))), "")
                loss_id = entry["action_id"], uid
                price, status, actual = self.loss_ratings(definition, before, after, embarked.get(uid, evidence.get("sp")))
                losses[loss_id] = {
                    "change": change, "window": window, "description": entry["description"],
                    "definition": definition, "nation": nationality_key(nation),
                    "service": definition.get("service") or "", "price": price,
                    "actual": actual, "status": status,
                    "disposition": loss_disposition(entry, uid),
                    "needs_definition": not nation or category != "Ground unit" or definition.get("review_status") != "Verified",
                }
        return losses

    def face_status(self, unit, definition):
        if definition.get("review_status") != "Verified":
            raise ValueError("A verified ground definition is required to identify the counter's strength face.")
        assignment = unit.get("face_assignment") or definition
        face = identified_face(unit, assignment, self.view.counter_project_dir)
        status = definition.get("faces", {}).get(face, {}).get("status")
        if face == "front" and status in (None, "", "Unknown", "Not applicable") and assignment.get("back_appearance") == "Blank color":
            status = "Full strength"
        return face, status

    def loss_ratings(self, definition, before, after, actual):
        if definition.get("review_status") != "Verified":
            return None, None, actual
        try:
            old_face, status = self.face_status(before, definition)
            new_face = self.face_status(after, definition)[0] if after else None
            full = next((face for face, data in definition.get("faces", {}).items()
                         if data.get("status") == "Full strength"), None)
            if full is None and status == "Full strength":
                full = old_face
            if actual is None:
                actual = str(self.view.combat_stacking_points(definition, old_face, before["name"])
                             - (self.view.combat_stacking_points(definition, new_face, before["name"]) if new_face else 0))
            price = chart_cost(definition, full, self.view.combat_stacking_points(definition, full, before["name"])) if full else None
        except ValueError:
            return None, None, actual
        return price, status, actual

    def ready_to_rebuild(self, losses, posts, rebuilt):
        latest = {loss_id[1]: loss_id for loss_id in losses}
        ready = {}
        window = self.view.movement_window()[:2]
        for loss_id, (post, change) in posts.items():
            uid = loss_id[1]
            if latest.get(uid) != loss_id or not post["replaceable"]:
                continue
            previous = rebuilt.get(loss_id)
            if previous and (previous["step"] != "dead_to_reduced" or window <= previous["player_turn"]):
                continue
            reduced = previous["counter_change"]["after"] if previous else change["after"]
            live = self.view.units.get(uid)
            if reduced is None:
                if live is None:
                    ready[loss_id] = losses[loss_id]
            elif (live and live["type_id"] == reduced["type_id"] and live["image_path"] == reduced["image_path"]
                  and live.get("active_face") == reduced.get("active_face")):
                ready[loss_id] = losses[loss_id]
        return ready

    def political_priority(self, losses, posts, rebuilt):
        view = self.view
        state = view.turn_state
        if phasing_side(state) != "axis" or (state["year"], state["month"], state["half"]) <= (1944, 7, "II"):
            return {}
        definitions = view.load_unit_definitions_lookup()
        pending = {}
        for uid, unit in view.units.items():
            definition = definitions.get(unit["type_id"], {})
            if (unit["hex_key"] is not None and political_rebuild_priority(definition)
                    and view.campaign_unit_side(definition) == "axis"):
                try:
                    _, status = self.face_status(unit, definition)
                except ValueError:
                    continue
                if status == "Reduced":
                    pending[uid] = unit["name"]
        latest = {loss_id[1]: loss_id for loss_id in losses}
        for uid, loss_id in latest.items():
            loss = losses[loss_id]
            post = posts.get(loss_id)
            if (uid not in view.units and political_rebuild_priority(loss["definition"])
                    and loss["change"]["after"] is None and loss_id not in rebuilt
                    and (post is None or post[0]["replaceable"])):
                pending[uid] = loss["change"]["before"]["name"]
        return pending

    def carried_priority_losses(self, losses, posts, rebuilt):
        """Expose opening or imported reduced formations with no combat loss event."""
        view = self.view
        definitions = view.load_unit_definitions_lookup()
        known = {loss_id[1] for loss_id in losses}
        candidates = {}
        for uid in self.political_priority(losses, posts, rebuilt).keys() - known:
            unit = view.units.get(uid)
            key = CARRIED_REDUCED, uid
            if unit is None or unit["hex_key"] is None or key in rebuilt:
                continue
            definition = definitions[unit["type_id"]]
            price, status, _ = self.loss_ratings(definition, unit, unit, "0")
            candidates[key] = {"change": {"before": unit, "after": unit}, "definition": definition, "price": price,
                               "description": "Carried reduced priority formation", "window": view.movement_window()[:2],
                               "nation": "germany", "service": definition.get("service") or "",
                               "status": status, "needs_definition": False}
        return candidates

    def post(self, loss_id, *, service, theatre, basis, divisor, share, mode, replaceable, penal, ruling):
        if not self.available():
            raise ValueError("Review combat replacements in the owning Initial Phase administration substep.")
        loss = self.losses().get(loss_id)
        if loss is None:
            raise ValueError("Select an earlier combat loss of the phasing side.")
        if loss["needs_definition"]:
            raise ValueError("Review the ground counter definition and its nation in Unit Editor before posting.")
        if service.strip().casefold() in ("", "unknown") or theatre.strip().casefold() in ("", "unknown"):
            raise ValueError("Confirm the service pool and theatre before posting.")
        name = loss["change"]["before"]["name"]
        payload = {
            "source_id": loss_id[0], "unit_id": loss_id[1],
            "nation": loss["nation"], "side": phasing_side(self.view.turn_state),
            "service": nationality_key(service), "theatre": nationality_key(theatre),
            "player_turn": self.view.movement_window()[:2],
            "basis": basis, "divisor": divisor, "share": share, "mode": mode,
            "disposition": loss["disposition"], "recorded_sp": loss["actual"],
            "replaceable": replaceable, "penal": penal, "ruling": ruling.strip(),
        }
        append_event(self.view.action_history, "replacement_post", payload,
                     f"Ground replacement loss reviewed: {name}")
        self.view.history_changed.emit()

    def rebuild(self, loss_id, *, target_status, basis, heavy, heavy_class, ruling, carried_scope=None):
        if not self.available():
            raise ValueError("Rebuild ground counters in the owning Initial Phase administration substep.")
        view = self.view
        pools, posts, rebuilt = self.ledger()
        losses = self.losses()
        carried = loss_id[0] == CARRIED_REDUCED
        if carried:
            loss = self.carried_priority_losses(losses, posts, rebuilt).get(loss_id)
        else:
            loss = self.ready_to_rebuild(losses, posts, rebuilt).get(loss_id)
        if loss is None:
            raise ValueError("Select a reviewed and still available casualty.")
        if carried:
            if (carried_scope not in pools
                    or carried_scope[:3] != ("axis", "germany", nationality_key(loss["service"]))):
                raise ValueError("Choose a recorded theatre pool for this formation's German service.")
            post = dict(zip(("side", "nation", "service", "theatre"), carried_scope))
            post.update(source_id=CARRIED_REDUCED, unit_id=loss_id[1], penal=False)
            change = loss["change"]
        else:
            post, change = posts[loss_id]
        uid = loss_id[1]
        live = view.units.get(uid)
        old = live or change["before"]
        definition = loss["definition"]
        if post["nation"] == "germany" and not political_rebuild_priority(definition):
            pending = self.political_priority(losses, posts, rebuilt)
            if pending:
                names = ", ".join(sorted(set(pending.values())))
                raise ValueError(f"Political Reliability (17.C.4.f) requires rebuilding these formations first: {names}.")
        key = live["hex_key"] if live else view.selected_hex_key
        props = view.map_definitions.get(key, {})
        if (view.hexes.get(key, {}).get("owner_side") != post["side"] or not terrain_component_verified(props)
                or props.get("surface") not in ("Land", "Mixed land/water")):
            raise ValueError("Rebuild on a hex with confirmed friendly ownership and verified land terrain.")
        definitions = view.load_unit_definitions_lookup()
        enemy = non_phasing_side(view.turn_state)
        if any(view.campaign_unit_side(definitions.get(view.units[item]["type_id"])) == enemy
               for item in stack_ids(view.units, key)):
            raise ValueError("An enemy counter occupies the selected rebuild hex.")
        if live and (self.face_status(live, definition)[1] != "Reduced" or target_status != "Full strength"):
            raise ValueError("An on-map counter must have a reviewed reduced face and rebuild to full strength.")
        assignment = old.get("face_assignment") or {field: definition.get(field) for field in
                                                    ("front_image", "back_image", "back_appearance", "blank_back_color")}
        validate_assignment(assignment)
        faces = [face for face in ("front", "back")
                 if (face != "back" or assignment["back_appearance"] == "Printed image")
                 and self.face_status({**old, "active_face": face}, definition)[1] == target_status]
        if len(faces) != 1:
            raise ValueError("The requested strength face needs a unique reviewed assignment in Unit Editor.")
        face = faces[0]
        if heavy_class != "none":
            self.check_heavy_class(definition, face, heavy_class)
        after = deepcopy(old)
        if not live:
            for field in ("entrained", "rail_travel", "ground_movement", "overrun_effects", "ground_supply",
                          "supply_marker", "collapse_check"):
                after.pop(field, None)
            stack = stack_ids(view.units, key)
            order = max((view.units[item]["stack_order"] for item in stack), default=-1) + 1
            after.update(hex_key=key, stack_order=order)
        after.update(active_face=face, face_assignment=deepcopy(assignment), image_path=assignment[f"{face}_image"])
        penal = not live and post["penal"]
        if penal and target_status != "Full strength":
            raise ValueError("A scheduled Penal return uses its full-strength face.")
        step = ("reduced_to_full" if live else "penal_return" if penal else
                "dead_to_full" if target_status == "Full strength" else "dead_to_reduced")
        snapshot = {"unit_id": uid, "before": live, "after": after}
        payload = {
            **{field: post[field] for field in ("source_id", "unit_id", "side", "nation", "service", "theatre")},
            "player_turn": view.movement_window()[:2], "step": step, "basis": basis,
            "heavy": heavy, "heavy_class": heavy_class, "ruling": ruling.strip(),
            "counter_change": snapshot,
        }
        pixmap = face_pixmap(after, view.counter_project_dir)
        append_event(view.action_history, "replacement_rebuild", payload,
                     f"Ground replacement: {old['name']} rebuilt to {target_status.lower()}")
        view.apply_combat_counter_snapshots([snapshot], "after", {uid: pixmap})
        view.history_changed.emit()

    @staticmethod
    def check_heavy_class(definition, face, heavy_class):
        details = definition.get("faces", {})
        full = next((name for name, row in details.items() if row.get("status") == "Full strength"), face)
        ratings = definition.get("ground", {}).get(full, {})
        size = ratings.get("unit_size_override") or definition.get("unit_size")
        kind = ratings.get("unit_type_override") or definition.get("unit_type")
        if heavy_class == "battalion" and size == "Battalion" and kind in ("Armour", "Heavy Armour"):
            return  # Player rules on verified heavy designation.
        if (heavy_class == "panzer16" and size == "Division" and kind == "Armour"
                and str(ratings.get("movement")) == "16"
                and "Semi Motorized" not in details.get(full, {}).get("descriptors", [])):
            return
        raise ValueError("The reviewed counter does not match the selected Heavy Armour class.")


def suggested_loss_basis(loss):
    price = loss["price"]
    if price is None or loss["status"] not in ("Full strength", "Reduced"):
        return {}
    change = loss["change"]
    fraction = Fraction(1, 2) if change["after"] is not None or loss["status"] == "Reduced" else 1
    return serialized({branch: value * fraction for branch, value in price.items()})
