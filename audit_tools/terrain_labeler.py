"""Standalone human labeling; writes only isolated audit labels, never live maps."""
import argparse, json, os, time
from pathlib import Path
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QDialog, QScrollArea, QComboBox, QLineEdit, QMessageBox
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt

ROOT = Path('audits/20261109/terrain')

def save_labels(path, data):
    path = Path(path)
    if path.exists():
        path.with_suffix('.json.bak').write_bytes(path.read_bytes())
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    os.replace(temporary, path)

class Labeler(QWidget):
    def __init__(self, root=ROOT, review_other=False, unanswered_only=False):
        super().__init__()
        root=Path(root).resolve()
        self.root = root
        self.queue = json.loads((root/'review_queue.json').read_text())
        self.path = root/'human_labels.json'
        self.answers = json.loads(self.path.read_text()) if self.path.exists() else {}
        if review_other:
            self.queue=[z for z in self.queue if self.answers.get(z['queue_id'],{}).get('label') in ['Other','Mixed','Unsure']]
        if unanswered_only:
            self.queue=[z for z in self.queue if not self.answers.get(z['queue_id'],{}).get('label')]
        if not self.queue:raise ValueError('No matching questions in this batch.')
        self.index = 0
        self.setWindowTitle('Terrain review — isolated labels')
        outer=QVBoxLayout(self);scroll=QScrollArea();scroll.setWidgetResizable(True);outer.addWidget(scroll)
        body=QWidget();layout=QVBoxLayout(body);scroll.setWidget(body)
        self.saved_status=QLabel();self.saved_status.setWordWrap(True);outer.addWidget(self.saved_status)
        self.resize(1120,850)
        self.title = QLabel(); layout.addWidget(self.title)
        pictures = QHBoxLayout(); layout.addLayout(pictures)
        self.picture = QLabel(); pictures.addWidget(self.picture)
        self.context = QLabel(); pictures.addWidget(self.context)
        instructions = QLabel('Classify the visible land texture. Background/desert is separate; leave Unknown if unclear.\nThe magenta outline marks the target. Add fills the specific-terrain field; Save answer / details saves it.\nA single specific terrain determines its broad answer for a new hex; multiple details save as Mixed. Existing broad answers are retained.')
        instructions.setWordWrap(True); layout.addWidget(instructions)
        if (root/'terrain-reference.png').exists():
            reference_button=QPushButton('Show UICFB p4 terrain key')
            reference_button.clicked.connect(self.show_reference); layout.addWidget(reference_button)
        self.background = 'Unknown'
        background_row = QHBoxLayout(); layout.addLayout(background_row)
        background_row.addWidget(QLabel('Background:'))
        for name in ['Unknown', 'Desert', 'Not desert']:
            button = QPushButton(name); button.clicked.connect(lambda checked=False, value=name: self.set_background(value)); background_row.addWidget(button)
        self.status = QLabel(); layout.addWidget(self.status)
        detail_row=QHBoxLayout();layout.addLayout(detail_row)
        detail_row.addWidget(QLabel('Optional specific terrain:'))
        self.detail_choice=QComboBox()
        from maps.terrain_editor import terrain_types
        self.detail_choice.addItems(terrain_types);detail_row.addWidget(self.detail_choice)
        add=QPushButton('Add');add.clicked.connect(self.add_detail);detail_row.addWidget(add)
        self.details=QLineEdit();self.details.setPlaceholderText('Comma-separated, e.g. Salt Marsh or Hills, Woods');layout.addWidget(self.details)
        self.notes=QLineEdit();self.notes.setPlaceholderText('Optional notes / uncertainty');layout.addWidget(self.notes)
        self.save_button=QPushButton('Save answer / details');self.save_button.clicked.connect(self.save_details);layout.addWidget(self.save_button)
        row = QHBoxLayout(); layout.addLayout(row)
        for label in ['Clear', 'Steppe', 'Swamp', 'Other', 'Mixed', 'Unsure']:
            button = QPushButton(label); button.clicked.connect(lambda checked=False, x=label: self.record(x)); row.addWidget(button)
        nav = QHBoxLayout(); layout.addLayout(nav)
        for text, delta in [('Previous', -1), ('Skip / Next', 1)]:
            button = QPushButton(text); button.clicked.connect(lambda checked=False, d=delta: self.move(d)); nav.addWidget(button)
        self.show_crop()

    def show_crop(self):
        z = self.queue[self.index]
        self.title.setText(f"{self.index+1}/{len(self.queue)} | {z['key']} | {z['hex_id']} | {z['split']}")
        pix = QPixmap(z['crop'])
        self.picture.setPixmap(pix.scaled(pix.width()*3, pix.height()*3, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        self.context.clear()
        if z.get('context'):
            self.context.setPixmap(QPixmap(z['context']).scaled(520,520,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))
        self.background = self.answers.get(z['queue_id'], {}).get('background', 'Unknown')
        self.details.setText(', '.join(self.answers.get(z['queue_id'],{}).get('terrain_details',[])))
        self.notes.setText(self.answers.get(z['queue_id'],{}).get('notes',''))
        old = self.answers.get(z['queue_id'], {}).get('label', 'unanswered')
        self.status.setText(f'Current answer: {old}. Background: {self.background}. Choose Mixed when one texture is misleading.')
        self.started = time.perf_counter()
        self.update_saved_status()

    def update_saved_status(self, message=''):
        count=sum(bool(self.answers.get(z['queue_id'],{}).get('label')) for z in self.queue)
        self.saved_status.setText(f'{message} Saved {count}/{len(self.queue)} in this view.\n{self.path}')

    def record(self, label, advance=True):
        z = self.queue[self.index]
        # Merge from disk so another open window cannot erase different hex answers.
        try:latest=json.loads(self.path.read_text()) if self.path.exists() else {}
        except (OSError,ValueError) as error:
            QMessageBox.critical(self,'Answers could not be read',str(error));return False
        old = latest.get(z['queue_id'], {})
        latest[z['queue_id']] = {**old, 'key': z['key'], 'label': label,
            'status': 'confirmed' if label in ['Clear', 'Steppe', 'Swamp'] else 'needs_review',
            'seconds': old.get('seconds',0) if not advance and old.get('label') else round(time.perf_counter()-self.started, 3), 'mode': 'manual', 'split': z['split'], 'background': self.background,
            'terrain_details':list(dict.fromkeys(v.strip() for v in self.details.text().split(',') if v.strip())), 'notes':self.notes.text()}
        try:save_labels(self.path, latest)
        except OSError as error:
            QMessageBox.critical(self,'Answer was NOT saved',str(error));return False
        self.answers=latest
        self.details.setText(', '.join(latest[z['queue_id']]['terrain_details']))
        message=f"Saved {z['queue_id']} as {label}."
        if advance:self.move(1)
        else:self.status.setText(message)
        self.update_saved_status(message)
        return True

    def add_detail(self):
        values=[v.strip() for v in self.details.text().split(',') if v.strip()]
        if self.detail_choice.currentText() not in values:values.append(self.detail_choice.currentText())
        self.details.setText(', '.join(values))

    def save_details(self):
        old=self.answers.get(self.queue[self.index]['queue_id'],{}).get('label')
        details=list(dict.fromkeys(v.strip() for v in self.details.text().split(',') if v.strip()))
        if old:label=old
        elif len(details)>1:label='Mixed'
        elif details:label=details[0] if details[0] in ['Clear','Steppe','Swamp'] else 'Other'
        else:
            self.status.setText('Choose a specific terrain or a broad answer (Unsure is valid).');return False
        return self.record(label,advance=False)

    def move(self, delta):
        # Save edited details on navigation rather than silently throwing them away.
        current=self.answers.get(self.queue[self.index]['queue_id'],{})
        edited=(self.details.text()!=', '.join(current.get('terrain_details',[])) or self.notes.text()!=current.get('notes','') or self.background!=current.get('background','Unknown'))
        if edited:
            if not self.save_details():return
        self.index = max(0, min(len(self.queue)-1, self.index+delta)); self.show_crop()

    def set_background(self, value):
        self.background = value
        self.status.setText(f'Background selected: {value}. Choose a texture button to save both answers.')

    def show_reference(self):
        dialog=QDialog(self); dialog.setWindowTitle('UICFB page 4 — original terrain key')
        layout=QVBoxLayout(dialog); scroll=QScrollArea(); layout.addWidget(scroll)
        label=QLabel(); label.setPixmap(QPixmap(str(self.root/'terrain-reference.png'))); scroll.setWidget(label)
        dialog.resize(940,750); dialog.exec()

    def closeEvent(self,event):
        current=self.answers.get(self.queue[self.index]['queue_id'],{})
        edited=(self.details.text()!=', '.join(current.get('terrain_details',[])) or self.notes.text()!=current.get('notes','') or self.background!=current.get('background','Unknown'))
        if edited:
            choice=QMessageBox.question(self,'Unsaved answer details','Save the current details before closing?',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Save)
            if choice==QMessageBox.StandardButton.Cancel or (choice==QMessageBox.StandardButton.Save and not self.save_details()):
                event.ignore();return
        event.accept()

if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--batch', type=Path, default=ROOT)
    filters=parser.add_mutually_exclusive_group();filters.add_argument('--review-other',action='store_true');filters.add_argument('--unanswered-only',action='store_true');args=parser.parse_args()
    app = QApplication([])
    try:window = Labeler(args.batch,review_other=args.review_other,unanswered_only=args.unanswered_only)
    except ValueError as error:
        if str(error)!='No matching questions in this batch.':raise
        QMessageBox.information(None,'Nothing left in this view','There are no matching unanswered/review questions. Your saved answers are retained.')
        raise SystemExit(0)
    window.show(); app.exec()
