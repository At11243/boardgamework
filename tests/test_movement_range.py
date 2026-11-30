from fractions import Fraction
import unittest

from rules.movement_range import reachable_routes


class MovementRangeTests(unittest.TestCase):
    def routes(self, edges, budget, **kwargs):
        def neighbors(source):
            return ((target, 0) for start, target in edges if start == source)
        return reachable_routes("start", budget, neighbors,
                                lambda start, target, side: edges[start, target], **kwargs)

    def test_least_cost_detour_fractional_budget_and_blocked_edges(self):
        routes = self.routes({
            ("start", "hill"): (3, False),
            ("hill", "goal"): (3, False),
            ("start", "road"): (Fraction(1, 2), False),
            ("road", "goal"): (Fraction(3, 2), False),
            ("goal", "too_far"): (Fraction(1, 2), False),
            ("start", "blocked"): None,
        }, 2)
        self.assertEqual(routes["goal"]["path"], ["start", "road", "goal"])
        self.assertEqual(routes["goal"]["cost"], 2)
        self.assertEqual([step["spent"] for step in routes["goal"]["steps"]], ["1/2", "3/2"])
        self.assertNotIn("too_far", routes)
        self.assertNotIn("blocked", routes)

    def test_first_hex_exception_does_not_extend_an_over_budget_route(self):
        edges = {("start", "hill"): (4, False), ("hill", "beyond"): (1, False)}
        routes = self.routes(edges, 1, allow_first_hex=True)
        self.assertIn("hill", routes)
        self.assertEqual(routes["hill"]["cost"], 1)
        self.assertEqual(routes["hill"]["terrain_cost"], 4)
        self.assertTrue(routes["hill"]["minimum_move"])
        self.assertEqual(routes["hill"]["steps"], [{"spent": "1", "terrain_cost": "4", "estimated": False}])
        self.assertNotIn("beyond", routes)
        self.assertNotIn("hill", self.routes(edges, 1))

    def test_estimates_propagate_and_confirmed_equal_cost_route_wins(self):
        routes = self.routes({
            ("start", "draft"): (1, True), ("draft", "goal"): (1, False),
            ("start", "verified"): (1, False), ("verified", "goal"): (1, False),
            ("draft", "estimate"): (1, False),
        }, 2)
        self.assertFalse(routes["goal"]["estimated"])
        self.assertEqual(routes["goal"]["path"], ["start", "verified", "goal"])
        self.assertTrue(routes["estimate"]["estimated"])
