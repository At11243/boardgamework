"""Recheck the exact original strips behind recovered transport omissions."""

from functools import cache
from hashlib import sha256
from pathlib import Path

from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.rail_subtypes import extended_rail_ties, palette_gauge, parallel_rail_score
from audit_tools.review_training import edge_id
from maps.campaign_grid_definitions import barbarossa_grids


RAIL_CLASSES = {
    "Low Capacity Railway": (0, False),
    "High Capacity Railway": (0, True),
    "Broad Gauge Low Cap RR": (1, False),
    "Broad Gauge High Cap RR": (1, True),
}


@cache
def original_board(name):
    QImageReader.setAllocationLimit(2048)
    path = Path("assets/maps") / barbarossa_grids[name]["filename"]
    source = QImage(str(path))
    assert not source.isNull(), path
    return source


def edge_identity(endpoints):
    return frozenset(endpoints)


def link_edge(row):
    return edge_identity(
        (tuple(row[f"{end}_key"]), row[f"{end}_side"]) for end in ("source", "target")
    )


def check_strip(cell, side, proof, kind, curved):
    source = original_board(cell[0])
    if kind in ("Tarmac Road", "Gravel Road"):
        strip = edge_sample(source, cell, side, depth=74, endpoint_margin=1)
        assert strip is not None and proof["ticks"] == 0
        if kind == "Tarmac Road":
            assert proof["support"] >= .84 and 0 <= proof["paired"] <= .17
        else:
            assert proof["support"] >= .76 and .38 <= proof["paired"] <= 1
    elif curved:
        assert kind == "Track"
        strip = edge_sample(source, cell, side, depth=49, endpoint_margin=0)
        assert strip is not None
        first, opposite = proof["first"], proof["opposite"]
        assert abs(first["x"] - opposite["x"]) <= 2
        assert abs(first["slope"] + opposite["slope"]) <= 1.2
        assert first["score"] + opposite["score"] >= 54
        assert all(len(half["dash_lengths"]) >= 3 for half in (first, opposite))
    elif kind == "Track":
        strip = edge_sample(source, cell, side, depth=36, endpoint_margin=0)
        assert strip is not None
        assert len(proof["dash_lengths"]) == 2
        assert all(len(lengths) >= 3 for lengths in proof["dash_lengths"])
    else:
        gauge, high = RAIL_CLASSES[kind]
        strip = edge_sample(source, cell, side, depth=61, endpoint_margin=1)
        assert strip is not None
        middle = len(strip) // 2
        close = strip[middle - 24:middle + 25]
        assert palette_gauge(close) == gauge == proof["gauge"]
        width = parallel_rail_score(close, gauge)
        assert width == proof["parallel_ink"]
        assert width >= .65 if high else width <= .25
        assert extended_rail_ties(strip, gauge) == proof["tie_count"] >= 1
        assert proof["route_support"] >= .8
    assert sha256(strip.tobytes()).hexdigest() == proof["sha256"]


def check_native_transport_omissions(receipt, terrain):
    tracks = receipt.get("native_omitted_track_proof", ())
    rails = receipt.get("native_omitted_rail_proof", ())
    curved_tracks = receipt.get("native_curved_track_proof", ())
    confirmations = [(result, "Track", False) for result in tracks]
    confirmations.extend((result, None, False) for result in rails)
    confirmations.extend((result, "Track", True) for result in curved_tracks)
    if not confirmations:
        return

    records = {tuple(row["key"]): row["properties"] for row in terrain["hexes"]}
    targets = {tuple(row["key"]) for row in receipt["edits"]}
    approved = {}
    for confirmation, track_type, curved in confirmations:
        key = tuple(confirmation["key"])
        assert key in targets
        assert records.get(key, {}).get("transport_review_status") != "Verified"
        for result in confirmation["sides"]:
            other = tuple(result["opposite_key"])
            previous = records[other]
            assert other not in targets
            assert previous.get("transport_review_status") == "Verified"
            assert not previous.get("transport_review_deferred_reason")
            assert previous.get("transport_verification_source") == result["prior_transport_verification_source"] is None
            assert key[0] == other[0]
            local_endpoint = key, result["side"]
            remote_endpoint = other, result["opposite_side"]
            kind = track_type or result["native_approach"]["kind"]
            if curved:
                local_x = result["native_approach"]["first"]["x"]
                opposite_x = result["native_opposite_approach"]["opposite"]["x"]
                assert abs(local_x + opposite_x - 74) <= 5
            for (cell, side), proof in (
                (local_endpoint, result["native_approach"]),
                (remote_endpoint, result["native_opposite_approach"]),
            ):
                if kind != "Track":
                    assert kind == proof["kind"]
                check_strip(cell, side, proof, kind, curved)
            physical_edge = edge_identity((local_endpoint, remote_endpoint))
            assert approved.setdefault(physical_edge, kind) == kind

    explained = set()
    for row in receipt["added_connections"]:
        endpoints = tuple(
            (tuple(row[f"{end}_key"]), row[f"{end}_side"]) for end in ("source", "target")
        )
        if any(records.get(key, {}).get("transport_review_status") == "Verified" for key, _ in endpoints):
            physical_edge = edge_identity(endpoints)
            assert approved.get(physical_edge) == row["type"], row
            explained.add(physical_edge)
    assert explained == approved.keys()


def check_preserved_route_crossings(receipt, terrain, network):
    confirmations = (
        *receipt.get("native_preserved_or_omitted_crossings", ()),
        *receipt.get("native_preserved_or_omitted_road_crossings", ()),
    )
    if not confirmations:
        return

    records = {tuple(row["key"]): row["properties"] for row in terrain["hexes"]}
    targets = {tuple(row["key"]) for row in receipt["edits"]}
    added = {link_edge(row): row["type"] for row in receipt["added_connections"]}
    confirmed_omissions = set()
    for confirmation in confirmations:
        key = tuple(confirmation["key"])
        assert key in targets
        assert records.get(key, {}).get("transport_review_status") != "Verified"
        for side, result in confirmation["sides"].items():
            direction = int(side)
            other, reverse = result["other"]
            other = tuple(other)
            assert edge_id(key, direction) == edge_id(other, reverse)
            physical_edge = edge_identity(((key, direction), (other, reverse)))
            kind = result["kind"]
            style, local_source, remote_source = result["proof"]
            assert style in ("track", "curved", "rail", "road")
            assert (style == "rail") == (kind in RAIL_CLASSES)
            assert (style == "road") == (kind in ("Tarmac Road", "Gravel Road"))
            if style == "curved":
                assert abs(local_source["first"]["x"] + remote_source["opposite"]["x"] - 74) <= 5
            if style == "track":
                assert abs(local_source["intercept"] + remote_source["intercept"] - 74) <= 5
            if style == "road":
                assert abs(local_source["offset"] + remote_source["offset"] - 72) <= 8
            check_strip(key, direction, local_source, kind, style == "curved")
            check_strip(other, reverse, remote_source, kind, style == "curved")
            saved = [row for row in network["connections"] if link_edge(row) & physical_edge]
            if result["reason"] in (
                "Saved crossing conflicts with the visually empty side.",
                "Saved transport subtype or endpoint conflicts with artwork.",
            ):
                assert saved == [result["saved"]] and kind == saved[0]["type"]
                assert link_edge(saved[0]) == physical_edge
                assert physical_edge not in added
            else:
                assert result["reason"] == "A verified transport record lacks the observed crossing."
                assert not saved and result["saved"] is None
                previous = records[other]
                assert other not in targets and previous.get("transport_review_status") == "Verified"
                assert previous.get("transport_verification_source") is None
                assert not previous.get("transport_review_deferred_reason")
                assert added.get(physical_edge) == kind
                confirmed_omissions.add(physical_edge)
    for physical_edge in added:
        if any(records.get(key, {}).get("transport_review_status") == "Verified" for key, _ in physical_edge):
            assert physical_edge in confirmed_omissions
