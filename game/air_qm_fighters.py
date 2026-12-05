"""Fighter interception of an Air Quartermaster flight under R16a 15.L.4.e."""

from collections import defaultdict

from game.air_defense import AirDefense
from game.air_qm_interdiction import AirQMInterdiction
from game.air_quartermaster import assigned_lift, assignment_for
from game.air_transfer import AirMission
from game.cas_defense import CASDefense, air_acev, damaged_aircraft, ready_escort
from rules.air_defense import FIGHTER_CODES
from rules.air_engagement import AirEngagement
from rules.air_operations import aircraft_wing_size, printed_air_range
from rules.air_quartermaster import AIR_QM_ATTACK_WINDOW, AIR_QM_FIGHTERS, fighter_interdiction_hits
from rules.air_transport import extended_airlift_available
from rules.foundations import to_fraction
from rules.movement_sequence import opposite
from rules.terminal_supply import printed_qm_capacities


class AirQMFighters(AirQMInterdiction):
    def deliveries(self):
        for marker, uid, entry in self.recipients():
            leg = entry["payload"]["air_qm_legs"][marker]
            if leg.get("endpoints") and leg["distance"] > 1:
                yield marker, uid, entry

    def contact_distances(self, marker, delivery):
        leg = delivery["payload"]["air_qm_legs"][marker]
        origin, destination = map(tuple, leg["endpoints"])
        view = self.view
        unit = view.units[marker]
        if unit["hex_key"] != origin:
            return {}
        identity = view.campaign_identity()
        nation = identity.nation_id(self.definitions[unit["type_id"]].get("nationality"))

        def accessible(site):
            return view.territorial_access(nation, site, "air", identity=identity) != "blocked"

        outward = view.hex_distances({origin}, leg["distance"], can_enter=accessible)
        homeward = view.hex_distances({destination}, leg["distance"], can_enter=accessible)
        if outward.get(destination) != leg["distance"]:
            return {}
        return {site: (a, b) for site, a in outward.items() if 0 < a < leg["distance"]
                and (b := homeward.get(site, 0)) and a + b == leg["distance"]}

    def escorts(self, site, side):
        view = self.view
        mission = AirMission(view)
        for uid, unit in view.units.items():
            definition = self.definitions.get(unit["type_id"], {})
            rating = definition.get("aircraft", {}).get(view.effective_unit_face(unit), {})
            if ((rating.get("aircraft_type_code") or "").strip().upper() not in FIGHTER_CODES
                    or view.campaign_unit_side(definition) != side):
                continue
            try:
                based, distance = ready_escort(mission, site, side, uid)
            except ValueError:
                continue
            yield uid, based["name"], based["hex_key"], distance, 2 * printed_air_range(rating)

    def profile(self, uid, distance):
        view = self.view
        unit = view.units[uid]
        definition = self.definitions[unit["type_id"]]
        face = view.effective_unit_face(unit)
        rating = definition["aircraft"][face]
        size = aircraft_wing_size(definition, face)
        alternate = "back" if face == "front" else "front"
        reduced = definition["aircraft"].get(alternate) if size == 1 and aircraft_wing_size(definition, alternate) == to_fraction("1/2") else None
        acev, soviet, versus_soviet = air_acev(view, definition)
        return {"steps": int(2 * size), "distance": distance, "range": str(printed_air_range(rating)),
                "face": CASDefense.combat_rating(rating), "reduced": CASDefense.combat_rating(reduced) if reduced else None,
                "acev": acev, "soviet": soviet, "versus_soviet": versus_soviet,
                "extended": extended_airlift_available(definition), "u3": view.ground_supply_status(unit) == "U3"}

    def record_fighters(self, marker, delivery_id, site, *, attackers, escorts, recipient_order, aircraft_order, ruling,
                        atac_faces=None, interdiction_face=None):
        view = self.view
        window = view.movement_window()
        deliveries = {entry["action_id"]: entry for qm, _, entry in self.deliveries() if qm == marker}
        if (view.history_blocked() or window[2] != AIR_QM_ATTACK_WINDOW or not ruling.strip()
                or not (delivery := deliveries.get(delivery_id)) or site not in (contacts := self.contact_distances(marker, delivery))):
            raise ValueError("Select an interior hex on the shortest recorded Air Quartermaster flight in Ground Movement.")
        row = delivery["payload"]
        side, leg = row["side"], row["air_qm_legs"][marker]
        enemy = opposite(side)
        recipients = {entry["payload"]["unit_id"]: entry for entry in (delivery, *deliveries.values())
                      if entry["payload"]["air_qm_legs"][marker]["endpoints"] == leg["endpoints"]}
        if len(recipient_order) != len(recipients) or set(recipient_order) != recipients.keys():
            raise ValueError("Order the complete set of ground recipients of this flight leg.")
        held, sizes = self.transport_roster(marker, aircraft_order)
        attack_options = {uid: (origin, distance, limit) for uid, _, origin, distance, limit in AirDefense(view, site).interceptors(
            enemy, include_ids=True, require_target_control=False)}
        escort_options = {uid: (origin, distance, limit) for uid, _, origin, distance, limit in self.escorts(site, side)} if escorts else {}
        if (not attackers or len(set((*attackers, *escorts))) != len(attackers) + len(escorts)
                or any(uid not in attack_options for uid in attackers) or any(uid not in escort_options for uid in escorts)):
            raise ValueError("Choose distinct ready fighters and ready escorts in range of the selected contact.")
        profiles, flights, launches = {}, {}, defaultdict(list)
        for ids, options, allegiance in ((attackers, attack_options, enemy), (escorts, escort_options, side)):
            for uid in ids:
                origin, distance, reach = options[uid]
                flights[uid] = {"origin": list(origin), "distance": distance, "range": str(reach), "side": allegiance}
                profiles[uid] = self.profile(uid, distance)
                launches[origin, allegiance].append(uid)
        mission = AirMission(view)
        for (base, allegiance), ids in launches.items():
            mission.check_launch_capacity(base, allegiance, ids)
        plan = {"superiority": list(attackers), "escorts": list(escorts), "ordered": True}
        formation = None
        if escorts:
            faces = iter(atac_faces) if atac_faces is not None else None

            def roll_atac(kind, purpose):
                manual = [next(faces, None)] if faces is not None else None
                return view.dice_service.roll(kind, purpose=purpose, manual_faces=manual)

            fire = {"return_fire": False, "attack_drm": 0, "reply_drm": 0}
            result = AirEngagement([], plan, profiles, roll_atac, **fire).resolve()
            formation = {"plan": plan, "profiles": profiles, "fire": fire, "result": result}
            outcomes = result["outcomes"]
        else:
            outcomes = {uid: {"steps": profile["steps"], "return": None} for uid, profile in profiles.items()}
        controller = view.assess_hex_occupation(site)[0] or view.hexes.get(site, {}).get("owner_side")
        changes, fighter_losses = [], {}
        for uid, outcome in outcomes.items():
            unit, allegiance = view.units[uid], flights[uid]["side"]
            loss = profiles[uid]["steps"] - outcome["steps"]
            after = damaged_aircraft(view, self.definitions[unit["type_id"]], unit, loss)
            if after is not None:
                after = {**after, "last_air_mission": {"kind": "interception" if uid in attackers else "escort", "player_turn": window[:2]}}
            if loss:
                fighter_losses[uid] = {"steps": loss, "disposition": "EFT" if controller == allegiance else "EHT"}
            changes.append({"unit_id": uid, "before": unit, "after": after})
        strike = {uid: str(to_fraction(profiles[uid]["face" if outcomes[uid]["steps"] == profiles[uid]["steps"] else "reduced"]["attack"]))
                  for uid in attackers if outcomes[uid]["steps"] and not outcomes[uid]["return"]}
        definition = self.definitions[view.units[marker]["type_id"]]
        caps = printed_qm_capacities(definition["ground"])
        lift = next(iter(caps)) if len(caps) == 1 else assigned_lift(view, marker, assignment_for(view, marker))
        roll, hits = None, 0
        if strike:
            roll = view.dice_service.roll("1D10", purpose="Air Quartermaster fighter interdiction (R16a 15.L.4.e)",
                                         manual_faces=[interdiction_face] if interdiction_face is not None else None)
            hits = fighter_interdiction_hits(sum(map(to_fraction, strike.values())), lift, roll)
        affected, unused = [], hits
        for uid in recipient_order:
            amount = to_fraction(recipients[uid]["payload"]["sp"])
            if amount <= unused:
                affected.append(uid)
                unused -= amount
        evidence = {"contact": list(site), "controller": controller, "leg_distances": list(contacts[site]),
                    "attackers": list(attackers), "escorts": list(escorts), "flights": flights, "profiles": profiles,
                    "formation": formation, "strike": strike, "lift": str(lift), "strike_roll": roll, "fighter_losses": fighter_losses}
        return self.post(marker, recipients, affected, aircraft_order, held, sizes, hits, hits, ruling,
                         AIR_QM_FIGHTERS, evidence, "Air Quartermaster fighter interception", changes)
