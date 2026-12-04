"""Recruit reviewed Soviet bands and resolve one printed raid attempt at a time."""

from secrets import randbelow
from uuid import uuid4

from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.airbases import recorded_airbase
from game.ground_special_effects import active_kind
from game.rail_work import RailNetwork
from game.soviet_special_operations import omsbon_support, partisan_zone, soviet_partisan
from maps.mapping_fields import terrain_component_verified
from rules.air_replacements import air_steps
from rules.foundations import to_fraction
from rules.partisans import PARTISAN_ACTION, RAID_TABLE, SOVIET_PARTISAN_IDS, is_soviet_partisan, player_period, raid_outcome
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


def partisan_entries(view):
    history = view.action_history
    return [entry["payload"] for entry in history["entries"][:history["cursor"]] if entry["kind"] == PARTISAN_ACTION]


def partisan_pool(view, definitions):
    deployed = {unit["type_id"] for unit in view.units.values()}
    return sorted(key for key in SOVIET_PARTISAN_IDS - deployed if is_soviet_partisan(key, definitions.get(key, {}), "front"))


def recruited_band(view, site, type_id, definitions):
    definition = definitions[type_id]
    return {"unit_id": uuid4().hex, "type_id": type_id, "name": f"Soviet partisan {definition['designation']}",
            "hex_key": site, "active_face": "front", "image_path": definition["front_image"],
            "stack_order": max((unit["stack_order"] for unit in view.units.values() if unit["hex_key"] == site), default=-1) + 1}


def check_common(view, confirmed, ruling, substeps):
    window = view.movement_window()
    if (not view.board_records or view.history_blocked() or not confirmed or not ruling.strip()
            or view.turn_state["at_game_turn_start"] or phasing_side(view.turn_state) != "allied"
            or window[2] not in substeps):
        raise ValueError("Confirm the reviewed partisan operation in its Soviet Player Turn substep.")
    return window


def recruitment_site(view, site, definitions, friendly_exception=False):
    props = view.map_definitions.get(site, {})
    owner = view.hexes.get(site, {}).get("owner_side")
    if (site is None or owner != ("allied" if friendly_exception else "axis")
            or not terrain_component_verified(props) or props.get("surface") not in ("Land", "Mixed land/water")
            or nationality_key(view.starting_nationality(site) or "") not in ("soviet union", "ussr", "soviet")):
        raise ValueError("Select verified land inside the Soviet starting territory under the required control.")
    if partisan_zone(view, site, definitions, view.units):
        raise ValueError("An Axis anti-partisan ZOI blocks recruitment.")
    if site in view.enemy_ground_hexes("allied", definitions):
        raise ValueError("Select a hex away from an Axis ground stack.")


def recruit_partisan(view, *, reference, limit, confirmed, ruling, type_id=None, friendly_exception=False,
                     slave_labour=False):
    window = check_common(view, confirmed, ruling, ("initial_supply_and_events", "initial_administration"))
    if slave_labour:
        from rules.engineering import slave_labour_allowance
        history = view.action_history
        limit = slave_labour_allowance(history["entries"][:history["cursor"]], window[0], "axis")
        if not limit:
            raise ValueError("Axis slave labour has not generated a Soviet recruitment allowance this Game Turn.")
        reference = f"R16a 14.B.3.l · Game Turn {window[0]}"
    if not reference.strip() or type(limit) is not int or limit < 1:
        raise ValueError("Enter the reviewed OB or chart allowance and its source reference.")
    site, definitions = view.selected_hex_key, view.load_unit_definitions_lookup()
    recruitment_site(view, site, definitions, friendly_exception)
    pool = partisan_pool(view, definitions)
    if not pool or type_id is not None and type_id not in pool:
        raise ValueError("No eligible verified partisan counter is available in the selected pool.")
    chosen = type_id or pool[randbelow(len(pool))]
    band = recruited_band(view, site, chosen, definitions)
    row = {"window": window, "operation": "recruit", "site": list(site), "ruling": ruling.strip(),
           "reference": reference.strip(), "limit": limit, "pool": pool, "random": type_id is None,
           "friendly_exception": friendly_exception,
           "counter_changes": [{"unit_id": band["unit_id"], "before": None, "after": band}]}
    if slave_labour:
        row["slave_labour"] = True
    return commit_partisan(view, row, f"{band['name']} recruited")


def raid_target(view, kind, site, definitions):
    if view.hexes.get(site, {}).get("owner_side") != "axis":
        raise ValueError("The raid target must be Axis-controlled.")
    if kind == "rail":
        network = RailNetwork(view)
        if not any(network.reviewed(site, neighbor) for neighbor, _ in network.links.get(site, ())):
            raise ValueError("Choose a hex with a reviewed railway.")
        return []
    if kind == "port":
        port = (view.map_definitions.get(site, {}).get("port") or {}).get("type")
        if not port or port in ("None", "Unknown"):
            raise ValueError("Choose a reviewed enemy port.")
        return []
    if kind == "airbase":
        aircraft = [unit for unit in view.units.values() if (base := unit.get("air_base") or {}).get("kind") == "airbase"
                    and tuple(base.get("hex_key") or ()) == unit["hex_key"] == site
                    and not unit.get("mission") and air_steps(definitions.get(unit["type_id"], {}), view.effective_unit_face(unit))
                    and view.campaign_unit_side(definitions.get(unit["type_id"], {})) == "axis"]
        if not aircraft and not recorded_airbase(view, site):
            raise ValueError("Choose a recorded enemy airbase.")
        return aircraft
    names = {"st": {"st", "supply terminal"}, "qm": {"qm", "quartermaster"}, "hq": {"army hq"}}[kind]
    targets = []
    for unit in view.units.values():
        if unit["hex_key"] != site:
            continue
        definition = definitions.get(unit["type_id"], {})
        label = nationality_key(active_kind(definition, view.effective_unit_face(unit)) or "")
        if label in names and definition.get("review_status") == "Verified" and view.campaign_unit_side(definition) == "axis":
            targets.append(unit)
    if not targets:
        raise ValueError("Select a hex containing the verified enemy installation or HQ.")
    return targets


def raid_partisan(view, kind, site, *, confirmed, ruling, affected_ids=(), manual_faces=None):
    window = check_common(view, confirmed, ruling, ("movement_ground_and_air",))
    unit = view.units.get(view.selected_unit_id) or {}
    definitions = view.load_unit_definitions_lookup()
    definition = definitions.get(unit.get("type_id"), {})
    origin = unit.get("hex_key")
    if kind not in RAID_TABLE or origin is None or not soviet_partisan(view, unit, definition):
        raise ValueError("Select a verified Soviet partisan on the map and choose a raid target.")
    if site not in {origin, *dict(view.movement_neighbors(origin, {}))}:
        raise ValueError("Select a target in the current or an adjacent hex.")
    targets = raid_target(view, kind, site, definitions)
    if kind in ("st", "qm", "hq") and len(targets) != 1:
        raise ValueError("Distinguish the enemy installation or HQ before resolving this raid.")
    affected_ids = sorted(set(affected_ids))
    for uid in affected_ids:
        candidate = view.units.get(uid) or {}
        identity = definitions.get(candidate.get("type_id"), {})
        if identity.get("review_status") != "Verified" or identity.get("counter_category") != "Ground unit" or view.campaign_unit_side(identity) != "axis":
            raise ValueError("Supply or HQ effects require reviewed Axis ground counter assignments.")
    uid = unit["unit_id"]
    allowance, mode = view.counter_movement_allowance(unit)
    spent = view.movement_points_spent(unit)
    face = view.effective_unit_face(unit)
    ratings = definition.get("ground", {}).get(face, {})
    printed = str(ratings.get("attack") or ratings.get("combat_strength") or "0").strip("() ")
    strength = to_fraction(printed)
    used = sum(row.get("raider") == uid and row["window"] == window for row in partisan_entries(view))
    if mode != "Tactical" or allowance - spent < 1 or strength < used + 1:
        raise ValueError("Each raid needs one remaining Tactical MP and one unused printed attack point.")
    modifier = -1 if partisan_zone(view, origin, definitions, view.units) and not omsbon_support(view, origin, definitions, view.units) else 0
    pool = partisan_pool(view, definitions)
    if pool and kind == "rail":
        try:
            recruitment_site(view, origin, definitions)
        except ValueError:
            pool = []
    faces = iter(manual_faces) if manual_faces is not None else None
    rolls = []

    def roll():
        if len(rolls) >= 100:
            raise ValueError("The raid has exhausted its reroll limit. Review the dice before retrying.")
        result = view.dice_service.roll("1D10", purpose=f"Soviet partisan {kind} raid",
                                        manual_faces=[next(faces, None)] if faces is not None else None)
        rolls.append(result)
        return result["value"]

    outcome = "reroll"
    while outcome == "reroll":
        outcome = raid_outcome(kind, roll(), pool_available=bool(pool), modifier=modifier)
    after = {**unit, "ground_movement": {"window": window, "mode": "Tactical", "spent": str(spent + 1)}}
    changes = [{"unit_id": uid, "before": unit, "after": None if outcome == "rout" else after}]
    target_id = targets[0]["unit_id"] if kind in ("st", "qm", "hq") else None
    quantity = None
    if outcome == "recruit":
        band = recruited_band(view, origin, pool[randbelow(len(pool))], definitions)
        changes.append({"unit_id": band["unit_id"], "before": None, "after": band})
    elif outcome == "air_loss" and targets:
        enemy = targets[randbelow(len(targets))]
        target_id = enemy["unit_id"]
        remaining = None
        if air_steps(definitions[enemy["type_id"]], view.effective_unit_face(enemy)) == 2:
            remaining, _ = flipped_instance(enemy, view.counter_project_dir)
            if air_steps(definitions[enemy["type_id"]], remaining["active_face"]) != 1:
                raise ValueError("Review the aircraft's reduced face before applying the raid.")
        changes.append({"unit_id": target_id, "before": enemy, "after": remaining})
    elif outcome == "qm_destroyed":
        changes.append({"unit_id": target_id, "before": targets[0], "after": None})
    elif outcome in ("shipping_hits", "defection"):
        quantity = str(to_fraction(roll()) / 2) if outcome == "shipping_hits" else (roll() + 2) // 3
    row = {"operation": "raid", "window": window, "site": list(site), "origin": list(origin), "raider": uid,
           "target_kind": kind, "target_id": target_id, "rolls": rolls, "modifier": modifier, "outcome": outcome,
           "pool": pool, "quantity": quantity, "affected_ids": affected_ids, "counter_changes": changes, "ruling": ruling.strip()}
    return commit_partisan(view, row, f"Partisan {kind} raid · {outcome.replace('_', ' ')}")


def commit_partisan(view, row, description):
    changes = row["counter_changes"]
    pixmaps = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
               for change in changes if change["after"] is not None}
    append_event(view.action_history, PARTISAN_ACTION, row, description)
    view.apply_combat_counter_snapshots(changes, "after", pixmaps)
    view.history_changed.emit()
    view.stack_changed.emit()
    return row


def raid_supply_status(view, uid, status):
    period = player_period(view.movement_window())
    down = {"Offensive": "General", "General": "E1", "E1": "E2", "E2": "E2", "U1": "U2", "U2": "U3", "U3": "U3"}
    for row in partisan_entries(view):
        if row["operation"] == "raid" and row["outcome"] in ("st_supply", "qm_destroyed") and uid in row["affected_ids"]:
            if 0 <= period - player_period(row["window"]) <= (1 if row["outcome"] == "st_supply" else 0):
                status = down.get(status, status)
    return status


def raid_hq_penalty(view, uid):
    period = player_period(view.movement_window())
    return any(row["operation"] == "raid" and row["outcome"] == "hq_cev" and uid in row["affected_ids"]
               and 0 <= period - player_period(row["window"]) <= 1 for row in partisan_entries(view))
