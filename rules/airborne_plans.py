"""Airborne alternatives and reinforcement identities under R16a 10.N.3."""
from rules.engineering import FORMATION_EVENT


def active_plans(entries, side, game_turn):
    """Return alternatives for this side's mission turn, excluding used or cancelled plans."""
    active = {}
    for index, entry in enumerate(entries):
        kind, row = entry["kind"], entry.get("payload")
        if kind not in ("airborne_plan", "airborne_drop") or row["side"] != side:
            continue
        if kind == "airborne_plan":
            if row.get("operation") == "cancel":
                active.pop(row.get("plan_id") or row["unit_id"], None)
            elif row["window"][0] + 1 == game_turn:
                active[row.get("plan_id") or row["unit_id"]] = index, row
        elif row["window"][0] == game_turn:
            selected = row.get("plan_id")
            if selected and selected in active:
                group = formation_identity(active[selected][1])
                if group:
                    active = {key: value for key, value in active.items()
                              if formation_identity(value[1]) != group}
                else:
                    active.pop(selected)
            elif row.get("planned") and not selected:
                active.pop(row["counter_changes"][0]["unit_id"], None)
    return active


def formation_identity(plan):
    if not plan.get("components"):
        return None
    return plan.get("formation") or ("arrival", plan["arrival"]["reference"].casefold())


def active_breakdown(entries, parent):
    for entry in reversed(entries):
        if entry["kind"] == FORMATION_EVENT and (row := entry["payload"])["formation"] == parent:
            if row["operation"] == "split":
                return {item["after"]["type_id"]: item["unit_id"] for item in row["counter_changes"][1:]}
            break
    return {}


def arrived_counter(entries, plan, turn):
    arrival = plan.get("arrival")
    if arrival is None:
        return None
    for entry in entries:
        if entry["kind"] != "reinforcement_arrival":
            continue
        row = entry["payload"]
        if row.get("airborne_arrival", "").casefold() != arrival["reference"].casefold() or row["side"] != plan["side"]:
            continue
        incoming = row["arrival_supply"]["prepared"]
        if (row["window"][:2] == turn and incoming["type_id"] == arrival["type_id"]
                and incoming.get("active_face", "unassigned") == arrival["face"] and row["counter_changes"][0]["after"]):
            return incoming["unit_id"]
    return None


def assigned_drop_sites(entries, plan, turn):
    """Resolve reviewed future OB identities and active breakdown boxes to actual counters."""
    arrived = arrived_counter(entries, plan, turn) if plan.get("arrival") else None
    if plan.get("arrival") and not arrived:
        return {}
    if not plan.get("components"):
        return {arrived or plan["unit_id"]: tuple(plan["site"])}
    current = active_breakdown(entries, arrived or plan["formation"])
    if set(current) != {item["type_id"] for item in plan["components"]}:
        return {}
    if any(item.get("unit_id", current[item["type_id"]]) != current[item["type_id"]] for item in plan["components"]):
        return {}
    return {current[item["type_id"]]: tuple(item["site"]) for item in plan["components"]}


def reinforcement_options(entries, side, turn, type_id):
    """Return one arrival choice per reviewed Order of Appearance entry."""
    already = {entry["payload"].get("airborne_arrival", "").casefold() for entry in entries
               if entry["kind"] == "reinforcement_arrival" and entry["payload"]["side"] == side
               and entry["payload"]["window"][0] == turn}
    options = {}
    for _, plan in active_plans(entries, side, turn).values():
        arrival = plan.get("arrival")
        if arrival and arrival["type_id"] == type_id and arrival["reference"].casefold() not in already:
            options.setdefault(arrival["reference"].casefold(), arrival)
    return list(options.values())


def validate_airborne_batches(entries, cursor):
    """A saved cursor can only sit before or after a complete divisional operation."""
    index = 0
    while index < len(entries):
        entry = entries[index]
        batch = entry["payload"].get("batch") if entry["kind"] == "airborne_drop" else None
        if batch is None:
            index += 1
            continue
        size = batch["size"]
        end = index + size
        if end > len(entries) or index < cursor < end:
            raise ValueError("Campaign history must contain a complete coordinated drop.")
        rows = entries[index:end]
        row = entry["payload"]
        _, plan = active_plans(entries[:index], row["side"], row["window"][0]).get(batch["plan_id"], (None, {}))
        sites = assigned_drop_sites(entries[:index], plan, row["window"][:2]) if formation_identity(plan) else {}
        found, aircraft = {}, set()
        for offset, flight in enumerate(rows):
            if flight["kind"] != "airborne_drop":
                raise ValueError("The coordinated drops must form one consecutive operation.")
            leg = flight["payload"]
            if (leg.get("batch") != {**batch, "index": offset} or leg.get("plan_id") != batch["plan_id"]
                    or leg["window"] != row["window"] or leg["side"] != row["side"]):
                raise ValueError("All coordinated flights must use the same chosen option and Movement Phase.")
            cargo, *transports = leg["counter_changes"]
            used = {change["unit_id"] for change in transports}
            if cargo["unit_id"] in found or aircraft & used:
                raise ValueError("The coordinated drop repeats a component or aircraft.")
            aircraft.update(used)
            found[cargo["unit_id"]] = tuple(leg["site"])
        if not sites or found != sites or len(found) != size:
            raise ValueError("The coordinated operation must drop every planned component into its assigned hex.")
        index = end
