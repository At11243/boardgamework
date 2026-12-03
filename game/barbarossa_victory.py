"""Reviewed VP awards and objective control for the standalone campaign."""

from fractions import Fraction

from game.action_history import append_event, ownership_changes
from game.soviet_recovery import MOSCOW_HEXES
from game.victory_awards import automatic_awards
from rules.barbarossa_victory import VICTORY_EVENT, VICTORY_LAST, victory_award, victory_date, victory_level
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
        if row.get("operation") == "objective":
            name = row["name"]
            objectives[name.casefold()] = (name, tuple(map(tuple, row["sites"])), row["class"])
    return objectives


def date_for(view):
    return [view.turn_state[key] for key in ("year", "month", "half")]


def current_score(view):
    entries = active_entries(view)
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
    for name, (sites, rate) in NAMED_BONUSES.items():
        canonical = tuple(view.canonical_hex_key(site) for site in sites)
        if any(site not in view.hexes for site in canonical):
            continue
        state = {site: owner_at_end(site) for site in canonical}
        captures = dict.fromkeys(totals, 0)
        # Replay this objective backwards to recognize full acquisition, including recaptures.
        for entry in reversed(campaign):
            changes = [change for change in ownership_changes(entry) if tuple(change["key"]) in state]
            if not changes:
                continue
            after = set(state.values())
            for change in changes:
                state[tuple(change["key"])] = change["before"]
            if len(after) == 1 and next(iter(after)) in totals:
                side = next(iter(after))
                opponent = "allied" if side == "axis" else "axis"
                if any(change["before"] == opponent and change["after"] == side for change in changes):
                    captures[side] += 1
        for side, count in captures.items():
            if count:
                points = count * rate
                totals[side] += points
                score_lines.append((f"Capture bonus · {name}", side.title(), points))
    credits = set()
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
                   reference="", award_date=None):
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
        if (not sites or any(site in conflicting or site not in view.map_definitions for site in sites)):
            raise ValueError("Choose mapped hexes that do not belong to another scored objective.")
        row.update(name=name, sites=[list(site) for site in sites], **{"class": kind})
        title = f"Reviewed scoring objective · {name}"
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
        if victory_date(date) <= VICTORY_LAST:
            raise ValueError("Finalize the score after completing June II 1943.")
        score = current_score(view)
        if score["unresolved"]:
            raise ValueError("Review unresolved objective ownership before finalizing.")
        row.update(axis=str(score["totals"]["axis"]), allied=str(score["totals"]["allied"]), result=score["result"])
        title = f"Barbarossa final score · {score['result']}"
    else:
        raise ValueError("Unknown Barbarossa victory operation.")
    append_event(view.action_history, VICTORY_EVENT, row, title)
    view.history_changed.emit()
    return row
