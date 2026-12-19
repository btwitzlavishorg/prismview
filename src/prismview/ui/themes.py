"""Modern Dark and Light QSS themes for PrismView."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

DARK_THEME = """
QWidget {
    color: #e6e8eb;
    selection-background-color: #2f5feb;
    selection-color: #ffffff;
}
QMainWindow, QDialog {
    background-color: #141619;
    color: #e6e8eb;
}
QToolBar {
    background-color: #1b1e23;
    border-bottom: 1px solid #2b3038;
    spacing: 4px;
    padding: 4px 8px;
}
QToolButton {
    background-color: transparent;
    color: #dfe3e8;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
}
QToolButton:hover {
    background-color: #292e36;
    border-color: #3a414c;
}
QToolButton:checked, QToolButton:pressed {
    background-color: #2f5feb;
    color: #ffffff;
}
QToolButton:disabled, QPushButton:disabled {
    color: #697180;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #22262c;
    color: #e6e8eb;
    border: 1px solid #343a44;
    border-radius: 6px;
    padding: 4px 8px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #4d7df5;
}
QComboBox QAbstractItemView {
    background-color: #22262c;
    color: #e6e8eb;
    border: 1px solid #343a44;
    selection-background-color: #2f5feb;
}
QPushButton {
    background-color: #262b33;
    color: #e6e8eb;
    border: 1px solid #383f4a;
    border-radius: 6px;
    padding: 6px 12px;
}
QPushButton:hover {
    background-color: #313742;
}
QPushButton:pressed {
    background-color: #2a3039;
}
QPushButton#primaryButton {
    background-color: #2f5feb;
    border-color: #2f5feb;
    color: #ffffff;
}
QGroupBox {
    border: 1px solid #2b3038;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #aeb6c2;
}
QDockWidget, QTreeWidget, QListWidget, QTableWidget {
    background-color: #181b20;
    color: #e6e8eb;
    border: 1px solid #2b3038;
}
QDockWidget::title {
    background-color: #1b1e23;
    padding: 6px 8px;
    border-bottom: 1px solid #2b3038;
}
QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #2f5feb;
    color: #ffffff;
}
QHeaderView::section {
    background-color: #20242b;
    color: #aeb6c2;
    border: none;
    border-bottom: 1px solid #2b3038;
    padding: 4px 6px;
}
QStatusBar {
    background-color: #1b1e23;
    color: #9aa3b2;
    border-top: 1px solid #2b3038;
}
QStatusBar QLabel {
    color: #9aa3b2;
}
QProgressBar {
    background-color: #22262c;
    color: #e6e8eb;
    border: 1px solid #343a44;
    border-radius: 5px;
    text-align: center;
    min-height: 16px;
}
QProgressBar::chunk {
    background-color: #2f5feb;
    border-radius: 4px;
}
QScrollBar:vertical {
    background: #181b20;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #3a414c;
    min-height: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar:horizontal {
    background: #181b20;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #3a414c;
    min-width: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QMenu {
    background-color: #1f2329;
    color: #e6e8eb;
    border: 1px solid #343a44;
    padding: 4px;
}
QMenu::item {
    padding: 5px 22px 5px 10px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2f5feb;
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: #343a44;
    margin: 4px 6px;
}
QToolTip {
    background-color: #1f2329;
    color: #e6e8eb;
    border: 1px solid #343a44;
    padding: 3px 6px;
}
"""

LIGHT_THEME = """
QWidget {
    color: #1a1d21;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QMainWindow, QDialog {
    background-color: #f5f6f8;
    color: #1a1d21;
}
QToolBar {
    background-color: #ffffff;
    border-bottom: 1px solid #dcdfe4;
    spacing: 4px;
    padding: 4px 8px;
}
QToolButton {
    background-color: transparent;
    color: #252930;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
}
QToolButton:hover {
    background-color: #ebedf0;
    border-color: #d0d5dd;
}
QToolButton:checked, QToolButton:pressed {
    background-color: #2563eb;
    color: #ffffff;
}
QToolButton:disabled, QPushButton:disabled {
    color: #9aa3b2;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    border-radius: 6px;
    padding: 4px 8px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #2563eb;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QPushButton {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    border-radius: 6px;
    padding: 6px 12px;
}
QPushButton:hover {
    background-color: #eef1f5;
}
QPushButton:pressed {
    background-color: #e2e7ee;
}
QPushButton#primaryButton {
    background-color: #2563eb;
    border-color: #2563eb;
    color: #ffffff;
}
QGroupBox {
    border: 1px solid #dcdfe4;
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #4b5563;
}
QDockWidget, QTreeWidget, QListWidget, QTableWidget {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #dcdfe4;
}
QDockWidget::title {
    background-color: #ffffff;
    padding: 6px 8px;
    border-bottom: 1px solid #dcdfe4;
}
QListWidget::item:selected, QTableWidget::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QHeaderView::section {
    background-color: #f2f4f7;
    color: #4b5563;
    border: none;
    border-bottom: 1px solid #dcdfe4;
    padding: 4px 6px;
}
QStatusBar {
    background-color: #ffffff;
    color: #525b68;
    border-top: 1px solid #dcdfe4;
}
QStatusBar QLabel {
    color: #525b68;
}
QProgressBar {
    background-color: #eef1f5;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    border-radius: 5px;
    text-align: center;
    min-height: 16px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 4px;
}
QScrollBar:vertical {
    background: #f5f6f8;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #c3cad4;
    min-height: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar:horizontal {
    background: #f5f6f8;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #c3cad4;
    min-width: 24px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0;
    height: 0;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QMenu {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    padding: 4px;
}
QMenu::item {
    padding: 5px 22px 5px 10px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: #dcdfe4;
    margin: 4px 6px;
}
QToolTip {
    background-color: #ffffff;
    color: #1a1d21;
    border: 1px solid #cfd5de;
    padding: 3px 6px;
}
"""


def make_palette(theme: str) -> QPalette:
    """Build a matching QPalette so native Fusion controls (checks, arrows) fit."""
    if theme == "light":
        colors = {
            QPalette.ColorRole.Window: "#f5f6f8",
            QPalette.ColorRole.WindowText: "#1a1d21",
            QPalette.ColorRole.Base: "#ffffff",
            QPalette.ColorRole.AlternateBase: "#eef1f5",
            QPalette.ColorRole.ToolTipBase: "#ffffff",
            QPalette.ColorRole.ToolTipText: "#1a1d21",
            QPalette.ColorRole.Text: "#1a1d21",
            QPalette.ColorRole.Button: "#ffffff",
            QPalette.ColorRole.ButtonText: "#1a1d21",
            QPalette.ColorRole.BrightText: "#ffffff",
            QPalette.ColorRole.Highlight: "#2563eb",
            QPalette.ColorRole.HighlightedText: "#ffffff",
            QPalette.ColorRole.PlaceholderText: "#7a8494",
            QPalette.ColorRole.Link: "#2563eb",
        }
    else:
        colors = {
            QPalette.ColorRole.Window: "#141619",
            QPalette.ColorRole.WindowText: "#e6e8eb",
            QPalette.ColorRole.Base: "#181b20",
            QPalette.ColorRole.AlternateBase: "#22262c",
            QPalette.ColorRole.ToolTipBase: "#1f2329",
            QPalette.ColorRole.ToolTipText: "#e6e8eb",
            QPalette.ColorRole.Text: "#e6e8eb",
            QPalette.ColorRole.Button: "#262b33",
            QPalette.ColorRole.ButtonText: "#e6e8eb",
            QPalette.ColorRole.BrightText: "#ffffff",
            QPalette.ColorRole.Highlight: "#2f5feb",
            QPalette.ColorRole.HighlightedText: "#ffffff",
            QPalette.ColorRole.PlaceholderText: "#697180",
            QPalette.ColorRole.Link: "#6f9bff",
        }
    palette = QPalette()
    for role, value in colors.items():
        palette.setColor(role, QColor(value))
    # Disabled text group
    disabled = "#9aa3b2" if theme == "light" else "#5d6470"
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor(disabled))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(disabled))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(disabled))
    return palette
