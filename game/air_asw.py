"""Airborne submarine detection and attacks in the existing naval sequence."""

from counters.counter_faces import face_pixmap, flipped_instance
from game.action_history import append_event
from game.air_transfer import AirMission, winter_air_issue
from game.carrier_air import CarrierAir
from game.naval_ice import naval_ice_state
from game.naval_routes import naval_route_state, naval_weather
from game.submarine_patrol import ASW_NAVIES, SubmarinePatrols, current_mover, frozen_port, patrol_book, patrol_rows
from rules.air_asw import AIR_ASW, AIR_ASW_CONVERSION, air_asw_result
from rules.air_operations import air_supply_allows_mission, aircraft_wing_size, printed_air_range
from rules.air_transport import extended_airlift_available
from rules.initial_phase import naval_air_codes
from rules.foundations import to_fraction
from rules.naval_task_groups import TASK_GROUP_WINDOWS
from rules.sides import nationality_key
from rules.submarine_patrol import patrol_members, survivor_patrol


class AirAntiSubmarine(AirMission):
    opening_mission = "bombing"

    def available(self):
        view = self.view
        return bool(view.board_records) and not view.history_blocked() and view.movement_window()[2] in TASK_GROUP_WINDOWS

    def aircraft(self, uid):
        view = self.view
        prior = [row for row in patrol_rows(view) if row["operation"] == AIR_ASW and row["aircraft"] == uid
                 and row["window"][:2] == view.movement_window()[:2]]
        unit = view.units.get(uid, {})
        if unit.get("naval_air_home") and not unit.get("air_base"):
            definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
            side, face = view.campaign_unit_side(definition, unit), view.effective_unit_face(unit)
            if not self.available() or view.campaign_control_issue(definition) or not air_supply_allows_mission(
                    view.ground_supply_status(unit), self.opening_mission):
                raise ValueError("Select a ready embarked ASW aircraft during a naval movement segment.")
            CarrierAir(view).strike_deck(unit, side, definition, face, cost=int(not prior), continuing_asw=bool(prior))
        else:
            unit, side, definition, face = self.ready_aircraft(uid, naval=True, continuing_asw=bool(prior))
        rating = definition.get("aircraft", {}).get(face, {})
        if definition.get("review_status") != "Verified" or "A" not in naval_air_codes(rating):
            raise ValueError("Air ASW requires a verified Code A aircraft assigned to Naval Cooperation.")
        return unit, side, definition, face, prior

    def record(self, aircraft, submarine, *, group_id=None, band, distance, ruling, sea=None, multi_engine=False, centre=None,
               detection_drm=0, attack_drm=0, radar=False, manual_faces=None, reduced_site=None, loss_uid=None):
        view = self.view
        unit, side, definition, face, previous = self.aircraft(aircraft)
        model = SubmarinePatrols(view)
        boat, boat_definition, _, boat_side = model.rating(submarine)
        states, pairs = patrol_book(view)
        patrol = states.get(submarine)
        partner = pairs.get(submarine)
        peer = states.get(partner)
        members = {submarine, partner} if partner else {submarine}
        if (not patrol or not patrol["active"] or boat_side == side or not ruling.strip()
                or submarine in pairs.values()):
            raise ValueError("Select an opposing on-station submarine and review the air mission.")
        if partner and (loss_uid not in members or any(frozen_port(view, tuple(state["home"])) for state in (patrol, peer))):
            raise ValueError("Choose the owning player's possible loss from the two available paired flotillas.")
        reduced_zone = None
        if reduced_site is not None:
            if patrol["reduced"]:
                raise ValueError("Only a newly reduced surviving flotilla can choose a new station.")
            reduced_zone = model.reduced_station(patrol, reduced_site)
        if issue := winter_air_issue(view, boat["hex_key"], definition, face):
            raise ValueError(issue)
        if band == "extended" and not extended_airlift_available(definition):
            raise ValueError("This aircraft's nationality is ineligible for Extended range.")
        rating = definition["aircraft"][face]
        window, mover = view.movement_window(), current_mover(view)
        group, leg = None, None
        site, zone = boat["hex_key"], patrol["zone"]
        if group_id:
            group = model.targets(submarine).get(group_id)
            if (not group or "Convoy" not in group["kind"] or model.groups.group_side(group_id) != side):
                raise ValueError("Escort ASW accompanies a friendly convoy currently in the submarine patrol.")
            site, zone = tuple(group["site"]), group["zone"]
            leg = model.group_leg(group_id, {**patrol, "reduced": False} if partner else patrol)
            if any(row["operation"] == "attack" and members & patrol_members(row) and row.get("group_id") == group_id
                   and row["window"] == window and row.get("mover") == mover for row in patrol_rows(view)):
                raise ValueError("Resolve escort air ASW before the submarine attacks the convoy.")
        self.check_mission_route(previous, group_id, zone, band, members)
        deck = None
        if unit.get("naval_air_home") and not unit.get("air_base"):
            from game.movement_sequence import orders

            state = orders(view)
            if state and state.pending_naval_raid():
                raise ValueError("Finish the declared naval attack before launching ASW.")
            carriers = CarrierAir(view)
            deck = carriers.strike_deck(unit, side, definition, face, cost=int(not previous), continuing_asw=bool(previous))
            launch = tuple(previous[0]["carrier"]["launch"]) if previous else tuple(deck["origin"])
            station = view.canonical_hex_key(centre) if centre else None
            anchors, _ = naval_route_state(view)
            if station not in view.hexes or station in anchors and anchors[station] != zone.upper():
                raise ValueError("Choose the printed centre hex of the submarine's sea zone.")
            if band not in ("normal", "extended"):
                raise ValueError("Carrier ASW uses Normal or eligible Extended range.")
            limit = printed_air_range(rating) * (to_fraction("3/2") if band == "extended" else 1) - 2
            start = tuple(previous[-1]["carrier"]["station"]) if previous else launch
            sailed = previous[-1]["distance"] if previous else 0
            if limit < sailed:
                raise ValueError("The aircraft has used its naval range and must recover.")
            distance = sailed + carriers.distance(start, station, limit - sailed, unit)
            if issue := winter_air_issue(view, station, definition, face):
                raise ValueError(issue)
            deck.update(launch=list(launch), station=list(station), leg_distance=distance - sailed,
                        codes=(rating.get("capacity_code") or "").strip().upper())
        navy = ASW_NAVIES.get(nationality_key(definition.get("nationality") or ""))
        if navy == "british":
            navy = "campaign_british"
        if navy not in AIR_ASW_CONVERSION:
            raise ValueError("This air force needs a reviewed conversion row in the Barbarossa ASW chart.")
        row = {"operation": AIR_ASW, "window": window, "uid": submarine, "aircraft": aircraft, "side": side,
               "before_patrol": patrol, "group_id": group_id, "leg": leg, "mover": mover, "zone": zone,
               "site": list(site), "band": band, "distance": distance, "multi_engine": multi_engine,
               "wings": str(aircraft_wing_size(definition, face)), "reach": str(printed_air_range(rating)),
               "navy": navy, "year": view.turn_state["year"], "sea": naval_weather(view, site, zone=zone).get("sea_condition") or sea,
               "supply": view.ground_supply_status(unit), "bombing": rating.get("close_air_support"),
               "radar": radar, "detection_drm": detection_drm, "attack_drm": attack_drm,
               "winter_line": zone.upper() in naval_ice_state(view)[0], "ruling": ruling.strip()}
        if partner:
            row["partner"] = {"uid": partner, "before": peer, "after": peer}
        if deck:
            row["carrier"] = deck
        dice = iter(manual_faces) if manual_faces is not None else None

        def roll(purpose):
            return view.dice_service.roll("1D10", purpose=purpose, manual_faces=None if dice is None else [next(dice, None)])

        result = air_asw_result(row, roll)
        if dice is not None and next(dice, None) is not None:
            raise ValueError("Supply one die digit per actual air ASW roll.")
        after = None if result["destroyed"] else {**patrol, "reduced": result["reduced"]}
        changes = [{"unit_id": aircraft, "before": unit, "after": {**unit, "last_air_mission": {
            "kind": AIR_ASW, "player_turn": window[:2]}}}]
        if partner:
            lost = members if result["destroyed"] else {loss_uid} if result["reduced"] else set()
            if len(lost) == 1:
                row["loss_uid"] = loss_uid
            after = None if submarine in lost else patrol
            row["partner"]["after"] = None if partner in lost else peer
            changes.extend({"unit_id": uid, "before": view.units[uid], "after": None}
                           for uid in (submarine, partner) if uid in lost)
        elif result["destroyed"] or result["reduced"] != patrol["reduced"]:
            reduced = None
            if not result["destroyed"]:
                reduced, _ = flipped_instance(boat, view.counter_project_dir)
                alternate = boat_definition.get("naval", {}).get(reduced["active_face"], {})
                if alternate.get("ship_type") != "SSF" or alternate.get("torpedo") in (None, "", "N/A"):
                    raise ValueError("Review the submarine's operational reduced face before applying the air attack.")
                if reduced_zone and reduced_site != boat["hex_key"]:
                    reduced = model.move(reduced, reduced_site)["after"]
                    after.update(site=list(reduced_site), zone=reduced_zone)
                    row["reduced_station"] = {"site": list(reduced_site), "zone": reduced_zone}
            changes.append({"unit_id": submarine, "before": boat, "after": reduced})
        row.update(effect=result, after_patrol=after, counter_changes=changes)
        if survivor := survivor_patrol(row):
            row["survivor_leg"] = model.group_leg(group_id, survivor)
        pictures = {change["unit_id"]: face_pixmap(change["after"], view.counter_project_dir)
                    for change in changes if change["after"] and change["after"]["hex_key"] is not None}
        append_event(view.action_history, AIR_ASW, row, f"{unit['name']} · Air ASW · {boat['name']}")
        view.apply_combat_counter_snapshots(changes, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row

    def check_mission_route(self, previous, group_id, zone, band, members):
        if not previous:
            return
        first, last = previous[0], previous[-1]
        if first["band"] != band or first["group_id"] != group_id:
            raise ValueError("Keep the same air ASW mission, convoy and range band for this sortie.")
        if any(row["zone"] == zone and (not group_id or members & patrol_members(row)) for row in previous):
            raise ValueError("This air mission has used its submarine detection opportunity here.")
        _, edges = naval_route_state(self.view)
        if not group_id and last["zone"] != zone and not edges.get(frozenset((last["zone"], zone))):
            raise ValueError("A sweeping aircraft must continue through a reviewed neighboring sea zone.")
