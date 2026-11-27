import unittest

from rules.national_supply import source_eligibility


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
