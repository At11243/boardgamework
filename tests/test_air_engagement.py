import copy
import unittest

from rules.air_engagement import AirEngagement, replay_engagement
from rules.dice import DiceService


class AirEngagementTests(unittest.TestCase):
    def fight(self, mission, plan, profiles, digits, return_fire=False):
        faces = iter(digits)

        def roll(kind, purpose):
            count = 2 if kind == "percentile" else 1
            return DiceService().roll(kind, purpose=purpose, manual_faces=[next(faces) for _ in range(count)])

        fire = {"return_fire": return_fire}
        result = AirEngagement(mission, {"ordered": True, **plan}, profiles, roll, **fire).resolve()
        self.assertIsNone(next(faces, None))
        evidence = {"plan": {"ordered": True, **plan}, "profiles": profiles, "fire": fire, "result": result}
        self.assertEqual(replay_engagement(evidence, mission), result["outcomes"])
        return evidence

    @staticmethod
    def profile(kind, attack, defense, *, steps=2, code="", distance=1, reach=8, bombs=False, acev=0, reduced=None):
        return {"steps": steps, "distance": distance, "range": str(reach), "acev": acev, "bombs": bombs,
                "face": {"kind": kind, "attack": str(attack), "defense": str(defense), "code": code}, "reduced": reduced}

    def test_simultaneous_loss_and_secondary_return_prefer_shared_pair(self):
        profiles = {"bomber": self.profile("B", 3, 4), "escort": self.profile("F", 10, 6),
                    "first": self.profile("F", 11, 3), "second": self.profile("F", 0, 10),
                    "reserve": self.profile("F", 1, 7)}
        evidence = self.fight(["bomber"], {"escorts": ["escort"], "superiority": ["first", "second"],
                                          "destroyers": ["reserve"]}, profiles, [0, 1, 0, 1])
        outcomes = evidence["result"]["outcomes"]
        self.assertEqual(outcomes["escort"]["steps"], 0)
        self.assertEqual(outcomes["first"]["steps"], 0)
        self.assertEqual(outcomes["second"]["return"], "R")
        self.assertIsNone(outcomes["reserve"]["return"])
        tampered = copy.deepcopy(evidence)
        tampered["result"]["outcomes"]["second"]["return"] = None
        with self.assertRaisesRegex(ValueError, "combat orders and dice"):
            replay_engagement(tampered, ["bomber"])

    def test_random_pairing_and_2r_fallback_are_replayed(self):
        profiles = {uid: self.profile("B", 0, 1) for uid in ("first", "second", "third")}
        profiles["fighter"] = self.profile("F", 8, 6)
        evidence = self.fight(["first", "second", "third"], {"ordered": False, "destroyers": ["fighter"]}, profiles,
                              [0, 1, 0, 1, 0, 0, 2])
        result = evidence["result"]
        self.assertEqual(result["engagements"][0]["pairs"], [["fighter", "first"]])
        self.assertEqual(result["outcomes"]["third"]["return"], "R")
        self.assertEqual(result["outcomes"]["first"]["steps"], 0)

    def test_night_separates_night_fighters_and_prevents_bomber_doubling(self):
        mission = ["bomber", "cover"]
        profiles = {"bomber": self.profile("NB", 5, 4), "cover": self.profile("NHB", 3, 3),
                    "fighter": self.profile("NF", 7, 6)}
        plan = {"night": True, "destroyers": ["fighter"]}
        evidence = self.fight(mission, plan, profiles, [1, 1], return_fire=True)
        row = evidence["result"]["engagements"][0]
        self.assertEqual(row["cover"], {})
        self.assertEqual([shot["strength"] for shot in row["shots"]], [0, -3])
        profiles["fighter"]["face"]["kind"] = "F"
        with self.assertRaisesRegex(ValueError, "NF or NHF"):
            self.fight(mission, plan, profiles, [])

    def test_gci_ratio_jettison_and_cancellation(self):
        profiles = {"bomber": self.profile("B", 0, 4), "fighter": self.profile("F", 7, 5, steps=1),
                    "i1": self.profile("F", 4, 3), "i2": self.profile("F", 3, 8),
                    "i3": self.profile("F", 3, 8)}
        mission = ["bomber", "fighter"]
        plan = {"superiority": ["i1", "i2"], "destroyers": ["i3"], "gci": ["i1"], "jettison": ["fighter"],
                "cancelled": True}
        evidence = self.fight(mission, plan, profiles, [1, 1, 1, 1])
        result = evidence["result"]
        self.assertEqual(result["ratio"], 1)
        self.assertEqual(result["engagements"][0]["shots"][0]["strength"], 3)
        self.assertEqual(result["engagements"][0]["shots"][2]["strength"], 4)
        self.assertFalse(any(row["delivery"] for row in result["outcomes"].values()))


if __name__ == "__main__":
    unittest.main()
