"""Published arrivals and readiness orders in the Grand Campaign."""
from dataclasses import dataclass

from PySide6.QtWidgets import QInputDialog, QMessageBox

from counters.counter_faces import face_pixmap
from game.action_history import append_event, arrival_counter
from game.air_transfer import AirMission
from game.arrival_supply import ARRIVAL_WINDOWS
from game.arrival_supply_dialog import review_arrival
from game.naval_task_groups import NavalTaskGroups
from game.sea_ice import reviewed_surface
from rules.foundations import to_fraction
from rules.grand_campaign_arrivals import (
    ARCHANGELSK, LENINGRAD_PORT, LENIN_BATTALION, LENIN_DESTINATION, LENIN_LINK, LENIN_REFERENCE, LENIN_SITE,
    OB_NAVAL_READINESS, POLYARNY_LABEL, READINESS_ORDERS, SOVIET_JUNE_II, STRASHNY_COMMISSION, STRASHNY_LABEL,
    STRASHNY_TYPE, URITSKIY_ORDER, ReadinessOrder,
    complete_opening_naval_readiness, uritskiy_transfer_status,
)
from rules.turn_sequence import phasing_side, turn_label, unit_stacking_points


@dataclass(frozen=True)
class GrandCampaignArrival:
    name: str
    type_id: str
    site: tuple
    destination: str
    linked_withdrawal: str | None = None

    @property
    def label(self):
        if self.linked_withdrawal:
            return f"Withdraw DD Lenin and receive {self.name} · {self.destination}"
        return f"{self.name} · {self.destination}"

    def schedule(self):
        return {"mode": "scheduled", "due": list(DUE),
                "reference": LENIN_REFERENCE if self.linked_withdrawal else
                f"Soviet OB v1.7, printed p. 24 / PDF p. 25 · {self.label}"}


DUE = SOVIET_JUNE_II
ARRIVALS = (
    GrandCampaignArrival("20A Rifle Corps HQ", "vassal:133:240245", ("Map 8", "FB-QF", 12, 91), "Orel QF:0939"),
    GrandCampaignArrival("28A Rifle Corps HQ", "vassal:133:240252", ARCHANGELSK, "Archangel QH:1301"),
    GrandCampaignArrival("22A Rifle Corps HQ", "vassal:133:240247", ("Map 6", "FB-SG", 46, 51), "Sverdlovsk SG:0825"),
    GrandCampaignArrival("24A Rifle Corps HQ", "vassal:133:240249", ("Map 6", "FB-SG", 56, 72), "Novolshimskoye SG:2915"),
    GrandCampaignArrival("Static Battalion Lenin", LENIN_BATTALION, LENIN_SITE, LENIN_DESTINATION, LENIN_LINK),
)


def grand_campaign_play(view):
    return (
        bool(view.board_records) and not view.history_blocked()
        and not view.campaign_metadata.get("scenario_title")
        and view.campaign_metadata.get("opening_setup", {}).get("stage") == "complete"
    )


def soviet_initial_phase(view):
    return (grand_campaign_play(view) and phasing_side(view.turn_state) == "allied"
            and view.movement_window()[2] in ARRIVAL_WINDOWS)


def current_date(view):
    turn = view.turn_state
    return turn["year"], turn["month"], turn["half"]


def available(view):
    return soviet_initial_phase(view) and current_date(view) == DUE


def pending_arrivals(view):
    if not available(view):
        return ()
    history = view.action_history
    used = {unit["type_id"] for unit in view.units.values()}
    for entry in history["entries"][:history["cursor"]]:
        if entry["kind"] == "reinforcement_arrival":
            row = entry["payload"]
            arrived = arrival_counter(row, row["counter_changes"][0])
            if arrived:
                used.add(arrived["type_id"])
    return tuple(arrival for arrival in ARRIVALS if arrival.type_id not in used)


def pending_readiness(view):
    if not soviet_initial_phase(view):
        return ()
    history = view.action_history
    recorded = {entry["payload"]["opening_id"] for entry in history["entries"][:history["cursor"]]
                if entry["kind"] == OB_NAVAL_READINESS}
    return tuple(order for order in READINESS_ORDERS
                 if order.due == current_date(view) and order.opening_id not in recorded)


def pending_strashny(view):
    if not available(view) or any(unit["type_id"] == STRASHNY_TYPE for unit in view.units.values()):
        return False
    history = view.action_history
    return not any(
        entry["kind"] == "reinforcement_arrival"
        and arrival_counter(entry["payload"], entry["payload"]["counter_changes"][0])["type_id"] == STRASHNY_TYPE
        for entry in history["entries"][:history["cursor"]]
    )


def commission_strashny(view, parent):
    if not pending_strashny(view):
        raise ValueError("DD Strashny is due once during the Soviet June II Initial Phase.")
    if not NavalTaskGroups(view).verified_port(LENINGRAD_PORT, "allied"):
        raise ValueError("Commission DD Strashny at the verified friendly Leningrad port.")
    definition = view.load_unit_definitions_lookup().get(STRASHNY_TYPE, {})
    front = definition.get("front_image")
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Naval unit"
            or view.campaign_unit_side(definition) != "allied"
            or (definition.get("naval", {}).get("front", {}).get("ship_type"),
                definition.get("naval", {}).get("front", {}).get("capacity_code")) != ("DD", "M")
            or not front or front == definition.get("back_image")):
        raise ValueError("Review the published Code M destroyer's front face.")
    area = view.campaign_hex_display_area(LENINGRAD_PORT)
    if area is None:
        raise ValueError("Cannot locate the published Leningrad arrival port.")
    review = review_arrival(view, LENINGRAD_PORT, "allied", "Naval unit", parent)
    if review is None:
        return None
    if not view.select_campaign_point(area.center()) or view.selected_hex_key != LENINGRAD_PORT:
        raise ValueError("Cannot select the published Leningrad arrival port.")
    return view.place_counter({"type_id": STRASHNY_TYPE, "image_path": front, "name": "DD Strashny"},
                              reinforcement={**review, "naval_commission": STRASHNY_COMMISSION})


def apply_readiness_order(view, order):
    if order not in pending_readiness(view):
        raise ValueError("Choose a pending readiness order during its scheduled Soviet Initial Phase.")
    ships = [ship for ship in view.units.values() if ship.get("opening_entry_id") == order.opening_id]
    if len(ships) != 1:
        raise ValueError("The order needs exactly one copy of the matching at-start destroyer.")
    before = ships[0]
    after = complete_opening_naval_readiness(before, order)
    definition = view.load_unit_definitions_lookup().get(order.type_id, {})
    if (definition.get("counter_category") != "Naval unit" or definition.get("review_status") != "Verified"
            or view.campaign_unit_side(definition, before) != "allied"):
        raise ValueError("The order requires a verified Soviet naval counter on the Allied side.")
    if not NavalTaskGroups(view).verified_port(order.site, "allied"):
        raise ValueError(f"{order.port_label} must be a verified, accessible Allied port for this order.")
    uid = before["unit_id"]
    change = {"unit_id": uid, "before": before, "after": after}
    pixmap = face_pixmap(after, view.counter_project_dir)
    append_event(view.action_history, OB_NAVAL_READINESS, {
        "window": view.movement_window(), "site": list(order.site), "side": "allied",
        "due": list(order.due), "opening_id": order.opening_id, "ruling": order.reference,
        "counter_changes": [change],
    }, order.label)
    view.apply_combat_counter_snapshots([change], "after", {uid: pixmap})
    view.stack_changed.emit()
    view.history_changed.emit()


URITSKIY_STATUS_LABEL = "Review DD Uritskiy’s transfer to Polyarny"


def show_uritskiy_transfer(parent, status):
    detail = {
        "pending": ("Refit complete at Archangelsk QH:1301. During Naval Movement, choose Hex Stack → Naval Task Groups, "
                    "form or join a group with Uritskiy and sail a reviewed route. Enter FB-PH:2724 for Polyarny."),
        "departed": f"Departure from Archangelsk recorded. Continue sailing to {POLYARNY_LABEL}.",
        "arrived": f"Arrival at {POLYARNY_LABEL} recorded during the scheduled Game Turn.",
        "arrived_late": f"Arrival at {POLYARNY_LABEL} recorded after the scheduled Game Turn.",
    }[status]
    QMessageBox.information(parent, "DD Uritskiy · June II 1941 transfer",
                            f"{detail}\n\nSoviet OB v1.7, printed p. 24 / PDF p. 25")


def place_arrival(view, arrival, parent=None):
    if arrival not in pending_arrivals(view):
        raise ValueError("Choose a pending Grand Campaign arrival during the Soviet June II 1941 Initial Phase.")
    site = arrival.site
    if (view.canonical_hex_key(site) != site or reviewed_surface(view, site) not in ("Land", "Mixed land/water")
            or not AirMission(view).friendly_owned(site, "allied")):
        raise ValueError(f"{arrival.destination} must be verified friendly land for this arrival.")
    definition = view.load_unit_definitions_lookup().get(arrival.type_id, {})
    front = definition.get("front_image")
    points = unit_stacking_points(definition, active_face="front")
    kind, size = ("Static", "Battalion") if arrival.linked_withdrawal else ("Corps HQ", "Corps")
    rating = definition.get("ground", {}).get("front", {})
    matches = ((rating.get("combat_strength"), rating.get("movement")) == ("(1)", "4")
               if arrival.linked_withdrawal else points["status"] == "allowed" and to_fraction(points["value"]) == 0)
    if (definition.get("review_status") != "Verified" or definition.get("counter_category") != "Ground unit"
            or definition.get("unit_type") != kind or definition.get("unit_size") != size
            or view.campaign_unit_side(definition) != "allied" or not matches
            or not isinstance(front, str) or not front.strip() or front == definition.get("back_image")
            or not (view.counter_project_dir / front).is_file()):
        raise ValueError(f"Review the printed front face and installed artwork of {arrival.name}.")
    if arrival.linked_withdrawal:
        view.lenin_withdrawal_snapshot()
    area = view.campaign_hex_display_area(site)
    if area is None:
        raise ValueError(f"Cannot locate {arrival.destination} on the current map.")
    review = review_arrival(view, site, "allied", "Ground unit", parent, published_ground=arrival.schedule())
    if review is None:
        return None
    if not view.select_campaign_point(area.center()) or view.selected_hex_key != site:
        raise ValueError(f"Cannot select the published destination {arrival.destination}.")
    if arrival.linked_withdrawal:
        review["linked_withdrawal"] = arrival.linked_withdrawal
    return view.place_counter({"type_id": arrival.type_id, "image_path": front, "name": arrival.name},
                              reinforcement=review)


def choose_grand_campaign_arrival(view, parent):
    if not grand_campaign_play(view):
        raise ValueError("Use the Grand Campaign arrivals and readiness orders during the Soviet Initial Phase, after opening setup.")
    history = view.action_history
    status = uritskiy_transfer_status(history["entries"][:history["cursor"]])
    choices = {order.label: order for order in (*pending_arrivals(view), *pending_readiness(view))}
    if pending_strashny(view):
        choices[STRASHNY_LABEL] = None
    if status:
        choices[URITSKIY_STATUS_LABEL] = None
    if not choices:
        if not soviet_initial_phase(view):
            raise ValueError("Use the Grand Campaign arrivals and readiness orders during the Soviet Initial Phase.")
        raise ValueError("There are no pending reviewed Soviet orders in this Initial Phase.")
    label, accepted = QInputDialog.getItem(parent, "Grand Campaign Arrivals", f"Soviet · {turn_label(view.turn_state)}",
                                           list(choices), editable=False)
    if accepted:
        order = choices[label]
        if label == URITSKIY_STATUS_LABEL:
            show_uritskiy_transfer(parent, status)
        elif label == STRASHNY_LABEL:
            commission_strashny(view, parent)
        elif isinstance(order, ReadinessOrder):
            apply_readiness_order(view, order)
            if order == URITSKIY_ORDER:
                show_uritskiy_transfer(parent, "pending")
        else:
            place_arrival(view, order, parent)
