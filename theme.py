"""Dark, CapCut-flavoured application stylesheet."""
from __future__ import annotations

APP_QSS = r"""
* {
    outline: none;
}
QMainWindow {
    background: #0b0b10;
}
QWidget {
    color: #e9e9f2;
    font-family: "Segoe UI";
    font-size: 12px;
}
QDialog, QMessageBox {
    background: #17171f;
}
QFrame#TopBar {
    background: #101016;
    border-bottom: 1px solid #20202b;
}
QLabel#BrandName {
    font-size: 14px;
    font-weight: 700;
    color: #f4f4fb;
}
QLabel#BrandSub {
    font-size: 9px;
    color: #76768a;
    letter-spacing: 1px;
}
QLabel#ProjectName {
    color: #a8a8bd;
    font-size: 12px;
}
QLabel#PanelTitle {
    color: #b7b7c9;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel#SectionLabel {
    color: #8b8ba0;
    font-size: 11px;
}
QLabel#ValueLabel {
    color: #d5d5e2;
    font-size: 11px;
}
QLabel#Muted {
    color: #7d7d92;
}
QLabel#Timecode {
    color: #f2f2fa;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 11px;
}
QLabel#TimecodeDim {
    color: #6e6e84;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 11px;
}
QFrame#Panel {
    background: #111117;
    border: 1px solid #1e1e29;
    border-radius: 12px;
}
QFrame#PanelHeader {
    background: transparent;
    border-bottom: 1px solid #1e1e29;
}
QFrame#Divider {
    background: #20202c;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QFrame#PreviewFrame {
    background: #07070b;
    border: 1px solid #1d1d27;
    border-radius: 12px;
}
QPushButton {
    background: #20202a;
    border: 1px solid #2c2c3a;
    border-radius: 8px;
    padding: 6px 12px;
    color: #e9e9f2;
}
QPushButton:hover {
    background: #272735;
    border-color: #3c3c4e;
}
QPushButton:pressed {
    background: #1a1a23;
}
QPushButton:disabled {
    color: #5c5c70;
    background: #181820;
    border-color: #24242f;
}
QPushButton#Primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7b61ff, stop:1 #6950f0);
    border: none;
    color: #ffffff;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#Primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b74ff, stop:1 #7a63ff);
}
QPushButton#Primary:pressed {
    background: #5c45d6;
}
QPushButton#Primary:disabled {
    background: #302b48;
    color: #8b87a8;
}
QPushButton#Ghost {
    background: transparent;
    border: 1px solid transparent;
    color: #b9b9cc;
}
QPushButton#Ghost:hover {
    background: #1c1c26;
    border-color: #2b2b38;
}
QPushButton#Small {
    padding: 3px 9px;
    border-radius: 6px;
    font-size: 11px;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 5px;
    color: #c9c9da;
}
QToolButton:hover {
    background: #1d1d28;
    border-color: #2d2d3c;
}
QToolButton:pressed {
    background: #14141c;
}
QToolButton:checked {
    background: #26263a;
    border-color: #4b3f96;
}
QToolButton#PlayButton {
    background: #f4f4fb;
    border-radius: 17px;
}
QToolButton#PlayButton:hover {
    background: #ffffff;
}
QToolButton#PlayButton:pressed {
    background: #d9d9e6;
}
QToolButton#Accent {
    background: #2a2347;
    border: 1px solid #4a3d85;
    color: #c8bdff;
}
QToolButton#Accent:hover {
    background: #342b58;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #262633;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7b61ff, stop:1 #9d8cff);
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 13px;
    height: 13px;
    margin: -5px 0;
    border-radius: 7px;
    background: #ffffff;
}
QSlider::handle:horizontal:hover {
    background: #dcd6ff;
}
QSlider::groove:vertical {
    width: 4px;
    background: #262633;
    border-radius: 2px;
}
QSlider::handle:vertical {
    height: 13px;
    width: 13px;
    margin: 0 -5px;
    border-radius: 7px;
    background: #ffffff;
}
QScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QListWidget {
    background: transparent;
    border: none;
}
QListWidget::item {
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 4px;
    color: #b9b9cc;
}
QListWidget::item:hover {
    background: #1a1a24;
    border-color: #262636;
}
QListWidget::item:selected {
    background: #232338;
    border-color: #5347a8;
    color: #ffffff;
}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QTextEdit {
    background: #17171f;
    border: 1px solid #2b2b38;
    border-radius: 6px;
    padding: 4px 7px;
    selection-background-color: #6c5ce7;
    selection-color: #ffffff;
}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {
    border-color: #38384a;
}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {
    color: #5f5f73;
    background: #15151c;
    border-color: #24242f;
}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus, QPlainTextEdit:focus {
    border-color: #6b58d6;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox::down-arrow {
    image: none;
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #8d8da2;
    margin-right: 7px;
}
QComboBox QAbstractItemView {
    background: #1b1b25;
    border: 1px solid #30303e;
    border-radius: 6px;
    selection-background-color: #6c5ce7;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 15px;
    border: none;
    background: transparent;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 15px;
    border: none;
    background: transparent;
}
QGroupBox {
    border: 1px solid #23232f;
    border-radius: 9px;
    margin-top: 15px;
    padding: 12px 9px 9px 9px;
    font-weight: 600;
    color: #c4c4d6;
    background: #13131a;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: #8f8fa6;
    font-size: 11px;
    letter-spacing: 0.4px;
}
QCheckBox {
    spacing: 7px;
    color: #c7c7d8;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid #3a3a4b;
    background: #14141c;
}
QCheckBox::indicator:hover {
    border-color: #5a5a72;
}
QCheckBox::indicator:checked {
    background: #6c5ce7;
    border-color: #7b61ff;
}
QTabWidget::pane {
    border: none;
    background: transparent;
}
QTabBar::tab {
    background: transparent;
    color: #8d8da2;
    padding: 7px 12px;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}
QTabBar::tab:selected {
    color: #ffffff;
    border-bottom: 2px solid #7b61ff;
}
QTabBar::tab:hover {
    color: #cfcfe2;
}
QMenu {
    background: #1b1b25;
    border: 1px solid #30303e;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item {
    padding: 6px 22px 6px 14px;
    border-radius: 5px;
    color: #dedee9;
}
QMenu::item:selected {
    background: #2c2c40;
}
QMenu::item:disabled {
    color: #5e5e72;
}
QMenu::separator {
    height: 1px;
    background: #2a2a38;
    margin: 5px 8px;
}
QScrollBar:vertical {
    background: #0d0d13;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #33333f;
    min-height: 28px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover {
    background: #44445a;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: #0d0d13;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #33333f;
    min-width: 30px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal:hover {
    background: #44445a;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}
QProgressBar {
    background: #1a1a24;
    border: 1px solid #2b2b38;
    border-radius: 6px;
    text-align: center;
    color: #e9e9f2;
    font-size: 10px;
    min-height: 14px;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7b61ff, stop:1 #12d6c4);
    border-radius: 5px;
}
QStatusBar {
    background: #0b0b10;
    color: #87879b;
    border-top: 1px solid #1c1c26;
}
QStatusBar::item {
    border: none;
}
QSplitter::handle {
    background: #0b0b10;
}
QSplitter::handle:horizontal {
    width: 8px;
}
QSplitter::handle:vertical {
    height: 8px;
}
QSplitter::handle:hover {
    background: #221f36;
}
QToolTip {
    background: #20202b;
    color: #e9e9f2;
    border: 1px solid #3a3a4b;
    padding: 5px 7px;
    border-radius: 4px;
}
"""