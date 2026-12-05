"""Exact captured transport capacity for R16a 17.B.4.a and 4.C.7.c–d."""

from rules.romanian_defection import romanian_roll


def defection_transport_allocation(port):
    capacities, units = port["capacities"], port["units"]
    if (not isinstance(capacities, dict) or set(capacities) != set(units)
            or any(type(value) is not int or value <= 0 or port["code"] == "LC" and value != 1
                   for value in capacities.values())):
        raise ValueError("Record the remaining whole transport points at this port.")
    remaining = sum(capacities.values()) * romanian_roll(port["roll"]) // 10
    allocation = {}
    for uid in units:
        seized = min(capacities[uid], remaining)
        allocation[uid] = seized
        remaining -= seized
    return allocation


def transport_prize(before, code, capacity, seized, prize_id):
    prize = {**before, "unit_id": prize_id, "naval_owner": "axis"}
    for key in ("naval_task_group", "naval_readiness", "naval_port_work", "naval_start_location"):
        prize.pop(key, None)
    if code == "NSP" and (losses := before.get("nsp_losses", 0) + capacity - seized):
        prize["nsp_losses"] = losses
    return prize
