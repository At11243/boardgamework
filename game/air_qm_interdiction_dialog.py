"""Review the AA allocated against an Air Quartermaster supply hex."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton

from game.air_qm_interdiction import AirQMInterdiction
from game.air_qm_fighters import AirQMFighters
from game.air_defense import AirDefense
from rules.air_quartermaster import area_aa_blocks, interdicted_supply_status
from rules.movement_sequence import opposite


class AirQMInterdictionDialog(QDialog):
    def __init__(self, view, site, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Air Quartermaster Area AA")
        self.resize(590, 610)
        self.model = AirQMInterdiction(view, site)
        self.marker = QComboBox()
        self.firing, self.affected, self.transports = QListWidget(), QListWidget(), QListWidget()
        self.transports.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.ruling, self.feedback, self.strength = QLineEdit(), QLabel(), QLabel()
        self.feedback.setWordWrap(True)
        self.post = QPushButton("Resolve Area AA")
        form = QFormLayout(self)
        for label, field in (("Air Quartermaster delivery", self.marker), ("Enemy AA counters", self.firing),
                             ("Recipients losing supply", self.affected), ("Drag to order transport losses", self.transports),
                             ("Reviewed firing and allocation", self.ruling)):
            form.addRow(label, field)
        form.addRow(self.strength)
        form.addRow(self.feedback)
        form.addRow(self.post)
        for uid in dict.fromkeys(marker for marker, _, _ in self.model.recipients()):
            self.marker.addItem(view.units[uid]["name"], uid)
        self.marker.currentIndexChanged.connect(self.refresh)
        self.firing.itemChanged.connect(self.refresh_strength)
        self.post.clicked.connect(self.record)
        self.refresh()

    def refresh(self):
        marker = self.marker.currentData()
        view = self.model.view
        self.firing.clear()
        self.affected.clear()
        self.transports.clear()
        self.sources = {}
        recipients = {uid: entry["payload"] for uid, entry in self.model.area_recipients(marker).items()}
        if recipients:
            self.sources = dict(self.model.firing_sources(next(iter(recipients.values()))["side"]))
        for uid, evidence in self.sources.items():
            site = view.mapped_hex_reference(tuple(evidence["site"]))
            self.add_option(self.firing, uid, f"{view.units[uid]['name']} · {site} · "
                            f"{evidence['light']} Light, {evidence['heavy']} Heavy")
        for uid, row in recipients.items():
            current = self.model.view.ground_supply_status(view.units[uid])
            self.add_option(self.affected, uid, f"{view.units[uid]['name']} · {row['sp']} SP · "
                            f"{current} → {interdicted_supply_status(row)}")
        for uid, unit in self.model.aircraft(marker).items():
            item = QListWidgetItem(unit["name"], self.transports)
            item.setData(Qt.ItemDataRole.UserRole, uid)
        self.refresh_strength()

    @staticmethod
    def add_option(widget, uid, name):
        item = QListWidgetItem(name, widget)
        item.setData(Qt.ItemDataRole.UserRole, uid)
        item.setCheckState(Qt.CheckState.Unchecked)

    @staticmethod
    def checked(widget):
        return [widget.item(index).data(Qt.ItemDataRole.UserRole) for index in range(widget.count())
                if widget.item(index).checkState() == Qt.CheckState.Checked]

    def refresh_strength(self, *_):
        blocks = area_aa_blocks({uid: self.sources[uid] for uid in self.checked(self.firing)})
        self.strength.setText(f"{blocks} complete AA blocks · {blocks} SP interdicted")
        self.post.setEnabled(bool(blocks))

    def record(self):
        transports = [self.transports.item(index).data(Qt.ItemDataRole.UserRole) for index in range(self.transports.count())]
        try:
            self.model.record(self.marker.currentData(), firing=self.checked(self.firing), affected=self.checked(self.affected),
                              aircraft_order=transports, ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()


class AirQMFighterDialog(QDialog):
    def __init__(self, view, site, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Intercept Air Quartermaster Supply")
        self.resize(600, 680)
        self.model = AirQMFighters(view, site)
        self.delivery, self.contact = QComboBox(), QComboBox()
        self.attackers, self.escorts, self.recipients, self.transports = (QListWidget() for _ in range(4))
        for roster in (self.recipients, self.transports):
            roster.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.ruling, self.feedback = QLineEdit(), QLabel()
        self.feedback.setWordWrap(True)
        self.post = QPushButton("Resolve Fighter Interception")
        form = QFormLayout(self)
        for label, field in (("Air supply flight", self.delivery), ("Contact on shortest route", self.contact),
                             ("Ready interceptors", self.attackers), ("Ready Air QM escorts", self.escorts),
                             ("Drag to order affected ground units", self.recipients),
                             ("Drag to order transport losses", self.transports), ("Reviewed contact and orders", self.ruling)):
            form.addRow(label, field)
        form.addRow(self.feedback)
        form.addRow(self.post)
        self.entries, seen = {}, set()
        for marker, _, entry in self.model.deliveries():
            start, end = map(tuple, entry["payload"]["air_qm_legs"][marker]["endpoints"])
            key = (marker, entry["action_id"])
            self.entries[key] = entry
            if (marker, start, end) not in seen:
                seen.add((marker, start, end))
                self.delivery.addItem(f"{view.units[marker]['name']} · {view.mapped_hex_reference(start)} → "
                                      f"{view.mapped_hex_reference(end)}", key)
        self.delivery.currentIndexChanged.connect(self.refresh_delivery)
        self.contact.currentIndexChanged.connect(self.refresh_fighters)
        self.post.clicked.connect(self.record)
        self.refresh_delivery()

    def refresh_delivery(self):
        self.contact.blockSignals(True)
        self.contact.clear()
        self.recipients.clear()
        self.transports.clear()
        if selected := self.delivery.currentData():
            marker, _ = selected
            view = self.model.view
            self.anchor = self.entries[selected]
            leg = self.anchor["payload"]["air_qm_legs"][marker]
            for site, (distance, _) in sorted(self.model.contact_distances(marker, self.anchor).items(), key=lambda item: item[1]):
                self.contact.addItem(f"{view.mapped_hex_reference(site)} · {distance} hexes from the Air QM", site)
            for (carrier, _), entry in self.entries.items():
                if carrier == marker and entry["payload"]["air_qm_legs"][marker]["endpoints"] == leg["endpoints"]:
                    row = entry["payload"]
                    uid = row["unit_id"]
                    self.add_ordered(self.recipients, uid, f"{view.units[uid]['name']} · {row['sp']} SP")
            for uid, unit in self.model.aircraft(marker).items():
                self.add_ordered(self.transports, uid, unit["name"])
        self.contact.blockSignals(False)
        self.refresh_fighters()

    @staticmethod
    def add_ordered(roster, uid, label):
        QListWidgetItem(label, roster).setData(Qt.ItemDataRole.UserRole, uid)

    @staticmethod
    def order(roster):
        return [roster.item(index).data(Qt.ItemDataRole.UserRole) for index in range(roster.count())]

    def refresh_fighters(self):
        self.attackers.clear()
        self.escorts.clear()
        site = self.contact.currentData()
        if site:
            side = self.anchor["payload"]["side"]
            view = self.model.view
            for roster, aircraft in (
                (self.attackers, AirDefense(view, site).interceptors(opposite(side), include_ids=True, require_target_control=False)),
                (self.escorts, self.model.escorts(site, side)),
            ):
                for uid, name, origin, distance, _ in aircraft:
                    AirQMInterdictionDialog.add_option(roster, uid, f"{name} · {view.mapped_hex_reference(origin)} · {distance} hexes")
        self.post.setEnabled(bool(self.attackers.count()))
        self.feedback.setText("" if self.post.isEnabled() else "No ready interceptors can reach this contact.")

    def record(self):
        marker, delivery = self.delivery.currentData()
        try:
            self.model.record_fighters(marker, delivery, self.contact.currentData(),
                                       attackers=AirQMInterdictionDialog.checked(self.attackers),
                                       escorts=AirQMInterdictionDialog.checked(self.escorts),
                                       recipient_order=self.order(self.recipients), aircraft_order=self.order(self.transports),
                                       ruling=self.ruling.text())
        except ValueError as error:
            self.feedback.setText(str(error))
            return
        self.accept()
