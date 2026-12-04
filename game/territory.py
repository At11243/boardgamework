"""Campaign ownership review under R16a 7.H.2.c–f and 7.H.3 (p45 / PDF p47)."""

from collections import defaultdict

from game.action_history import append_event
from game.airbases import AirbaseOperations
from maps.mapping_fields import terrain_component_verified
from rules.sides import nationality_key


OPPOSING_SIDE = {"axis": "allied", "allied": "axis"}
CITIES = {"Great City", "Major City", "Small City"}
SETTLEMENTS = CITIES | {"None", "Large Town", "Town", "Point of Interest"}


class TerritoryReview:
    def __init__(self, view):
        self.view = view

    def land(self, key):
        props = self.view.map_definitions.get(key, {})
        return terrain_component_verified(props) and props.get("surface") in ("Land", "Mixed land/water")

    def owner(self, key):
        if not self.land(key):
            raise ValueError("Choose a hex with verified land terrain.")
        owner = self.view.hexes.get(key, {}).get("owner_side")
        if owner not in OPPOSING_SIDE:
            raise ValueError("The current owner must be recorded as Axis or Allied.")
        return owner

    def zoi_claim(self, key):
        view = self.view
        owner = self.owner(key)
        props = view.map_definitions[key]
        settlement = (props.get("settlement") or {}).get("type", "None")
        if (props.get("details_review_status") != "Verified" and props.get("review_status") != "Verified"
                or settlement not in SETTLEMENTS):
            raise ValueError("Verify the hex details and settlement before checking ZOI ownership.")
        if (settlement in CITIES or AirbaseOperations(view, key).initial() or any(
                unit.get("hex_key") == key and (unit.get("airfield") or unit.get("air_base"))
                for unit in view.units.values())):
            raise ValueError("ZOI alone cannot take a city or airbase.")
        definitions = view.load_unit_definitions_lookup()
        occupants = defaultdict(list)
        for unit in view.units.values():
            if unit["hex_key"] is not None:
                occupants[unit["hex_key"]].append(unit)
        for unit in occupants[key]:
            definition = definitions.get(unit["type_id"], {})
            if definition.get("review_status") != "Verified":
                raise ValueError(f"Verify the occupying counter {unit['name']} before checking ZOI ownership.")
            if definition.get("counter_category") == "Ground unit":
                side = view.campaign_unit_side(definition)
                if side == owner:
                    raise ValueError(f"An opposing ground counter occupies the hex ({unit['name']}).")
                if side not in OPPOSING_SIDE:
                    raise ValueError(f"Review the allegiance of occupying ground counter {unit['name']}.")
        claimant = OPPOSING_SIDE[owner]
        evidence = definitions, occupants
        gaps = {}
        defending_zoi = view.projected_hex_zoi(key, owner, None, evidence, gaps)
        if defending_zoi == "Unknown":
            raise ValueError(gaps.get(key, "The defending ZOI needs review."))
        if defending_zoi != "None":
            raise ValueError(f"The owner projects {defending_zoi} ZOI into the hex.")
        claiming_zoi = view.projected_hex_zoi(key, claimant, None, evidence, gaps)
        if claiming_zoi != "Full":
            raise ValueError(gaps.get(key, f"The claimant projects {claiming_zoi} ZOI. Uncontested Full ZOI is required."))
        return claimant

    def apply_zoi(self, key, *, ruling):
        side = self.zoi_claim(key)
        return self.apply("zoi", [key], side, ruling=ruling)

    def apply_isolation(self, key, *, owner_can_trace, claimant_endpoint, ruling):
        owner = self.owner(key)
        reference = claimant_endpoint.strip()
        if owner_can_trace is not False or not reference:
            raise ValueError("Confirm the owner has no qualifying LOC and identify the opposing owned hex in General Supply.")
        claimant = OPPOSING_SIDE[owner]
        endpoints = [site for site, record in self.view.hexes.items() if record.get("owner_side") == claimant
                     and reference.casefold() in (self.view.mapped_hex_reference(site).casefold(),
                                                  f"{site[0]} {self.view.mapped_hex_reference(site)}".casefold())]
        if len(endpoints) != 1 or not self.land(endpoints[0]):
            raise ValueError("Enter the reference of one verified land hex already owned by the claimant. Include the board if needed.")
        return self.apply("isolation", [key], claimant, ruling=ruling,
                          claimant_endpoint=reference, claimant_site=list(endpoints[0]))

    def apply_surrender(self, territory, conqueror_id, outcome, last_loyal_turn, *, ruling):
        view = self.view
        nations = {row["nation_id"]: row for row in view.player_setup["nations"] if row.get("kind", "nation") == "nation"}
        conqueror = nations.get(conqueror_id, {})
        identity = view.campaign_identity()
        side = identity.side(conqueror_id)
        if side not in OPPOSING_SIDE or nationality_key(territory) == nationality_key(conqueror["name"]):
            raise ValueError("Choose a different, belligerent conquering nation.")
        designated = nationality_key(territory)
        keys = [key for key in view.map_definitions
                if designated and nationality_key(view.starting_nationality(key) or "") == designated]
        if not keys:
            raise ValueError("Select a hex with the surrendering territory's starting nationality.")
        sites = set(keys)
        loyal_nation = identity.nation_id(territory)
        from game.national_surrender import seat_status

        national = seat_status(view)[1].get(loyal_nation)
        if national and national["payload"]["operation"] != "exile":
            raise ValueError("Use Government and National Surrender for the recorded treaty and its territory timing.")
        definitions = view.load_unit_definitions_lookup()
        for unit in view.units.values():
            if unit.get("hex_key") not in sites:
                continue
            definition = definitions.get(unit["type_id"], {})
            nationality = definition.get("nationality") or ""
            loyal = identity.nation_id(nationality) == loyal_nation if loyal_nation else nationality_key(nationality) == designated
            if loyal and view.regular_occupation_face(unit, definition):
                raise ValueError(f"Loyal regular ground counter {unit['name']} still occupies the territory.")
        return self.apply("surrender", keys, side, ruling=ruling, territory=territory, conqueror=conqueror["name"],
                          outcome=outcome, last_loyal_turn=list(last_loyal_turn))

    def apply(self, method, keys, claimant, *, ruling, **evidence):
        view = self.view
        if view.history_blocked():
            raise ValueError("Finish the current map action before recording ownership.")
        changes = []
        unvisited = {}
        for key in keys:
            record = view.hexes.get(key)
            if record is None:
                record = unvisited[key] = view.movement_hex_record(key)
            previous = record.get("owner_side")
            if previous != claimant:
                changes.append({"key": list(key), "before": previous, "after": claimant})
        if not changes:
            raise ValueError("The reviewed territory already belongs to the claimant's side.")
        labels = {"zoi": "Uncontested Full ZOI", "isolation": "LOC isolation", "surrender": "Surrender or exile"}
        append_event(view.action_history, "ownership_ruling", {
            "method": method, "claimant": claimant, "ruling": ruling.strip(), "ownership_changes": changes,
            "player_turn": view.movement_window()[:2], **evidence,
        }, f"{labels[method]} · {len(changes)} {'hex' if len(changes) == 1 else 'hexes'} to {claimant.title()}")
        view.hexes.update(unvisited)
        view.apply_hex_ownership(changes, "after")
        view.stack_changed.emit()
        view.history_changed.emit()
        return len(changes)
