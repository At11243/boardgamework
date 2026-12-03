import unittest
from types import SimpleNamespace

from game.axis_supply_data import AXIS_SOURCE_CITIES, AXIS_SOURCE_CROSSINGS
from game.national_supply import (
    FINNISH_SOURCES, HELSINKI_SOURCE_CROSSINGS, VIIPURI_SOURCE_CROSSINGS,
    national_supply_status, reviewed_supply_rail_use,
)
from game.rail_work import RailNetwork
from game.swedish_supply_data import (
    HAPARANDA, STOCKHOLM_TORNIO_LOW_RAIL, SWEDISH_NORTHERN_CROSSINGS, SWEDISH_SAVED_GAUGE_CONFLICTS,
    SWEDISH_SOURCES, SWEDISH_SOURCE_CROSSINGS, TORNIO, TORNIO_CROSSING,
)
from rules.national_supply import source_eligibility
from rules.rail import rail_segment
from rules.supply import continental_loc
from rules.turn_sequence import default_turn_state


class NationalSupplyTests(unittest.TestCase):
    def test_lost_home_city_still_counts_toward_national_total(self):
        cities = {key: {"size": "Major City", "friendly": key != "C"} for key in "ABC"}
        result = source_eligibility("A", cities, {frozenset("AB"), frozenset("AC")},
                                    roster_complete=True, rail_complete=True, political_rules_checked=True)
        self.assertEqual(result[0], "ineligible")

    def test_political_override_and_incomplete_routes(self):
        cities = {key: {"size": "Small City", "friendly": True} for key in "AB"}
        rule = ({"A", "B"}, 1)
        self.assertEqual(source_eligibility("A", cities, set(), political_rule=rule)[0], "unknown")
        self.assertEqual(source_eligibility("A", cities, {frozenset("AB")}, political_rule=rule)[0], "eligible")

    def test_town_can_be_capital_when_city_count_allows_it(self):
        cities = {"A": {"size": "Town", "friendly": True},
                  "B": {"size": "Small City", "friendly": True}}
        self.assertEqual(source_eligibility("A", cities, set(), capital="A", roster_complete=True,
                                            political_rules_checked=True)[0], "eligible")

    def test_finnish_opening_corridor_uses_live_owners_links_and_damage(self):
        keys = [("Map 5", "FB-PG", col, row) for col, row in
                ((43, 54), (42, 55), (41, 55), (41, 56), (40, 57), (40, 58), (39, 57), (38, 58), (37, 58))]
        view = SimpleNamespace(
            hexes={key: {"owner_side": "axis"} for key in keys},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments={
                index: {"source_key": start, "target_key": end,
                        "type": "Broad Gauge Low Cap RR" if index < 5 else "Broad Gauge High Cap RR"}
                for index, (start, end) in enumerate(zip(keys, keys[1:]))
            },
        )
        viipuri = next(key for key, name in FINNISH_SOURCES.items() if name == "Viipuri")
        view.hexes[viipuri] = {"owner_side": "allied"}
        self.assertEqual(national_supply_status(view, "Finland", keys[0], "axis")[0], "eligible")
        self.assertEqual(national_supply_status(view, "Finnish", viipuri, "axis")[0], "ineligible")
        self.assertEqual(national_supply_status(view, "Finland", keys[3], "axis")[0], "ineligible")
        self.assertIsNone(national_supply_status(view, "United Kingdom", keys[0], "axis"))
        view.hexes[keys[3]]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Finland", keys[0], "axis")[0], "unknown")
        view.hexes[keys[3]]["owner_side"] = "axis"
        view.action_history = {"entries": [{"kind": "rail_work", "payload": {
            "operation": "break", "hex": list(keys[3])}}], "cursor": 1}
        self.assertEqual(national_supply_status(view, "Finland", keys[0], "axis")[0], "unknown")
        view.action_history["cursor"] = 0
        self.assertEqual(national_supply_status(view, "Finland", keys[0], "axis")[0], "eligible")
        del view.transport_segments[2]
        self.assertEqual(national_supply_status(view, "Finland", keys[0], "axis")[0], "unknown")

    def test_partial_home_roster_can_prove_a_two_peer_source(self):
        cities = {key: {"size": "Major City", "friendly": True} for key in "ABC"}
        cities["D"] = {"friendly": True}
        links = {frozenset("AB"), frozenset("AC")}
        self.assertEqual(source_eligibility("A", cities, links, political_rules_checked=True)[0], "eligible")
        self.assertEqual(source_eligibility("D", cities, links, political_rules_checked=True)[0], "unknown")
        self.assertEqual(source_eligibility("E", cities, links, political_rules_checked=True)[0], "unknown")
        cities["C"]["friendly"] = False
        self.assertEqual(source_eligibility("A", cities, links, political_rules_checked=True)[0], "unknown")

    def test_swedish_neutral_network_needs_two_distinct_friendly_rail_peers(self):
        sources = {name: key for key, name in SWEDISH_SOURCES.items()}
        keys = set(SWEDISH_SOURCES) | {key for a, b, _ in SWEDISH_SOURCE_CROSSINGS for key in (a, b)}
        view = SimpleNamespace(
            map_definitions={key: {"starting_nation": "Sweden"} for key in keys},
            hexes={key: {"owner_side": "neutral"} for key in keys},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments={
                index: {"source_key": a, "target_key": b, "type": kind}
                for index, (a, b, kind) in enumerate(SWEDISH_SOURCE_CROSSINGS)
            },
        )
        stockholm, huddinge = sources["Stockholm"], sources["Huddinge"]
        for site in sources.values():
            self.assertEqual(national_supply_status(view, "Sweden", site, "neutral")[0], "eligible")
        self.assertEqual(national_supply_status(view, "Sweden", huddinge, "axis")[0], "ineligible")
        self.assertEqual(national_supply_status(view, "Finland", stockholm, "axis")[0], "ineligible")
        junction = ("Map 5", "FB-OG", 47, 39)
        # Huddinge remains reachable, but one peer is insufficient.
        view.action_history = {"entries": [{"kind": "rail_work", "payload": {
            "operation": "break", "hex": list(junction)}}], "cursor": 1}
        self.assertEqual(national_supply_status(view, "Sweden", stockholm, "neutral")[0], "unknown")
        view.action_history["cursor"] = 0
        view.map_definitions[junction]["starting_nation"] = "Norway"
        self.assertEqual(national_supply_status(view, "Sweden", stockholm, "neutral")[0], "unknown")

    def test_helsinki_qualifies_through_the_reviewed_broad_gauge_line(self):
        helsinki = next(site for site, name in FINNISH_SOURCES.items() if name == "Helsinki")
        view = SimpleNamespace(
            hexes={key: {"owner_side": "axis"} for a, b, _ in HELSINKI_SOURCE_CROSSINGS for key in (a, b)},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments={
                index: {"source_key": a, "target_key": b, "type": kind}
                for index, (a, b, kind) in enumerate(HELSINKI_SOURCE_CROSSINGS)
            },
        )
        self.assertEqual(national_supply_status(view, "Finland", helsinki, "axis")[0], "eligible")
        view.hexes[("Map 5", "FB-PG", 42, 61)]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Finland", helsinki, "axis")[0], "unknown")

    def test_viipuri_needs_control_of_the_source_and_its_rail_connection(self):
        viipuri = next(site for site, name in FINNISH_SOURCES.items() if name == "Viipuri")
        links = HELSINKI_SOURCE_CROSSINGS.keys() | VIIPURI_SOURCE_CROSSINGS.keys()
        view = SimpleNamespace(
            hexes={key: {"owner_side": "axis"} for a, b, _ in links for key in (a, b)},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments={i: {"source_key": a, "target_key": b, "type": kind}
                                for i, (a, b, kind) in enumerate(links)},
        )
        view.hexes[viipuri]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Finland", viipuri, "axis")[0], "ineligible")
        view.hexes[viipuri]["owner_side"] = "axis"
        self.assertEqual(national_supply_status(view, "Finland", viipuri, "axis")[0], "eligible")
        view.hexes[("Map 5", "FB-PG", 42, 68)]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Finland", viipuri, "axis")[0], "unknown")

    def test_haparanda_corridor_preserves_saved_gauge_keys_and_exceeds_loc_range(self):
        stockholm = next(key for key, city in SWEDISH_SOURCES.items() if city == "Stockholm")
        edges = set(SWEDISH_NORTHERN_CROSSINGS) | {TORNIO_CROSSING}
        for a, b, kind in SWEDISH_SAVED_GAUGE_CONFLICTS:
            edges.remove(rail_segment(a, b, "Low Capacity Railway"))
            edges.add((a, b, kind))
        view = SimpleNamespace(
            map_definitions={}, turn_state=default_turn_state(),
            action_history={"entries": [], "cursor": 0},
            transport_segments={i: {"source_key": a, "target_key": b, "type": kind}
                                for i, (a, b, kind) in enumerate(edges)},
        )
        rail = RailNetwork(view)

        def links(key):
            for end, kind in rail.links.get(key, ()):
                use = reviewed_supply_rail_use(rail, key, end, kind)
                transfer = (key, end) == (HAPARANDA, TORNIO)
                if use and not use.supply and use.gauge == ("broad" if transfer else "standard"):
                    yield end, use.stage, False

        endpoints, _ = continental_loc(stockholm, links)
        self.assertNotIn(TORNIO, endpoints)
        self.assertNotIn(HAPARANDA, endpoints)
        seen, frontier = {stockholm}, [stockholm]
        while frontier:
            for end, _, _ in links(frontier.pop()):
                if end not in seen:
                    seen.add(end)
                    frontier.append(end)
        self.assertIn(TORNIO, seen)
        self.assertEqual(STOCKHOLM_TORNIO_LOW_RAIL, 50)

        a, b, raw_kind = next(iter(SWEDISH_SAVED_GAUGE_CONFLICTS))
        self.assertEqual(reviewed_supply_rail_use(rail, a, b, raw_kind).gauge, "standard")
        rail.state.gauges[(a, b, raw_kind)] = {"gauge": "broad", "side": "axis", "window": (1, 0)}
        self.assertTrue(reviewed_supply_rail_use(rail, a, b, raw_kind).supply)
        rail.state.turn_starts["axis"] = (2, 0)
        self.assertEqual(reviewed_supply_rail_use(rail, a, b, raw_kind).gauge, "broad")

    def test_soviet_corridor_uses_two_distinct_home_cities(self):
        keys = [("Map 8", "FB-QF", col, row) for col, row in
                ((37, 87), (37, 88), (37, 89), (38, 90), (39, 89), (40, 89))]
        view = SimpleNamespace(
            map_definitions={key: {"starting_nation": "Soviet Union"} for key in keys},
            hexes={key: {"owner_side": "allied"} for key in keys},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments={
                index: {"source_key": start, "target_key": end, "type": "Broad Gauge High Cap RR"}
                for index, (start, end) in enumerate(zip(keys, keys[1:]))
            },
        )
        duplicate = ("Map 8", "FB-QF", 37, 86)
        view.map_definitions[duplicate] = {
            "starting_nation": "Soviet Union", "review_status": "Verified",
            "settlement": {"name": "Dniprodzerzhynsk", "type": "Major City"},
        }
        view.hexes[duplicate] = {"owner_side": "allied"}
        view.transport_segments["duplicate"] = {"source_key": duplicate, "target_key": keys[0],
                                                "type": "Broad Gauge High Cap RR"}
        # Keep the extra hex in the city roster without relying on a crossing
        # outside the individually checked opening corridor.
        view.movement_neighbors = lambda *args: ()
        self.assertEqual(national_supply_status(view, "USSR", keys[1], "allied")[0], "eligible")
        view.hexes[keys[-1]]["owner_side"] = "axis"
        self.assertEqual(national_supply_status(view, "Soviet Union", keys[1], "allied")[0], "manual")
        view.hexes[keys[-1]]["owner_side"] = "allied"
        view.map_definitions[keys[-1]]["starting_nation"] = "Romania"
        self.assertEqual(national_supply_status(view, "Soviet Union", keys[1], "allied")[0], "manual")
        self.assertEqual(national_supply_status(view, "Soviet Union", keys[-1], "allied")[0], "ineligible")

    def test_bulgarian_two_city_rule_and_german_border_city(self):
        transport = {
            index: {"source_key": start, "target_key": end, "type": kind}
            for index, (start, end, kind) in enumerate(AXIS_SOURCE_CROSSINGS)
        }
        view = SimpleNamespace(
            map_definitions={key: {"starting_nation": nation.title()}
                             for nation, cities in AXIS_SOURCE_CITIES.items() for key in cities},
            hexes={site: {"owner_side": "axis"} for start, end, _ in AXIS_SOURCE_CROSSINGS
                   for site in (start, end)},
            action_history={"entries": [], "cursor": 0}, turn_state=default_turn_state(),
            transport_segments=transport,
        )
        sofia, plovdiv = AXIS_SOURCE_CITIES["bulgaria"]
        self.assertEqual(national_supply_status(view, "Bulgaria", sofia, "axis")[0], "eligible")
        view.hexes[plovdiv]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Bulgaria", sofia, "axis")[0], "ineligible")
        gleiwitz, _, bytom = AXIS_SOURCE_CITIES["germany"]
        view.map_definitions[bytom]["starting_nation"] = "Poland"
        self.assertEqual(national_supply_status(view, "German", bytom, "axis")[0], "eligible")
        self.assertEqual(national_supply_status(view, "Germany", gleiwitz, "axis")[0], "eligible")
        self.assertEqual(national_supply_status(view, "Slovakia", bytom, "axis", general_supply=True)[0], "eligible")
        self.assertEqual(national_supply_status(view, "Slovakia", bytom, "axis")[0], "ineligible")
        self.assertEqual(national_supply_status(view, "Slovakia", sofia, "axis", general_supply=True)[0], "ineligible")
        self.assertEqual(national_supply_status(view, "Slovakia", bytom, "allied", general_supply=True)[0], "ineligible")
        view.hexes[bytom]["owner_side"] = "allied"
        self.assertEqual(national_supply_status(view, "Slovakia", bytom, "axis", general_supply=True)[0], "ineligible")
