"""Record reviewed Rule 17.B.12 deliveries and their release."""
from game.action_history import append_event
from game.air_transfer import AirMission
from game.rail_work import RailNetwork
from game.supply_profiles import port_class
from rules.foreign_aid import AID_PHASES, FOREIGN_AID, aid_state
from rules.foundations import to_fraction
from rules.rail import rail_paths
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


class ForeignAid:
    def __init__(self, view):
        self.view = view

    def deliveries(self):
        history = self.view.action_history
        return aid_state(history["entries"][:history["cursor"]])

    def context(self, ruling):
        view = self.view
        window = view.movement_window()
        if (window[2] not in AID_PHASES or view.history_blocked() or not view.board_records
                or not ruling.strip()):
            raise ValueError("Record the review during the owning Initial Phase.")
        return {"window": window, "side": phasing_side(view.turn_state), "ruling": ruling.strip()}

    def available_nations(self):
        view = self.view
        side = phasing_side(view.turn_state)
        return {nationality_key(row["name"]): row["name"] for row in view.player_setup["nations"]
                if view.campaign_unit_side({"nationality": row["name"]}) == side}

    def rail_route(self, origin, site, side):
        view = self.view
        city = view.map_definitions.get(site, {})
        if ("Verified" not in (city.get("details_review_status"), city.get("review_status"))
                or (city.get("settlement") or {}).get("type") not in ("Small City", "Major City", "Great City")):
            raise ValueError("Select a reviewed Small, Major or Great City as the rail entrepôt.")
        network = RailNetwork(view)
        origins = [key for key in network.links if view.mapped_hex_reference(key).casefold() == origin.strip().casefold()]
        if len(origins) != 1 or origins[0] == site:
            raise ValueError("Enter the printed hex reference of the distinctly reviewed rail source.")
        origins = origins[0]
        if view.hexes.get(origins, {}).get("owner_side") != side:
            raise ValueError("The rail source must be friendly owned.")
        enemies = view.enemy_ground_hexes(side, view.load_unit_definitions_lookup())

        def high_rail(start, gauge):
            for end, kind in network.links.get(start, ()):
                if (view.hexes.get(end, {}).get("owner_side") == side and end not in enemies
                        and network.reviewed(start, end)):
                    state = network.use(start, end, kind)
                    if not state.movement and state.movement_cost == 1 and state.gauge == gauge:
                        yield end, kind, 1

        if origins not in enemies:
            for gauge in ("standard", "broad"):
                finding = rail_paths(origins, lambda key: high_rail(key, gauge), len(network.links),
                                     destination=site).get(site)
                if finding:
                    return [list(key) for key in finding[0]]
        raise ValueError("No unbroken, friendly-owned high-capacity line connects the donor source to this city.")

    def deliver(self, *, donor, recipient, branch, amount, mode, manifest, ruling, origin="",
                model="", donor_air_service="", recipient_air_service=""):
        context = self.context(ruling)
        nations = self.available_nations()
        if donor[0] not in nations or recipient[0] not in nations:
            raise ValueError("Select two nations on the acting side.")
        site = self.view.selected_hex_key
        side = context["side"]
        air = AirMission(self.view)
        if site is None or not air.friendly_owned(site, side):
            raise ValueError("Select a friendly-owned entrepôt free of enemy ground counters.")
        port = ("General Port", "Large Port", "Great Port")
        if mode == "sea" and port_class(self.view, site) not in port:
            raise ValueError("Sea delivery needs a reviewed General, Large or Great Port.")
        if mode == "air" and (site not in air.airbases() or not air.can_land(site, side)):
            raise ValueError("Air delivery needs a friendly operational airbase.")
        route = {"path": self.rail_route(origin, site, side)} if mode == "rail" else {}
        payload = {**context, **route, "operation": "deliver", "site": list(site), "mode": mode,
                   "branch": branch, "amount": str(to_fraction(amount)), "manifest": manifest.strip()}
        if branch == "fuel":
            sources = [route["path"][0]] if route else [
                key for key in self.view.hexes if self.view.mapped_hex_reference(key).casefold() == origin.strip().casefold()]
            if len(sources) != 1 or not air.friendly_owned(tuple(sources[0]), side):
                raise ValueError("Identify the friendly donor Fuel Point stockpile by its printed hex reference.")
            payload["origin_site"] = list(sources[0])
        for role, scope in (("donor", donor), ("recipient", recipient)):
            payload.update({f"{role}_{field}": nationality_key(value)
                            for field, value in zip(("nation", "service", "theatre"), scope, strict=True)})
        if branch == "arp":
            payload.update(model=nationality_key(model), donor_air_service=nationality_key(donor_air_service),
                           recipient_air_service=nationality_key(recipient_air_service))
        append_event(self.view.action_history, FOREIGN_AID, payload,
                     f"Foreign aid delivered · {manifest.strip()} · {self.view.mapped_hex_reference(site)}")
        self.view.history_changed.emit()

    def advance(self, delivery_id, operation, *, ruling):
        context = self.context(ruling)
        row = self.deliveries().get(delivery_id)
        if not row or row["recipient_nation"] not in self.available_nations():
            raise ValueError("Select a delivery for a recipient still on the acting side.")
        append_event(self.view.action_history, FOREIGN_AID, {**context, "delivery_id": delivery_id, "operation": operation},
                     f"Foreign aid {'activated' if operation == 'activate' else 'released'} · {row['manifest']}")
        self.view.history_changed.emit()
