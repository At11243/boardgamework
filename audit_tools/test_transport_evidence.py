import unittest

from audit_tools.review_training import edge_id
from audit_tools.transport_evidence import index_evidence, lookup


class EvidenceTests(unittest.TestCase):
    def test_neighbor_and_hold_preserve_original_reference(self):
        key = ["Map 8", "FB-PF", 33, 61]
        side = 4
        neighbor, opposite = next(
            (k, s) for col in range(32, 35) for row in range(60, 63)
            if (col, row) != (33, 61) for k in [["Map 8", "FB-PF", col, row]]
            for s in range(6) if edge_id(k, s) == edge_id(key, side))
        observation = dict(key=key, side=side, role="evaluation", kind="transport",
                           label="Crossing", sources=["fixture"])
        status = dict(observation, i=0, reasons=[])
        for holds in ([], [dict(key=neighbor, side=opposite, reason="ambiguous ink")]):
            index = index_evidence([observation], [status], holds)
            sides = lookup(index, neighbor)
            found = sides[opposite]
            self.assertEqual(found["observed_from"], key)
            self.assertEqual("binary_label" in found, not holds)
            self.assertEqual(sum(s["state"] == "no observation" for s in sides), 5)
        with self.assertRaises(ValueError):
            index_evidence([observation], [dict(status, side=2)], [])


if __name__ == "__main__":
    unittest.main()
