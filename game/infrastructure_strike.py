"""Fly a reviewed operational strike against a port or rail line."""
from counters.counter_faces import face_pixmap
from game.action_history import append_event
from game.airbase_strike import AirbaseStrike
from game.rail_work import RailNetwork, RailWork
from rules.airbase_strike import strike_factors
from rules.foundations import to_fraction
from rules.infrastructure_strike import (
    INFRASTRUCTURE_PHASES, INFRASTRUCTURE_TARGETS, infrastructure_hits, port_hit_total, port_hits,
)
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

    def rating(self, uid, target):
        unit, side, definition, face = self.ready_aircraft(uid)
        self.target_type(target, side)
        code = (definition["aircraft"][face].get("capacity_code") or "").strip().upper()
        if self.kind == "port" and code in ("", "UNKNOWN"):
            raise ValueError("Review the aircraft's naval cooperation codes.")
        naval = self.kind == "port" and any(letter in code for letter in "SVMA") and code != "N/A"
        if naval != (self.view.movement_window()[2] == "movement_naval_segments"):
            raise ValueError("Use the naval segment for naval-coded port attacks and the ground/air substep for other bombing.")
        return unit, side, self.bombing_load(unit, target, definition, face)

    def record(self, target, side, committed, *, ruling, defense=None, defense_faces=None, hit_faces=None,
               functioning_yard=False):
        view = self.view
        if not self.available() or not committed or not ruling.strip():
            raise ValueError("Select ready aircraft and record the operating conditions during the bombing window.")
        target_type = self.target_type(target, side)
        yard_network = None
        if self.kind == "yard":
            if functioning_yard is not True:
                raise ValueError("Confirm the yard has a functioning rail supply line from an enemy source or terminal.")
            yard_network = self.yard_network(target)
        loads, defended, changes, _ = self.resolve_flight(target, side, committed, defense, defense_faces,
                                                          mission_kind="infrastructure_bombing")
        points = strike_factors(loads)
        threshold = INFRASTRUCTURE_TARGETS[self.kind]
        roll = view.dice_service.roll("percentile", purpose=f"{self.kind.title()} bombing fractional hit",
                                     manual_faces=hit_faces) if 0 < points < threshold else None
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
               "ruling": ruling.strip(), "counter_changes": snapshots}
        if self.kind == "yard":
            applied, rail_break = yard_impact(
                [entry["payload"] for entry in entries if is_yard_work(entry)], target,
                row["window"], target_type, hits,
            )
            row.update(yard_city=target_type, yard_network=yard_network, yard_hits=applied,
                       yard_break=rail_break, functioning_yard=True)
        append_event(view.action_history, "infrastructure_strike", row,
                     f"{view.mapped_hex_reference(target)} · {self.kind} bombing · {row.get('yard_hits', hits)} hits")
        view.apply_combat_counter_snapshots(snapshots, "after", pictures)
        view.stack_changed.emit()
        view.history_changed.emit()
        return row
