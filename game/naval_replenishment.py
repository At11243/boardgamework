"""Recorded oil stocks and group replenishment at an underway rendezvous."""
from game.naval_task_groups import NavalTaskGroups
from game.naval_routes import naval_weather
from rules.foundations import to_fraction
from rules.antiaircraft import replenish_naval_aa
from rules.naval_ras import ROYAL_NAVY, capital_ras_navy, capital_ras_transfer, oiler_stock, ras_navy, replenish_receiver, replenish_torpedoes
from rules.naval_task_groups import fuel_available
from rules.sides import nationality_key


class NavalReplenishment:
    def __init__(self, view):
        self.view = view
        self.groups = NavalTaskGroups(view)

    def oiler(self, source, uid):
        view = self.view
        unit = view.units.get(uid)
        if not unit or uid not in source["members"] or unit["hex_key"] != tuple(source["site"]):
            raise ValueError("Choose an oiler traveling with this task group.")
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {})
        face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        kind = (face.get("ship_type") or "").strip().upper()
        nation = nationality_key(definition.get("nationality") or "")
        name = nationality_key(face.get("ship_name") or definition.get("designation") or "")
        if nation in ROYAL_NAVY and name.removeprefix("hms ") == "vindictive":
            kind = "ASR"
        if nation == "germany" and kind == "AMC":
            kind = "ASR"
        if (kind not in ("AO", "ASR") or definition.get("review_status") != "Verified"
                or unit.get("naval_port_work")):
            raise ValueError("Choose a verified Type AO or ASR available for service.")
        return unit, ras_navy(nation), kind

    def ship_profile(self, group):
        view = self.view
        if len(group["members"]) != 1:
            raise ValueError("Track the supplying capital ship and escorting destroyer in their own groups.")
        uid = group["members"][0]
        unit = view.units.get(uid)
        definition = view.load_unit_definitions_lookup().get(unit["type_id"], {}) if unit else {}
        if (not unit or unit["hex_key"] != tuple(group["site"]) or unit.get("naval_port_work")
                or definition.get("review_status") != "Verified" or self.groups.needs_emergency([unit])):
            raise ValueError("Choose available ships with reviewed naval definitions at the rendezvous.")
        face = definition.get("naval", {}).get(view.effective_unit_face(unit), {})
        return {"nation": definition.get("nationality") or "", "code": (face.get("ship_type") or "").strip().upper(),
                "name": face.get("ship_name") or definition.get("designation") or ""}

    def capital_oiler_candidate(self, group):
        if not group or group["port"] or len(group["members"]) != 1:
            return False
        try:
            profile = self.ship_profile(group)
            capital_ras_navy({**profile, "carrier_class": "Essex"}, self.view.turn_state["year"])
        except ValueError:
            return False
        return True

    def record_capital_transfer(self, source_id, target_id, *, ruling, sea, source_full, escort_full, target_fuel,
                                carrier_class=""):
        view, window = self.view, self.groups.require_window()
        states = self.groups.states()
        source, target = states.get(source_id), states.get(target_id)
        sides = {row["group_id"]: row["side"] for row in self.groups.entries()}
        if (not source or not target or source_id == target_id or sides[source_id] != sides[target_id]
                or tuple(source["site"]) != view.selected_hex_key or not ruling.strip()):
            raise ValueError("Choose friendly rendezvous groups and confirm the destroyer is escorting the supplying ship.")
        side = sides[source_id]
        self.groups.check_side_order(side, window)
        if {source_id, target_id}.intersection(self.groups.engagements()):
            raise ValueError("Resolve transit combat before replenishment.")
        conditions = naval_weather(view, tuple(source["site"]), zone=source.get("zone"))
        sea = conditions.get("sea_condition") or sea
        provider = {**self.ship_profile(source), "carrier_class": carrier_class}
        escort = self.ship_profile(target)
        year = view.turn_state["year"]
        donor, receiver, amounts = capital_ras_transfer(source, target, window, year=year, provider=provider, escort=escort,
                                                        source_full=source_full, escort_full=escort_full, target_fuel=target_fuel,
                                                        sea=sea)
        before, after = {source_id: source, target_id: target}, {source_id: donor, target_id: receiver}
        self.groups.record_group_change("naval_ras", window, side, before, after, [], ruling,
                                        f"{source['name']} refueled {target['name']}", operation="capital_transfer",
                                        source=source_id, target=target_id, year=year, provider=provider, escort=escort,
                                        source_full=source_full, escort_full=escort_full, target_fuel=target_fuel,
                                        sea=sea, **amounts)
        return amounts

    def record(self, source_id, uid, *, ruling, target_id=None, sea=None, points=None, target_fuel=None,
               named=False, capacity=1, supplied=False, rearm_torpedoes=False, restock_provisions=False, rearm_aa=False,
               ship_fuel_after=None, reviewed_smp=None, german_surface_review=False):
        view, window = self.view, self.groups.require_window()
        states = self.groups.states()
        source = states.get(source_id)
        if not source or tuple(source["site"]) != view.selected_hex_key or not ruling.strip():
            raise ValueError("Select the oiler's task group and record the replenishment evidence.")
        sides = {row["group_id"]: row["side"] for row in self.groups.entries()}
        side = sides[source_id]
        self.groups.check_side_order(side, window)
        engagements = self.groups.engagements()
        if source_id in engagements or target_id in engagements:
            raise ValueError("Resolve transit combat before replenishment.")
        unit, navy, kind = self.oiler(source, uid)
        if type(rearm_torpedoes) is not bool or rearm_torpedoes and (kind != "ASR" or target_id is None):
            raise ValueError("Only a Type ASR refueling a receiving group at sea can replenish torpedoes.")
        if type(rearm_aa) is not bool or rearm_aa and (kind != "ASR" or target_id is None):
            raise ValueError("Only a Type ASR refueling a receiving group at sea can replenish AA ammunition.")
        if type(restock_provisions) is not bool or restock_provisions and (kind != "ASR" or target_id is None):
            raise ValueError("Only a Type ASR transferring fuel can restock provisions at sea.")
        before, after = {source_id: source}, {source_id: source}
        torpedo_changes = []
        if target_id is None:
            if (ship_fuel_after is not None or reviewed_smp is not None or german_surface_review is not False or not source["port"]
                    or source.get("refueling") or supplied is not True
                    or not self.groups.verified_port(view.selected_hex_key, side)):
                raise ValueError("Load reviewed oiler stock at a supplied friendly port.")
            updated = {**unit, "naval_oiler": oiler_stock(named, capacity, points, kind=kind)}
            evidence = {"operation": "load", "supplied": True}
        else:
            target = states.get(target_id)
            if (target_id == source_id or not target or sides.get(target_id) != side or source["port"] or target["port"]
                    or target["zone"].upper() != source["zone"].upper() or sea not in ("Calm", "Rough")):
                raise ValueError("Rendezvous with a friendly group in the same sea zone in Calm or Rough conditions.")
            weather = naval_weather(view, tuple(source["site"]), zone=source.get("zone"))
            if weather.get("sea_condition") == "Stormy":
                raise ValueError("The recorded sea conditions are Stormy. Replenishment requires Calm or Rough.")
            ships = [view.units.get(ship) for ship in target["members"]]
            if not ships or any(not ship or ship["hex_key"] != tuple(target["site"]) or ship.get("naval_task_group") != target_id for ship in ships):
                raise ValueError("Replenishing requires an intact receiving group.")
            definitions = view.load_unit_definitions_lookup()
            if any(ras_navy(definitions.get(ship["type_id"], {}).get("nationality") or "") != navy for ship in ships):
                raise ValueError("The receiving ships must use the same eligible replenishment procedure.")
            if {"FAS", "SSF"}.intersection(self.groups.ship_codes(ships)):
                raise ValueError("Fast attack and submarine replenishment uses separate rules.")
            stock = unit.get("naval_oiler")
            amount = to_fraction(points)
            if not stock or stock.get("kind", "AO") != kind or not 0 < amount <= to_fraction(stock["fuel"]):
                raise ValueError("The transfer exceeds the oiler's remaining Fuel Points.")
            changed, smp, idle = replenish_receiver(target, window, navy, stock["named"], target_fuel,
                                                    provisions=restock_provisions, ship_fuel_after=ship_fuel_after,
                                                    reviewed_smp=reviewed_smp, german_surface_review=german_surface_review)
            updated = {**unit, "naval_oiler": {**stock, "fuel": str(to_fraction(stock["fuel"]) - amount)}}
            before[target_id], after[target_id] = target, changed
            evidence = {"operation": "transfer", "target": target_id, "sea": sea, "points": str(amount),
                        "target_fuel": target_fuel, "smp": smp, "idle": idle}
            if reviewed_smp is not None:
                evidence["reviewed_smp"] = reviewed_smp
                evidence["german_surface_review"] = True
            if ship_fuel_after is not None:
                evidence["ship_fuel_after"] = {key: str(to_fraction(amount)) for key, amount in ship_fuel_after.items()}
                evidence["target_fuel"] = str(fuel_available(changed))
                ships = [ship for ship in ships if ship["unit_id"] in ship_fuel_after]
            if restock_provisions:
                evidence["restock_provisions"] = True
            if rearm_torpedoes:
                torpedo_changes = [{"unit_id": ship["unit_id"], "before": ship, "after": replenish_torpedoes(ship)}
                                   for ship in ships if ship.get("naval_torpedo_spent")]
                if not torpedo_changes:
                    raise ValueError("The receiving group has no recorded torpedo expenditure.")
                evidence["torpedoes"] = [change["unit_id"] for change in torpedo_changes]
            if rearm_aa:
                by_id = {change["unit_id"]: change for change in torpedo_changes}
                aa_ships = [ship for ship in ships if ship.get("naval_aa_spent")]
                if not aa_ships:
                    raise ValueError("The receiving group has no recorded AA ammunition expenditure.")
                for ship in aa_ships:
                    member = ship["unit_id"]
                    change = by_id.setdefault(member, {"unit_id": member, "before": ship, "after": ship})
                    change["after"] = replenish_naval_aa(change["after"])
                torpedo_changes = list(by_id.values())
                evidence["aa_rearm"] = [ship["unit_id"] for ship in aa_ships]
        if updated == unit:
            raise ValueError("The oiler's recorded fuel stock is already at that level.")
        if kind == "ASR":
            evidence["supply_kind"] = kind
        self.groups.record_group_change("naval_ras", window, side, before, after,
                                       [{"unit_id": uid, "before": unit, "after": updated}, *torpedo_changes], ruling,
                                       f"{unit['name']} · {'loaded fuel' if target_id is None else 'replenished at sea'}",
                                       source=source_id, navy=navy, **evidence)
        return after
