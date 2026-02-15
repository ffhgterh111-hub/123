# -*- coding: utf-8 -*-
"""
Configuration constants and style strings.
"""

DEFAULT_CONFIG = {
    "usbpcap": r"C:\Users\Me\Desktop\sketch\tools\USBPcap\USBPcapCMD.exe",
    "tshark": r"C:\Users\Me\Desktop\sketch\tools\wireshark-portable\App\Wireshark\tshark.exe",
    "output_dir": "mouse_analysis",
}
VALIDATION_THRESHOLD = 0.70
ACTIONS = [
    ("idle",          "Не трогай мышь (baseline)",  "🖱️",   3),
    ("move_right",    "Двигай мышь ВПРАВО",         "➡️",   3),
    ("move_left",     "Двигай мышь ВЛЕВО",          "⬅️",   3),
    ("move_down",     "Двигай мышь ВНИЗ",           "⬇️",   3),
    ("move_up",       "Двигай мышь ВВЕРХ",          "⬆️",   3),
    ("click_left",    "Кликай ЛЕВУЮ кнопку",        "🖱️",   4),
    ("click_right",   "Кликай ПРАВУЮ кнопку",       "🖱️",   4),
    ("click_middle",  "Кликай СРЕДНЮЮ кнопку",      "🖱️",   4),
    ("scroll_up",     "Крути колёсико ВВЕРХ",        "🔼",   3),
    ("scroll_down",   "Крути колёсико ВНИЗ",        "🔽",   3),
    ("click_back",    "Нажимай кнопку НАЗАД",       "◀️",   4),
    ("click_forward", "Нажимай кнопку ВПЕРЁД",      "▶️",   4),
]
BORDER_RADIUS = 12

ARDUINO_BOARDS = {
    "Arduino Leonardo":       "arduino:avr:leonardo",
    "Arduino Micro":          "arduino:avr:micro",
    "Arduino Pro Micro":      "arduino:avr:micro",
    "SparkFun Pro Micro":     "SparkFun:avr:promicro",
}

REQUIRED_LIBRARIES = [
    "USB_Host_Shield_2.0",
    "HID-Project",
]

MAIN_STYLE = f"""
QWidget {{
    color: #e4e6eb;
    font-family: "Segoe UI", "SF Pro Display", -apple-system, sans-serif;
    font-size: 13px;
}}
QLabel {{
    color: #e4e6eb;
    background: transparent;
}}
QLabel#title {{
    font-size: 20px;
    font-weight: 600;
    color: #e4e6eb;
}}
QLabel#subtitle {{
    font-size: 12px;
    color: #8e9297;
    font-weight: 400;
}}
QLabel#section_title {{
    font-size: 14px;
    font-weight: 600;
    color: #e4e6eb;
    padding: 4px 0;
}}
QLabel#success_label {{
    color: #4fae4e;
    font-weight: 600;
}}
QLabel#warning_label {{
    color: #e8a838;
    font-weight: 600;
}}
QLabel#error_label {{
    color: #eb5757;
    font-weight: 600;
}}
QLabel#action_label {{
    font-size: 16px;
    font-weight: 600;
    color: #e4e6eb;
    padding: 8px;
}}
QLabel#countdown_label {{
    font-size: 42px;
    font-weight: 700;
    color: #6ab2f2;
}}
QLabel#mono {{
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
    color: #6ab2f2;
    background: transparent;
}}
QLabel#truth_hex {{
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
    font-size: 11px;
    color: #6ab2f2;
    background: #1e2127;
    border-radius: 4px;
    padding: 3px 8px;
}}
QPushButton {{
    background-color: transparent;
    color: #e4e6eb;
    border: 1px solid #3e4249;
    border-radius: 8px;
    padding: 7px 16px;
    font-size: 13px;
    font-weight: 500;
    min-height: 32px;
}}
QPushButton:hover {{
    background-color: #3e4249;
}}
QPushButton:pressed {{
    background-color: #32353b;
}}
QPushButton:disabled {{
    color: #5d6066;
    border-color: #2e3035;
}}
QPushButton#primary {{
    background-color: #3390ec;
    border: none;
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background-color: #4ea4f6;
}}
QPushButton#primary:pressed {{
    background-color: #2b7fd4;
}}
QPushButton#primary:disabled {{
    background-color: #2e3035;
    color: #5d6066;
}}
QPushButton#danger {{
    background-color: #eb5757;
    border: none;
    color: #ffffff;
}}
QPushButton#danger:hover {{
    background-color: #f06e6e;
}}
QPushButton#accent {{
    background-color: #3390ec;
    border: none;
    color: #ffffff;
}}
QPushButton#accent:hover {{
    background-color: #4ea4f6;
}}
QPushButton#ghost {{
    background: transparent;
    border: none;
    color: #8e9297;
    padding: 4px 8px;
    min-height: 24px;
}}
QPushButton#ghost:hover {{
    color: #e4e6eb;
    background: #3e4249;
}}
QProgressBar {{
    background-color: #2e3035;
    border: none;
    border-radius: 6px;
    text-align: center;
    color: #e4e6eb;
    font-weight: 600;
    font-size: 11px;
    min-height: 20px;
    max-height: 20px;
}}
QProgressBar::chunk {{
    background-color: #3390ec;
    border-radius: 6px;
}}
QTextEdit {{
    background-color: #17181c;
    color: #e4e6eb;
    border: 1px solid #2e3035;
    border-radius: 8px;
    padding: 8px;
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
    font-size: 11px;
    selection-background-color: #3390ec;
}}
QTableWidget {{
    background-color: #17181c;
    color: #e4e6eb;
    border: 1px solid #2e3035;
    border-radius: 8px;
    gridline-color: #2e3035;
    selection-background-color: #3390ec;
}}
QTableWidget::item {{
    padding: 3px 6px;
    border-bottom: 1px solid #232529;
}}
QHeaderView::section {{
    background-color: #1e2127;
    color: #8e9297;
    border: none;
    border-bottom: 1px solid #2e3035;
    border-right: 1px solid #2e3035;
    padding: 5px 8px;
    font-weight: 600;
    font-size: 11px;
}}
QListWidget {{
    background-color: #17181c;
    border: 1px solid #2e3035;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}}
QListWidget::item {{
    padding: 10px 12px;
    border-bottom: 1px solid #232529;
    border-radius: 6px;
    margin: 2px 0;
}}
QListWidget::item:selected {{
    background-color: #3390ec;
    color: #ffffff;
}}
QListWidget::item:hover:!selected {{
    background-color: #1e2127;
}}
QLineEdit {{
    background-color: #17181c;
    color: #e4e6eb;
    border: 1px solid #2e3035;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 13px;
    selection-background-color: #3390ec;
}}
QLineEdit:focus {{
    border-color: #3390ec;
}}
QComboBox {{
    background-color: #1e2127;
    color: #e4e6eb;
    border: 1px solid #2e3035;
    border-radius: 8px;
    padding: 6px 12px;
    min-height: 30px;
}}
QComboBox:hover {{
    border-color: #3390ec;
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: #1e2127;
    color: #e4e6eb;
    border: 1px solid #2e3035;
    border-radius: 8px;
    selection-background-color: #3390ec;
    outline: none;
}}
QFrame#card {{
    background-color: #1e2127;
    border: 1px solid #2e3035;
    border-radius: 10px;
}}
QFrame#card_success {{
    background-color: #1a2e1a;
    border: 1px solid #2d5a2d;
    border-radius: 10px;
}}
QFrame#card_error {{
    background-color: #2e1a1a;
    border: 1px solid #5a2d2d;
    border-radius: 10px;
}}
QFrame#card_active {{
    background-color: #1a2540;
    border: 1px solid #3390ec;
    border-radius: 10px;
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 4px 0;
}}
QScrollBar::handle:vertical {{
    background: #3e4249;
    border-radius: 3px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: #5d6066;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QSplitter::handle {{
    background: #2e3035;
    width: 1px;
}}
"""