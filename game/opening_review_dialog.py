"""Review source evidence and confirm individual opening placements."""
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QBrush, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QVBoxLayout,
)

from game.dice_dialog import DiceReveal
from game.opening_campaign import OpeningCampaign, fortified_region_summary, starting_rail_placement
from maps.hex_model import hex_vertices
from rules.opening_setup import (
    NAVAL_READINESS_LABELS, opening_destination_key, opening_destinations, opening_location, review_opening,
    setup_location_instances, OPENING_STAGES, opening_step,
)

CHOICE_COLORS = {"Ready": "#49dd88", "Prohibited": "#ee6268", "Review": "#edcd77"}


class OpeningMapPreview(QLabel):
    def __init__(self, activate):
        super().__init__()
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMouseTracking(True)
        self.activate = activate
        self.targets = []

    def target_at(self, point):
        pixmap = self.pixmap()
        if pixmap.isNull():
            return None
        point -= QPointF((self.width() - pixmap.width()) / 2, (self.height() - pixmap.height()) / 2)
        return next((target for shape, target in self.targets
                     if shape.containsPoint(point, Qt.FillRule.OddEvenFill)), None)

    def mouseMoveEvent(self, event):
        target = self.target_at(event.position())
        self.setToolTip(target[2] if target else "")
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (target := self.target_at(event.position())):
            self.activate(*target)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class OpeningReviewDialog(QDialog):
    def __init__(self, opening, records, view, parent=None, *, guided=False):
        super().__init__(parent)
        self.opening = opening
        self.view = view
        self.campaign = OpeningCampaign(opening, view) if guided else None
        self.current_roll_visual = None
        self.choice_markers = []
        self.audit = review_opening(opening, records)
        self.setWindowTitle(f"Opening Setup Review — {opening['opening']}")
        self.resize(1050, 600)

        layout = QVBoxLayout(self)
        layout.addWidget(self.description(opening["scope"]))
        layout.addWidget(self.description(opening["setup_order"]))
        layout.addWidget(self.description(opening["variant_scope"]))
        self.fixed_progress = self.description()
        layout.addWidget(self.fixed_progress)

        body = QHBoxLayout()
        self.roster = QListWidget()
        self.roster.setAccessibleName("Opening roster")
        self.roster.setMinimumWidth(365)
        self.roster.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for row in opening["placements"]:
            self.roster.addItem(row["unit"])
        roster_panel = QVBoxLayout()
        self.roster_search = QLineEdit()
        self.roster_search.setPlaceholderText("Find a counter")
        self.roster_search.setAccessibleName("Find an opening counter")
        self.roster_search.textChanged.connect(self.filter_roster)
        roster_panel.addWidget(self.roster_search)
        roster_panel.addWidget(self.roster, 1)
        body.addLayout(roster_panel, 1)

        details = QVBoxLayout()
        self.instruction = self.description()
        details.addWidget(self.instruction)
        evidence = QHBoxLayout()
        self.counter_art = self.description(alignment=Qt.AlignmentFlag.AlignCenter)
        self.counter_art.setMinimumSize(110, 105)
        evidence.addWidget(self.counter_art)
        self.map_art = OpeningMapPreview(self.click_choice)
        self.map_art.setMinimumHeight(105)
        evidence.addWidget(self.map_art, 1)
        details.addLayout(evidence)
        self.location = self.description()
        self.result = self.description()
        self.destination = QComboBox()
        self.destination.setAccessibleName("Opening placement hex")
        details.addWidget(self.location)
        details.addWidget(self.destination)
        details.addWidget(self.result)
        self.stage_result = self.description()
        self.roll_visual_host = QVBoxLayout()
        if guided:
            details.addWidget(self.stage_result)
            details.addLayout(self.roll_visual_host)
        details.addStretch()
        body.addLayout(details, 2)
        layout.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.place_button = QPushButton("Place Selected Counter…")
        self.locations_button = QPushButton("Bases and Ports…")
        self.inspect_button = QPushButton("Show on Map")
        self.inspect_button.clicked.connect(self.inspect_on_map)
        buttons.addButton(self.inspect_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.inspect_key = None
        self.next_button = QPushButton()
        if guided:
            buttons.addButton(self.next_button, QDialogButtonBox.ButtonRole.ActionRole)
            self.next_button.clicked.connect(self.advance_stage)
        buttons.addButton(self.place_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.locations_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.roster.currentRowChanged.connect(self.show_entry)
        self.destination.currentIndexChanged.connect(self.show_destination)
        self.place_button.clicked.connect(self.confirm_placement)
        self.locations_button.clicked.connect(self.browse_locations)
        ready = self.refresh_roster()
        self.roster.setCurrentRow(ready)
        if guided:
            self.update_stage()
            self.finished.connect(lambda _: self.view.show_opening_choices(()))

    def advance_stage(self):
        try:
            self.finish_step()
        except (OSError, ValueError) as error:
            self.stage_result.setText(str(error))

    def finish_step(self):
        if self.campaign.stage is None:
            self.campaign.start()
            changes = self.campaign.run_stage()
        else:
            remaining = self.campaign.remaining_choices()
            if remaining:
                self.roster.setCurrentRow(self.opening["placements"].index(remaining[0]))
                self.stage_result.setText("Choose the remaining eligible placements before finishing this step.")
                return
            if self.campaign.stage == 6:
                answer = QMessageBox.question(
                    self, "Confirm Axis Deployment",
                    "Has the Axis finished all deployment, including any placements handled manually?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel)
                if answer != QMessageBox.StandardButton.Yes:
                    return
            changes = self.campaign.advance()
        self.update_stage(changes)

    def update_stage(self, changes=None):
        stage = self.campaign.stage
        ready = self.refresh_roster()
        if changes is not None and changes[0] and ready == 0:
            ready = self.opening["placements"].index(changes[0][0])
        if changes is not None and changes[1]:
            last_row, _ = changes[1][-1]
            ready = self.opening["placements"].index(last_row)
        elif stage == "ur":
            ready = next((i for i, row in enumerate(self.opening["placements"]) if self.campaign.result(row)), ready)
        self.roster.setCurrentRow(ready)
        self.show_entry(ready)
        self.next_button.setEnabled(stage != "complete" and bool(self.view.board_records)
                                    and self.view.opening_window_available())
        self.next_button.setText("Start guided setup" if stage is None else "Finish this setup step")
        if stage is None:
            return
        message = OPENING_STAGES[stage]
        if count := self.campaign.state.get("opening_control_hexes"):
            message += f"\nOpening control assigned to {count:,} map hexes."
        if changes is not None:
            placed, _, pending = changes
            message += f" · {len(placed)} automatically placed · {len(pending)} need review"
            if stage == "ur":
                recorded = len(self.campaign.state["fortified_regions"])
                message += f"\n{recorded} Success Table results recorded. Select a region to inspect its roll."
            if placed:
                message += "\n" + ", ".join(row["unit"] for row in placed[:4])
                if len(placed) > 4:
                    message += f" and {len(placed) - 4} more in the roster"
        message += f"\nSoviet infantry SRP from fortified regions: {self.campaign.infantry_srp()}"
        if stage == "complete" and self.view.turn_state["weather_determined"]:
            history = self.view.action_history
            weather = next((entry["payload"]["roll"] for entry in reversed(history["entries"][:history["cursor"]])
                            if entry["kind"] == "weather_roll"), None)
            if weather:
                message += (f"\nOpening weather · temperature die {weather['faces'][0] or 10}, "
                            f"weather die {weather['faces'][1] or 10}. See the Turn panel for zone results.")
                self.show_roll(weather)
        self.stage_result.setText(message)

    @staticmethod
    def description(text="", *, alignment=Qt.AlignmentFlag.AlignLeft):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setAlignment(alignment)
        return label

    def filter_roster(self, text):
        query = text.strip().casefold()
        for i, row in enumerate(self.opening["placements"]):
            fields = (row["unit"], row.get("place", ""), row.get("printed_hex", ""))
            self.roster.item(i).setHidden(not any(query in field.casefold() for field in fields))

    def inspect_on_map(self):
        if self.inspect_key is None:
            return
        if display := self.view.campaign_hex_display_area(tuple(self.inspect_key)):
            self.view.fitInView(display.adjusted(-120, -120, 120, 120), Qt.AspectRatioMode.KeepAspectRatio)
            self.view.select_campaign_point(display.center())

    def refresh_roster(self):
        first_ready = None
        fixed_total = fixed_placed = 0
        for index, row in enumerate(self.opening["placements"]):
            status, _, _ = self.view.opening_placement_status(row)
            if self.campaign and (result := self.campaign.result(row)):
                status = "Resolved" if status == "Placed" or result["outcome"] == "removed" else "Placement pending"
            active = self.campaign is None or self.campaign.can_choose(row)
            if not active and status in ("Ready", "Choose hex", "Choose location"):
                status = f"Scheduled · {OPENING_STAGES[opening_step(row)]}"
            label = f"{row['unit']} · {status}"
            self.roster.item(index).setText(label)
            self.roster.item(index).setToolTip(label)
            if opening_destinations(row) and not row.get("placement_choice") and not row.get("fortified_region"):
                fixed_total += 1
                fixed_placed += status == "Placed"
            if active and status in ("Ready", "Choose hex", "Choose location") and first_ready is None:
                first_ready = index
        self.fixed_progress.setText(f"{fixed_placed} of {fixed_total} reviewed fixed placements confirmed")
        return first_ready if first_ready is not None else 0

    def show_entry(self, index):
        if index < 0:
            return
        row = self.opening["placements"][index]
        procedure = self.campaign.result(row) if self.campaign else None
        source = self.opening["sources"][row["source"]]
        options = opening_destinations(row)
        named_off_map = len(options) == 1 and "off_map_id" in options[0]
        printed_location = " · ".join(filter(None, (row.get("place"), row.get("printed_hex"))))
        if named_off_map:
            printed_location = f"{options[0]['label']} · {options[0]['reference']} (off map)"
        kind = ("Success Table" if row.get("fortified_region") else
                "Player choice" if row.get("placement_choice") else "Fixed by OB")
        instruction = row.get("placement_choice", printed_location)
        if row.get("placement_choice") and row.get("printed_hex"):
            instruction += f" ({row['printed_hex']})"
        setup_condition = row.get("setup_condition")
        self.instruction.setText(
            f"{kind} — {instruction}\n{row['ob_unit']}\n"
            f"{source['file']} ({source['edition']}) · printed p. {row['printed_page']} / PDF p. {row['pdf_page']}"
            + (f"\n{setup_condition}" if setup_condition else "")
        )
        if row.get("counter_spec", {}).get("category") == "Naval unit" and row.get("side", "allied") == "allied":
            self.instruction.setText(self.instruction.text() + "\nAllied naval placement · At Starts step 7")
        elif row.get("setup_step") == 2:
            self.instruction.setText(self.instruction.text() + "\nFortification placement · At Starts step 2")

        face = row.get("fortified_region", {}).get("faces", {}).get((procedure or {}).get("outcome"))
        status, reason, counter = self.view.opening_placement_status({**row, **face} if face else row)
        pixmap = QPixmap(str(self.view.counter_project_dir / counter["image_path"])) if counter else QPixmap()
        if pixmap.isNull():
            self.counter_art.setText("Counter image unavailable")
        else:
            self.counter_art.setPixmap(pixmap.scaled(100, 100, Qt.AspectRatioMode.KeepAspectRatio,
                                                      Qt.TransformationMode.SmoothTransformation))
        candidates = self.audit[index]["reference_candidates"]
        key = options[0].get("hex") if len(options) == 1 else None
        if key is None and len(candidates) == 1:
            key = candidates[0]
        self.destination.blockSignals(True)
        self.destination.clear()
        choose = bool(row.get("placement_choice") and options) or len(options) > 1
        self.destination.setVisible(choose and status != "Placed")
        self.choice_markers = []
        if choose and status != "Placed":
            self.destination.addItem("Choose a placement location…", None)
            for option in opening_destinations(row):
                choice_status, choice_reason, _ = self.view.opening_placement_status(row, opening_destination_key(option))
                available = choice_status == "Ready"
                label = f"{option['label']} · {option['reference']}"
                if not available:
                    label += " — prohibited" if choice_status == "Prohibited" else " — evidence needed"
                self.destination.addItem(label, option)
                item = self.destination.model().item(self.destination.count() - 1)
                item.setEnabled(available)
                item.setToolTip(option.get("condition", choice_reason) if available else choice_reason)
                if "hex" in option:
                    self.choice_markers.append((option["hex"], choice_status, choice_reason, option))
        elif status == "Placed":
            history = self.view.action_history
            for action in reversed(history["entries"][:history["cursor"]]):
                if action["kind"] == "place" and action["after"].get("opening_entry_id") == row["id"]:
                    key = action["after"]["hex_key"]
                    if key is None:
                        reason = f"Confirmed at {action['after']['off_map_location']['name']} (off map)."
                    break
        self.destination.blockSignals(False)
        self.inspect_key = key if key and key[0] in self.view.board_records else None
        self.inspect_button.setEnabled(self.inspect_key is not None)
        self.map_art.targets = []
        if self.campaign:
            self.view.show_opening_choices(())
        if self.choice_markers:
            self.show_destination()
            if self.campaign and self.campaign.can_choose(row):
                self.focus_choice()
        elif named_off_map:
            self.map_art.setText("Off-map location")
        else:
            self.show_map([(key, "Review", "", None)] if key else [])
        location = row.get("map_evidence")
        if not location and key:
            location = f"Printed-reference candidate on {key[0]}. See the issue below."
        if not location and named_off_map:
            location = "Named off-map location. Its occupants are listed in Bases and Ports."
        if not location:
            location = "No single playable map hex has been resolved."
        if counter:
            location = f"Counter candidate · {counter['type_id']} ({counter['active_face']})\n{location}"
        if status in ("Choose hex", "Choose location") and self.choice_markers:
            location += "\nGreen can be placed. Red is prohibited. Hatched hexes need evidence. Click a hex for details or to place."
        self.location.setText(location)
        if status == "Placed" and key:
            option = next((option for option in options if option.get("hex") == list(key)), None)
            reference = option["reference"] if option else self.view.mapped_hex_reference(key)
            reason = f"Confirmed at {reference}."
        elif self.choice_markers and status == "Review":
            reasons = [self.destination.itemData(i, Qt.ItemDataRole.ToolTipRole)
                       for i in range(1, self.destination.count())]
            reason = "\n".join(dict.fromkeys(reasons))
        if procedure is not None:
            summary = fortified_region_summary(procedure)
            if status == "Placed" or procedure["outcome"] == "removed":
                status, reason = "Resolved", summary
            else:
                status, reason = "Placement pending", f"{summary}. {reason}"
        elif self.campaign and not self.campaign.can_choose(row) and status in ("Ready", "Choose hex", "Choose location"):
            status, reason = "Scheduled", OPENING_STAGES[opening_step(row)]
        self.result.setText(f"{status} · {reason}")
        self.place_button.setEnabled(self.campaign is None and status == "Ready")
        if self.campaign is not None:
            self.show_roll(procedure["roll"] if procedure else None)

    def show_roll(self, roll):
        if self.current_roll_visual is not None:
            self.roll_visual_host.removeWidget(self.current_roll_visual)
            self.current_roll_visual.deleteLater()
            self.current_roll_visual = None
        if roll is not None:
            self.current_roll_visual = DiceReveal(roll["faces"], self)
            self.roll_visual_host.addWidget(self.current_roll_visual)

    def show_destination(self, *_):
        option = self.destination.currentData()
        selected = option.get("hex") if option else None
        self.show_map(self.choice_markers, selected=selected, choices=True)
        if option and selected is None:
            self.map_art.setText(f"{option['label']} · off map")
        available = option is not None and self.destination.model().item(self.destination.currentIndex()).isEnabled()
        active = self.campaign is None or self.campaign.can_choose(self.opening["placements"][self.roster.currentRow()])
        self.place_button.setEnabled(available and active)
        if option:
            self.result.setText(self.destination.currentData(Qt.ItemDataRole.ToolTipRole))
        elif any(status == "Ready" for _, status, _, _ in self.choice_markers):
            self.result.setText("Choose an available destination.")

    def focus_choice(self):
        targets = {tuple(key): (option, status, reason) for key, status, reason, option in self.choice_markers}
        self.view.show_opening_choices(
            ((key, CHOICE_COLORS.get(status, CHOICE_COLORS["Review"]), status != "Prohibited" and status != "Ready")
             for key, (_, status, _) in targets.items()), lambda key: self.click_choice(*targets[key]))
        areas = [self.view.campaign_hex_display_area(tuple(key)) for key, _, _, _ in self.choice_markers
                 if key[0] in self.view.board_records]
        areas = [area for area in areas if area is not None]
        if areas:
            bounds = QRectF(areas[0])
            for area in areas[1:]:
                bounds = bounds.united(area)
            self.view.fitInView(bounds.adjusted(-100, -100, 100, 100), Qt.AspectRatioMode.KeepAspectRatio)

    def click_choice(self, option, status, reason):
        self.result.setText(reason)
        if status != "Ready":
            return
        row = self.opening["placements"][self.roster.currentRow()]
        if self.campaign is not None and not self.campaign.can_choose(row):
            self.result.setText("This choice opens at its scheduled deployment step.")
            return
        if self.confirm_option(row, option):
            self.refresh_roster()
            self.show_entry(self.roster.currentRow())

    def show_map(self, markers, *, selected=None, choices=False):
        points = []
        self.map_art.targets = []
        for key, status, reason, option in markers:
            if key[0] not in self.view.board_records:
                continue
            try:
                display = self.view.campaign_hex_display_area(key)
            except ValueError:
                continue
            if display is not None:
                point = display.center()
                points.append((round(point.x()), round(point.y()), key, status, reason, option))
        if not points:
            self.map_art.setText("Map preview unavailable")
            return
        xs, ys, *_ = zip(*points)
        bounds = QRect(min(xs) - 155, min(ys) - 84, max(xs) - min(xs) + 310, max(ys) - min(ys) + 168)
        scale = min(1.0, 470 / bounds.width(), 216 / bounds.height())
        preview = QPixmap(round(bounds.width() * scale), round(bounds.height() * scale))
        preview.fill(QColor("#303941"))
        painter = QPainter(preview)
        painter.scale(scale, scale)
        painter.translate(-bounds.left(), -bounds.top())
        for board in self.view.board_records.values():
            origin_x, origin_y = board["origin"]
            board_rect = QRect(origin_x, origin_y, *board["size"])
            visible = bounds.intersected(board_rect)
            if not visible.isEmpty():
                painter.drawPixmap(visible, board["item"].pixmap(), visible.translated(-origin_x, -origin_y))
        for x, y, key, status, reason, option in points:
            is_selected = selected is not None and tuple(key) == tuple(selected)
            color = "#ffd259" if is_selected else CHOICE_COLORS.get(status, CHOICE_COLORS["Review"])
            if choices:
                grid, cx, cy = self.view.hex_key_geometry(key)
                polygon = QPolygonF([QPointF(px, py) for px, py in hex_vertices(grid, cx, cy)])
                pen = QPen(QColor(color), 2 / scale)
                painter.setPen(pen)
                fill = QColor(color)
                fill.setAlpha(170 if status == "Review" else 90)
                pattern = Qt.BrushStyle.BDiagPattern if status == "Review" else Qt.BrushStyle.SolidPattern
                painter.setBrush(QBrush(fill, pattern))
                painter.drawPolygon(polygon)
                self.map_art.targets.append((painter.transform().map(polygon), (option, status, reason)))
                continue
            color = "#ff555c"
            radius = max(13, round(7 / scale))
            pen = QPen(QColor("#14212a"))
            pen.setWidthF(6 / scale)
            painter.setPen(pen)
            painter.drawEllipse(x - radius, y - radius, 2 * radius, 2 * radius)
            pen.setColor(QColor(color))
            pen.setWidthF(3 / scale)
            painter.setPen(pen)
            painter.drawEllipse(x - radius, y - radius, 2 * radius, 2 * radius)
        painter.end()
        self.map_art.setPixmap(preview)

    def confirm_placement(self):
        index = self.roster.currentRow()
        row = self.opening["placements"][index]
        options = opening_destinations(row)
        choose = len(options) > 1 or row.get("placement_choice")
        option = self.destination.currentData() if choose else next(iter(options), None)
        if not option:
            return
        self.confirm_option(row, option)
        self.refresh_roster()
        self.show_entry(index)

    def confirm_option(self, row, option):
        destination = opening_destination_key(option)
        entrained = None
        if row.get("starting_rail_choice"):
            answer = QMessageBox.question(
                self, "Kalino Starting Rail Mode",
                "Start the 153rd Rifle Division entrained at Kalino?\n"
                "Choose Yes to start entrained or No to start on foot.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                return False
            entrained = answer == QMessageBox.StandardButton.Yes
        if self.campaign is not None:
            try:
                return self.campaign.choose(row, option, entrained=entrained)
            except (OSError, ValueError, KeyError) as error:
                QMessageBox.warning(self, "Opening Placement Failed", str(error))
                return False
        status, _, _ = self.view.opening_placement_status(row, destination)
        if status != "Ready":
            return False
        naval = row.get("counter_spec", {}).get("category") == "Naval unit"
        air = row.get("counter_spec", {}).get("category") == "Air unit"
        axis = row.get("side") == "axis"
        step = row.get("setup_step", 4 if axis else 7 if naval else 3)
        if naval or air or row.get("airfield_capacity") or step == 2:
            setup_prompt = (f"Confirm that the earlier deployment steps are complete. "
                            f"This assignment uses At Starts v1.12, step {step}, printed p. 1 / PDF p. 2.")
        else:
            setup_prompt = ("Confirm that the fortifications due before fixed Allied placement are accounted for. "
                            "Soviet fortified-region/UR counters are resolved after Axis deployment.")
        area = option["hex"][0] if "hex" in option else "off map"
        answer = QMessageBox.question(
            self, "Confirm Opening Placement",
            f"Place {row['unit']} at {option['label'] or option['reference']} "
            f"({option['reference']}, {area})?\n"
            f"{option.get('condition') or row.get('setup_condition', '')}\n\n"
            f"{setup_prompt}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        try:
            placement = starting_rail_placement(self.view, row, destination, entrained)
            self.view.place_opening_entry(placement, destination, opening=self.opening)
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, "Opening Placement Failed", str(error))
            return False
        return True

    def browse_locations(self, *, location_id=None):
        dialog = OpeningLocationDialog(self, location_id=location_id)
        dialog.exec()
        self.refresh_roster()
        self.show_entry(self.roster.currentRow())


class OpeningLocationDialog(QDialog):
    def __init__(self, review, *, location_id=None):
        super().__init__(review)
        self.review = review
        self.setWindowTitle("Opening Bases and Ports")
        self.resize(660, 440)
        layout = QVBoxLayout(self)
        self.location = QComboBox()
        self.location.setAccessibleName("Base or port")
        self.source = review.description()
        self.occupants = QListWidget()
        self.occupants.setAccessibleName("Location occupants")
        self.candidates = QListWidget()
        self.candidates.setAccessibleName("Eligible opening counters")
        for widget in (self.location, self.source, QLabel("Occupants"), self.occupants,
                       QLabel("Eligible opening counters"), self.candidates):
            layout.addWidget(widget)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.assign = buttons.addButton("Assign Selected Counter…", QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.locations = {}
        for row in review.opening["placements"]:
            for option in opening_destinations(row):
                location = opening_location(row, option, review.opening)
                if location:
                    _, entries = self.locations.setdefault(location["id"], (location, []))
                    if "capacity" in location:
                        self.locations[location["id"]] = (location, entries)
                    entries.append((row, option))
        for unit in review.view.units.values():
            for field in ("airfield", "air_base", "off_map_location", "naval_start_location"):
                location = unit.get(field)
                if location:
                    self.locations.setdefault(location["id"], (location, []))
        for location, _ in sorted(self.locations.values(), key=lambda item: item[0]["name"]):
            kind = {"airbase": "Airbase", "port": "Port", "holding": "Holding location",
                    "strategic": "Strategic zone"}[location["kind"]]
            area = location["reference"] if location["hex_key"] else f"{location['reference']} · off map"
            self.location.addItem(f"{location['name']} · {kind} · {area}", location["id"])
        selected = review.view.selected_hex_key
        if location_id in self.locations:
            self.location.setCurrentIndex(self.location.findData(location_id))
        elif selected is not None:
            for location, _ in self.locations.values():
                if location["hex_key"] and tuple(location["hex_key"]) == selected:
                    self.location.setCurrentIndex(self.location.findData(location["id"]))
                    break
        self.location.currentIndexChanged.connect(self.refresh)
        self.candidates.currentRowChanged.connect(lambda index: self.assign.setEnabled(index >= 0))
        self.assign.clicked.connect(self.assign_selected)
        self.refresh()

    def refresh(self, *_):
        self.occupants.clear()
        self.candidates.clear()
        self.eligible = []
        self.assign.setEnabled(False)
        location_id = self.location.currentData()
        if location_id is None:
            self.source.setText("No source-confirmed opening bases or ports are listed.")
            return
        location, entries = self.locations[location_id]
        source = location["source"]
        view = self.review.view
        caption = (f"{source['file']} ({source['edition']}) · "
                   f"printed p. {source['printed_page']} / PDF p. {source['pdf_page']}")
        if capacity := location.get("capacity"):
            placed = any((unit.get("airfield") or {}).get("id") == location_id for unit in view.units.values())
            field_status = "Airfield placed" if placed else "Place the airfield counter first"
            caption += f"\n{field_status} · Capacity {capacity} wings"
        self.source.setText(caption)
        definitions = view.load_unit_definitions_lookup()
        occupants = setup_location_instances(location, view.units, definitions)
        for unit in occupants:
            readiness = unit.get("naval_readiness")
            label = NAVAL_READINESS_LABELS.get(readiness) if isinstance(readiness, str) else None
            self.occupants.addItem(f"{unit['name']} · {label}" if label else unit["name"])
        if not occupants:
            self.occupants.addItem("No counters assigned")
        for row, option in entries:
            campaign = self.review.campaign
            if campaign is not None and (not campaign.can_choose(row)
                                         or not (row.get("placement_choice") or len(opening_destinations(row)) > 1)):
                continue
            if view.opening_placement_status(row, opening_destination_key(option))[0] == "Ready":
                self.eligible.append((row, option))
                self.candidates.addItem(row["unit"])

    def assign_selected(self):
        selected = self.candidates.currentRow()
        if selected >= 0 and self.review.confirm_option(*self.eligible[selected]):
            self.refresh()
