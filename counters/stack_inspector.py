"""Stack membership, instance selection, reviewed face flipping, and movement ledger."""
from fractions import Fraction
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QApplication,
    QVBoxLayout,
    QWidget,
)
from counters.counter_state import stack_ids
from rules.foundations import format_fraction


class StackInspector(QWidget):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        layout = QVBoxLayout(self)

        self.heading = QLabel("Select a campaign hex")
        self.stacking_label = QLabel()
        self.stacking_label.setWordWrap(True)
        self.results = QListWidget()
        self.details = QLabel("Click a counter or choose an instance here.")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)

        layout.addWidget(self.heading)
        layout.addWidget(self.stacking_label)
        layout.addWidget(self.results)
        layout.addWidget(self.details)

        self.flip_button = QPushButton("Flip Selected Counter")
        self.flip_reason = QLabel()
        self.flip_reason.setWordWrap(True)
        layout.addWidget(self.flip_button)
        layout.addWidget(self.flip_reason)
        self.flip_button.clicked.connect(view.flip_selected_counter)

        # Movement Mode Selector
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Move Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Tactical", "Operational", "Administrative"])
        self.mode_combo.currentTextChanged.connect(self.on_mode_changed)
        mode_row.addWidget(self.mode_combo, 1)
        layout.addLayout(mode_row)

        move_btn_row = QHBoxLayout()
        self.move_button = QPushButton("Move Counter")
        self.done_move_button = QPushButton("Done Move")
        self.cancel_move_button = QPushButton("Cancel Move (Esc)")
        move_btn_row.addWidget(self.move_button)
        move_btn_row.addWidget(self.done_move_button)
        move_btn_row.addWidget(self.cancel_move_button)
        layout.addLayout(move_btn_row)

        self.move_reason = QLabel()
        self.move_reason.setWordWrap(True)
        layout.addWidget(self.move_reason)
        self.copy_movement_details = QPushButton("Copy Movement Details")
        self.copy_movement_details.clicked.connect(self.copy_range_details)
        layout.addWidget(self.copy_movement_details)

        self.move_button.clicked.connect(view.begin_counter_move)
        # clicked emits a boolean, while finish_counter_move accepts a hex key.
        self.done_move_button.clicked.connect(lambda _checked=False: view.finish_counter_move())
        self.cancel_move_button.clicked.connect(view.cancel_counter_move)
        self.results.currentItemChanged.connect(self.choose_instance)

        view.stack_changed.connect(self.refresh)
        view.turn_changed.connect(self.refresh)

    def on_mode_changed(self, text):
        self.view.movement_mode = text
        self.view.refresh_movement_range()
        self.refresh()

    def copy_range_details(self, *_):
        QApplication.clipboard().setText(self.view.movement_range_report())
        self.view.window().statusBar().showMessage("Movement details copied; paste them to share the current range calculation.")

    def refresh(self):
        view = self.view
        key = view.selected_hex_key
        ids = stack_ids(view.units, key)
        reference = view.hexes.get(key, {}).get("game_reference", "Select a campaign hex")
        self.heading.setText(f"{reference} | {len(ids)} counters | top first")

        if key is not None and key in view.hexes:
            stack_res = view.evaluate_selected_hex_stacking(key)
            self.stacking_label.setText(f"Stacking (R16a 5.A.7): {stack_res['explanation']}")
        else:
            self.stacking_label.setText("")

        self.results.blockSignals(True)
        try:
            self.results.clear()
            for uid in reversed(ids):
                unit = view.units[uid]
                item = QListWidgetItem(unit["name"])
                item.setData(Qt.ItemDataRole.UserRole, uid)
                item.setToolTip(f"Instance: {uid}\nType: {unit['type_id']}")
                self.results.addItem(item)
                if uid == view.selected_unit_id:
                    self.results.setCurrentItem(item)
        finally:
            self.results.blockSignals(False)

        unit = view.units.get(view.selected_unit_id)
        if unit:
            sp_res = view.evaluate_unit_stacking(unit)
            details_text = (
                f"{unit['name']}\nInstance: {unit['unit_id']}\n"
                f"Face: {unit['active_face']}\n"
                f"Stacking Points: {sp_res['explanation']}"
            )
            if view.moving_unit_id == unit["unit_id"]:
                rem = max(Fraction(0), view.move_total_mps - view.move_spent_mps)
                details_text += (
                    f"\n\n[MOVING - {view.movement_mode}]\n"
                    f"MPs: {format_fraction(rem)} / {format_fraction(view.move_total_mps)} remaining\n"
                    f"Route: {len(view.move_path) - 1} hex(es) stepped"
                )
            self.details.setText(details_text)
        else:
            self.details.setText("Click a counter or choose an instance here.")

        reason = view.flip_unavailable_reason()
        self.flip_button.setEnabled(not reason)
        self.flip_button.setToolTip(reason or "Switch between reviewed faces; no gameplay effects applied.")
        self.flip_reason.setText(reason)

        is_moving = view.moving_unit_id is not None
        reason = view.move_unavailable_reason()
        self.move_button.setEnabled(not is_moving and not reason)
        self.done_move_button.setEnabled(is_moving and len(view.move_path) > 1)
        self.cancel_move_button.setEnabled(is_moving)
        self.mode_combo.setEnabled(not is_moving)
        self.results.setEnabled(not is_moving)
        self.copy_movement_details.setEnabled(unit is not None)
        count = max(0, len(view.movement_routes) - 1)
        max_steps = max((len(route["path"]) - 1 for route in view.movement_routes.values()), default=0)
        allowance = ""
        if unit and view.movement_routes:
            total, mode = view.counter_movement_allowance(unit)
            remaining = view.move_total_mps - view.move_spent_mps if is_moving else total
            allowance = f"{format_fraction(max(Fraction(0), remaining))} MP available; "
        legend = (f"Range: {count} reachable hexes; {allowance}up to {max_steps} steps along an affordable route. "
                  "Green = reachable (dashed = estimate); dotted green = one-hex minimum move (all MPs). "
                  "Yellow = missing/unreviewed movement information; red = prohibited. Click for the reason.")
        self.move_reason.setText((reason or view.move_feedback or "Click Move Counter, then a highlighted destination.")
                                + ("\n" + legend if view.movement_routes else ""))

    def choose_instance(self, current, previous):
        self.view.select_unit(current.data(Qt.ItemDataRole.UserRole) if current else None)
