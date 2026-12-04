"""Reviewed winter navigation under R16a 3.B.5.b.i–iii."""

NAVAL_ICE_REVIEW = "naval_ice_review"


def winter_route_zones(zones, underway, winter_zones):
    return [zone.strip().upper() for zone in zones[int(underway):] if zone.strip().upper() in winter_zones]


def air_strike_ice_modifiers(group, winter_zones, ice_conditions):
    if group["port"]:
        if ice_conditions.get(tuple(group["site"])) == "coastal":
            return {"attack": 2, "naval_aa": -1}
    elif group["zone"].upper() in winter_zones:
        return {"attack": 2, "naval_aa": -2}
    return None


def icebreaker_use(states, row):
    """Consume one ready marker until it has spent a complete segment in port."""
    evidence = row.get("naval_ice", {})
    if not (marker := evidence.get("icebreaker")):
        return
    group, window = row["before_group"], row["window"]
    current = states.get(marker)
    if (not current or not group["port"] or current["site"] != group["site"] or current["side"] != row["side"]
            or current.get("depleted") or not row.get("full_supply")):
        raise ValueError("An iced port departure needs its fully replenished icebreaker and ships.")
    states[marker] = {**current, "depleted": window}


def icebreaker_review(states, row):
    marker, operation = row["marker"], row["operation"]
    previous = states.get(marker)
    if operation == "station":
        if previous:
            raise ValueError("This icebreaker marker is already registered.")
    else:
        from rules.naval_task_groups import naval_segment

        if (not previous or not previous.get("depleted") or previous["site"] != row["site"] or previous["side"] != row["side"]
                or naval_segment(row["window"]) - naval_segment(previous["depleted"]) < 2):
            raise ValueError("Replenish the marker after a complete segment in its supplied port following use.")
    states[marker] = row
