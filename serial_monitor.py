# -*- coding: utf-8 -*-
"""
Serial monitor GUI and background worker.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QScrollArea, QTextEdit, QFrame, QLineEdit
)
from PySide6.QtCore import QThread, Signal, Qt, QTimer, QDateTime
from PySide6.QtGui import QFont
import serial.tools.list_ports
import serial
from datetime import datetime

def make_card():
    f = QFrame()
    f.setObjectName("card")
    l = QVBoxLayout(f)
    l.setContentsMargins(16, 14, 16, 14)
    l.setSpacing(10)
    return f, l


class SerialMonitorWorker(QThread):
    data_received = Signal(bytes)
    error = Signal(str)
    connected = Signal()
    disconnected = Signal()

    def __init__(self):
        super().__init__()
        self.serial_port = None
        self._running = False
        self._port_name = ""
        self._baudrate = 115200

    def configure(self, port, baudrate):
        self._port_name = port
        self._baudrate = baudrate

    def run(self):
        self._running = True
        try:
            self.serial_port = serial.Serial(
                self._port_name,
                self._baudrate,
                timeout=0.1,
                write_timeout=1
            )
            self.connected.emit()

            while self._running:
                try:
                    if self.serial_port and self.serial_port.is_open:
                        waiting = self.serial_port.in_waiting
                        if waiting > 0:
                            data = self.serial_port.read(waiting)
                            if data:
                                self.data_received.emit(data)
                        else:
                            self.msleep(10)
                    else:
                        break
                except Exception as e:
                    if self._running:
                        self.error.emit(str(e))
                    break

        except Exception as e:
            self.error.emit(f"Не удалось открыть {self._port_name}: {str(e)}")
        finally:
            self._close_port()
            self.disconnected.emit()

    def send(self, data):
        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(data)
                return True
        except Exception as e:
            self.error.emit(f"Ошибка отправки: {str(e)}")
        return False

    def stop(self):
        self._running = False
        self._close_port()

    def _close_port(self):
        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.close()
        except:
            pass
        self.serial_port = None


class SerialMonitorPage(QWidget):
    BAUD_RATES = [300, 1200, 2400, 4800, 9600, 19200, 38400, 57600,
                  74880, 115200, 230400, 250000, 500000, 1000000, 2000000]

    LINE_ENDINGS = {
        "No line ending": b"",
        "Newline (\\n)": b"\n",
        "Carriage return (\\r)": b"\r",
        "Both NL & CR": b"\r\n",
    }

    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self._worker = None
        self._is_connected = False
        self._auto_scroll = True
        self._show_timestamp = False
        self._hex_mode = False
        self._rx_count = 0
        self._tx_count = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc = QWidget()
        lay = QVBoxLayout(sc)
        lay.setContentsMargins(28, 16, 28, 16)
        lay.setSpacing(12)
        scroll.setWidget(sc)
        outer.addWidget(scroll)

        t = QLabel("Serial Monitor")
        t.setObjectName("title")
        lay.addWidget(t)

        # Connection card
        conn_card, conn_l = make_card()
        row1 = QHBoxLayout()
        row1.setSpacing(8)

        row1.addWidget(QLabel("Порт:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(180)
        row1.addWidget(self.port_combo)

        refresh_btn = QPushButton("🔄")
        refresh_btn.setFixedWidth(36)
        refresh_btn.setToolTip("Обновить порты")
        refresh_btn.clicked.connect(self._refresh_ports)
        row1.addWidget(refresh_btn)

        row1.addSpacing(12)

        row1.addWidget(QLabel("Baud:"))
        self.baud_combo = QComboBox()
        for b in self.BAUD_RATES:
            self.baud_combo.addItem(str(b), b)
        idx = self.BAUD_RATES.index(115200) if 115200 in self.BAUD_RATES else 0
        self.baud_combo.setCurrentIndex(idx)
        self.baud_combo.setFixedWidth(100)
        row1.addWidget(self.baud_combo)

        row1.addStretch()

        self.connect_btn = QPushButton("🔌 Открыть")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.setFixedWidth(140)
        self.connect_btn.setFixedHeight(36)
        self.connect_btn.clicked.connect(self._toggle_connection)
        row1.addWidget(self.connect_btn)

        conn_l.addLayout(row1)

        self.conn_status = QLabel("⚫ Отключен")
        self.conn_status.setStyleSheet("color: #5d6066; font-size: 12px;")
        conn_l.addWidget(self.conn_status)

        lay.addWidget(conn_card)

        # Monitor card
        monitor_card, monitor_l = make_card()

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self.autoscroll_btn = QPushButton("📜 Автоскролл")
        self.autoscroll_btn.setObjectName("ghost")
        self.autoscroll_btn.setCheckable(True)
        self.autoscroll_btn.setChecked(True)
        self.autoscroll_btn.setFixedHeight(28)
        self.autoscroll_btn.clicked.connect(self._toggle_autoscroll)
        self.autoscroll_btn.setStyleSheet("""
            QPushButton { background: #3390ec; border: none; color: white;
                          border-radius: 6px; padding: 4px 8px; min-height: 24px;
                          font-size: 11px; }
            QPushButton:!checked { background: transparent; color: #8e9297;
                                   border: 1px solid #3e4249; }
            QPushButton:hover:!checked { background: #3e4249; color: #e4e6eb; }
        """)
        toolbar.addWidget(self.autoscroll_btn)

        self.timestamp_btn = QPushButton("🕐 Время")
        self.timestamp_btn.setObjectName("ghost")
        self.timestamp_btn.setCheckable(True)
        self.timestamp_btn.setFixedHeight(28)
        self.timestamp_btn.clicked.connect(lambda: setattr(self, '_show_timestamp', self.timestamp_btn.isChecked()))
        self.timestamp_btn.setStyleSheet("""
            QPushButton { background: transparent; border: 1px solid #3e4249;
                          color: #8e9297; border-radius: 6px; padding: 4px 8px;
                          min-height: 24px; font-size: 11px; }
            QPushButton:checked { background: #3390ec; border: none; color: white; }
            QPushButton:hover:!checked { background: #3e4249; color: #e4e6eb; }
        """)
        toolbar.addWidget(self.timestamp_btn)

        self.hex_btn = QPushButton("HEX")
        self.hex_btn.setCheckable(True)
        self.hex_btn.setFixedHeight(28)
        self.hex_btn.setFixedWidth(50)
        self.hex_btn.clicked.connect(lambda: setattr(self, '_hex_mode', self.hex_btn.isChecked()))
        self.hex_btn.setStyleSheet("""
            QPushButton { background: transparent; border: 1px solid #3e4249;
                          color: #8e9297; border-radius: 6px; padding: 4px 8px;
                          min-height: 24px; font-size: 11px; font-family: monospace; }
            QPushButton:checked { background: #e8a838; border: none; color: #17181c; }
            QPushButton:hover:!checked { background: #3e4249; color: #e4e6eb; }
        """)
        toolbar.addWidget(self.hex_btn)

        toolbar.addStretch()

        self.rx_label = QLabel("RX: 0")
        self.rx_label.setStyleSheet("color: #4fae4e; font-size: 11px; font-weight: 600; background: transparent;")
        toolbar.addWidget(self.rx_label)

        self.tx_label = QLabel("TX: 0")
        self.tx_label.setStyleSheet("color: #6ab2f2; font-size: 11px; font-weight: 600; background: transparent;")
        toolbar.addWidget(self.tx_label)

        toolbar.addSpacing(8)

        clear_btn = QPushButton("🗑️ Очистить")
        clear_btn.setObjectName("ghost")
        clear_btn.setFixedHeight(28)
        clear_btn.clicked.connect(self._clear_output)
        toolbar.addWidget(clear_btn)

        monitor_l.addLayout(toolbar)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMinimumHeight(300)
        self.output.setFont(QFont("JetBrains Mono", 10))
        self.output.setStyleSheet("""
            QTextEdit {
                background-color: #0d1117;
                color: #e4e6eb;
                border: 1px solid #2e3035;
                border-radius: 8px;
                padding: 8px;
                font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
                font-size: 11px;
                selection-background-color: #3390ec;
            }
        """)
        monitor_l.addWidget(self.output)

        # Input area
        input_frame = QFrame()
        input_frame.setStyleSheet("""
            QFrame {
                background-color: #17181c;
                border: 1px solid #2e3035;
                border-radius: 8px;
            }
        """)
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(8, 6, 8, 6)
        input_layout.setSpacing(8)

        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText("Введи сообщение и нажми Enter или Отправить...")
        self.input_field.setStyleSheet("""
            QLineEdit {
                background-color: #0d1117;
                color: #e4e6eb;
                border: 1px solid #3e4249;
                border-radius: 6px;
                padding: 6px 10px;
                font-family: "JetBrains Mono", "Consolas", monospace;
                font-size: 12px;
            }
            QLineEdit:focus { border-color: #3390ec; }
            QLineEdit:disabled { color: #5d6066; background: #1e2127; }
        """)
        self.input_field.returnPressed.connect(self._send_message)
        self.input_field.setEnabled(False)
        input_layout.addWidget(self.input_field, 1)

        self.line_ending_combo = QComboBox()
        for name in self.LINE_ENDINGS:
            self.line_ending_combo.addItem(name)
        self.line_ending_combo.setCurrentIndex(1)
        self.line_ending_combo.setFixedWidth(150)
        self.line_ending_combo.setStyleSheet("""
            QComboBox {
                background: #1e2127; color: #8e9297; border: 1px solid #3e4249;
                border-radius: 6px; padding: 4px 8px; font-size: 11px; min-height: 26px;
            }
        """)
        input_layout.addWidget(self.line_ending_combo)

        self.send_btn = QPushButton("Отправить")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedWidth(100)
        self.send_btn.setFixedHeight(32)
        self.send_btn.clicked.connect(self._send_message)
        self.send_btn.setEnabled(False)
        input_layout.addWidget(self.send_btn)

        monitor_l.addWidget(input_frame)

        lay.addWidget(monitor_card)

        # Quick commands card
        quick_card, quick_l = make_card()
        quick_l.addWidget(QLabel("⚡ Быстрые команды (для Mouse Emulator)"))

        quick_row1 = QHBoxLayout()
        quick_row1.setSpacing(6)
        quick_commands = [
            ("↑ Вверх", "0,-50"),
            ("↓ Вниз", "0,50"),
            ("← Лево", "-50,0"),
            ("→ Право", "50,0"),
            ("Стоп", "0,0"),
        ]
        self._quick_btns = []
        for label, cmd in quick_commands:
            btn = QPushButton(label)
            btn.setFixedHeight(32)
            btn.setStyleSheet("""
                QPushButton {
                    background: #1e2127; border: 1px solid #3e4249;
                    border-radius: 6px; color: #e4e6eb; padding: 4px 12px;
                    font-size: 11px; min-height: 28px;
                }
                QPushButton:hover { background: #3e4249; }
                QPushButton:disabled { color: #5d6066; }
            """)
            btn.clicked.connect(lambda checked, c=cmd: self._send_quick(c))
            btn.setEnabled(False)
            quick_row1.addWidget(btn)
            self._quick_btns.append(btn)
        quick_l.addLayout(quick_row1)

        quick_row2 = QHBoxLayout()
        quick_row2.setSpacing(6)
        mode_commands = [
            ("Serial Mode", "666,0"),
            ("RawHID Mode", "666,1"),
            ("Тест 100,100", "100,100"),
            ("Тест -100,-100", "-100,-100"),
        ]
        for label, cmd in mode_commands:
            btn = QPushButton(label)
            btn.setFixedHeight(32)
            btn.setStyleSheet("""
                QPushButton {
                    background: #1e2127; border: 1px solid #3e4249;
                    border-radius: 6px; color: #8e9297; padding: 4px 12px;
                    font-size: 11px; min-height: 28px;
                }
                QPushButton:hover { background: #3e4249; color: #e4e6eb; }
                QPushButton:disabled { color: #5d6066; }
            """)
            btn.clicked.connect(lambda checked, c=cmd: self._send_quick(c))
            btn.setEnabled(False)
            quick_row2.addWidget(btn)
            self._quick_btns.append(btn)

        quick_l.addLayout(quick_row2)
        lay.addWidget(quick_card)
        lay.addSpacing(20)

    def on_enter(self):
        self._refresh_ports()

    def _refresh_ports(self):
        current = self.port_combo.currentData()
        self.port_combo.clear()
        try:
            ports = serial.tools.list_ports.comports()
        except:
            ports = []
        if not ports:
            self.port_combo.addItem("Нет портов")
            return
        for p in sorted(ports, key=lambda x: x.device):
            label = p.device
            if p.description and p.description != "n/a":
                label += f"  • {p.description}"
            if p.manufacturer:
                label += f" ({p.manufacturer})"
            self.port_combo.addItem(label, p.device)
        if current:
            for i in range(self.port_combo.count()):
                if self.port_combo.itemData(i) == current:
                    self.port_combo.setCurrentIndex(i)
                    break

    def _toggle_connection(self):
        if self._is_connected:
            self._disconnect()
        else:
            self._connect()

    def _connect(self):
        port = self.port_combo.currentData()
        if not port:
            self.conn_status.setText("✗ Выбери порт")
            self.conn_status.setStyleSheet("color: #eb5757; font-size: 12px;")
            return
        baud = self.baud_combo.currentData()
        if not baud:
            baud = 115200

        self.connect_btn.setEnabled(False)
        self.connect_btn.setText("⏳ Подключение...")
        self.conn_status.setText(f"Подключение к {port} @ {baud}...")
        self.conn_status.setStyleSheet("color: #e8a838; font-size: 12px;")

        self._worker = SerialMonitorWorker()
        self._worker.configure(port, baud)
        self._worker.data_received.connect(self._on_data_received)
        self._worker.error.connect(self._on_error)
        self._worker.connected.connect(self._on_connected)
        self._worker.disconnected.connect(self._on_disconnected)
        self._worker.start()

    def _disconnect(self):
        if self._worker:
            self._worker.stop()
            self._worker.wait(2000)
            self._worker = None

    def _on_connected(self):
        self._is_connected = True
        port = self.port_combo.currentData()
        baud = self.baud_combo.currentData()
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("🔌 Закрыть")
        self.connect_btn.setObjectName("danger")
        self.connect_btn.setStyleSheet("""
            QPushButton {
                background-color: #eb5757; border: none; color: white;
                border-radius: 8px; padding: 7px 16px; font-size: 13px;
                font-weight: 600; min-height: 32px;
            }
            QPushButton:hover { background-color: #f06e6e; }
        """)
        self.conn_status.setText(f"🟢 Подключен: {port} @ {baud}")
        self.conn_status.setStyleSheet("color: #4fae4e; font-size: 12px; font-weight: 600;")
        self.input_field.setEnabled(True)
        self.send_btn.setEnabled(True)
        self.port_combo.setEnabled(False)
        self.baud_combo.setEnabled(False)
        for btn in self._quick_btns:
            btn.setEnabled(True)
        self._append_system(f"── Подключен к {port} @ {baud} ──")

    def _on_disconnected(self):
        self._is_connected = False
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText("🔌 Открыть")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.setStyleSheet("""
            QPushButton {
                background-color: #3390ec; border: none; color: white;
                border-radius: 8px; padding: 7px 16px; font-size: 13px;
                font-weight: 600; min-height: 32px;
            }
            QPushButton:hover { background-color: #4ea4f6; }
        """)
        self.conn_status.setText("⚫ Отключен")
        self.conn_status.setStyleSheet("color: #5d6066; font-size: 12px;")
        self.input_field.setEnabled(False)
        self.send_btn.setEnabled(False)
        self.port_combo.setEnabled(True)
        self.baud_combo.setEnabled(True)
        for btn in self._quick_btns:
            btn.setEnabled(False)
        self._append_system("── Отключен ──")

    def _on_error(self, msg):
        self._append_error(msg)
        self.conn_status.setText(f"✗ {msg}")
        self.conn_status.setStyleSheet("color: #eb5757; font-size: 12px;")

    def _on_data_received(self, data):
        self._rx_count += len(data)
        self.rx_label.setText(f"RX: {self._rx_count}")
        if self._hex_mode:
            hex_str = ' '.join(f'{b:02X}' for b in data)
            self._append_rx(hex_str)
        else:
            try:
                text = data.decode('utf-8', errors='replace')
            except:
                text = data.decode('latin-1', errors='replace')
            text = text.replace('\r\n', '\n').replace('\r', '\n')
            self._append_rx(text)

    def _send_message(self):
        if not self._is_connected or not self._worker:
            return
        text = self.input_field.text()
        if not text:
            return
        line_ending_name = self.line_ending_combo.currentText()
        line_ending = self.LINE_ENDINGS.get(line_ending_name, b"")
        data = text.encode('utf-8') + line_ending
        if self._worker.send(data):
            self._tx_count += len(data)
            self.tx_label.setText(f"TX: {self._tx_count}")
            self._append_tx(text)
            self.input_field.clear()
        else:
            self._append_error("Ошибка отправки")

    def _send_quick(self, cmd):
        if not self._is_connected or not self._worker:
            return
        line_ending_name = self.line_ending_combo.currentText()
        line_ending = self.LINE_ENDINGS.get(line_ending_name, b"\n")
        data = cmd.encode('utf-8') + line_ending
        if self._worker.send(data):
            self._tx_count += len(data)
            self.tx_label.setText(f"TX: {self._tx_count}")
            self._append_tx(cmd)

    def _append_rx(self, text):
        ts = ""
        if self._show_timestamp:
            ts = f'<span style="color:#5d6066;">[{datetime.now().strftime("%H:%M:%S.%f")[:-3]}] </span>'
        html = f'{ts}<span style="color:#e4e6eb;">{self._escape_html(text)}</span>'
        self._append_html(html)

    def _append_tx(self, text):
        ts = ""
        if self._show_timestamp:
            ts = f'<span style="color:#5d6066;">[{datetime.now().strftime("%H:%M:%S.%f")[:-3]}] </span>'
        html = f'{ts}<span style="color:#6ab2f2;">→ {self._escape_html(text)}</span>'
        self._append_html(html)

    def _append_system(self, text):
        html = f'<span style="color:#e8a838; font-style:italic;">{self._escape_html(text)}</span>'
        self._append_html(html)

    def _append_error(self, text):
        html = f'<span style="color:#eb5757;">✗ {self._escape_html(text)}</span>'
        self._append_html(html)

    def _append_html(self, html):
        self.output.append(html)
        if self._auto_scroll:
            sb = self.output.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _escape_html(self, text):
        return (text.replace('&', '&amp;')
                    .replace('<', '&lt;')
                    .replace('>', '&gt;')
                    .replace(' ', '&nbsp;')
                    .replace('\n', '<br>'))

    def _toggle_autoscroll(self):
        self._auto_scroll = self.autoscroll_btn.isChecked()

    def _clear_output(self):
        self.output.clear()
        self._rx_count = 0
        self._tx_count = 0
        self.rx_label.setText("RX: 0")
        self.tx_label.setText("TX: 0")

    def cleanup(self):
        if self._worker:
            self._worker.stop()
            self._worker.wait(2000)