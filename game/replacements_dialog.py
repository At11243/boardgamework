"""Ground replacement review in Turn Sequence."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from game.ground_replacements import GroundReplacements, group_loss_basis, suggested_loss_basis, validate_loss_group
from rules.national_operations import ACTIVE_OPERATIONS_SRP
from rules.replacements import BRANCHES, CARRIED_REDUCED, FINNISH_EQUIPMENT, NATIONAL_SRP_POOL, combat_credit, rebuild_cost, serialized
from rules.sides import nationality_key
from rules.turn_sequence import phasing_side


def summarize(values):
    return "   ".join(f"{label} {values[key]}" for label, key in zip(("Inf", "Arm", "Art", "Heavy Arm"), BRANCHES))


class GroundReplacementsDialog(QDialog):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ground Replacements")
        self.resize(720, 480)
        self.campaign = GroundReplacements(view)
        self.theatre = ""
        layout = QVBoxLayout(self)
        note = QLabel("R16a 16.A.2–3, printed pp131–132 / PDF pp133–134 · C16 p13 (printed and PDF)")
        note.setWordWrap(True)
        layout.addWidget(note)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        review_tab, rebuild_tab = QWidget(), QWidget()
        tabs.addTab(review_tab, "Pending losses")
        tabs.addTab(rebuild_tab, "Rebuild")
        self.pending, self.candidates, self.pools = QListWidget(), QListWidget(), QListWidget()
        pool_tab = QWidget()
        pools_layout = QVBoxLayout(pool_tab)
        pools_layout.addWidget(self.pools)
        self.donate_button = QPushButton("Donate From Selected Pool…")
        self.receipt_button = QPushButton("Receive Scheduled SRPs…")
        self.finnish_capture = QPushButton("Claim Captured Soviet Equipment…")
        self.ship_button = QPushButton("Deliver From National Pool…")
        self.donate_button.setEnabled(False)
        self.ship_button.setEnabled(False)
        pools_layout.addWidget(self.receipt_button)
        pools_layout.addWidget(self.finnish_capture)
        pools_layout.addWidget(self.ship_button)
        pools_layout.addWidget(self.donate_button)
        tabs.addTab(pool_tab, "Replacement pools")
        self.review_button = QPushButton("Review Selected Loss…")
        self.review_group_button = QPushButton("Review Selected Losses Together…")
        self.pending.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.review_error = QLabel()
        self.review_error.setWordWrap(True)
        self.rebuild_button = QPushButton("Rebuild Selected Unit…")
        self.transfer_button = QPushButton("Transfer Selected Dead Pile Entry…")
        self.priority_note = QLabel()
        self.priority_note.setWordWrap(True)
        for tab, listing, button, note in (
            (review_tab, self.pending, self.review_button,
             "Review combat-time isolation, regular status and national rules. Unreviewed losses stay pending."),
            (rebuild_tab, self.candidates, self.rebuild_button,
             "Select the arrival hex on the map before opening this dialog. Reduced units stay on their current hex."),
        ):
            column = QVBoxLayout(tab)
            reminder = QLabel(note)
            reminder.setWordWrap(True)
            column.addWidget(reminder)
            if tab is rebuild_tab:
                column.addWidget(self.priority_note)
            column.addWidget(listing)
            column.addWidget(button)
            if tab is rebuild_tab:
                column.addWidget(self.transfer_button)
            else:
                column.addWidget(self.review_group_button)
                column.addWidget(self.review_error)
        self.review_button.clicked.connect(self.review)
        self.review_group_button.clicked.connect(self.review_group)
        self.pending.itemSelectionChanged.connect(
            lambda: self.review_group_button.setEnabled(len(self.pending.selectedItems()) > 1))
        self.rebuild_button.clicked.connect(self.rebuild)
        self.pending.currentRowChanged.connect(lambda row: self.review_button.setEnabled(row >= 0))
        self.candidates.currentItemChanged.connect(self.select_rebuild)
        self.transfer_button.clicked.connect(self.transfer_dead)
        self.pending.itemDoubleClicked.connect(lambda _: self.review())
        self.candidates.itemDoubleClicked.connect(lambda _: self.rebuild())
        self.pools.currentItemChanged.connect(self.select_pool)
        self.donate_button.clicked.connect(self.donate)
        self.receipt_button.clicked.connect(lambda: self.production())
        self.finnish_capture.clicked.connect(self.claim_finnish_equipment)
        self.ship_button.clicked.connect(self.ship)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    @staticmethod
    def add_row(listing, loss_id, title, tooltip):
        item = QListWidgetItem(title)
        item.setData(Qt.ItemDataRole.UserRole, loss_id)
        item.setToolTip(tooltip)
        listing.addItem(item)

    def refresh(self):
        self.finnish_capture.setVisible(bool(self.campaign.finnish_equipment_choices()))
        self.pools.clear()
        self.pending.clear()
        self.candidates.clear()
        self.review_button.setEnabled(False)
        self.review_group_button.setEnabled(False)
        self.rebuild_button.setEnabled(False)
        self.transfer_button.setEnabled(False)
        balances, posts, rebuilt = self.campaign.ledger()
        self.posts, self.rebuilt = posts, rebuilt
        self.losses = self.campaign.losses()
        self.carried = self.campaign.carried_priority_losses(self.losses, posts, rebuilt)
        priority = self.campaign.political_priority(self.losses, posts, rebuilt)
        self.priority_note.setVisible(bool(priority))
        self.priority_note.setText("German Political Reliability · Rebuild first: " + ", ".join(sorted(set(priority.values()))))
        ready = self.campaign.ready_to_rebuild(self.losses, posts, rebuilt)
        for key, loss in self.losses.items():
            name = loss["change"]["before"]["name"]
            kind = "Eliminated" if loss["change"]["after"] is None else "Reduced"
            if key not in posts:
                self.add_row(self.pending, key, f"{name} · {kind} · {loss['description']}", loss["description"])
            elif key in ready:
                if key in rebuilt:
                    kind = "Reduced"
                if posts[key][0]["penal"] and kind == "Eliminated":
                    kind = f"Penal return from Game Turn {loss['window'][0] + 2}"
                self.add_row(self.candidates, key, f"{name} · {kind} · {posts[key][0]['theatre']}", loss["description"])
        for key, loss in self.carried.items():
            name = loss["change"]["before"]["name"]
            self.add_row(self.candidates, key, f"{name} · Carried reduced priority formation", loss["description"])
        side = phasing_side(self.campaign.view.turn_state)
        for (owner, nation, service, theatre), pool in sorted(balances.items()):
            if owner == side:
                self.add_row(self.pools, (owner, nation, service, theatre),
                             f"{theatre} · {nation} · {service}    {summarize(pool)}", service)
        if not self.pools.count():
            self.pools.addItem("No ground SRPs have been posted for this side.")

    def review(self):
        item = self.pending.currentItem()
        if item:
            key = tuple(item.data(Qt.ItemDataRole.UserRole))
            dialog = ReviewGroundLossDialog(self.campaign, key, self.losses[key], self.theatre, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.theatre = dialog.theatre.text().strip()
                self.refresh()

    def review_group(self):
        self.review_error.clear()
        group = {tuple(item.data(Qt.ItemDataRole.UserRole)): self.losses[tuple(item.data(Qt.ItemDataRole.UserRole))]
                 for item in self.pending.selectedItems()}
        try:
            validate_loss_group(group)
        except ValueError as error:
            self.review_error.setText(str(error))
            return
        key, first = next(iter(group.items()))
        dialog = ReviewGroundLossDialog(self.campaign, key, first, self.theatre, self, group=group)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.theatre = dialog.theatre.text().strip()
            self.refresh()

    def rebuild(self):
        item = self.candidates.currentItem()
        if item:
            key = tuple(item.data(Qt.ItemDataRole.UserRole))
            loss = self.carried[key] if key in self.carried else self.losses[key]
            dialog = RebuildGroundUnitDialog(self.campaign, key, loss, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()

    def select_rebuild(self, item, _previous):
        self.rebuild_button.setEnabled(item is not None)
        key = tuple(item.data(Qt.ItemDataRole.UserRole)) if item else None
        posted = self.posts.get(key)
        self.transfer_button.setEnabled(bool(
            posted and not posted[0]["penal"] and key not in self.rebuilt and posted[1]["after"] is None))

    def transfer_dead(self):
        item = self.candidates.currentItem()
        if item is None:
            return
        key = tuple(item.data(Qt.ItemDataRole.UserRole))
        dialog = QDialog(self)
        dialog.setWindowTitle("Transfer Dead Pile Entry")
        form = QFormLayout(dialog)
        destination, evidence = QLineEdit(), QLineEdit()
        form.addRow("Receiving theatre", destination)
        form.addRow("Reviewed receiving dead pile", evidence)
        error = QLabel()
        error.setWordWrap(True)
        form.addRow(error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)

        def transfer():
            try:
                self.campaign.transfer_dead(key, destination.text(), evidence.text())
            except ValueError as issue:
                error.setText(str(issue))
                return
            dialog.accept()

        buttons.accepted.connect(transfer)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def select_pool(self, item, _previous):
        scope = item.data(Qt.ItemDataRole.UserRole) if item else None
        national = bool(scope and scope[3] == NATIONAL_SRP_POOL)
        self.ship_button.setEnabled(national)
        self.donate_button.setEnabled(bool(scope and not national and set(self.campaign.friendly_nations()) - {scope[1]}))

    def production(self, scope=None):
        if GroundProductionDialog(self.campaign, scope, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def claim_finnish_equipment(self):
        if FinnishEquipmentDialog(self.campaign, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def ship(self):
        item = self.pools.currentItem()
        if item and (scope := item.data(Qt.ItemDataRole.UserRole)):
            self.production(tuple(scope))

    def donate(self):
        item = self.pools.currentItem()
        if item and (scope := item.data(Qt.ItemDataRole.UserRole)):
            dialog = DonateGroundSRPsDialog(self.campaign, tuple(scope), self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()


class FinnishEquipmentDialog(QDialog):
    def __init__(self, campaign, parent=None):
        super().__init__(parent)
        self.campaign = campaign
        self.setWindowTitle("Claim Captured Soviet Equipment")
        form = QFormLayout(self)
        self.casualty = QComboBox()
        for key, (name, category, _) in campaign.finnish_equipment_choices().items():
            armour, artillery = FINNISH_EQUIPMENT[category]
            self.casualty.addItem(f"{name} · {armour} Armour, {artillery} Artillery SRP", key)
        self.theatre, self.ruling = QLineEdit(), QLineEdit()
        form.addRow("Isolated Soviet defender", self.casualty)
        form.addRow("Receiving Finnish theatre", self.theatre)
        form.addRow("Capture evidence", self.ruling)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.record)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def record(self):
        try:
            self.campaign.claim_finnish_equipment(self.casualty.currentData(), self.theatre.text(), self.ruling.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.accept()


class GroundProductionDialog(QDialog):
    def __init__(self, campaign, scope, parent=None):
        super().__init__(parent)
        self.campaign, self.scope = campaign, scope
        self.setWindowTitle("Deliver Scheduled SRPs" if scope else "Receive Scheduled SRPs")
        form = QFormLayout(self)
        note = QLabel("Enter a completed transport and its charged capacity. One SRP is one SP of cargo before transport modifiers. "
                      "Armour is motorised. Armour and Artillery have heavy equipment. Overseas deliveries need a port supply terminal."
                      if scope else "Use the national OB or Replacement Schedule. Enter one due row at its exact fractional values.")
        note.setWordWrap(True)
        form.addRow(note)
        self.reference, self.ruling = QLineEdit(), QLineEdit()
        if scope:
            form.addRow(QLabel(f"{scope[1]} · {scope[2]}"))
            self.theatre = QLineEdit()
            form.addRow("Receiving theatre", self.theatre)
            self.mode = QComboBox()
            for mode in ("Rail", "Sea", "Air"):
                self.mode.addItem(mode, mode.lower())
            form.addRow("Transport mode", self.mode)
            self.overseas = QCheckBox("Allocate to the selected overseas port terminal")
            form.addRow(self.overseas)
        else:
            self.nation, self.service = QComboBox(), QLineEdit()
            for key, label in campaign.friendly_nations().items():
                self.nation.addItem(label, key)
            turn = campaign.view.turn_state
            self.due = QLineEdit(f"{turn['year']} {turn['month']} {turn['half']}")
            form.addRow("Nation", self.nation)
            form.addRow("Service", self.service)
            form.addRow("Due date (year month I/II)", self.due)
            self.active_ops = QCheckBox("Use AX-REP monthly allowance and confirm active operations")
            form.addRow(self.active_ops)
        form.addRow("Unique transport manifest line" if scope else "Published source, page and schedule row", self.reference)
        self.basis = {branch: QLineEdit("0") for branch in BRANCHES}
        for branch, field in self.basis.items():
            form.addRow(branch.replace("_", " ").capitalize(), field)
        form.addRow("Delivery and capacity evidence" if scope else "Reviewed schedule and eligibility", self.ruling)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        if not scope:
            self.nation.currentIndexChanged.connect(self.refresh_allowance)
            self.active_ops.toggled.connect(self.refresh_allowance)
            self.refresh_allowance()

    def refresh_allowance(self, *_):
        available = self.nation.currentData() in ACTIVE_OPERATIONS_SRP
        self.active_ops.setVisible(available)
        if not available:
            self.active_ops.setChecked(False)
        for field in (self.reference, *self.basis.values()):
            field.setEnabled(not self.active_ops.isChecked())

    def apply(self):
        basis = {branch: field.text().strip() for branch, field in self.basis.items()}
        ruling = self.ruling.text()
        try:
            if self.scope:
                self.campaign.ship_production(self.scope, theatre=self.theatre.text(), mode=self.mode.currentData(),
                                              overseas=self.overseas.isChecked(), manifest=self.reference.text(),
                                              basis=basis, ruling=ruling)
            else:
                year, month, half = self.due.text().upper().split()
                due = int(year), int(month), half
                nation, service = self.nation.currentData(), self.service.text()
                if self.active_ops.isChecked():
                    self.campaign.receive_active_operations(nation, service, due=due, confirmed=True, ruling=ruling)
                else:
                    self.campaign.receive_production(nation, service, reference=self.reference.text(),
                                                     due=due, basis=basis, ruling=ruling)
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.accept()


class DonateGroundSRPsDialog(QDialog):
    def __init__(self, campaign, scope, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Donate Ground SRPs")
        self.campaign, self.scope = campaign, scope
        form = QFormLayout(self)
        form.addRow(QLabel(f"Same theatre: {scope[3]} · R16a 16.A.2.e, printed p132 / PDF p134"))
        donor = self.campaign.ledger()[0][scope]
        form.addRow(QLabel(f"Available from {scope[1]} · {scope[2]}    {summarize(donor)}"))
        self.recipient = QComboBox()
        self.recipient.addItem("Choose a friendly nation", None)
        for key, name in sorted(campaign.friendly_nations().items()):
            if key != scope[1]:
                self.recipient.addItem(name, key)
        form.addRow("Recipient", self.recipient)
        self.service, self.armour, self.artillery, self.ruling = QLineEdit(), QLineEdit("0"), QLineEdit("0"), QLineEdit()
        for label, field in (("Recipient service pool", self.service), ("Armour SRPs", self.armour),
                             ("Artillery SRPs", self.artillery), ("Player ruling / evidence", self.ruling)):
            form.addRow(label, field)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.confirm = buttons.addButton("Confirm Donation", QDialogButtonBox.ButtonRole.AcceptRole)
        self.confirm.clicked.connect(self.apply)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def apply(self):
        basis = {"infantry": "0", "armour": self.armour.text(), "artillery": self.artillery.text(), "heavy_armour": "0"}
        try:
            self.campaign.donate(self.scope, recipient=self.recipient.currentData(),
                                 service=self.service.text(), basis=basis, ruling=self.ruling.text())
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.accept()


class ReplacementForm(QDialog):
    def __init__(self, campaign, key, loss, parent):
        super().__init__(parent)
        self.campaign, self.key = campaign, key
        before = loss["change"]["before"]
        self.setWindowTitle(before["name"])
        self.resize(620, 440)
        self.form = QFormLayout(self)
        self.add_note(f"{loss['description']} · Game Turn {loss['window'][0]} · {loss['nation'] or 'Nation pending'}")
        if loss["needs_definition"]:
            self.add_note("Pending a verified ground counter definition and campaign nationality.")
        self.basis = {}

    def add_note(self, text):
        note = QLabel(text)
        note.setWordWrap(True)
        self.form.addRow(note)

    def add_basis(self, label, suggested):
        self.add_note(label)
        for branch in BRANCHES:
            field = QLineEdit(suggested.get(branch, "0" if branch == "heavy_armour" else ""))
            field.textChanged.connect(self.update_total)
            self.form.addRow(branch.replace("_", " ").capitalize(), field)
            self.basis[branch] = field

    def basis_values(self):
        return {branch: field.text().strip() for branch, field in self.basis.items()}

    def finish_form(self, action):
        self.ruling = QLineEdit()
        self.form.addRow("Player ruling / evidence", self.ruling)
        self.total = QLabel()
        self.total.setWordWrap(True)
        self.form.addRow(self.total)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.form.addRow(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.confirm = buttons.addButton(action, QDialogButtonBox.ButtonRole.AcceptRole)
        self.confirm.clicked.connect(self.apply_ruling)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)
        self.update_total()

    def update_total(self):
        if not hasattr(self, "total"):
            return
        try:
            self.total.setText(summarize(self.calculate()))
        except ValueError as error:
            self.total.setText(str(error))

    def apply_ruling(self):
        try:
            if self.apply() is False:
                return
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.accept()


class ReviewGroundLossDialog(ReplacementForm):
    def __init__(self, campaign, key, loss, theatre="", parent=None, *, group=None):
        super().__init__(campaign, key, loss, parent)
        self.group = group
        if group:
            self.setWindowTitle("Review Ground Losses Together")
        self.disposition = loss["disposition"]
        labels = {
            "interned": "German internment under the Finnish armistice. No combat SRPs or political cost.",
            "review_required": "Review regular status and replacement isolation at the start of combat (15.H.1.b).",
            "isolated": "No combat SRPs. The unit lacked a LOS in its Combat review (15.H.1.b and 16.A.3).",
            "air_supply_isolated": "Air supply preserves Infantry SRPs for an isolated elimination. Review whether a friendly airbase was within the unit’s ground MSR (15.D.4.c).",
            "annihilated": "Annihilation gives no combat SRPs. Review OB eligibility for rebuilding separately.",
            "attacker_advanced": "Defender vacated and the attacker advanced. The default is no credit.",
            "retreat_stacking": "Forced overstack loss in retreat. Credit the branch loss directly (10.G.2.a.iii).",
            "mixed_retreat": "Mixed retreat losses. Enter the final branch credit after ruling on each cause.",
            "escort_partial": "Partial success on a commando-assisted retreat. The loss qualifies for combat replacements (10.L.11.d).",
        }
        detail = labels[self.disposition]
        if self.disposition == "review_required" and loss.get("combat_isolation") == "LOS":
            detail = "Combat Orders recorded an open replacement LOS. Review regular status and the applicable replacement rate."
        if group:
            self.add_note(detail)
        else:
            self.add_note(f"Actual loss in the combat record: {loss['actual'] if loss['actual'] is not None else 'requires review'} SP. "
                          + detail)
        self.service, self.theatre = QLineEdit(loss["service"]), QLineEdit(theatre)
        self.form.addRow("Service pool", self.service)
        self.form.addRow("Theatre", self.theatre)
        self.mode = QComboBox()
        choices = {
            "interned": (("No credit · interned", "excluded"),),
            "review_required": (("Choose an eligibility ruling", None), ("Eligible · standard or national rate", "standard"),
                                ("Ineligible · no credit", "excluded")),
            "isolated": (("No credit · isolated", "excluded"),),
            "air_supply_isolated": (("Review the airbase connection", None),
                                    ("No friendly airbase within MSR · half Infantry credit", "air_supply_half"),
                                    ("Friendly airbase within MSR · full Infantry credit", "air_supply_base")),
            "annihilated": (("No credit · annihilated", "excluded"),),
            "attacker_advanced": (("No credit · attacker advanced", "excluded"),
                                  ("Optional 25% of standard credit in Infantry", "quarter")),
            "retreat_stacking": (("Direct retreat stacking credit", "direct"),),
            "mixed_retreat": (("Reviewed split · enter the final branch credit", "reviewed_split"),),
            "escort_partial": (("Ordinary combat replacement credit", "standard"),),
        }
        for label, value in choices[self.disposition]:
            self.mode.addItem(label, value)
        self.form.addRow("Credit method", self.mode)
        penal_default = loss["definition"].get("unit_type") in ("Penal", "Penal Security")
        self.divisor = QLineEdit("8" if penal_default else "4" if loss["nation"] == "united kingdom" else "3")
        self.share = QLineEdit("1")
        self.form.addRow("Rate divisor (review P&E)", self.divisor)
        self.form.addRow("Eligible share (review any Air LOS)", self.share)
        self.replaceable = QComboBox()
        self.replaceable.addItem("Review the order of battle", None)
        self.replaceable.addItem("Eligible to rebuild", True)
        self.replaceable.addItem("Permanent loss / ineligible to rebuild", False)
        self.form.addRow("Unit return", self.replaceable)
        self.penal = QCheckBox("Penal unit under 10.E.4 (eliminated unit returns in one month)")
        self.penal.setChecked(penal_default)
        self.form.addRow(self.penal)
        if group:
            self.add_note("Review the suggested C16 branch quantities for each casualty. Post individually if a quantity or rule differs.")
            listing = QListWidget()
            for item in group.values():
                basis = suggested_loss_basis(item)
                values = summarize(basis) if basis else "Branch quantities need individual review if credit applies"
                listing.addItem(f"{item['change']['before']['name']} · {values}")
            self.form.addRow(listing)
        else:
            suggested = suggested_loss_basis(loss) if self.disposition != "mixed_retreat" else {}
            basis_label = ("Enter the final SRPs for each branch after resolving each retreat cause."
                           if self.disposition == "mixed_retreat" else "Review the branch SP actually lost under C16.")
            self.add_basis(basis_label + " Enter exact fractions and explicit zeros.", suggested)
        self.finish_form("Post Group" if group else "Post Loss Review")
        self.mode.currentIndexChanged.connect(self.update_total)
        self.divisor.textChanged.connect(self.update_total)
        self.share.textChanged.connect(self.update_total)

    def calculate(self):
        if self.group:
            total = dict.fromkeys(BRANCHES, 0)
            mode = self.mode.currentData()
            for loss in self.group.values():
                credit = combat_credit(group_loss_basis(loss, mode), mode, self.divisor.text(),
                                       self.share.text(), self.disposition)
                for branch, amount in credit.items():
                    total[branch] += amount
            return total
        return combat_credit(self.credit_basis(), self.mode.currentData(), self.divisor.text(),
                             self.share.text(), self.disposition)

    def credit_basis(self):
        return dict.fromkeys(BRANCHES, "0") if self.mode.currentData() == "excluded" else self.basis_values()

    def apply(self):
        if self.group:
            self.campaign.post_group(self.group, service=self.service.text(), theatre=self.theatre.text(),
                                     divisor=self.divisor.text(), share=self.share.text(), mode=self.mode.currentData(),
                                     replaceable=self.replaceable.currentData(), penal=self.penal.isChecked(),
                                     ruling=self.ruling.text())
            return
        self.campaign.post(self.key, service=self.service.text(), theatre=self.theatre.text(), basis=self.credit_basis(),
                           divisor=self.divisor.text(), share=self.share.text(), mode=self.mode.currentData(),
                           replaceable=self.replaceable.currentData(), penal=self.penal.isChecked(), ruling=self.ruling.text())


class RebuildGroundUnitDialog(ReplacementForm):
    def __init__(self, campaign, key, loss, parent=None):
        super().__init__(campaign, key, loss, parent)
        balances, posts, _ = campaign.ledger()
        self.carried_pool = None
        if key[0] == CARRIED_REDUCED:
            self.carried_pool = QComboBox()
            identity = "axis", "germany", nationality_key(loss["service"])
            for scope, balance in sorted(balances.items()):
                if scope[:3] == identity and scope[3] != NATIONAL_SRP_POOL:
                    self.carried_pool.addItem(f"{scope[3]} · {summarize(balance)}", scope)
            self.form.addRow("German service theatre pool", self.carried_pool)
            post = {"nation": "germany", "penal": False}
        else:
            post = posts[key][0]
            scope = tuple(post[field] for field in ("side", "nation", "service", "theatre"))
            self.add_note(f"Pool {post['theatre']} · {post['service']}    {summarize(balances[scope])}")
        self.live = campaign.view.units.get(key[1])
        self.penal = not self.live and post["penal"]
        hex_key = self.live["hex_key"] if self.live else campaign.view.selected_hex_key
        location = campaign.view.hex_reference(hex_key) if hex_key else "No map hex selected"
        self.add_note(f"Placement: {location}. "
                      + ("Record the start-of-Initial-Phase LOS to a replacement source. "
                         "In EZOI the hex needs at least 2 SRP of friendly non-support units."
                         if self.live else "Record the OB arrival location and any overseas port supply terminal allocation."))
        self.target = QComboBox()
        self.target.addItem("Full strength")
        if not self.live and not self.penal:
            self.target.addItem("Reduced")
        self.form.addRow("Rebuild to", self.target)
        self.heavy_class = QComboBox()
        for label, value in (("Ordinary branches", "none"), ("German Heavy Armour battalion", "battalion"),
                             ("German fully motorised MA 16 Panzer division", "panzer16")):
            self.heavy_class.addItem(label, value)
        self.heavy = QLineEdit("0")
        self.use_local_factory = QCheckBox("Use matching isolated factory output with a direct supply route")
        if self.penal:
            self.add_note(f"Free Penal return from Game Turn {loss['window'][0] + 2} under 10.E.4.")
            self.heavy_class.hide()
            self.heavy.hide()
        else:
            self.form.addRow("Heavy Armour class", self.heavy_class)
            self.form.addRow("Heavy Armour SRP substituted", self.heavy)
            if post["nation"] == "soviet union":
                self.form.addRow(self.use_local_factory)
            self.add_basis("Review the full-strength unit cost. C16 halves the cost for a single strength step.",
                           serialized(loss["price"]) if loss["price"] is not None else {})
        self.finish_form("Confirm Rebuild")
        self.target.currentIndexChanged.connect(self.update_total)
        self.heavy_class.currentIndexChanged.connect(self.update_total)
        self.heavy.textChanged.connect(self.update_total)
        self.nation = post["nation"]
        if self.carried_pool is not None and not self.carried_pool.count():
            self.confirm.setEnabled(False)
            self.error.setText("This formation's service needs a recorded theatre pool.")
        self.update_total()

    def calculate(self):
        if self.penal or not hasattr(self, "nation"):
            return dict.fromkeys(BRANCHES, 0)
        step = ("reduced_to_full" if self.live else "dead_to_full" if self.target.currentText() == "Full strength"
                else "dead_to_reduced")
        return rebuild_cost(self.basis_values(), step, self.heavy.text(), self.heavy_class.currentData(), self.nation)

    def apply(self):
        scope = self.carried_pool.currentData() if self.carried_pool is not None else None
        arrival = None
        if not self.live:
            from game.arrival_supply_dialog import review_arrival
            from rules.turn_sequence import phasing_side

            view = self.campaign.view
            arrival = review_arrival(view, view.selected_hex_key, phasing_side(view.turn_state), "Ground unit", self,
                                     ruling=self.ruling.text())
            if arrival is None:
                return False
        self.campaign.rebuild(self.key, target_status=self.target.currentText(), basis=self.basis_values(),
                              heavy=self.heavy.text(), heavy_class=self.heavy_class.currentData(), ruling=self.ruling.text(),
                              carried_scope=tuple(scope) if scope else None, arrival=arrival,
                              use_local_factory=self.use_local_factory.isChecked())
