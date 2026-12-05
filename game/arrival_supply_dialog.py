"""Review the arrival hex and collect a required immediate collapse ruling."""

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit

from game.arrival_supply import ARRIVAL_STATES, DOVATOR_ARRIVAL_SUPPLY, dovator_arrival, local_arrival_supply
from game.supply_review import CollapseDialog
from rules.airborne_plans import reinforcement_options


def review_arrival(view, site, side, category, parent, *, ruling="", type_id=None, published_ground=None):
    if site is None:
        raise ValueError("Select the on-map arrival hex first.")
    dialog = QDialog(parent)
    dialog.setWindowTitle("Arrival Supply")
    form = QFormLayout(dialog)
    grade = QComboBox()
    grade.addItem("Review the supply trace to the arrival hex", None)
    dovator = category == "Ground unit" and dovator_arrival(view, type_id)
    for status in (("Offensive",) if dovator else ARRIVAL_STATES):
        grade.addItem(status, status)
    known = "Offensive" if dovator else local_arrival_supply(view, site, side, category)
    grade.setCurrentIndex(grade.findData(known))
    grade.setEnabled(known is None)
    evidence = QLineEdit(ruling or (DOVATOR_ARRIVAL_SUPPLY if dovator else ""))
    form.addRow("Supply at " + view.mapped_hex_reference(site), grade)
    form.addRow("Supply evidence" if published_ground else "Order of battle and supply evidence", evidence)
    planned = QComboBox()
    planned.addItem("Ordinary reinforcement", None)
    if category == "Ground unit" and type_id and not published_ground:
        history = view.action_history
        for item in reinforcement_options(history["entries"][:history["cursor"]], side, view.movement_window()[0], type_id):
            planned.addItem(item["reference"], item["reference"])
    if planned.count() > 1:
        form.addRow("Scheduled airborne arrival", planned)
    ground_schedule = QComboBox()
    reference, due = QLineEdit(), QLineEdit()
    if published_ground:
        locator = QLabel(published_ground["reference"])
        locator.setWordWrap(True)
        form.addRow("Published OB row and destination", locator)
        date = " ".join(map(str, published_ground["due"]))
        form.addRow("Published date (year month I/II)", QLabel(date))
    elif category == "Ground unit" and type_id:
        ground_schedule.addItem("Use ordinary reinforcement review", None)
        ground_schedule.addItem("On the OB date", "scheduled")
        ground_schedule.addItem("Two Game Turns early on reduced face", "early")
        turn = view.turn_state
        due.setText(f"{turn['year']} {turn['month']} {turn['half']}")
        form.addRow("Ground schedule", ground_schedule)
        form.addRow("Published OB row and destination", reference)
        form.addRow("Published date (year month I/II)", due)
        reference.setEnabled(False)
        due.setEnabled(False)
        ground_schedule.currentIndexChanged.connect(lambda row: reference.setEnabled(row > 0))
        ground_schedule.currentIndexChanged.connect(lambda row: due.setEnabled(row > 0))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if not dialog.exec():
        return None
    status = grade.currentData()
    if status is None or not evidence.text().strip():
        raise ValueError("Record the arrival supply grade and its evidence.")
    result = {"status": status, "ruling": evidence.text()}
    if planned.currentData() is not None:
        result["airborne_arrival"] = planned.currentData()
    if published_ground:
        result["ground_schedule"] = dict(published_ground)
    elif ground_schedule.currentData() is not None:
        if planned.currentData() is not None:
            raise ValueError("Use one published ground or airborne schedule for this arrival.")
        try:
            year, month, half = due.text().upper().split()
            date = [int(year), int(month), half]
        except ValueError:
            raise ValueError("Enter the published date as year, month and I/II.") from None
        result["ground_schedule"] = {"mode": ground_schedule.currentData(), "due": date,
                                     "reference": reference.text().strip()}
    if category == "Ground unit" and status in ("U2", "U3") or category == "Air unit" and status == "U3":
        context = view.collapse_site_context(site, side, status, 0, aircraft=category == "Air unit")
        collapse = CollapseDialog(context, parent)
        if not collapse.exec():
            return None
        result["collapse"] = collapse.roll_inputs()
    return result
