"""Recheck native shore evidence and exact legacy river-absence edits."""

from hashlib import sha256
import json

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.review_training import edge_id
from audits.map_vision_pilot.target27078.native_transport_omissions import original_board


def check_coastal_absences(receipt):
    edits = {tuple(row["key"]): row for row in receipt["edits"]}
    claimed = {}
    for approval in receipt.get("approvals", ()):
        for observation in approval["observations"]:
            proof = observation.get("coastal_legacy_absence")
            if not proof:
                continue
            assert approval["surface"] == "Mixed land/water"
            assert observation["field"] == "waterway" and observation["value"] == "None"
            assert proof["original_import"] == "67acddb" and proof["pre_import"] == "8fc849c"
            physical = (
                (tuple(approval["key"]), observation["side"]),
                (tuple(observation["neighbor_key"]), observation["neighbor_side"]),
            )
            assert edge_id(*physical[0]) == edge_id(*physical[1])
            assert len(proof["native_endpoints"]) == 2
            for (key, side), native in zip(physical, proof["native_endpoints"]):
                assert key == tuple(native["key"]) and side == native["side"]
                assert native["ordinary_extent"] >= 37 and native["banks"]
                assert native["depth"] == 37 and native["endpoint_margin"] == 3
                strip = edge_sample(original_board(key[0]), key, side, depth=37, endpoint_margin=3)
                assert strip is not None
                assert sha256(strip.tobytes()).hexdigest() == native["source_strip_sha256"]
            for patch in proof["original_machine_fields"]:
                key, side = tuple(patch["key"]), patch["side"]
                assert (key, side) in physical
                before, after = edits[key]["before"], edits[key]["after"]
                assert before["review_status"] == "Suggested" and not before.get("details_verification_source")
                previous = before["hexsides"][str(side)]
                assert previous["waterway"] in ("Minor River", "Major River")
                assert previous == patch["before_hexside"]
                assert sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest() == patch["sha256"]
                expected = {**previous, "waterway": "None"}
                for border in approval.get("paired", ()):
                    border_ends = (
                        (tuple(approval["key"]), border["side"]),
                        (tuple(border["neighbor_key"]), border["neighbor_side"]),
                    )
                    if (key, side) in border_ends:
                        assert previous.get("border") in (None, "Unknown", "None", border["label"])
                        expected["border"] = border["label"]
                assert after["hexsides"][str(side)] == expected
                claimed[(key, str(side))] = previous
    if claimed:
        assert receipt["before"]["transport_verified"] == receipt["after"]["transport_verified"]
        assert not receipt.get("added_connections")
        for key, edit in edits.items():
            for side, before in edit["before"].get("hexsides", {}).items():
                after = edit["after"].get("hexsides", {}).get(side, {})
                if (before.get("waterway") in ("Major River", "Minor River")
                        and after.get("waterway") == "None"):
                    assert claimed.get((key, side)) == before or any(
                        edge.get("chart_observation") == "Weather zone only"
                        and (key, int(side)) in (
                            (tuple(approval["key"]), edge["side"]),
                            (tuple(edge["neighbor_key"]), edge["neighbor_side"]),
                        )
                        for approval in receipt.get("approvals", ())
                        for edge in approval["observations"]
                    )
