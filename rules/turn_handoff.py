"""Air Return and end-of-turn history records (R16a 6.3.f–g and 8.B.5)."""
from rules.foundations import to_fraction
from rules.air_quartermaster import AIR_QM_ASSIGNMENT, AIR_QM_COMBAT
from rules.interdiction import BAI_KINDS
from rules.overflight_aa import validate_return_aa

AIR_RETURN = "air_return"
END_TURN = "end_player_turn"
AIR_RECOVERY = "air_recovery"
HANDOFF_OPENED = "turn_handoff_opened"
TURN_END_REVIEW = "turn_end_review"
AIR_LOSS_SOURCES = (
    "air_supply", "air_transport", "airbase_operation", "close_air_support", "airbase_strike", "infrastructure_strike",
    "strategic_strike", "combat_carpet_bombing", "naval_air_strike", "airborne_drop", AIR_RECOVERY, AIR_QM_ASSIGNMENT,
    *AIR_QM_COMBAT,
)
RETURN_FLIGHTS = (frozenset(AIR_LOSS_SOURCES) - {"air_supply", "air_transport", "airbase_operation", "airborne_drop",
                                              AIR_RECOVERY, AIR_QM_ASSIGNMENT, *AIR_QM_COMBAT}) | {"air_asw"}


def player_window(turn):
    return [turn["game_turn"], turn["player_turn_index"]]


def valid_window(window, phase):
    return (isinstance(window, list) and len(window) == 3 and window[2] == phase
            and type(window[0]) is int and window[0] >= 1 and type(window[1]) is int and window[1] in (0, 1))


def return_reach(load):
    reach = to_fraction(load["range"])
    distance = load.get("distance")
    if distance is None or distance <= reach:
        return reach
    return reach * (to_fraction("3/2") if load.get("extended") and distance * 2 <= reach * 3 else 2)


def validate_roster(rows, site_key=tuple):
    if not isinstance(rows, dict):
        raise ValueError("Invalid Air Return roster.")
    checked = {}
    for uid, row in rows.items():
        if not isinstance(uid, str) or not uid or not isinstance(row, dict):
            raise ValueError("An Air Return item must identify its aircraft.")
        side, kind, source = (row.get(field) for field in ("side", "kind", "source"))
        if (side not in ("axis", "allied", None) or kind not in ("sortie", "carrier", "patrol", "review")
                or not isinstance(source, str) or not source
                or row.get("range") is not None and to_fraction(row["range"]) <= 0
                or row.get("distance") is not None and (type(row["distance"]) is not int or row["distance"] < 0)
                or "shore_only" in row and (kind != "carrier" or row["shore_only"] is not True or row.get("base"))
                or kind == "carrier" and (not isinstance(row.get("carrier"), str) or not row["carrier"])):
            raise ValueError("Invalid Air Return side, mission or range.")
        checked[uid] = {**row, **{key: list(site_key(row[key])) for key in ("base", "position") if row.get(key) is not None}}
    return checked


def validate_recovery(row, changes, site_key=tuple, *, route_key=tuple):
    if (not valid_window(row.get("window"), AIR_RETURN) or len(changes) != 1
            or row.get("side") not in ("axis", "allied") or not isinstance(row.get("source"), str) or not row["source"]):
        raise ValueError("A recovery needs one aircraft and its recorded Air Return mission.")
    change = changes[0]
    old, new = change["before"], change["after"]
    if row.get("unit_id") != change["unit_id"]:
        raise ValueError("The recovery snapshot must match the selected aircraft.")
    mode = row.get("mode")
    ferry = row.get("overseas_ferry")
    if ferry is not None and (mode != "land" or row.get("supply") != "overseas"
                              or not isinstance(ferry, str) or not ferry or "overseas_msr" not in row):
        raise ValueError("A ferry route must name a reviewed Overseas diversion service.")
    if mode == "lost":
        if (new is not None or row.get("disposition") not in ("EFT", "EHT")
                or row.get("reason") not in ("no_landing", "intercepted", "overflight_aa")):
            raise ValueError("Record the reason for elimination and its territory disposition.")
        if row["reason"] == "no_landing" and row["disposition"] != "EFT":
            raise ValueError("Without a legal landing, record elimination over friendly territory (R16a 6.3.f).")
    elif mode in ("land", "carrier"):
        site = site_key(row.get("site"))
        to_deck = mode == "carrier" and isinstance(row.get("deck"), dict)
        position = None if to_deck else site
        if (new is None or (tuple(new["hex_key"]) if new.get("hex_key") is not None else None) != position or new.get("mission")
                or type(new.get("stack_order")) is not int or new["stack_order"] < 0):
            raise ValueError("A recovered aircraft must finish on its chosen landing site.")
        if mode == "land":
            base = new.get("air_base") or {}
            distance = row.get("distance")
            if (tuple(base.get("hex_key") or ()) != site or base.get("kind") != "airbase" or new.get("naval_air_home")
                    or type(distance) is not int or distance < 0 or to_fraction(row.get("range")) < distance
                    or row.get("supply") not in ("home", "continental", "overseas", "ship_launch")):
                raise ValueError("Record the airbase, legal return distance, and any alternate-base supply.")
            if row["supply"] in ("continental", "overseas"):
                source = site_key(row.get("supply_source"))
                if row["supply"] == "continental":
                    route = row.get("rail_loc")
                    if not isinstance(route, list) or not route or site_key(route[0]) != source or site_key(route[-1]) != site:
                        raise ValueError("The recorded rail LOC must connect the national source to the alternate landing hex.")
                    for route_site in route:
                        site_key(route_site)
            if "overseas_msr" in row:
                route = row["overseas_msr"]
                if (row["supply"] != "overseas" or not isinstance(route, list) or not route
                        or site_key(route[0]) != source or site_key(route[-1]) != site):
                    raise ValueError("The recorded Overseas MSR must connect the air supply terminal to the alternate landing hex.")
                key_for_route = route_key if ferry else site_key
                row = {**row, "overseas_msr": [list(key_for_route(key)) for key in route]}
        elif new.get("naval_air_home") != row.get("carrier") or new.get("air_base") is not None:
            raise ValueError("Recover the aircraft onto its recorded ship.")
        permitted = {"hex_key", "stack_order", "mission", "air_base", "naval_air_home"}
        if mode == "land":
            permitted.update(("deck_transport", "deck_ready", "deck_partner"))
        if row.get("reduced") is True:
            if row.get("contact") not in ("intercepted", "overflight_aa"):
                raise ValueError("Record the return-leg contact that reduced the aircraft.")
            permitted.update(("active_face", "image_path", "face_assignment"))
            if old.get("active_face") == new.get("active_face"):
                raise ValueError("A recorded return-leg step loss must reduce the aircraft's face.")
        if any(old.get(key) != new.get(key) for key in old.keys() | new.keys() if key not in permitted):
            raise ValueError("Air Return must preserve unrelated counter state.")
        row = {**row, "site": list(site)}
    else:
        raise ValueError("Choose landing, carrier recovery, or a reviewed air loss.")
    if "return_aa" in row:
        row = {**row, "return_aa": validate_return_aa(row, site_key)}
    return {**row, "counter_changes": changes}


def validate_opened(row, site_key=tuple):
    if not isinstance(row, dict) or not any(valid_window(row.get("window"), phase) for phase in (AIR_RETURN, END_TURN)):
        raise ValueError("Open a legacy handoff at Air Return or End Player Turn.")
    roster = validate_roster(row.get("roster"), site_key)
    if row["window"][2] == END_TURN and roster:
        raise ValueError("The Air Return roster must already be closed at End Player Turn.")
    return {**row, "roster": roster}


def validate_end_review(row):
    if (not isinstance(row, dict) or not valid_window(row.get("window"), END_TURN)
            or row.get("side") not in ("axis", "allied") or not isinstance(row.get("ruling"), str) or not row["ruling"].strip()):
        raise ValueError("Record the End Player Turn accounting and its reviewed evidence.")
    loss_ids = row.get("losses")
    searches = row.get("expiring_searches")
    if (not isinstance(loss_ids, list) or any(not isinstance(item, list) or len(item) != 3
            or any(not isinstance(part, str) or not part for part in item) or item[0] not in ("ground", "air") for item in loss_ids)
            or len({tuple(item) for item in loss_ids}) != len(loss_ids)
            or not isinstance(searches, list) or any(not isinstance(item, str) or not item for item in searches)
            or len(set(searches)) != len(searches)):
        raise ValueError("Record distinct casualty references and expired naval intelligence searches.")
    return row


def validate_handoff_history(entries):
    """Keep the return roster, recoveries and end review consistent across redo and reload."""
    active = None
    phase = None
    pending = {}
    reviewed = None
    sources, state = {}, None
    for entry in entries:
        kind, row = entry["kind"], entry.get("payload")
        if not isinstance(row, dict):
            continue
        if entry.get("action_id"):
            sources[entry["action_id"]] = "bai" if kind == "infrastructure_strike" and row.get("target_kind") in BAI_KINDS else kind
        if kind == "turn_advance":
            from rules.turn_sequence import current_substep
            before, after = row["before_turn"], row["after_turn"]
            state = after
            actual = current_substep(before)["substep_id"]
            if active == player_window(before) and phase == actual:
                if phase == AIR_RETURN and pending:
                    raise ValueError("Air Return cannot close with outstanding flights.")
                if phase == END_TURN and row.get("end_turn_review") != reviewed:
                    raise ValueError("End Player Turn must preserve its latest accounting review.")
            phase = current_substep(after)["substep_id"]
            if "air_return_roster" in row:
                active, pending = player_window(after), dict(row["air_return_roster"])
                reviewed = None
            elif active != player_window(after):
                active, reviewed, pending = None, None, {}
        elif kind == HANDOFF_OPENED:
            window = row["window"]
            if active == window[:2]:
                raise ValueError("The player turn already has a guided Air Return roster.")
            active, phase, pending = window[:2], window[2], dict(row["roster"])
            reviewed = None
        elif kind == AIR_RECOVERY:
            unit = pending.get(row["unit_id"], {})
            if (active != row["window"][:2] or phase != AIR_RETURN or unit.get("source") != row["source"]
                    or unit.get("side") not in (None, row["side"])):
                raise ValueError("A recovery must match an outstanding aircraft in its Air Return window.")
            if (row.get("mode") == "carrier" and unit.get("shore_only") or row.get("mode") == "land"
                    and (row.get("supply") == "ship_launch") != unit.get("shore_only", False)):
                raise ValueError("Code Y ship launches must recover at a friendly airbase.")
            if route := row.get("return_aa"):
                from rules.foundations import effective_option

                if (sources.get(unit.get("source")) != route["mission"] or unit.get("position") != route["path"][0]
                        or unit.get("range") != route["range"] or state is not None
                        and not effective_option(state["rules_profile"]["options"], "mid_course_aa")
                        or route["mission"] == "naval_air_strike" and unit.get("kind") != "sortie"):
                    raise ValueError("Use the returning bombing mission's recorded origin, range and Mid-Course AA option.")
            if sources.get(unit.get("source")) == "bai" and (row.get("contact") == "overflight_aa" or row.get("reason") == "overflight_aa"):
                raise ValueError("BAI aircraft do not engage Mid-Course AA.")
            pending.pop(row["unit_id"])
        elif kind == TURN_END_REVIEW:
            if active != row["window"][:2] or phase != END_TURN:
                raise ValueError("Accounting reviews belong to the active End Player Turn.")
            reviewed = entry["action_id"]
