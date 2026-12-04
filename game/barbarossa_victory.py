"""Reviewed VP awards and objective control for the standalone campaign."""

from fractions import Fraction

from game.action_history import append_event, ownership_changes
from game.soviet_recovery import MOSCOW_HEXES
from game.victory_awards import automatic_awards
from maps.mapping_fields import details_component_verified, terrain_component_verified
from rules.barbarossa_victory import (AGREED_WINNERS, REVIEWED_CAPTURE_BONUSES, VICTORY_EVENT, VICTORY_LAST, VP_BONUSES,
                                     victory_award, victory_date, victory_level)
from rules.national_surrender import NATIONAL_SURRENDER
from rules.foundations import to_fraction
from rules.national_operations import LENINGRAD_CORE
from rules.soviet_campaign import SOVIET_CAMPAIGN_REVIEW
from rules.soviet_fuel import BAKU
from rules.soviet_politics import ROSTOV_CORE, STALINGRAD_CORE


# Reviewed city cores and audited At Start OB sites. Complete unknown city footprints in the objective review.
OBJECTIVES = {
    "Moscow": MOSCOW_HEXES, "Leningrad": tuple(sorted(LENINGRAD_CORE)), "Rostov": ROSTOV_CORE,
    "Baku": (BAKU,), "Murmansk": (("Map 2", "FB-PH", 74, 78),), "Stalingrad": STALINGRAD_CORE,
}
NAMED_BONUSES = {
    "Sevastopol": ((("Map 11", "FB-QE", 3, 83),), 20),
    "Riga": ((("Map 5", "FB-PG", 62, 57),), 5),
    "Vyazma": ((("Map 8", "FB-QG", 0, 85),), 20),
    "Kharkov": ((("Map 8", "FB-QF", 30, 92), ("Map 8", "FB-QF", 30, 93)), 20),
}


def active_entries(view):
    history = view.action_history
    return history["entries"][:history["cursor"]]


def objective_rows(view):
    objectives = {name.casefold(): (name, tuple(view.canonical_hex_key(site) for site in sites), "named")
                  for name, sites in OBJECTIVES.items()}
    for entry in active_entries(view):
        row = entry["payload"] if entry["kind"] == VICTORY_EVENT else {}
        if row.get("operation") == "objective" and row["class"] != "capture":
            name = row["name"]
            objectives[name.casefold()] = (name, tuple(map(tuple, row["sites"])), row["class"])
        elif row.get("operation") == "objective_roster":
            for objective in row["objectives"]:
                name = objective["name"]
                objectives[name.casefold()] = (name, tuple(map(tuple, objective["sites"])), "city_port")
    return objectives


def verified_city_port_objectives(view):
    """Build a reviewable C16 roster from artwork-backed sites already in play."""
    registered = objective_rows(view)
    used = {site for _, sites, _ in registered.values() for site in sites}
    candidates = {}
    for site, props in view.map_definitions.items():
        if site in used or not terrain_component_verified(props):
            continue
        settlement = props.get("settlement") or {}
        port = props.get("port") or {}
        labels = set()
        if details_component_verified(props) and settlement.get("type") == "Major City" and settlement.get("name"):
            labels.add(settlement["name"].strip())
        if (props.get("port_component_verification_source") and port.get("type") in ("General Port", "Large Port", "Great Port")
                and port.get("name")):
            labels.add(port["name"].strip())
        if labels and not (set(label.casefold() for label in labels) & registered.keys()):
            candidates[site] = labels
    result = []
    canonical_cache = {}
    while candidates:
        start = min(candidates)
        names = candidates.pop(start)
        sites, frontier = {start}, [(start, {name.casefold() for name in names})]
        while frontier:
            current, current_names = frontier.pop()
            for neighbor, _ in view.movement_neighbors(current, canonical_cache):
                labels = candidates.get(neighbor, set())
                folded = {name.casefold() for name in labels}
                if folded & current_names:
                    names.update(candidates.pop(neighbor))
                    sites.add(neighbor)
                    frontier.append((neighbor, folded))
        if any(view.hexes.get(site, {}).get("owner_side") for site in sites):
            name = " / ".join(sorted(names))
            if name.casefold() in registered or any(other["name"].casefold() == name.casefold() for other in result):
                name += f" ({view.mapped_hex_reference(start)})"
            result.append({"name": name, "sites": [list(site) for site in sorted(sites)]})
    return result


def capture_bonus_rows(view, entries, campaign, owner_at_end):
    objectives = {name: (sites, rate, None) for name, (sites, rate) in NAMED_BONUSES.items()}
    for entry in entries:
        row = entry["payload"] if entry["kind"] == VICTORY_EVENT else {}
        if row.get("operation") == "objective" and row["class"] == "capture":
            category = row["name"].casefold()
            objectives[REVIEWED_CAPTURE_BONUSES[category]] = row["sites"], VP_BONUSES[category][1], category
    for name, (sites, rate, category) in objectives.items():
        footprint = [view.canonical_hex_key(site) for site in sites]
        state = {site: owner_at_end(site) for site in footprint}
        for entry in reversed(campaign):
            changes = [change for change in ownership_changes(entry) if tuple(change["key"]) in state]
            if not changes:
                continue
            owners = set(state.values())
            for change in changes:
                state[tuple(change["key"])] = change["before"]
            if len(owners) == 1:
                side = owners.pop()
                opponent = {"axis": "allied", "allied": "axis"}.get(side)
                if opponent and any(change["before"] == opponent and change["after"] == side for change in changes):
                    yield entry["action_id"], category, name, side, rate


def date_for(view):
    return [view.turn_state[key] for key in ("year", "month", "half")]


def current_score(view):
    entries = active_entries(view)
    final = next((entry["payload"] for entry in reversed(entries)
                  if entry["kind"] == VICTORY_EVENT and entry["payload"]["operation"] == "final"), None)
    if final:
        totals = {side: to_fraction(final[side]) for side in ("axis", "allied")}
        return {"totals": totals, "result": final["result"], "margin": totals["axis"] - totals["allied"],
                "lines": [(label, side, to_fraction(points)) for label, side, points in final.get("lines", ())],
                "unresolved": list(final.get("unresolved", ())), "final": final}
    year = view.turn_state["year"]
    end = next((index for index, entry in enumerate(entries) if entry["kind"] == "turn_advance"
                and victory_date([entry["payload"]["after_turn"][key] for key in ("year", "month", "half")]) > VICTORY_LAST),
               len(entries) - 1)
    campaign = entries[:end + 1]
    later_ownership = {}
    for entry in reversed(entries[end + 1:]):
        for change in ownership_changes(entry):
            later_ownership[tuple(change["key"])] = change["before"]

    def owner_at_end(site):
        return later_ownership.get(site, view.hexes.get(site, {}).get("owner_side"))

    totals = {"axis": Fraction(0), "allied": Fraction(0)}
    open_items, score_lines = [], []
    by_site = {}
    for entry in campaign:
        for change in ownership_changes(entry):
            by_site.setdefault(tuple(change["key"]), []).append((entry["action_id"], change["before"], change["after"]))
    for name, sites, kind in objective_rows(view).values():
        owners = {owner_at_end(site) for site in sites}
        if None in owners:
            open_items.append(name)
            score_lines.append((name, "Unreviewed control", 0))
            continue
        if len(owners) != 1 or not owners.issubset(set(totals)):
            score_lines.append((name, "Split or neutral control", 0))
            continue
        side = owners.pop()
        worth = 0
        if side == "axis":
            worth = 60 if kind == "named" and (name.casefold() != "stalingrad" or year >= 1942) else 30 if kind != "named" else 0
        elif any(any(old == "axis" and new == "allied" for _, old, new in by_site.get(site, ())) for site in sites):
            worth = 35
        totals[side] += worth
        score_lines.append((name, side.title(), worth))
    credits = set()
    for source, category, name, side, points in capture_bonus_rows(view, entries, campaign, owner_at_end):
        credits.add((source, category, side))
        totals[side] += points
        score_lines.append((f"Capture bonus · {name} · source:{source}", side.title(), points))
    for source, category, side, points, label in automatic_awards(view, campaign):
        credits.add((source, category, side))
        totals[side] += points
        score_lines.append((f"{label} · {category.replace('_', ' ')} · source:{source}", side.title(), points))
    government_moves = set()
    for event in campaign:
        row = event.get("payload")
        if event["kind"] == SOVIET_CAMPAIGN_REVIEW and row["operation"] == "relocate":
            government_moves.add((tuple(row["window"][:2]), tuple(row["site"]), tuple(row["destination"])))
        elif (event["kind"] == NATIONAL_SURRENDER and row["operation"] == "evade"
              and row.get("nation_name", "").casefold() == "soviet union"):
            government_moves.add((tuple(row["window"][:2]), tuple(row["origin"]), tuple(row["destination"])))
    if government_moves:
        points = 100 * len(government_moves)
        totals["axis"] += points
        score_lines.append(("Recorded Soviet government relocation", "Axis", points))
    for entry in entries:
        if entry["kind"] == VICTORY_EVENT and entry["payload"]["operation"] == "award":
            row = entry["payload"]
            if (row["reference"].casefold().removeprefix("source:"), row["category"], row["side"]) in credits:
                continue
            points = victory_award(row["category"], row["side"], row["date"], row["quantity"])
            totals[row["side"]] += points
            score_lines.append((row["reference"], row["side"].title(), points))
    result, margin = victory_level(totals["axis"], totals["allied"])
    return {"totals": totals, "result": result, "margin": margin, "lines": score_lines, "unresolved": sorted(open_items)}


def record_victory(view, operation, *, ruling, confirmed, name="", sites=(), kind="", category="", side="", quantity=None,
                   reference="", award_date=None, agreed_winner=None, terms="", axis_accept=False, allied_accept=False):
    if not view.board_records or view.history_blocked() or not confirmed or not ruling.strip():
        raise ValueError("Confirm the standalone campaign scoring evidence.")
    entries = active_entries(view)
    if any(entry["kind"] == VICTORY_EVENT and entry["payload"]["operation"] == "final" for entry in entries):
        raise ValueError("Undo the recorded final score before revising the victory ledger.")
    date = date_for(view)
    row = {"operation": operation, "window": view.movement_window(), "date": date, "ruling": ruling.strip()}
    if operation == "objective":
        name = name.strip()
        prior = objective_rows(view)
        sites = tuple(view.canonical_hex_key(site) for site in sites)
        if kind == "named" and name.casefold() not in {key.casefold() for key in OBJECTIVES}:
            raise ValueError("Use the printed name of an existing named city.")
        if kind == "named" and not set(prior[name.casefold()][1]).issubset(sites):
            raise ValueError("Retain the reviewed named city core when adding objective hexes.")
        if kind != "named" and name.casefold() in {key.casefold() for key in OBJECTIVES}:
            raise ValueError("The named city needs the named objective class.")
        conflicting = {site for label, (_, other, _) in prior.items() if label != name.casefold() for site in other}
        if not sites or any(site not in view.map_definitions for site in sites):
            raise ValueError("Choose the reviewed mapped hexes for this objective.")
        if kind != "capture" and any(site in conflicting for site in sites):
            raise ValueError("Choose hexes that do not belong to another scored city or port.")
        row.update(name=name, sites=[list(site) for site in sites], **{"class": kind})
        title = f"Reviewed scoring objective · {name}"
    elif operation == "objective_roster":
        row["objectives"] = verified_city_port_objectives(view)
        if not row["objectives"]:
            raise ValueError("There are no new verified major cities or qualifying ports with recorded ownership.")
        title = f"Reviewed scoring objectives · {len(row['objectives'])} cities or ports"
    elif operation == "award":
        reference = reference.strip()
        if award_date:
            if victory_date(award_date) > victory_date(date):
                raise ValueError("Record the award on its current or earlier Game Turn.")
            date = list(award_date)
            row["date"] = date
        points = victory_award(category, side, date, quantity)
        if any((source, auto_category, auto_side) == (reference.casefold().removeprefix("source:"), category, side)
               for source, auto_category, auto_side, _, _ in automatic_awards(view, entries)):
            raise ValueError("This source already scores automatically for that side and category.")
        if category == "government_move":
            raise ValueError("The government relocation award comes from its recorded campaign action.")
        row.update(category=category, side=side, quantity=str(to_fraction(quantity)), reference=reference, points=str(points))
        title = f"Barbarossa VP · {reference} · {points}"
    elif operation == "final":
        if agreed_winner is None and victory_date(date) <= VICTORY_LAST:
            raise ValueError("Finalize the score after completing June II 1943.")
        score = current_score(view)
        if agreed_winner is None and score["unresolved"]:
            raise ValueError("Review unresolved objective ownership before finalizing.")
        result = score["result"]
        if agreed_winner is not None:
            if agreed_winner not in AGREED_WINNERS or not terms.strip() or axis_accept is not True or allied_accept is not True:
                raise ValueError("Record the agreed victory terms and both players' acceptance.")
            result = AGREED_WINNERS[agreed_winner]
            row.update(method="agreed", agreed_winner=agreed_winner, terms=terms.strip(),
                       axis_accept=True, allied_accept=True)
        row.update(axis=str(score["totals"]["axis"]), allied=str(score["totals"]["allied"]), result=result,
                   lines=[[label, credit, str(points)] for label, credit, points in score["lines"]],
                   unresolved=score["unresolved"])
        title = f"Barbarossa final result · {result}"
    else:
        raise ValueError("Unknown Barbarossa victory operation.")
    append_event(view.action_history, VICTORY_EVENT, row, title)
    view.history_changed.emit()
    return row
