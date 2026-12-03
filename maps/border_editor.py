from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QVBoxLayout, QWidget,
)

from maps.map_layers import BORDER_STYLES


class BorderEditor(QWidget):
    def __init__(self, map_view, activate_tool, border_overlay, nationality_overlay, parent=None):
        super().__init__(parent)
        self.map_view = map_view
        layout = QVBoxLayout(self)
        overlays = QGroupBox("Map overlays", self)
        overlay_layout = QVBoxLayout(overlays)
        for action in (border_overlay, nationality_overlay):
            checkbox = QCheckBox(action.text(), overlays)
            checkbox.setChecked(action.isChecked())
            checkbox.toggled.connect(action.setChecked)
            action.toggled.connect(checkbox.setChecked)
            overlay_layout.addWidget(checkbox)
        layout.addWidget(overlays)

        editing = QGroupBox("Starting nationality", self)
        form = QFormLayout(editing)
        self.nation = QComboBox(editing)
        form.addRow("Starting nation", self.nation)
        self.tool_buttons = {}
        for tool, label in (("paint", "Paint starting nationality"), ("paintfill", "Fill blank territory"),
                            ("single", "Assign one hex")):
            form.addRow(self.add_tool(tool, label, editing, activate_tool))
        self.instructions = QLabel(editing)
        self.instructions.setWordWrap(True)
        form.addRow(self.instructions)
        self.feedback = QLabel(editing)
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        form.addRow(self.feedback)
        self.jump = QPushButton("Go to highlighted location", editing)
        self.jump.clicked.connect(map_view.jump_to_border_issue)
        self.jump.hide()
        form.addRow(self.jump)
        map_view.border_feedback_changed.connect(self.show_feedback)
        undo = QPushButton("Undo last map edit", editing)
        undo.clicked.connect(map_view.undo_terrain_brush)
        form.addRow(undo)
        layout.addWidget(editing)

        printed = QGroupBox("Printed border tools", self)
        printed_form = QFormLayout(printed)
        self.kind = QComboBox(printed)
        self.kind.addItems(list(BORDER_STYLES))
        self.kind.currentTextChanged.connect(self.change_border_type)
        printed_form.addRow("Printed border type", self.kind)
        for tool, label in (("mark", "Mark border"), ("erase", "Erase border"),
                            ("fill", "Fill within marked borders"), ("enclave", "Fill printed enclave")):
            printed_form.addRow(self.add_tool(tool, label, printed, activate_tool))
        coast = QCheckBox("Allow coastline-only fills", printed)
        coast.setToolTip("An island can be filled when verified water surrounds its land-bearing hexes.")
        coast.setChecked(map_view.border_coast_only)
        coast.toggled.connect(self.set_coast_only)
        printed_form.addRow(coast)
        layout.addWidget(printed)

        review = QGroupBox("Map review", self)
        review_layout = QVBoxLayout(review)
        self.flag_button = QPushButton("Flag for review", review)
        self.flag_button.setCheckable(True)
        self.flag_button.clicked.connect(lambda checked: self.select_tool(activate_tool, "flag", checked))
        self.tool_buttons["flag"] = self.flag_button
        review_layout.addWidget(self.flag_button)
        flags_visible = QCheckBox("Show flagged hexes", review)
        flags_visible.toggled.connect(map_view.set_map_review_flags_visible)
        review_layout.addWidget(flags_visible)
        self.flags = QComboBox(review)
        self.flags.setPlaceholderText("No flagged hexes")
        self.flags.currentIndexChanged.connect(self.show_flag)
        review_layout.addWidget(self.flags)
        self.flag_note = QLabel(review)
        self.flag_note.setWordWrap(True)
        review_layout.addWidget(self.flag_note)
        actions = QHBoxLayout()
        self.go_to_flag = QPushButton("Go to hex", review)
        self.go_to_flag.clicked.connect(self.jump_to_flag)
        actions.addWidget(self.go_to_flag)
        self.resolve_flag = QPushButton("Clear flag", review)
        self.resolve_flag.clicked.connect(self.clear_flag)
        actions.addWidget(self.resolve_flag)
        review_layout.addLayout(actions)
        layout.addWidget(review)
        layout.addStretch()
        self.nation.currentIndexChanged.connect(self.update_nation)
        map_view.border_tool_changed.connect(self.sync_tool)
        map_view.stack_changed.connect(self.refresh_nations)
        map_view.map_review_flags_changed.connect(self.refresh_flags)
        self.refresh_nations()
        self.refresh_flags()
        self.sync_tool(map_view.border_tool)

    def add_tool(self, tool, label, parent, activate_tool):
        button = QPushButton(label, parent)
        button.setCheckable(True)
        button.clicked.connect(lambda checked: self.select_tool(activate_tool, tool, checked))
        self.tool_buttons[tool] = button
        return button

    def select_tool(self, activate_tool, tool, checked):
        self.update_nation()
        activate_tool(tool if checked else None, self.nation.currentData(), self.kind.currentText())
        self.sync_tool(self.map_view.border_tool)

    def change_border_type(self, kind):
        if self.map_view.border_tool in ("mark", "erase"):
            self.map_view.set_border_tool(self.map_view.border_tool, border_kind=kind)

    def set_coast_only(self, enabled):
        self.map_view.border_coast_only = enabled

    def refresh_flags(self):
        current = self.flags.currentData()
        with QSignalBlocker(self.flags):
            self.flags.clear()
            for key in sorted(self.map_view.map_review_flags):
                self.flags.addItem(self.map_view.mapped_hex_reference(key), key)
            self.flags.setCurrentIndex(max(0, self.flags.findData(current)))
        self.show_flag()

    def show_flag(self):
        key = self.flags.currentData()
        note = self.map_view.map_review_flags.get(key, {}).get("note", "")
        self.flag_note.setText(note)
        self.flag_note.setVisible(bool(note))
        self.go_to_flag.setEnabled(key is not None)
        self.resolve_flag.setEnabled(key is not None)

    def jump_to_flag(self):
        view, key = self.map_view, self.flags.currentData()
        if key is None or key[0] not in view.board_records:
            self.show_feedback("Load the board containing this flagged hex.", False)
            return
        _, x, y = view.hex_key_geometry(key)
        view.centerOn(x, y)
        self.show_feedback(self.flags.currentText(), False)

    def clear_flag(self):
        key = self.flags.currentData()
        if key is not None:
            try:
                self.map_view.save_map_review_flag(key)
            except (OSError, ValueError) as error:
                self.show_feedback(str(error), False)

    def show_feedback(self, message, can_jump):
        self.feedback.setText(message)
        self.feedback.setVisible(bool(message))
        self.jump.setVisible(can_jump)

    def refresh_nations(self):
        names = self.map_view.border_nations()
        if names == getattr(self, "_names", None):
            return
        self._names = names
        current = self.nation.currentData()
        with QSignalBlocker(self.nation):
            self.nation.clear()
            self.nation.addItem("Choose a nation…", None)
            for name in names:
                self.nation.addItem(name, name)
            self.nation.addItem("Clear starting nationality", "")
            self.nation.setCurrentIndex(max(0, self.nation.findData(current)))
        self.update_nation()

    def update_nation(self):
        choice = self.nation.currentData()
        for mode in ("fill", "single", "enclave", "paint"):
            self.tool_buttons[mode].setEnabled(choice is not None)
        self.tool_buttons["paintfill"].setEnabled(bool(choice))
        if (self.map_view.border_tool in ("fill", "single", "enclave", "paint", "paintfill")
                and self.map_view.border_nation_choice is not None):
            if choice is None or (self.map_view.border_tool == "paintfill" and not choice):
                self.map_view.stop_border_tool()
            else:
                self.map_view.border_nation_choice = choice

    def sync_tool(self, tool):
        for mode, button in self.tool_buttons.items():
            button.setChecked(mode == tool)
        if tool in ("mark", "erase"):
            with QSignalBlocker(self.kind):
                self.kind.setCurrentText(self.map_view.border_kind)
        self.instructions.setText({
            "mark": "Click near a printed hexside to mark the border.",
            "erase": "Click near a marked hexside to erase it.",
            "fill": "Click verified land inside the territory. The fill stops at marked borders and verified water.",
            "enclave": "Click inside a closed international outline. The fill crosses water and assigns only land-bearing hexes.",
            "single": "Click one hex, then confirm its starting nationality.",
            "flag": "Click the hex you want to review. You can leave a note about what looks wrong.",
            "paint": "Drag across hexes to paint nationality. Release to save the stroke.",
            "paintfill": "Paint a closed outline, then click a blank hex inside. The fill includes water and unreviewed terrain.",
            None: "Choose a nation and paint whole hexes. Terrain review can happen separately.",
        }[tool] + (" Press Esc to stop editing." if tool else ""))
