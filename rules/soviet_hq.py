"""Soviet Offensive Supply HQ limits, R16a 17.C.10.l.iv.1 (printed p162)."""


def hq_supply_scope(turn):
    month = turn["year"], turn["month"]
    if month < (1942, 11):
        return "same_hex"
    if month <= (1943, 3):
        return "one_adjacent_hex"
    return None


def hq_supply_record(record, canonical_key=tuple, hexes=None):
    if (not isinstance(record, dict) or not isinstance(record.get("hq_id"), str) or not record["hq_id"]
            or type(record.get("adjacent")) is not bool):
        raise ValueError("Invalid Soviet Offensive Supply headquarters assignment.")
    site = record.get("site")
    if (not isinstance(site, (tuple, list)) or len(site) != 4 or not all(isinstance(value, str) for value in site[:2])
            or not all(type(value) is int for value in site[2:])):
        raise ValueError("Invalid Soviet Offensive Supply recipient hex.")
    site = canonical_key(site)
    if hexes is not None and site not in hexes:
        raise ValueError("The recorded Soviet Offensive Supply recipient hex is missing.")
    return {**record, "site": list(site)}


def hq_supply_lanes(entries, player_turn=None):
    """Track the one adjacent recipient hex each HQ has supported that Player Turn."""
    lanes = {}
    for entry in entries:
        kind = entry["kind"]
        if kind == "ground_supply":
            changes = (entry,)
        elif kind == "supply_logistics":
            changes = entry["payload"]["counter_changes"]
        else:
            continue
        for change in changes:
            after = (change.get("after") or {}).get("ground_supply") or {}
            window = after.get("player_turn")
            if after.get("status") != "Offensive" or player_turn is not None and window != player_turn:
                continue
            record = after.get("soviet_hq")
            if record is None:
                continue
            record = hq_supply_record(record)
            if not record["adjacent"]:
                continue
            key = tuple(window), record["hq_id"]
            recipient = tuple(record["site"])
            if lanes.setdefault(key, recipient) != recipient:
                raise ValueError("A Soviet HQ may give adjacent Offensive Supply to only one hex in the same Player Turn.")
    return lanes
