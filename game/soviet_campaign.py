"""Player review entry points for Soviet political and economic effects."""

from game.action_history import append_event
from rules.foundations import to_fraction
from rules.soviet_campaign import SOVIET_CAMPAIGN_REVIEW, campaign_ledger


# Soviet OB v1.7, printed p19 / PDF p20 names these two Moscow city hexes.
MOSCOW_KREMLIN = "FB-QG:1003"
MOSCOW_CITY_REFS = (MOSCOW_KREMLIN, "FB-QG:0903")


def soviet_campaign_state(view):
    history = view.action_history
    return campaign_ledger(history["entries"][:history["cursor"]])


def settlement_name(view, site):
    props = view.map_definitions.get(site) or {}
    return ((props.get("settlement") or {}).get("name") or "").strip().casefold()


def is_moscow(view, site):
    if site is None:
        return False
    if view.mapped_hex_reference(site) in MOSCOW_CITY_REFS:
        return True
    props = view.map_definitions.get(site, {})
    return ("Verified" in (props.get("review_status"), props.get("details_review_status"))
            and settlement_name(view, site) in ("moscow", "moscow-kremlin", "moskva", "kuntsevo"))


def capital_affected_sites(view, ledger):
    if ledger.capital is None:
        return ()
    site = tuple(ledger.capital["site"])
    return view.hex_distances((site,), 5)


def factory_review(view, unit, date):
    ledger = soviet_campaign_state(view)
    site = unit["hex_key"]
    if ledger.capital and ledger.capital["operation"] == "relocate":
        if site == tuple(ledger.capital["site"]) or is_moscow(view, site):
            raise ValueError("Moscow lost its production when the Soviet capital was relocated (R16a 17.C.10.i.ii).")
    return {"site": list(site) if site is not None else None, "don_shortfall": ledger.don_shortfall(date)}


def record_campaign_review(view, operation, *, confirmed, ruling, destination=None, srp=None,
                           receipt="", external_sp=None, lend_lease_nsp=None, axis_held=None):
    if not view.board_records or view.history_blocked() or confirmed is not True or not ruling.strip():
        raise ValueError("Confirm the reviewed campaign conditions and record the supporting evidence.")
    window = view.movement_window()
    row = {"operation": operation, "window": window, "ruling": ruling.strip(),
           "date": [view.turn_state[key] for key in ("year", "month", "half")]}
    if operation in ("capture", "relocate"):
        if view.turn_state["at_game_turn_start"]:
            raise ValueError("Record the capital displacement during the Game Turn when it occurs.")
        site = view.selected_hex_key
        if not is_moscow(view, site):
            raise ValueError("Select the Moscow hex that held the Soviet capital marker (Kremlin: FB-QG:1003).")
        owner = view.hexes.get(site, {}).get("owner_side")
        if operation == "capture" and owner != "axis":
            raise ValueError("The capital hex must be Axis-owned to record its capture.")
        if operation == "relocate":
            if is_moscow(view, destination) or owner != "allied" or view.hexes.get(destination, {}).get("owner_side") != "allied":
                raise ValueError("Voluntary relocation requires a Soviet-held origin and a friendly destination.")
            row["destination"] = list(destination)
            description = f"Soviet capital relocated from {view.mapped_hex_reference(site)} to {view.mapped_hex_reference(destination)}"
        else:
            description = f"Soviet capital captured at {view.mapped_hex_reference(site)}"
        row["site"] = list(site)
    elif operation == "losses":
        row.update(loss_turn=window[0] - 1, srp=str(to_fraction(srp)))
        description = f"Soviet isolated or overextended losses · Game Turn {row['loss_turn']} · {row['srp']} SRP"
    elif operation == "don_control":
        row["axis_held"] = axis_held
        description = "Don Basin is enemy-owned" if axis_held else "Don Basin no longer qualifies as enemy-owned"
    else:
        row.update(receipt=receipt.strip(), external_sp=str(to_fraction(external_sp)), lend_lease_nsp=str(to_fraction(lend_lease_nsp)))
        description = f"Soviet external deliveries · {row['receipt']}"
    append_event(view.action_history, SOVIET_CAMPAIGN_REVIEW, row, description)
    view.history_changed.emit()
    view.stack_changed.emit()
    return row
