"""Apply reviewed ground replacements to a campaign's existing counters and history."""

from copy import deepcopy
from fractions import Fraction

from counters.counter_faces import face_pixmap, identified_face, validate_assignment
from counters.counter_state import stack_ids
from game.action_history import (append_event, arko_replacement_losses, counter_changes, replacement_casualty_changes,
                                 replacement_disposition, replacement_history, replacement_loss_window)
from game.factory_replacements import stage_factory_draws
from rules.national_surrender import finnish_internment
from maps.mapping_fields import terrain_component_verified
from rules.artillery_effects import ground_face_type
from rules.foundations import to_fraction
from rules.movement import GROUND_TRANSPORT_TYPES, classify_campaign_movement
from rules.national_operations import active_operations_srp, political_rebuild_priority
from rules.combat_sequence import CARPET
from rules.replacements import (BRANCHES, CARRIED_REDUCED, DEAD_PILE_TRANSFER, LOSS_ACTIONS, NATIONAL_SRP_POOL,
                                FINNISH_EQUIPMENT, FINNISH_EQUIPMENT_CAPTURE, REPLACEMENT_GROUP, SCHEDULED_SRP_RECEIPT,
                                SRP_SHIPMENT, amounts, cargo_replacement_losses, chart_cost, ob_counter_type, rebuild_cost, retired_ob_types,
                                finnish_equipment_source, serialized, special_ground_rebuild_basis)
from rules.ground_reconnaissance import GROUND_RECCE
from rules.sides import nationality_key
from rules.national_defection import FINNISH_NAMES, defection_sides, update_defection_sides
from rules.positional_aa import is_positional_aa, positional_aa_points
from rules.turn_sequence import non_phasing_side, phasing_side
from rules.amphibious_evacuation import EVACUATION
from rules.soviet_special_units import verified_soviet_ground


class GroundReplacements:
    def __init__(self, view):
        self.view = view

    def available(self):
        return (bool(self.view.board_records) and not self.view.history_blocked()
                and self.view.movement_window()[2] == "initial_administration")

    def entries(self):
        history = self.view.action_history
        return history["entries"][:history["cursor"]]

    def finnish_equipment_choices(self):
        view = self.view
        side = phasing_side(view.turn_state)
        if not self.available() or view.campaign_unit_side({"nationality": "Finland"}) != side:
            return {}
        entries = self.entries()
        claimed = {(row["source_id"], row["unit_id"]) for entry in entries if entry["kind"] == FINNISH_EQUIPMENT_CAPTURE
                   for row in (entry["payload"],)}
        definitions, types, choices = view.load_unit_definitions_lookup(), {}, {}
        for entry in entries:
            if entry["kind"] in LOSS_ACTIONS and (row := entry["payload"]).get("replacement_isolation"):
                before_turn = row["before_turn"]
                if phasing_side(before_turn) == side and before_turn["game_turn"] < view.turn_state["game_turn"]:
                    for uid in row["replacement_isolation"]:
                        stamp = entry["action_id"], uid
                        if stamp in claimed or not (evidence := finnish_equipment_source(entry, uid)):
                            continue
                        casualty, attackers = evidence
                        forces = {actor: types.get(actor) for actor in attackers}
                        if any(nationality_key(definitions.get(actor_type, {}).get("nationality") or "") not in FINNISH_NAMES
                               or definitions.get(actor_type, {}).get("review_status") != "Verified"
                               for actor_type in forces.values()):
                            continue
                        definition = definitions.get(casualty["type_id"], {})
                        if verified_soviet_ground(definition):
                            face = view.effective_unit_face(casualty)
                            category = finnish_equipment_class(casualty, definition, face)
                            if category:
                                choices[stamp] = casualty["name"], category, forces
            for change in counter_changes(entry):
                if change["after"] is not None:
                    types[change["unit_id"]] = change["after"]["type_id"]
        return choices

    def claim_finnish_equipment(self, loss_id, theatre, ruling):
        choice = self.finnish_equipment_choices().get(loss_id)
        theatre = nationality_key(theatre)
        if not choice or not theatre or not ruling.strip():
            raise ValueError("Choose a qualifying Finnish combat loss, its receiving theatre and reviewed evidence.")
        name, category, forces = choice
        armour, artillery = FINNISH_EQUIPMENT[category]
        row = {"side": phasing_side(self.view.turn_state), "nation": "finland", "service": "finnish army",
               "theatre": theatre, "player_turn": self.view.movement_window()[:2], "ruling": ruling.strip(),
               "source_id": loss_id[0], "unit_id": loss_id[1], "attacker_types": forces, "equipment_class": category,
               "basis": serialized({**dict.fromkeys(BRANCHES, 0), "armour": armour, "artillery": artillery})}
        append_event(self.view.action_history, FINNISH_EQUIPMENT_CAPTURE, row, f"Finnish troops recovered equipment from {name}")
        self.view.history_changed.emit()
        return row

    def ledger(self):
        return replacement_history(self.entries())

    def friendly_nations(self):
        side = phasing_side(self.view.turn_state)
        return {nationality_key(row["name"]): row["name"] for row in self.view.player_setup["nations"]
                if self.view.campaign_unit_side({"nationality": row["name"]}) == side}

    def production_context(self, nation, service, ruling):
        if not self.available() or nation not in self.friendly_nations():
            raise ValueError("Review a replacement entry for a phasing-side nation during Initial Administration.")
        service = nationality_key(service)
        if service in ("", "unknown"):
            raise ValueError("Enter the receiving service, as recorded on the unit definitions.")
        return {"side": phasing_side(self.view.turn_state), "nation": nation, "service": service,
                "player_turn": self.view.movement_window()[:2], "ruling": ruling.strip()}

    def receive_production(self, nation, service, *, reference, due, basis, ruling):
        context = self.production_context(nation, service, ruling)
        turn = self.view.turn_state
        append_event(self.view.action_history, SCHEDULED_SRP_RECEIPT, {
            **context, "theatre": NATIONAL_SRP_POOL, "due": list(due),
            "date": [turn["year"], turn["month"], turn["half"]], "reference": reference.strip(),
            "basis": serialized(amounts(basis)),
        }, f"Scheduled ground SRPs received · {reference.strip()}")
        self.view.history_changed.emit()

    def receive_active_operations(self, nation, service, *, due, confirmed, ruling):
        context = self.production_context(nation, service, ruling)
        page, basis = active_operations_srp(nation, confirmed)
        turn = self.view.turn_state
        reference = f"AX-REP p{page} {nation} monthly active operations"
        append_event(self.view.action_history, SCHEDULED_SRP_RECEIPT, {
            **context, "theatre": NATIONAL_SRP_POOL, "due": list(due), "reference": reference,
            "date": [turn["year"], turn["month"], turn["half"]],
            "basis": serialized(basis), "active_operations": True,
        }, f"Scheduled ground SRPs received · {reference}")
        self.view.history_changed.emit()

    def ship_production(self, scope, *, theatre, mode, overseas, manifest, basis, ruling):
        from game.supply_profiles import emplaced_terminal, port_class

        side, nation, service, pool = scope
        context = self.production_context(nation, service, ruling)
        if scope not in self.ledger()[0] or side != context["side"] or pool != NATIONAL_SRP_POOL:
            raise ValueError("Select a national production pool belonging to the phasing side.")
        site = self.view.selected_hex_key if overseas else None
        terminal = None
        if overseas:
            terminal = emplaced_terminal(self.view, nation, site) if site and port_class(self.view, site) else None
            if not terminal:
                raise ValueError("Select a friendly operating Supply Terminal at a reviewed port before opening Ground Replacements.")
        append_event(self.view.action_history, SRP_SHIPMENT, {
            **context, "theatre": nationality_key(theatre), "reference": manifest.strip(), "mode": mode,
            "overseas": overseas, "site": list(site) if site else None, "terminal_id": terminal,
            "basis": serialized(amounts(basis)),
        }, f"Ground SRP shipment received · {manifest.strip()}")
        self.view.history_changed.emit()

    def transfer_dead(self, loss_id, theatre, ruling):
        """R16a 16.A.4.c. The counter changes dead piles without moving SRPs."""
        if not self.available():
            raise ValueError("Transfer an eliminated unit during its owning Initial Administration.")
        _, posts, rebuilt = self.ledger()
        loss = self.ready_to_rebuild(self.losses(), posts, rebuilt).get(loss_id)
        if not loss or loss_id[1] in self.view.units or loss_id in rebuilt or posts[loss_id][0]["penal"]:
            raise ValueError("Select an eliminated, rebuildable unit from the dead pile.")
        post = posts[loss_id][0]
        append_event(self.view.action_history, DEAD_PILE_TRANSFER, {
            **{field: post[field] for field in ("side", "nation", "service", "source_id", "unit_id")},
            "from_theatre": post["theatre"], "theatre": nationality_key(theatre),
            "player_turn": self.view.movement_window()[:2], "ruling": ruling.strip(),
        }, f"Transferred {loss['change']['before']['name']} to {theatre.strip()} dead pile")
        self.view.history_changed.emit()

    def motor_pools(self, unit):
        view = self.view
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        if (not self.available() or phasing_side(view.turn_state) != "axis" or not unit.get("demotorised")
                or view.campaign_unit_side(definition) != "axis" or not unit.get("hex_key")):
            return {}
        identity = "axis", nationality_key(definition.get("nationality") or ""), nationality_key(definition.get("service") or "")
        pools, _, _ = self.ledger()
        return {scope: amounts["armour"] for scope, amounts in pools.items()
                if scope[:3] == identity and scope[3] != NATIONAL_SRP_POOL and amounts["armour"] > 0}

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

    def losses(self, *, side=None, include_current=False):
        view = self.view
        current = view.movement_window()[:2]
        side = side or phasing_side(view.turn_state)
        definitions = view.load_unit_definitions_lookup()
        losses = {}
        arko = arko_replacement_losses(self.entries())
        arrivals = {entry["payload"]["reference"] for entry in self.entries()
                    if entry["kind"] == EVACUATION and entry["payload"]["operation"] == "arrive"}
        entries = self.entries()
        political_sides = defection_sides(entries)
        for entry in entries:
            update_defection_sides(political_sides, entry)
            embarked = cargo_replacement_losses(entry)
            payload = entry.get("payload", {})
            transports = (replacement_casualty_changes(entry, arko)
                          if entry["kind"] in ("move", "stack_move") else ())
            evacuated = entry["kind"] == EVACUATION and payload["operation"] == "embark" and payload["reference"] in arrivals
            if (entry["kind"] not in LOSS_ACTIONS and not finnish_internment(entry)
                    and not embarked and not evacuated and not transports and entry["action_id"] not in arko):
                continue
            turn = payload.get("before_turn", {})
            window = replacement_loss_window(entry)
            if window > current or window == current and not include_current:
                continue
            attack = next((attack for attack in turn.get("declared_attacks", ())
                           if attack["attack_id"] == payload.get("attack_id")), {})
            attackers = payload.get("attackers", attack.get("attacker_ids", ()))
            partisans = {uid for group in payload["groups"] for uid in group["partisans"]} if entry["kind"] == GROUND_RECCE else set()
            snapshots = replacement_casualty_changes(entry, arko)
            for change in snapshots:
                before, after = change["before"], change["after"]
                if after and all(before.get(field) == after.get(field) for field in ("active_face", "image_path")):
                    continue
                definition = definitions.get(before["type_id"], {})
                category = definition.get("counter_category")
                if category not in (None, "", "Unknown", "Ground unit"):
                    continue
                face = view.effective_unit_face(before)
                ratings = definition.get("ground", {}).get(face, {})
                kind = ratings.get("unit_type_override") or definition.get("unit_type")
                if kind == "Fortified Region (UR)" or ratings.get("format") == "Coastal defense":
                    continue  # R16a 4.A.3.a.v and 4.A.5.d
                uid = change["unit_id"]
                casualty = change.get("arko_host", uid)
                if casualty in partisans or (embarked and casualty not in embarked):
                    continue
                actor_index = window[1] if casualty in attackers else 1 - window[1]
                if turn:
                    historic_side = turn["side_order"][actor_index]
                elif evacuated or entry["kind"] in (CARPET, "naval_task_group"):
                    historic_side = payload["side"]
                elif entry["kind"] == "convoy_engagement":
                    historic_side = next((form["payload"]["side"] for form in self.entries()
                                          if form["kind"] == "naval_task_group"
                                          and form["payload"]["group_id"] == payload["groups"][1]), None)
                elif payload.get("ground_losses") and payload.get("before_patrol"):
                    historic_side = "allied" if payload["before_patrol"]["side"] == "axis" else "axis"
                else:
                    historic_side = "axis"
                label = nationality_key(definition.get("nationality") or "")
                affiliation = political_sides.get(label) or view.campaign_unit_side(definition)
                if (affiliation or historic_side) != side:
                    continue
                evidence = next((row for row in (*payload.get("replacement_losses", []), *payload.get("casualties", []))
                                 if row["unit_id"] == uid), change)
                nation = next((row["name"] for row in view.player_setup["nations"]
                               if any(nationality_key(name) == label for name in (row["name"], *row.get("aliases", [])))), "")
                loss_id = entry["action_id"], uid
                actual_sp = None if "arko_host" in change else embarked.get(uid, evidence.get("sp"))
                price, status, actual = self.loss_ratings(definition, before, after, actual_sp)
                losses[loss_id] = {
                    "change": change, "window": window, "description": entry["description"],
                    "definition": definition, "nation": nationality_key(nation),
                    "service": definition.get("service") or "", "price": price,
                    "actual": actual, "status": status,
                    "disposition": replacement_disposition(entry, casualty),
                    "combat_isolation": payload.get("replacement_isolation", {}).get(casualty),
                    "needs_definition": not nation or category != "Ground unit" or definition.get("review_status") != "Verified",
                }
        return losses

    def face_status(self, unit, definition):
        if definition.get("review_status") != "Verified":
            raise ValueError("A verified ground definition is required to identify the counter's strength face.")
        assignment = unit.get("face_assignment") or definition
        face = identified_face(unit, assignment, self.view.counter_project_dir)
        status = definition.get("faces", {}).get(face, {}).get("status")
        fixed_cost = special_ground_rebuild_basis(ground_face_type(definition, face))
        if (face == "front" and assignment.get("back_appearance") == "Blank color"
                and (status in (None, "", "Unknown", "Not applicable") or fixed_cost and status == "Other")):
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
            if is_positional_aa(definition, old_face):
                old_points = positional_aa_points(definition, old_face, before)
                new_points = positional_aa_points(definition, new_face, after) if new_face else 0
                full_points = positional_aa_points(definition, full, before) if full else None
                rating = chart_cost(definition, full, Fraction(full_points, 4)) if full_points else None
                lost = str(Fraction(old_points - new_points, 4)) if old_points is not None and new_points is not None else actual
                return rating, status, lost
            if after is None and ground_face_type(definition, old_face) in GROUND_TRANSPORT_TYPES:
                return special_ground_rebuild_basis(ground_face_type(definition, old_face)), status, "2"
            if actual is None:
                actual = str(self.view.combat_stacking_points(definition, old_face, before["name"])
                             - (self.view.combat_stacking_points(definition, new_face, before["name"]) if new_face else 0))
            price = chart_cost(definition, full, self.view.combat_stacking_points(definition, full, before["name"])) if full else None
        except ValueError:
            return None, None, actual
        return price, status, actual

    def ready_to_rebuild(self, losses, posts, rebuilt):
        latest = {loss_id[1]: loss_id for loss_id in losses}
        retired = retired_ob_types(self.entries())
        ready = {}
        window = self.view.movement_window()[:2]
        for loss_id, (post, change) in posts.items():
            uid = loss_id[1]
            if latest.get(uid) != loss_id or not post["replaceable"] or ob_counter_type(change["before"]) in retired:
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
        payload = self.loss_post(loss_id, loss, service=service, theatre=theatre, basis=basis, divisor=divisor,
                                 share=share, mode=mode, replaceable=replaceable, penal=penal, ruling=ruling)
        name = loss["change"]["before"]["name"]
        append_event(self.view.action_history, "replacement_post", payload,
                     f"Ground replacement loss reviewed: {name}")
        self.view.history_changed.emit()

    def loss_post(self, loss_id, loss, *, service, theatre, basis, divisor, share, mode, replaceable, penal, ruling):
        if loss["needs_definition"]:
            raise ValueError("Review the ground counter definition and its nation in Unit Editor before posting.")
        if service.strip().casefold() in ("", "unknown") or theatre.strip().casefold() in ("", "unknown"):
            raise ValueError("Confirm the service pool and theatre before posting.")
        return {
            "source_id": loss_id[0], "unit_id": loss_id[1],
            "name": loss["change"]["before"]["name"],
            "nation": loss["nation"], "side": phasing_side(self.view.turn_state),
            "service": nationality_key(service), "theatre": nationality_key(theatre),
            "player_turn": self.view.movement_window()[:2],
            "basis": basis, "divisor": divisor, "share": share, "mode": mode,
            "disposition": loss["disposition"], "recorded_sp": loss["actual"],
            "replaceable": replaceable, "penal": penal, "ruling": ruling.strip(),
        }
    def post_group(self, loss_ids, *, service, theatre, divisor, share, mode, replaceable, penal, ruling):
        if not self.available():
            raise ValueError("Review combat replacements in the owning Initial Phase administration substep.")
        losses = self.losses()
        ids = tuple(loss_ids)
        if len(ids) < 2 or len(set(ids)) != len(ids) or any(key not in losses for key in ids):
            raise ValueError("Select at least two distinct earlier ground combat losses.")
        selected = {key: losses[key] for key in ids}
        validate_loss_group(selected)
        posts = [
            self.loss_post(key, loss, service=service, theatre=theatre, basis=group_loss_basis(loss, mode),
                           divisor=divisor, share=share, mode=mode, replaceable=replaceable, penal=penal, ruling=ruling)
            for key, loss in selected.items()
        ]
        append_event(self.view.action_history, REPLACEMENT_GROUP, {"posts": posts},
                     f"Ground replacements · {len(posts)} losses reviewed")
        self.view.history_changed.emit()

    def rebuild(self, loss_id, *, target_status, basis, heavy, heavy_class, ruling, carried_scope=None, arrival=None,
                use_local_factory=False):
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
                    or carried_scope[3] == NATIONAL_SRP_POOL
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
        fixed_cost = special_ground_rebuild_basis(ground_face_type(definition, face))
        if fixed_cost and (live or target_status != "Full strength" or post["penal"]
                           or heavy_class != "none" or to_fraction(heavy) or amounts(basis) != fixed_cost):
            raise ValueError("Rebuild this counter at its fixed full-strength cost under R16a 14.D or 14.E.")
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
        factory_spending = {}
        if penal:
            if view.turn_state["game_turn"] < loss["window"][0] + 2:
                raise ValueError("An eliminated Penal unit returns after one month.")
        else:
            scope = tuple(post[field] for field in ("side", "nation", "service", "theatre"))
            cost = rebuild_cost(basis, step, heavy, heavy_class, post["nation"])
            if use_local_factory:
                review = {**post, "player_turn": view.movement_window()[:2], "counter_change": {"after": after}}
                cost, factory_spending["local_factory_draws"] = stage_factory_draws(view, self.entries(), review, cost)
            if any(amount > pools.get(scope, {}).get(branch, 0) for branch, amount in cost.items()):
                raise ValueError("This theatre pool has insufficient SRPs in the required branches.")
        description = f"Ground replacement: {old['name']} rebuilt to {target_status.lower()}"
        supply = {}
        if live:
            pixmap = face_pixmap(after, view.counter_project_dir)
        else:
            from game.arrival_supply import stage_arrival

            review, after, pixmap, note = stage_arrival(view, after, post["side"], "Ground unit",
                                                       **(arrival or {"ruling": ruling}))
            supply["arrival_supply"] = review
            description += f" · {note}"
        snapshot = {"unit_id": uid, "before": live, "after": after}
        payload = {
            **{field: post[field] for field in ("source_id", "unit_id", "side", "nation", "service", "theatre")},
            "player_turn": view.movement_window()[:2], "step": step, "basis": basis,
            "heavy": heavy, "heavy_class": heavy_class, "ruling": ruling.strip(),
            "counter_change": snapshot, **supply, **factory_spending,
        }
        append_event(view.action_history, "replacement_rebuild", payload, description)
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


def finnish_equipment_class(unit, definition, face):
    size = definition.get("faces", {}).get(face, {}).get("unit_size_override") or definition.get("unit_size")
    kind = ground_face_type(definition, face)
    if size == "Brigade" and kind in ("Armour", "Light Armour"):
        return "tank brigade"
    if kind == "Artillery" and size == "Regiment":
        return "artillery regiment"
    if kind not in ("Infantry", "Light Infantry", "Mountain Infantry") or size not in ("Division", "Regiment"):
        return None
    movement = classify_campaign_movement(definition, unit, active_face=face)
    traits = movement.get("value") or {}
    if movement["status"] == "allowed" and not traits.get("is_semi_motorised"):
        prefix = "motorised " if traits.get("is_motorised") else ""
        return f"{prefix}infantry {size.lower()}"
    return None


def suggested_loss_basis(loss):
    price = loss["price"]
    if price is None or loss["status"] not in ("Full strength", "Reduced"):
        return {}
    change = loss["change"]
    fraction = Fraction(1, 2) if change["after"] is not None or loss["status"] == "Reduced" else 1
    return serialized({branch: value * fraction for branch, value in price.items()})


def validate_loss_group(losses):
    def policy(loss):
        return (loss["nation"], nationality_key(loss["service"]), loss["disposition"],
                loss["definition"].get("unit_type") in ("Penal", "Penal Security"))

    if (not losses or any(loss["needs_definition"] or loss["disposition"] == "mixed_retreat" for loss in losses.values())
            or len({policy(loss) for loss in losses.values()}) != 1):
        raise ValueError("Choose losses with the same verified nation, service, casualty disposition and Penal status.")


def group_loss_basis(loss, mode):
    if mode == "excluded":
        return dict.fromkeys(BRANCHES, "0")
    basis = suggested_loss_basis(loss)
    if not basis:
        raise ValueError(f"Review the branch quantities for {loss['change']['before']['name']} individually.")
    return basis
