"""Fly a reviewed operational strike against a port or rail line."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.airbase_strike import AirbaseStrike
from game.air_weather import ground_bombing_weather
from game.interdiction import sea_bai_target
from game.movement_sequence import require_naval_side, sortie
from game.rail_work import RailNetwork, RailWork
from game.target_aa import area_bai_fire, bai_area
from rules.airbase_strike import strike_factors
from rules.air_operations import aircraft_wing_size
from rules.air_weather import reviewed_ground_bombing_scale, reviewed_sea_bombing_scale, sea_bombing_points
from rules.foundations import to_fraction
from rules.initial_phase import naval_air_codes
from rules.interdiction import BAI_KINDS, bai_ceiling, bai_delivery
from rules.infrastructure_strike import (
    INFRASTRUCTURE_PHASES, INFRASTRUCTURE_TARGETS, infrastructure_hits, port_hit_total, port_hits,
)
from rules.movement_sequence import NAVAL_ORDER_WINDOWS
from rules.opening_setup import PORT_BASING_CAPACITY
from rules.rail_capacity import CapacityLedger
from rules.rail_marshalling import YARD_CITY_LIMITS, is_yard_work, yard_impact


class InfrastructureStrike(AirbaseStrike):
    opening_airbase_attack = False
    def __init__(self, view, kind):
        super().__init__(view)
        self.kind = kind

    def available(self):
        view = self.view
        return bool(view.board_records) and not view.history_blocked() and view.movement_window()[2] in INFRASTRUCTURE_PHASES[self.kind]

    def target_type(self, site, side):
        view = self.view
        if self.kind == "bai":
            if site not in view.hexes or view.map_definitions.get(site, {}).get("surface") not in ("Land", "Mixed land/water"):
                raise ValueError("Choose a mapped land hex as the centre of the land interdiction mission.")
            return None
        if self.kind == "sea_bai":
            return sea_bai_target(view, site)
        owner = view.hexes.get(site, {}).get("owner_side")
        if owner not in ("axis", "allied") or owner == side:
            raise ValueError("Review the opposing ownership of the selected target hex.")
        if self.kind == "port":
            props = view.map_definitions.get(site, {})
            name = (props.get("port") or {}).get("type")
            if name not in PORT_BASING_CAPACITY or not props.get("port_component_verification_source"):
                raise ValueError("Choose a port verified against the printed map.")
            return name
        network = RailNetwork(view)
        reviewed_links = [(neighbor, kind) for neighbor, kind in network.links.get(site, ()) if network.reviewed(site, neighbor)]
        if not reviewed_links:
            raise ValueError("Choose a hex on a verified printed rail link.")
        if self.kind == "yard":
            props = view.map_definitions.get(site, {})
            city = (props.get("settlement") or {}).get("type")
            if city not in YARD_CITY_LIMITS or (props.get("review_status") != "Verified"
                                               and props.get("details_review_status") != "Verified"):
                raise ValueError("Choose a rail marshalling yard at a verified Small, Major, or Great City.")
            if network.state.hex_break(site):
                raise ValueError("A yard with a recorded rail break still needs a functioning rail supply line.")
            return city
        return None

    def yard_network(self, target):
        view = self.view
        side = view.hexes[target]["owner_side"]
        rail = RailNetwork(view)
        ledger = CapacityLedger(rail.entries)
        work = RailWork(view)
        networks = {key for neighbor, kind in rail.links.get(target, ()) if rail.reviewed(target, neighbor)
                    and not (use := rail.use(target, neighbor, kind)).supply
                    and (key := work.network_at(ledger, target, use.gauge, side)) is not None}
        if len(networks) != 1:
            raise ValueError("Resolve the yard's rail network in the network review before bombing.")
        network = networks.pop()
        if ledger.limit(view.movement_window()[0], network) is None:
            raise ValueError("Review the yard network's military rail capacity before bombing.")
        return network

    def operational(self, unit, definition, ratings):
        return to_fraction(ratings.get("close_air_support"))

    def bai_bonus(self, unit, definition, face):
        rating = definition["aircraft"][face]
        if "T" not in (rating.get("capacity_code") or "").upper():
            return 0
        size = aircraft_wing_size(definition, face)
        if size not in (1, to_fraction("1/2")):
            raise ValueError("Review the size of the Code T interceptor or bomber before an interdiction sortie.")
        return 5 if size == 1 else 2

    def bombing_ceiling(self, printed, distance, reach, extended, *, unit, definition, face):
        if self.kind not in BAI_KINDS:
            return super().bombing_ceiling(printed, distance, reach, extended, unit=unit, definition=definition, face=face)
        dive = (definition["aircraft"][face].get("aircraft_type_code") or "").strip().upper() == "D"
        return bai_ceiling(printed, distance, reach, extended, dive, self.bai_bonus(unit, definition, face))

    def rating(self, uid, target):
        naval_window = self.view.movement_window()[2] in NAVAL_ORDER_WINDOWS
        unit, side, definition, face = self.ready_aircraft(
            uid, naval=naval_window and self.kind in ("port", "sea_bai"))
        if self.kind != "sea_bai":
            self.target_type(target, side)
        ratings = definition["aircraft"][face]
        code = (ratings.get("capacity_code") or "").strip().upper()
        if self.kind == "port" and code in ("", "UNKNOWN"):
            raise ValueError("Review the aircraft's naval cooperation codes.")
        naval = self.kind == "port" and any(letter in code for letter in "SVMAO") and code != "N/A"
        if (naval and not naval_window) or naval_window and self.kind not in ("port", "sea_bai"):
            raise ValueError("Use the naval segment for naval-coded port attacks and the ground/air substep for other bombing.")
        if self.kind == "sea_bai":
            require_naval_side(self.view, side, cooperation=True)
            if not naval_air_codes(ratings):
                raise ValueError("Sea-zone interdiction requires a naval-coded aircraft.")
        load = self.bombing_load(unit, target, definition, face)
        if self.kind in BAI_KINDS:
            load["bai_bonus"] = self.bai_bonus(unit, definition, face)
        if self.kind == "sea_bai":
            if bai_ceiling(to_fraction(load["printed"]), load["distance"], to_fraction(load["range"]),
                           load["extended"], load["dive"], 0) <= 0:
                raise ValueError("Sea-zone interdiction requires operational bombing factors within range.")
            load["naval_codes"] = "".join(sorted(naval_air_codes(ratings)))
        return unit, side, load

    def sea_aa(self, target, side, area, count, *, night=False, extra_drm=0):
        if type(count) is not int or count < len(area):
            raise ValueError(f"Review the total printed sea-zone hex count (at least {len(area)} mapped members).")
        return area_bai_fire(self.view, target, side, area, count, "sea_bai", night=night, extra_drm=extra_drm)

    def mission_weather(self, target, side, *, zone=None):
        if self.kind != "sea_bai":
            return ground_bombing_weather(self.view, target, side)
        from game.air_weather import sea_bombing_support
        from game.naval_routes import naval_weather

        sea = naval_weather(self.view, target, zone=zone).get("sea_condition")
        if sea is None:
            return None
        review = {"sea": sea, "nearby": sea_bombing_support(self.view, zone, side)}
        return {**review, "scale": str(sea_bombing_points(1, sea, review["nearby"]))}

    def record(self, target, side, committed, *, ruling, defense=None, defense_faces=None, hit_faces=None,
               functioning_yard=False):
        view = self.view
        if not self.available() or not committed or not ruling.strip():
            raise ValueError("Select ready aircraft and record the operating conditions during the bombing window.")
        require_naval_side(view, side, cooperation=True)
        order = sortie(view, side, f"infrastructure_strike:{self.kind}", committed, target)
        target_type = self.target_type(target, side)
        zone, area, link, aa_evidence = None, (), (), None
        if self.kind == "sea_bai":
            zone, area, link = target_type
            defense = defense or {}
            if defense.get("determined"):
                raise ValueError("Use ordinary area AA against sea-zone interdiction.")
            if defense.get("calculate_aa"):
                aa_evidence = self.sea_aa(target, side, area, defense.get("bai_hex_count"),
                                          night=bool((defense.get("formation") or {}).get("night")),
                                          extra_drm=defense.get("aa_drm", 0))
        yard_network = None
        if self.kind == "yard":
            if functioning_yard is not True:
                raise ValueError("Confirm the yard has a functioning rail supply line from an enemy source or terminal.")
            yard_network = self.yard_network(target)
        loads, defended, changes, _ = self.resolve_flight(target, side, committed, defense, defense_faces,
                                                          mission_kind="infrastructure_bombing",
                                                          defense_label={"port": "Port bombing", "bai": "BAI",
                                                                         "sea_bai": "Sea-zone BAI"}.get(self.kind),
                                                          aa_evidence=aa_evidence)
        roll = None
        weather = self.mission_weather(target, side, zone=zone)
        scale = (reviewed_sea_bombing_scale(weather) if self.kind == "sea_bai"
                 else reviewed_ground_bombing_scale(weather))
        if self.kind in BAI_KINDS:
            points, hits = bai_delivery(loads, weather_scale=scale)
        else:
            points = strike_factors(loads, weather_scale=scale)
            threshold = INFRASTRUCTURE_TARGETS[self.kind]
            if 0 < points < threshold:
                roll = view.dice_service.roll("percentile", purpose=f"{self.kind.title()} bombing fractional hit",
                                              manual_faces=hit_faces)
            hits = infrastructure_hits(self.kind, points, roll["value"] if roll else None)
        before_hits = after_hits = None
        history = view.action_history
        entries = history["entries"][:history["cursor"]]
        if self.kind == "port":
            before_hits = port_hits(entries, target, view.movement_window()[0])
            after_hits = port_hit_total(PORT_BASING_CAPACITY[target_type], before_hits, hits)
        snapshots = list(changes.values())
        pictures = {item["unit_id"]: face_pixmap(item["after"], view.counter_project_dir)
                    for item in snapshots if item["after"]}
        row = {"site": list(target), "window": view.movement_window(), "side": side, "target_kind": self.kind,
               "port_type": target_type if self.kind == "port" else None, "before_hits": before_hits, "after_hits": after_hits,
               "loads": loads, "defense": defended, "points": str(points), "roll": roll, "hits": hits,
               "weather_adjustment": weather,
               "ruling": ruling.strip(), "counter_changes": snapshots, **order}
        if self.kind == "yard":
            applied, rail_break = yard_impact(
                [entry["payload"] for entry in entries if is_yard_work(entry)], target,
                row["window"], target_type, hits,
            )
            row.update(yard_city=target_type, yard_network=yard_network, yard_hits=applied,
                       yard_break=rail_break, functioning_yard=True)
        if self.kind in BAI_KINDS:
            row.update(bai_area=[list(site) for site in (area or bai_area(view, target))], bai_level=hits)
        if zone:
            row.update(sea_zone=zone, ferry_link=[list(site) for site in link])
        result = (f"{zone + ' · ' if zone else ''}BAI level {hits}" if self.kind in BAI_KINDS
                  else f"{self.kind} bombing · {row.get('yard_hits', hits)} hits")
        append_event(view.action_history, "infrastructure_strike", row, f"{view.mapped_hex_reference(target)} · {result}")
        view.apply_combat_counter_snapshots(snapshots, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
