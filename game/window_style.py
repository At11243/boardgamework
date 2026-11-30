"""Visual styling for the desktop campaign window."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QLabel, QVBoxLayout


def rule_dialog_layout(dialog, title):
    dialog.setProperty("ruleDialog", True)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    heading = QLabel(title)
    heading.setObjectName("rule-dialog-heading")
    heading.setWordWrap(True)
    layout.addWidget(heading)
    return layout


def apply_campaign_style(window):
    palette = window.palette()
    colors = {
        "Window": "#252b31", "WindowText": "#f1ece3", "Base": "#1e242a",
        "AlternateBase": "#2c333b", "Text": "#f1ece3", "Button": "#353e47",
        "ButtonText": "#f1ece3", "Highlight": "#3e6275", "HighlightedText": "#ffffff",
        "PlaceholderText": "#b4bbc1", "ToolTipBase": "#f1ece3", "ToolTipText": "#252b31",
        "Link": "#a1d3ec", "BrightText": "#ffffff",
    }
    for role, color in colors.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#9aa3aa"))
    window.setPalette(palette)
    window.setStyleSheet("""
        QMainWindow::separator { background: #353d45; width: 5px; height: 5px; }
        QMainWindow::separator:hover { background: #9f8b60; }
        QMenuBar, QStatusBar { background: #20262c; color: #f1ece3; }
        QMenuBar::item { padding: 6px 10px; background: transparent; }
        QMenuBar::item:selected, QMenu::item:selected { background: #3e6275; color: #ffffff; }
        QMenu { background: #282f36; color: #f1ece3; border: 1px solid #515b64; }
        QStatusBar { padding: 3px 8px; }
        QDockWidget { color: #f1ece3; font-weight: 600; }
        QDockWidget::title { background: #303840; padding: 6px 9px; border-bottom: 1px solid #4b545c; }
        QMainWindow > QTabBar::tab { background: #2b3239; color: #c8ced3; padding: 7px 10px; }
        QMainWindow > QTabBar::tab:selected { color: #f1ece3; background: #39434d; border-bottom: 2px solid #bfa56d; }
        QToolTip { color: #252b31; background: #f1ece3; border: 1px solid #bfa56d; }
        QDialog[ruleDialog="true"] { background: #252b31; }
        QLabel#rule-dialog-heading { color: #f5edde; font-family: 'Georgia'; font-size: 23px; }
        QDialog[ruleDialog="true"] QGroupBox {
            color: #e1c78e; border: 1px solid #49525c; border-radius: 4px; margin-top: 8px; padding-top: 8px;
        }
        QDialog[ruleDialog="true"] QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
        QDialog[ruleDialog="true"] QLabel[ruleResult="true"] {
            color: #f1ece3; background: #303840; border-left: 3px solid #bfa56d; padding: 7px 9px;
        }
        QDialog[ruleDialog="true"] QPlainTextEdit, QDialog[ruleDialog="true"] QListWidget {
            background: #1e242a; color: #f1ece3; border: 1px solid #49525c; border-radius: 3px;
            selection-background-color: #3e6275; selection-color: #ffffff;
        }
        QDialog[ruleDialog="true"] QListWidget::item { padding: 5px 6px; }
        QDialog[ruleDialog="true"] QComboBox, QDialog[ruleDialog="true"] QLineEdit,
        QDialog[ruleDialog="true"] QPushButton, QDialog[ruleDialog="true"] QSpinBox {
            color: #f1ece3; background: #353e47; border: 1px solid #56616c; border-radius: 3px; padding: 5px 8px;
        }
        QDialog[ruleDialog="true"] QComboBox { padding-right: 20px; }
        QDialog[ruleDialog="true"] QPushButton:hover { background: #414c57; }
        QDialog[ruleDialog="true"] QComboBox:disabled, QDialog[ruleDialog="true"] QLineEdit:disabled,
        QDialog[ruleDialog="true"] QPushButton:disabled { color: #a6afb7; }
        QDialog[ruleDialog="true"] QComboBox:focus, QDialog[ruleDialog="true"] QLineEdit:focus,
        QDialog[ruleDialog="true"] QPushButton:focus, QDialog[ruleDialog="true"] QSpinBox:focus { border-color: #e9ca8a; }
        QDialog[ruleDialog="true"] QPushButton[primary="true"] {
            background: #3a5b6e; color: #ffffff; border: 1px solid #7393a4; border-radius: 3px; padding: 6px 12px;
        }
        QDialog[ruleDialog="true"] QPushButton[primary="true"]:hover { background: #486f85; }
        QDialog[ruleDialog="true"] QPushButton[primary="true"]:focus { border-color: #e9ca8a; }
        QDialog[ruleDialog="true"] QPushButton[primary="true"]:disabled {
            background: #303840; color: #a6afb7; border-color: #49525c;
        }
        QWidget#stack-content { background: #252b31; }
        QWidget#stack-content QLabel { color: #f1ece3; }
        QLabel#hex-heading { color: #f5edde; font-family: 'Georgia'; font-size: 24px; }
        QLabel#hex-reference, QLabel#stack-metadata { color: #c3c9ce; }
        QLabel#move-feedback[rejected="true"] {
            color: #f6dca9; background: #40352c; border-left: 3px solid #d7a761; padding: 5px 7px;
        }
        QLabel[stackRole="label"] { color: #c3c9ce; }
        QLabel[stackRole="value"] { color: #f5edde; font-weight: 600; }
        QFrame#hex-summary { background: #2d353d; border: 1px solid #49525c; border-radius: 4px; }
        QListWidget#stack-counters { background: #1e242a; border: 1px solid #49525c; border-radius: 3px; }
        QListWidget#stack-counters::item { padding: 5px 7px; }
        QListWidget#stack-counters::item:selected { background: #3e6275; color: #ffffff; }
        QWidget#turn-panel { background: #252b31; }
        QLabel#turn-calendar { color: #f5edde; font-family: 'Georgia'; font-size: 24px; }
        QLabel#turn-metadata { color: #c3c9ce; }
        QLabel#turn-phase { color: #e1c78e; font-weight: 600; }
        QLabel#turn-step { color: #f5edde; font-size: 16px; font-weight: 600; }
        QFrame#turn-current { background: #2d353d; border: 1px solid #49525c; border-left: 3px solid #bfa56d; border-radius: 4px; }
        QWidget#turn-panel QGroupBox {
            color: #e0d7c9; border: 1px solid #49525c; border-radius: 4px; margin-top: 8px; padding-top: 7px;
        }
        QWidget#turn-panel QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
        QListWidget#turn-reminders { background: #1e242a; border: 1px solid #49525c; border-radius: 3px; }
        QListWidget#turn-reminders::item { padding: 3px 6px; }
        QListWidget#turn-reminders::item:selected { background: #3e6275; color: #ffffff; }
        QWidget#history-panel { background: #252b31; }
        QLabel#history-metadata { color: #c3c9ce; }
        QLabel#history-detail-heading { color: #e1c78e; font-weight: 600; }
        QListWidget#history-list, QPlainTextEdit#history-details {
            background: #1e242a; color: #f1ece3; border: 1px solid #49525c; border-radius: 3px;
        }
        QListWidget#history-list::item { padding: 5px 7px; border-bottom: 1px solid #353d45; }
        QListWidget#history-list::item:selected { background: #3e6275; color: #ffffff; }
        QWidget#history-panel QSplitter::handle { background: #353d45; height: 4px; }
        QWidget#history-panel QSplitter::handle:hover { background: #9f8b60; }
        QWidget#stack-inspector QPushButton, QWidget#stack-inspector QComboBox, QWidget#turn-panel QPushButton,
        QWidget#history-panel QPushButton {
            color: #f1ece3; background: #353e47; border: 1px solid #56616c; border-radius: 3px; padding: 5px 8px;
        }
        QWidget#stack-inspector QComboBox { padding-right: 20px; }
        QWidget#stack-inspector QPushButton:hover, QWidget#turn-panel QPushButton:hover,
        QWidget#history-panel QPushButton:hover { background: #414c57; }
        QWidget#stack-inspector QPushButton:focus, QWidget#stack-inspector QComboBox:focus,
        QWidget#turn-panel QPushButton:focus, QWidget#history-panel QPushButton:focus,
        QListWidget#history-list:focus, QPlainTextEdit#history-details:focus { border-color: #e9ca8a; }
        QWidget#stack-inspector QPushButton:disabled, QWidget#stack-inspector QComboBox:disabled,
        QWidget#turn-panel QPushButton:disabled, QWidget#history-panel QPushButton:disabled { color: #a6afb7; }
        QWidget#stack-inspector QPushButton[primary="true"], QWidget#turn-panel QPushButton[primary="true"] {
            background: #3a5b6e; color: #ffffff; border: 1px solid #7393a4; border-radius: 3px;
        }
        QWidget#stack-inspector QPushButton[primary="true"]:hover,
        QWidget#turn-panel QPushButton[primary="true"]:hover { background: #486f85; }
        QWidget#stack-inspector QPushButton[primary="true"]:focus,
        QWidget#turn-panel QPushButton[primary="true"]:focus { border-color: #e9ca8a; }
        QWidget#stack-inspector QPushButton[primary="true"]:disabled,
        QWidget#turn-panel QPushButton[primary="true"]:disabled {
            background: #303840; color: #a6afb7; border-color: #49525c;
        }
    """)
