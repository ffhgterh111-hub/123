# -*- coding: utf-8 -*-
"""
All GUI page classes and helper threads.
"""

import json
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QProgressBar, QScrollArea, QTableWidget, QTableWidgetItem,
    QTextEdit, QHeaderView, QListWidget, QListWidgetItem, QLineEdit,
    QComboBox, QFileDialog
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QColor

from constants import ACTIONS, VALIDATION_THRESHOLD
from data_structures import CalibrationResult
from utils import find_truth_by_action


# Helper for card frames (used by many pages)
def make_card():
    f = QFrame()
    f.setObjectName("card")
    l = QVBoxLayout(f)
    l.setContentsMargins(16, 14, 16, 14)
    l.setSpacing(10)
    return f, l


# ----------------------------------------------------------------------
# Thread classes used by pages
# ----------------------------------------------------------------------
class ScanFilterThread(QThread):
    progress = Signal(int, int, str)
    finished = Signal(list)

    def __init__(self, scanner):
        super().__init__()
        self.scanner = scanner

    def run(self):
        self.finished.emit(
            self.scanner.list_filters(
                lambda i, t, m: self.progress.emit(i, t, m)
            )
        )


class ScanDevicesThread(QThread):
    progress = Signal(float, float, int, int)
    finished_json = Signal(str)

    def __init__(self, scanner, device, duration=7):
        super().__init__()
        self.scanner = scanner
        self.device = device
        self.duration = duration

    def run(self):
        r = self.scanner.scan_devices(
            self.device, self.duration,
            lambda e, d, nd, np: self.progress.emit(e, d, nd, np)
        )
        self.finished_json.emit(json.dumps(r))


class StartCaptureThread(QThread):
    ready = Signal()

    def __init__(self, capture, flt, addr):
        super().__init__()
        self.capture = capture
        self.flt = flt
        self.addr = addr

    def run(self):
        self.capture.start(self.flt, self.addr)
        time.sleep(0.5)
        self.ready.emit()


class CaptureThread(QThread):
    packet_received = Signal(int, float)
    finished = Signal(list)

    def __init__(self, capture, duration):
        super().__init__()
        self.capture = capture
        self.duration = duration

    def run(self):
        self.finished.emit(
            self.capture.collect(
                self.duration,
                lambda p, c, r: self.packet_received.emit(c, r)
            )
        )


class UploadThread(QThread):
    log = Signal(str)
    progress = Signal(int)
    finished = Signal(bool, str)

    def __init__(self, uploader, sketch_code, fqbn, port, config_h=None, config_cpp=None):
        super().__init__()
        self.uploader = uploader
        self.sketch_code = sketch_code
        self.config_h = config_h
        self.config_cpp = config_cpp
        self.fqbn = fqbn
        self.port = port

    def run(self):
        def log_cb(msg):
            self.log.emit(msg)

        self.progress.emit(5)
        log_cb("━" * 50)
        log_cb("🚀 Начинаю загрузку")
        log_cb(f"   Плата: {self.fqbn}")
        log_cb(f"   Порт:  {self.port}")
        log_cb("━" * 50)

        ok, msg = self.uploader.install_core(self.fqbn, log_cb)
        if not ok:
            self.finished.emit(False, f"Toolchain: {msg}")
            return

        self.progress.emit(30)
        log_cb("")

        ok, msg = self.uploader.compile_and_upload(
            self.sketch_code, self.fqbn, self.port, log_cb,
            self.config_h, self.config_cpp  # Передаём конфиги
        )
        self.progress.emit(100)
        self.finished.emit(ok, msg)


# ----------------------------------------------------------------------
# Page classes
# ----------------------------------------------------------------------
class WelcomePage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(14)

        t = QLabel("USB Mouse Protocol Analyzer")
        t.setObjectName("title")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)

        st = QLabel("Автоматический анализ протокола USB мыши → Arduino скетч → Загрузка")
        st.setObjectName("subtitle")
        st.setAlignment(Qt.AlignCenter)
        st.setWordWrap(True)
        lay.addWidget(st)

        lay.addSpacing(8)

        card, cl = make_card()
        cl.addWidget(QLabel("⚙️  Конфигурация"))

        # USBPcap
        row1 = QHBoxLayout()
        lb1 = QLabel("USBPcap")
        lb1.setFixedWidth(60)
        row1.addWidget(lb1)
        self.i1 = QLineEdit(self.mw.config["usbpcap"])
        row1.addWidget(self.i1)
        self.s1 = QLabel("")
        self.s1.setFixedWidth(24)
        row1.addWidget(self.s1)
        cl.addLayout(row1)

        # tshark
        row2 = QHBoxLayout()
        lb2 = QLabel("tshark")
        lb2.setFixedWidth(60)
        row2.addWidget(lb2)
        self.i2 = QLineEdit(self.mw.config["tshark"])
        row2.addWidget(self.i2)
        self.s2 = QLabel("")
        self.s2.setFixedWidth(24)
        row2.addWidget(self.s2)
        cl.addLayout(row2)

        # Output dir
        row3 = QHBoxLayout()
        lb3 = QLabel("Output")
        lb3.setFixedWidth(60)
        row3.addWidget(lb3)
        self.i3 = QLineEdit(self.mw.config["output_dir"])
        row3.addWidget(self.i3)
        cl.addLayout(row3)

        vb = QPushButton("Проверить")
        vb.setObjectName("accent")
        vb.setFixedWidth(120)
        vb.clicked.connect(self._validate)
        cl.addWidget(vb, alignment=Qt.AlignRight)

        self.vlabel = QLabel("")
        cl.addWidget(self.vlabel)
        lay.addWidget(card)

        card2, cl2 = make_card()
        cl2.addWidget(QLabel("📋  Порядок работы:"))
        steps = [
            "1 → Сканируем USB, находим мышь",
            "2 → Калибровка: серия действий",
            "3 → Анализ протокола",
            "4 → Генерация скетча",
            "5 → Загрузка на Arduino",
        ]
        for step in steps:
            sl = QLabel(step)
            sl.setStyleSheet("color:#8e9297;font-size:12px;padding:2px 0 2px 12px;")
            cl2.addWidget(sl)
        lay.addWidget(card2)
        lay.addStretch()

    def _validate(self):
        from pathlib import Path
        ok1 = Path(self.i1.text()).exists()
        ok2 = Path(self.i2.text()).exists()
        self.s1.setText("✓" if ok1 else "✗")
        self.s1.setStyleSheet(f"color:{'#4fae4e' if ok1 else '#eb5757'};font-weight:bold;")
        self.s2.setText("✓" if ok2 else "✗")
        self.s2.setStyleSheet(f"color:{'#4fae4e' if ok2 else '#eb5757'};font-weight:bold;")
        if ok1 and ok2:
            self.mw.config["usbpcap"] = self.i1.text()
            self.mw.config["tshark"] = self.i2.text()
            self.mw.config["output_dir"] = self.i3.text()
            from usb_scanner import USBScanner
            from packet_capture import PacketCapture
            self.mw.scanner = USBScanner(self.mw.config["usbpcap"], self.mw.config["tshark"])
            self.mw.capture = PacketCapture(self.mw.config["usbpcap"], self.mw.config["tshark"])
            self.vlabel.setText("✓ Готово")
            self.vlabel.setStyleSheet("color:#4fae4e;font-weight:600;")
        else:
            self.vlabel.setText("✗ Проверь пути")
            self.vlabel.setStyleSheet("color:#eb5757;font-weight:600;")


class ScanPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.devices = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 20, 28, 20)
        lay.setSpacing(12)

        t = QLabel("Сканирование USB")
        t.setObjectName("title")
        lay.addWidget(t)

        card1, cl1 = make_card()
        cl1.addWidget(QLabel("USBPcap фильтр"))
        r = QHBoxLayout()
        self.fc = QComboBox()
        self.fc.addItem("Нажми Сканировать...")
        r.addWidget(self.fc, 1)
        self.sfb = QPushButton("Сканировать")
        self.sfb.setObjectName("accent")
        self.sfb.clicked.connect(self._sf)
        r.addWidget(self.sfb)
        cl1.addLayout(r)
        self.fp = QProgressBar()
        self.fp.setVisible(False)
        cl1.addWidget(self.fp)
        lay.addWidget(card1)

        card2, cl2 = make_card()
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Устройство"))
        self.sdb = QPushButton("Сканировать")
        self.sdb.setObjectName("accent")
        self.sdb.clicked.connect(self._sd)
        self.sdb.setEnabled(False)
        r2.addWidget(self.sdb)
        cl2.addLayout(r2)

        self.hint = QLabel("⚡ Двигай мышью!")
        self.hint.setObjectName("warning_label")
        self.hint.setVisible(False)
        cl2.addWidget(self.hint)

        self.dp = QProgressBar()
        self.dp.setVisible(False)
        cl2.addWidget(self.dp)

        self.dl = QListWidget()
        self.dl.setMinimumHeight(120)
        self.dl.itemClicked.connect(self._sel)
        cl2.addWidget(self.dl)

        self.sl = QLabel("")
        cl2.addWidget(self.sl)

        lay.addWidget(card2)
        lay.addStretch()

    def on_enter(self):
        pass

    def _sf(self):
        self.fp.setVisible(True)
        self.fp.setRange(0, 10)
        self.sfb.setEnabled(False)
        self._ft = ScanFilterThread(self.mw.scanner)
        self._ft.progress.connect(lambda i, t, m: self.fp.setValue(i))
        self._ft.finished.connect(self._onf)
        self._ft.start()

    def _onf(self, filters):
        self.fp.setVisible(False)
        self.sfb.setEnabled(True)
        self.fc.clear()
        if filters:
            for f in filters:
                self.fc.addItem(f)
            self.sdb.setEnabled(True)
        else:
            self.fc.addItem("Не найдено")

    def _sd(self):
        ud = self.fc.currentText()
        if "Не найдено" in ud or "Нажми" in ud:
            return
        self.hint.setVisible(True)
        self.dp.setVisible(True)
        self.dp.setRange(0, 100)
        self.sdb.setEnabled(False)
        self.dl.clear()
        self._dt = ScanDevicesThread(self.mw.scanner, ud)
        self._dt.progress.connect(lambda e, d, nd, np: self.dp.setValue(min(int(e / d * 100), 100) if d > 0 else 0))
        self._dt.finished_json.connect(self._ond)
        self._dt.start()

    def _ond(self, js):
        self.dp.setVisible(False)
        self.hint.setVisible(False)
        self.sdb.setEnabled(True)
        self.dl.clear()
        try:
            raw = json.loads(js)
            self.devices = {}
            for k, v in raw.items():
                da = int(k)
                eps = {int(ek): ev for ek, ev in v.get("endpoints", {}).items()}
                self.devices[da] = {"endpoints": eps, "total_packets": v.get("total_packets", 0)}
        except:
            return
        for da, dd in sorted(self.devices.items()):
            parts = [f"EP 0x{ep:02X} ({ei['packet_count']}pkts)" for ep, ei in sorted(dd["endpoints"].items())]
            samples = "".join(f" [{s}]" for ep, ei in sorted(dd["endpoints"].items()) for s in ei["samples"][:1])
            item = QListWidgetItem(f"Device {da}  •  {dd['total_packets']} pkts  •  {', '.join(parts)}{samples}")
            item.setData(Qt.UserRole, da)
            self.dl.addItem(item)

    def _sel(self, item):
        da = item.data(Qt.UserRole)
        self.mw.selected_device = da
        self.mw.selected_filter = self.fc.currentText()
        self.mw.device_info = {"device_address": da, "usbpcap_filter": self.mw.selected_filter}
        self.sl.setText(f"✓ Device {da}")
        self.sl.setStyleSheet("color:#4fae4e;font-weight:600;")


class CalibratePage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.cur_idx = -1
        self.action_cards = {}
        self._is_recal = False
        self._recal_list = []
        self._recal_idx = -1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 16, 28, 16)
        lay.setSpacing(10)

        t = QLabel("Калибровка")
        t.setObjectName("title")
        lay.addWidget(t)

        of = QFrame()
        of.setObjectName("card")
        ol = QHBoxLayout(of)
        ol.setContentsMargins(14, 10, 14, 10)
        self.olbl = QLabel("0/12")
        self.olbl.setStyleSheet("font-size:13px;font-weight:600;")
        ol.addWidget(self.olbl)
        self.op = QProgressBar()
        self.op.setRange(0, len(ACTIONS))
        ol.addWidget(self.op, 1)
        self.oc = QLabel("0%")
        self.oc.setStyleSheet("font-size:13px;font-weight:600;color:#5d6066;")
        ol.addWidget(self.oc)
        lay.addWidget(of)

        self.af = QFrame()
        self.af.setObjectName("card_active")
        al = QVBoxLayout(self.af)
        al.setContentsMargins(16, 16, 16, 16)
        self.ai = QLabel("🖱️")
        self.ai.setAlignment(Qt.AlignCenter)
        self.ai.setStyleSheet("font-size:40px;background:transparent;")
        al.addWidget(self.ai)
        self.ainst = QLabel("Нажми Старт")
        self.ainst.setObjectName("action_label")
        self.ainst.setAlignment(Qt.AlignCenter)
        self.ainst.setWordWrap(True)
        al.addWidget(self.ainst)
        self.cdl = QLabel("")
        self.cdl.setObjectName("countdown_label")
        self.cdl.setAlignment(Qt.AlignCenter)
        al.addWidget(self.cdl)
        self.ap = QProgressBar()
        self.ap.setRange(0, 100)
        self.ap.setVisible(False)
        al.addWidget(self.ap)
        self.pcl = QLabel("")
        self.pcl.setAlignment(Qt.AlignCenter)
        self.pcl.setStyleSheet("color:#8e9297;font-size:12px;")
        al.addWidget(self.pcl)
        self.tl = QLabel("")
        self.tl.setObjectName("truth_hex")
        self.tl.setAlignment(Qt.AlignCenter)
        self.tl.setVisible(False)
        al.addWidget(self.tl)
        lay.addWidget(self.af)

        br = QHBoxLayout()
        br.setSpacing(8)
        self.startb = QPushButton("Старт")
        self.startb.setObjectName("primary")
        self.startb.clicked.connect(self._start)
        br.addWidget(self.startb)
        self.skipb = QPushButton("Пропустить")
        self.skipb.clicked.connect(self._skip)
        self.skipb.setEnabled(False)
        br.addWidget(self.skipb)
        self.recalb = QPushButton("Перекалибровать")
        self.recalb.setObjectName("danger")
        self.recalb.clicked.connect(self._recal)
        self.recalb.setVisible(False)
        br.addWidget(self.recalb)
        lay.addLayout(br)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sw = QWidget()
        self.rl = QVBoxLayout(sw)
        self.rl.setSpacing(4)
        self.rl.setContentsMargins(0, 0, 0, 0)
        self.rl.addStretch()
        sa.setWidget(sw)
        lay.addWidget(sa, 1)

    def on_enter(self):
        if self.mw.selected_device is None:
            self.ainst.setText("⚠️ Сначала выбери устройство")
            self.startb.setEnabled(False)
            return
        self.startb.setEnabled(True)
        self.ainst.setText(f"Device {self.mw.selected_device} • Нажми Старт")

    def _start(self):
        self.startb.setEnabled(False)
        self.skipb.setEnabled(True)
        self.recalb.setVisible(False)
        self._is_recal = False
        self._sct = StartCaptureThread(self.mw.capture, self.mw.selected_filter, self.mw.selected_device)
        self._sct.ready.connect(self._onready)
        self._sct.start()

    def _onready(self):
        self.cur_idx = -1
        self._next()

    def _next(self):
        self.cur_idx += 1
        if self.cur_idx >= len(ACTIONS):
            self._done()
            return
        name, instr, icon, dur = ACTIONS[self.cur_idx]
        self._setup(name, instr, icon, dur)

    def _nextr(self):
        self._recal_idx += 1
        if self._recal_idx >= len(self._recal_list):
            self._done()
            return
        name, instr, icon, dur = self._recal_list[self._recal_idx]
        if name in self.action_cards:
            w = self.action_cards.pop(name)
            self.rl.removeWidget(w)
            w.deleteLater()
        self._setup(name, instr, icon, dur)

    def _setup(self, name, instr, icon, dur):
        prefix = "🔄 " if self._is_recal else ""
        self.ai.setText(icon)
        self.ainst.setText(f"{prefix}{instr}")
        self.cdl.setText("2")
        self.pcl.setText("")
        self.tl.setVisible(False)
        self.ap.setVisible(False)
        if not self._is_recal:
            self.olbl.setText(f"{self.cur_idx+1}/{len(ACTIONS)}")
            self.op.setValue(self.cur_idx)
        self._cdr = 2
        self._cd = dur
        self._cn = name
        self._cdt = QTimer()
        self._cdt.timeout.connect(self._tick)
        self._cdt.start(1000)

    def _tick(self):
        self._cdr -= 1
        if self._cdr > 0:
            self.cdl.setText(str(self._cdr))
        else:
            self._cdt.stop()
            self.cdl.setText("● REC")
            self.cdl.setStyleSheet("font-size:42px;font-weight:700;color:#4fae4e;")
            self._rec()

    def _rec(self):
        self.ap.setVisible(True)
        self.ap.setValue(0)
        self.mw.capture.drain(0.02)
        self._ct = CaptureThread(self.mw.capture, self._cd)
        self._ct.packet_received.connect(self._onpkt)
        self._ct.finished.connect(self._onrec)
        self._ct.start()

    def _onpkt(self, c, r):
        pct = int(((self._cd - r) / self._cd) * 100) if self._cd > 0 else 0
        self.ap.setValue(min(pct, 100))
        self.pcl.setText(f"📦 {c}")

    def _onrec(self, pkts):
        name = self._cn
        self.ap.setValue(100)
        self.mw.calibrator.store_action_data(name, pkts)
        r = self.mw.calibrator.validate_action(name, pkts)
        self.mw.analyzer.ingest_many(pkts)
        self._addcard(name, r)
        if r.truth and r.truth.get("data"):
            self.tl.setText(f"[{r.truth['data']}] {r.truth['percentage']}%")
            self.tl.setVisible(True)
        oc = self.mw.calibrator.get_overall_confidence()
        self.oc.setText(f"{oc:.0%}")
        color = "#4fae4e" if oc >= 0.7 else "#e8a838" if oc >= 0.5 else "#eb5757"
        self.oc.setStyleSheet(f"font-size:13px;font-weight:600;color:{color};")
        self.cdl.setStyleSheet("font-size:42px;font-weight:700;color:#6ab2f2;")
        QTimer.singleShot(400, self._nextr if self._is_recal else self._next)

    def _addcard(self, name, r):
        c = QFrame()
        c.setObjectName("card_success" if r.is_valid else "card_error")
        cl = QHBoxLayout(c)
        cl.setContentsMargins(10, 6, 10, 6)
        cl.setSpacing(8)

        cl.addWidget(QLabel("✓" if r.is_valid else "✗"))

        nl = QLabel(name)
        nl.setStyleSheet("font-weight:600;min-width:100px;font-size:12px;")
        cl.addWidget(nl)

        cp = int(r.confidence * 100)
        cb = QProgressBar()
        cb.setRange(0, 100)
        cb.setValue(cp)
        cb.setFixedWidth(70)
        cb.setFixedHeight(12)
        cb.setFormat(f"{cp}%")
        bg = "#4fae4e" if cp >= 70 else "#eb5757"
        cb.setStyleSheet(f"QProgressBar{{background:#2e3035;border-radius:6px;font-size:9px;}}QProgressBar::chunk{{background:{bg};border-radius:6px;}}")
        cl.addWidget(cb)

        if r.truth and r.truth.get("data"):
            td = QLabel(r.truth["data"])
            td.setObjectName("mono")
            td.setStyleSheet("font-size:10px;color:#6ab2f2;background:transparent;")
            cl.addWidget(td)

        dl = QLabel(r.validation_details)
        dl.setStyleSheet("color:#5d6066;font-size:10px;")
        cl.addWidget(dl, 1)

        pl = QLabel(f"📦{len(r.packets)}")
        pl.setStyleSheet("color:#5d6066;font-size:10px;")
        cl.addWidget(pl)

        self.rl.insertWidget(self.rl.count() - 1, c)
        self.action_cards[name] = c

    def _skip(self):
        if hasattr(self, "_ct") and self._ct.isRunning():
            return
        if hasattr(self, "_cdt"):
            self._cdt.stop()
        name = self._cn
        self.mw.calibrator.store_action_data(name, [])
        r = CalibrationResult(name, [])
        r.needs_recalibration = True
        r.validation_details = "Пропущено"
        self.mw.calibrator.results[name] = r
        self._addcard(name, r)
        self.cdl.setStyleSheet("font-size:42px;font-weight:700;color:#6ab2f2;")
        QTimer.singleShot(300, self._nextr if self._is_recal else self._next)

    def _done(self):
        self.ainst.setText("Калибровка завершена")
        self.ai.setText("✓")
        self.cdl.setText("")
        self.skipb.setEnabled(False)
        self.ap.setVisible(False)
        self.tl.setVisible(False)
        self.op.setValue(len(ACTIONS))
        failed = self.mw.calibrator.get_failed_actions()
        if failed:
            self.recalb.setVisible(True)
            self.recalb.setText(f"Перекалибровать ({len(failed)})")
            self.pcl.setText(f"⚠️ {len(failed)} ниже {VALIDATION_THRESHOLD:.0%}")
        else:
            self.pcl.setText("✓ Всё пройдено")
        self.startb.setText("Повторить")
        self.startb.setEnabled(True)

    def _recal(self):
        failed = self.mw.calibrator.get_failed_actions()
        if not failed:
            return
        self._recal_list = [(n, i, ic, d) for n, i, ic, d in ACTIONS if n in failed]
        self._recal_idx = -1
        self._is_recal = True
        self.recalb.setVisible(False)
        self.skipb.setEnabled(True)
        self._nextr()


class ResultsPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc = QWidget()
        self.lay = QVBoxLayout(sc)
        self.lay.setContentsMargins(28, 16, 28, 16)
        self.lay.setSpacing(12)
        scroll.setWidget(sc)
        outer.addWidget(scroll)

        t = QLabel("Результаты анализа")
        t.setObjectName("title")
        self.lay.addWidget(t)

        # Truth card
        self.truth_card = QFrame()
        self.truth_card.setObjectName("card")
        tc = QVBoxLayout(self.truth_card)
        tc.setContentsMargins(16, 14, 16, 14)
        tc.setSpacing(8)
        tc.addWidget(QLabel("🎯  Truth Packets"))
        self.truth_container = QVBoxLayout()
        self.truth_container.setSpacing(4)
        tc.addLayout(self.truth_container)
        self.lay.addWidget(self.truth_card)

        # Report format card
        fc = QFrame()
        fc.setObjectName("card")
        fl = QVBoxLayout(fc)
        fl.setContentsMargins(16, 14, 16, 14)
        fl.setSpacing(8)
        fl.addWidget(QLabel("🔬  Формат репорта"))
        self.ft = QTableWidget()
        self.ft.setColumnCount(5)
        self.ft.setHorizontalHeaderLabels(["Offset", "Name", "Type", "Size", "Description"])
        self.ft.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.ft.horizontalHeader().setStretchLastSection(True)
        self.ft.verticalHeader().setVisible(False)
        self.ft.setEditTriggers(QTableWidget.NoEditTriggers)
        fl.addWidget(self.ft)
        self.lay.addWidget(fc)

        # Byte analysis card
        bc = QFrame()
        bc.setObjectName("card")
        bl = QVBoxLayout(bc)
        bl.setContentsMargins(16, 14, 16, 14)
        bl.setSpacing(8)
        bl.addWidget(QLabel("📊  Байты"))
        self.ep_info = QLabel("")
        self.ep_info.setStyleSheet("color:#8e9297;font-size:11px;")
        bl.addWidget(self.ep_info)
        self.bt = QTableWidget()
        self.bt.setColumnCount(8)
        self.bt.setHorizontalHeaderLabels(["Byte", "Unique", "Const", "Min(s)", "Max(s)", "Changes", "Role", "Details"])
        self.bt.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.bt.horizontalHeader().setStretchLastSection(True)
        self.bt.verticalHeader().setVisible(False)
        self.bt.setEditTriggers(QTableWidget.NoEditTriggers)
        bl.addWidget(self.bt)
        self.lay.addWidget(bc)

        # JSON card
        jc = QFrame()
        jc.setObjectName("card")
        jl = QVBoxLayout(jc)
        jl.setContentsMargins(16, 14, 16, 14)
        jl.setSpacing(8)
        jh = QHBoxLayout()
        jh.addWidget(QLabel("📋  JSON"))
        jh.addStretch()
        self.copy_btn = QPushButton("Копировать")
        self.copy_btn.setObjectName("ghost")
        self.copy_btn.setFixedHeight(28)
        self.copy_btn.clicked.connect(self._copy)
        jh.addWidget(self.copy_btn)
        jl.addLayout(jh)
        self.jv = QTextEdit()
        self.jv.setReadOnly(True)
        self.jv.setMinimumHeight(200)
        jl.addWidget(self.jv)
        self.lay.addWidget(jc)

        # Save card
        sc2 = QFrame()
        sc2.setObjectName("card")
        sl = QHBoxLayout(sc2)
        sl.setContentsMargins(16, 12, 16, 12)
        sl.addWidget(QLabel("💾"))
        sv = QVBoxLayout()
        sv.setSpacing(2)
        sv.addWidget(QLabel("Сохранить отчёт"))
        self.sst = QLabel("JSON")
        self.sst.setStyleSheet("color:#8e9297;font-size:11px;")
        sv.addWidget(self.sst)
        sl.addLayout(sv, 1)
        self.saveb = QPushButton("Сохранить")
        self.saveb.setObjectName("primary")
        self.saveb.setFixedWidth(120)
        self.saveb.clicked.connect(self._save)
        sl.addWidget(self.saveb)
        self.lay.addWidget(sc2)
        self.lay.addSpacing(20)

    def on_enter(self):
        try:
            self.mw.capture.stop()
        except:
            pass
        fmt = self.mw.analyzer.analyze(self.mw.calibrator.raw_packets)
        truth = self.mw.calibrator.get_truth_summary()

        # Clear truth container
        while self.truth_container.count():
            item = self.truth_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for an, t in truth.items():
            row = QFrame()
            row.setStyleSheet("QFrame{background:#17181c;border-radius:6px;}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 6, 10, 6)
            rl.setSpacing(10)

            nl = QLabel(an)
            nl.setFixedWidth(110)
            nl.setStyleSheet("font-weight:600;font-size:12px;color:#e4e6eb;background:transparent;")
            rl.addWidget(nl)

            if t and t.get("data"):
                hl = QLabel(t["data"])
                hl.setStyleSheet('font-family:monospace;font-size:11px;color:#6ab2f2;background:#1a1d21;border-radius:4px;padding:2px 8px;')
                rl.addWidget(hl)
                pc = "#4fae4e" if t["is_truth"] else "#eb5757"
                pl = QLabel(f"{t['percentage']}%")
                pl.setFixedWidth(45)
                pl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                pl.setStyleSheet(f"font-weight:700;color:{pc};font-size:12px;background:transparent;")
                rl.addWidget(pl)
            else:
                rl.addWidget(QLabel("—"))
            rl.addStretch()
            self.truth_container.addWidget(row)

        fields = fmt.get("fields", [])
        self.ft.setRowCount(len(fields))
        for i, f in enumerate(fields):
            row_data = [
                str(f.get("offset", "")),
                f.get("name", ""),
                f.get("type", ""),
                str(f.get("size", "")),
                f.get("description", "")
            ]
            for j, val in enumerate(row_data):
                item = QTableWidgetItem(val)
                if j == 1:
                    item.setForeground(QColor("#6ab2f2"))
                self.ft.setItem(i, j, item)
        self.ft.setFixedHeight(max(80, 30 + len(fields) * 30))

        for ep_addr, ea in sorted(self.mw.analyzer.endpoints.items()):
            self.ep_info.setText(
                f"EP 0x{ep_addr:02X} • {ea.total_packets}pkts • {ea.get_dominant_length()}B • {ea.get_polling_rate_hz():.0f}Hz"
            )
            self.bt.setRowCount(len(ea.byte_analysis))
            for row, (idx, ba) in enumerate(sorted(ea.byte_analysis.items())):
                self.bt.setItem(row, 0, QTableWidgetItem(f"[{idx}]"))
                self.bt.setItem(row, 1, QTableWidgetItem(str(len(ba.values_seen))))
                ci = QTableWidgetItem("●" if ba.is_constant else "—")
                ci.setTextAlignment(Qt.AlignCenter)
                self.bt.setItem(row, 2, ci)
                self.bt.setItem(row, 3, QTableWidgetItem(str(ba.min_signed)))
                self.bt.setItem(row, 4, QTableWidgetItem(str(ba.max_signed)))
                self.bt.setItem(row, 5, QTableWidgetItem(str(ba.change_count)))
                role = "—"
                for f in fields:
                    if f.get("offset", -1) <= idx < f.get("offset", -1) + f.get("size", 1):
                        role = f.get("name", "").upper()
                        break
                ri = QTableWidgetItem(role)
                if role != "—":
                    ri.setForeground(QColor("#4fae4e"))
                self.bt.setItem(row, 6, ri)
                self.bt.setItem(row, 7, QTableWidgetItem(""))
            self.bt.setFixedHeight(max(100, 30 + len(ea.byte_analysis) * 28))
            break  # Only show first endpoint for simplicity

        report = {
            "report_format": fmt,
            "truth_packets": {n: (t["data"] if t else None) for n, t in truth.items()}
        }
        self.jv.setPlainText(json.dumps(report, indent=2, ensure_ascii=False))

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.jv.toPlainText())
        self.copy_btn.setText("✓")
        QTimer.singleShot(2000, lambda: self.copy_btn.setText("Копировать"))

    def _save(self):
        p = self.mw.analyzer.save_report(self.mw.config["output_dir"], self.mw.device_info, self.mw.calibrator)
        self.sst.setText(f"✓ {p}")
        self.sst.setStyleSheet("color:#4fae4e;font-weight:600;font-size:11px;")


class SketchGeneratorPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        self.generated_sketch = ""
        self.generated_library_h = ""
        self.generated_library_cpp = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 16, 28, 16)
        lay.setSpacing(12)

        t = QLabel("Генерация скетча")
        t.setObjectName("title")
        lay.addWidget(t)

        ic, il = make_card()
        il.addWidget(QLabel("Скетч под вашу мышь:"))
        self.proto_summary = QLabel("")
        self.proto_summary.setStyleSheet("color:#8e9297;font-size:12px;")
        self.proto_summary.setWordWrap(True)
        il.addWidget(self.proto_summary)
        lay.addWidget(ic)

        # Вкладки для просмотра файлов
        tab_frame = QFrame()
        tab_frame.setObjectName("card")
        tab_layout = QVBoxLayout(tab_frame)

        # Переключатель файлов
        file_selector = QHBoxLayout()
        self.btn_sketch = QPushButton("📄 mouse_emulator.ino")
        self.btn_sketch.setObjectName("primary")
        self.btn_sketch.clicked.connect(lambda: self.show_file("sketch"))
        file_selector.addWidget(self.btn_sketch)

        self.btn_h = QPushButton("📚 mouse_config.h")
        self.btn_h.setObjectName("ghost")
        self.btn_h.clicked.connect(lambda: self.show_file("h"))
        file_selector.addWidget(self.btn_h)

        self.btn_cpp = QPushButton("📚 mouse_config.cpp")
        self.btn_cpp.setObjectName("ghost")
        self.btn_cpp.clicked.connect(lambda: self.show_file("cpp"))
        file_selector.addWidget(self.btn_cpp)

        file_selector.addStretch()
        tab_layout.addLayout(file_selector)

        # Редактор для текущего файла
        self.file_editor = QTextEdit()
        self.file_editor.setReadOnly(True)
        self.file_editor.setFont(QFont("JetBrains Mono", 10))
        self.file_editor.setMinimumHeight(400)
        tab_layout.addWidget(self.file_editor)

        lay.addWidget(tab_frame)

        # Кнопки действий
        br = QHBoxLayout()
        self.copy_btn = QPushButton("📋 Копировать текущий")
        self.copy_btn.setObjectName("accent")
        self.copy_btn.clicked.connect(self._copy_current)
        br.addWidget(self.copy_btn)

        self.save_all_btn = QPushButton("💾 Сохранить всё")
        self.save_all_btn.setObjectName("primary")
        self.save_all_btn.clicked.connect(self._save_all)
        br.addWidget(self.save_all_btn)

        br.addStretch()
        lay.addLayout(br)
        lay.addStretch()

    def on_enter(self):
        try:
            self.generated_sketch, self.generated_library_h, self.generated_library_cpp = self._generate_all()
            self.show_file("sketch")
            fmt = self.mw.analyzer.report_format
            fields = fmt.get("fields", [])
            parts = [f"EP:{fmt.get('endpoint', '?')}", f"Report:{fmt.get('total_size', 0)}B"]
            for f in fields:
                parts.append(f"{f['name']}@{f['offset']}")
            self.proto_summary.setText(" | ".join(parts))
        except Exception as e:
            import traceback
            self.file_editor.setPlainText(f"Ошибка:\n{e}\n{traceback.format_exc()}")

    def show_file(self, file_type):
        """Переключение между файлами в редакторе"""
        if file_type == "sketch":
            self.file_editor.setPlainText(self.generated_sketch)
            self.btn_sketch.setObjectName("primary")
            self.btn_h.setObjectName("ghost")
            self.btn_cpp.setObjectName("ghost")
        elif file_type == "h":
            self.file_editor.setPlainText(self.generated_library_h)
            self.btn_sketch.setObjectName("ghost")
            self.btn_h.setObjectName("primary")
            self.btn_cpp.setObjectName("ghost")
        else:  # cpp
            self.file_editor.setPlainText(self.generated_library_cpp)
            self.btn_sketch.setObjectName("ghost")
            self.btn_h.setObjectName("ghost")
            self.btn_cpp.setObjectName("primary")

        # Обновляем стили кнопок
        for btn in [self.btn_sketch, self.btn_h, self.btn_cpp]:
            btn.style().polish(btn)

    def _generate_all(self):
        """Генерирует скетч с прямым HID, строго по данным калибровки"""
        fmt = self.mw.analyzer.report_format
        fields = fmt.get("fields", [])
        device_id = self.mw.selected_device or "unknown"

        # Извлекаем информацию о полях ИЗ КАЛИБРОВКИ
        btn_field = next((f for f in fields if f["name"] == "buttons"), None)
        wheel_field = next((f for f in fields if f["name"] == "wheel"), None)
        x_field = next((f for f in fields if f["name"] == "x_axis"), None)
        y_field = next((f for f in fields if f["name"] == "y_axis"), None)

        # Смещения (абсолютные, без домыслов)
        btn_offset = btn_field["offset"] if btn_field else 0
        wheel_offset = wheel_field["offset"] if wheel_field else -1
        x_off = x_field["offset"] if x_field else -1
        y_off = y_field["offset"] if y_field else -1

        # Типы данных и знаки
        x_type = x_field.get("type", "int8") if x_field else "int8"
        y_type = y_field.get("type", "int8") if y_field else "int8"
        x_sign = x_field.get("sign", "normal") if x_field else "normal"
        y_sign = y_field.get("sign", "normal") if y_field else "normal"

        # Маски кнопок (какие биты реально используются)
        button_bits = {}
        if btn_field and "bits" in btn_field:
            button_bits = btn_field["bits"]  # например {"0":"left", "1":"right", ...}

        # Формируем массив масок для удобства
        left_bit = None
        right_bit = None
        middle_bit = None
        back_bit = None
        forward_bit = None
        for bit, name in button_bits.items():
            if name == "left":
                left_bit = int(bit)
            elif name == "right":
                right_bit = int(bit)
            elif name == "middle":
                middle_bit = int(bit)
            elif name == "back":
                back_bit = int(bit)
            elif name == "forward":
                forward_bit = int(bit)

        # Если калибровка не дала битов, используем стандартные
        if left_bit is None: left_bit = 0
        if right_bit is None: right_bit = 1
        if middle_bit is None: middle_bit = 2
        if back_bit is None: back_bit = 3
        if forward_bit is None: forward_bit = 4

        # Генерируем скетч
        sketch = f"""/*
     * Arduino Mouse Emulator - Direct HID (calibration-based)
     * Device: {device_id}
     * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
     *
     * This sketch uses raw HID reports without any report ID.
     * Button bits are mapped exactly as calibrated.
     */

    #include <hidboot.h>
    #include <usbhub.h>
    #include <SPI.h>
    #include <HID.h>

    //==============================================================================
    // Custom HID Report Descriptor - Standard Mouse (NO REPORT ID)
    //==============================================================================
    static const uint8_t _hidReportDescriptor[] PROGMEM = {{
        0x05, 0x01,        // Usage Page (Generic Desktop)
        0x09, 0x02,        // Usage (Mouse)
        0xA1, 0x01,        // Collection (Application)
        0x09, 0x01,        //   Usage (Pointer)
        0xA1, 0x00,        //   Collection (Physical)

        // Buttons 1-5 (5 bits)
        0x05, 0x09,        //     Usage Page (Button)
        0x19, 0x01,        //     Usage Minimum (1)
        0x29, 0x05,        //     Usage Maximum (5)
        0x15, 0x00,        //     Logical Minimum (0)
        0x25, 0x01,        //     Logical Maximum (1)
        0x95, 0x05,        //     Report Count (5)
        0x75, 0x01,        //     Report Size (1)
        0x81, 0x02,        //     Input (Data,Var,Abs)

        // Padding to byte boundary (3 bits)
        0x95, 0x01,        //     Report Count (1)
        0x75, 0x03,        //     Report Size (3)
        0x81, 0x01,        //     Input (Const)

        // X, Y, Wheel (8 bits each, relative)
        0x05, 0x01,        //     Usage Page (Generic Desktop)
        0x09, 0x30,        //     Usage (X)
        0x09, 0x31,        //     Usage (Y)
        0x09, 0x38,        //     Usage (Wheel)
        0x15, 0x81,        //     Logical Minimum (-127)
        0x25, 0x7F,        //     Logical Maximum (127)
        0x75, 0x08,        //     Report Size (8)
        0x95, 0x03,        //     Report Count (3)
        0x81, 0x06,        //     Input (Data,Var,Rel)

        0xC0,              //   End Collection
        0xC0               // End Collection
    }};

    //==============================================================================
    // Mouse Parser - Uses calibration data to decode raw report
    //==============================================================================
    class MouseRptParser : public HIDReportParser {{
    public:
        void Parse(USBHID *hid, bool is_rpt_id, uint8_t len, uint8_t *buf) override {{
            (void)hid; (void)is_rpt_id;

            // USB Host Shield often adds report ID (0x01) as first byte
            uint8_t* data = buf;
            uint8_t dataLen = len;
            if (len > 0 && buf[0] == 0x01) {{
                data = buf + 1;
                dataLen--;
            }}

            // Need at least enough bytes for our fields
            uint8_t maxOffset = 0;
            if ({btn_offset} >= 0) maxOffset = max(maxOffset, (uint8_t){btn_offset});
            if ({x_off} >= 0) {{
                maxOffset = max(maxOffset, (uint8_t){x_off});
                if (strcmp("{x_type}", "int16_le") == 0) maxOffset = max(maxOffset, (uint8_t)({x_off}+1));
            }}
            if ({y_off} >= 0) {{
                maxOffset = max(maxOffset, (uint8_t){y_off});
                if (strcmp("{y_type}", "int16_le") == 0) maxOffset = max(maxOffset, (uint8_t)({y_off}+1));
            }}
            if ({wheel_offset} >= 0) maxOffset = max(maxOffset, (uint8_t){wheel_offset});

            if (dataLen <= maxOffset) return;

            //----------------------------------------------------------------------
            // 1. Buttons - use raw bits from calibrated offset
            //----------------------------------------------------------------------
            uint8_t buttons = 0;
            if ({btn_offset} >= 0 && {btn_offset} < dataLen) {{
                buttons = data[{btn_offset}];
            }}

            //----------------------------------------------------------------------
            // 2. X axis
            //----------------------------------------------------------------------
            int16_t dx = 0;
            if ({x_off} >= 0 && {x_off} < dataLen) {{
                if (strcmp("{x_type}", "int16_le") == 0 && {x_off}+1 < dataLen) {{
                    dx = (int16_t)(data[{x_off}] | (data[{x_off+1}] << 8));
                }} else {{
                    dx = (int8_t)data[{x_off}];
                }}
                if (strcmp("{x_sign}", "inverted") == 0) dx = -dx;
            }}

            //----------------------------------------------------------------------
            // 3. Y axis
            //----------------------------------------------------------------------
            int16_t dy = 0;
            if ({y_off} >= 0 && {y_off} < dataLen) {{
                if (strcmp("{y_type}", "int16_le") == 0 && {y_off}+1 < dataLen) {{
                    dy = (int16_t)(data[{y_off}] | (data[{y_off+1}] << 8));
                }} else {{
                    dy = (int8_t)data[{y_off}];
                }}
                if (strcmp("{y_sign}", "inverted") == 0) dy = -dy;
            }}

            //----------------------------------------------------------------------
            // 4. Wheel
            //----------------------------------------------------------------------
            int8_t wheel = 0;
            if ({wheel_offset} >= 0 && {wheel_offset} < dataLen) {{
                wheel = (int8_t)data[{wheel_offset}];
            }}

            //----------------------------------------------------------------------
            // 5. Send raw HID report (4 bytes: buttons, X, Y, wheel)
            //----------------------------------------------------------------------
            uint8_t report[4];

            // Handle large movements by splitting into chunks
            int16_t remX = dx;
            int16_t remY = dy;

            while (remX != 0 || remY != 0) {{
                int8_t partX = constrain(remX, -127, 127);
                int8_t partY = constrain(remY, -127, 127);

                report[0] = buttons;
                report[1] = (uint8_t)partX;
                report[2] = (uint8_t)partY;
                report[3] = (uint8_t)wheel;

                HID().SendReport(0, report, 4);

                remX -= partX;
                remY -= partY;

                if (remX != 0 || remY != 0) delay(1);
            }}

            // If only wheel movement
            if (dx == 0 && dy == 0 && wheel != 0) {{
                report[0] = buttons;
                report[1] = 0;
                report[2] = 0;
                report[3] = (uint8_t)wheel;
                HID().SendReport(0, report, 4);
            }}
        }}
    }};

    //==============================================================================
    // Global objects
    //==============================================================================
    USB Usb;
    USBHub Hub(&Usb);
    HIDBoot<USB_HID_PROTOCOL_MOUSE> HidMouse(&Usb);
    MouseRptParser Prs;
    bool usbInitialized = false;
    unsigned long lastInitAttempt = 0;
    const unsigned long REINIT_INTERVAL = 2000;

    //==============================================================================
    // Setup
    //==============================================================================
    void setup() {{
        Serial.begin(115200);
        delay(1000);

        // Install custom HID descriptor
        static HIDSubDescriptor node(_hidReportDescriptor, sizeof(_hidReportDescriptor));
        HID().AppendDescriptor(&node);

        // Initialize USB host
        for (uint8_t i = 0; i < 5; i++) {{
            if (Usb.Init() == -1) {{
                delay(500);
            }} else {{
                usbInitialized = true;
                break;
            }}
        }}

        if (usbInitialized) {{
            delay(200);
            HidMouse.SetReportParser(0, &Prs);
        }}
        lastInitAttempt = millis();
    }}

    //==============================================================================
    // Main loop
    //==============================================================================
    void loop() {{
        if (!usbInitialized) {{
            if (millis() - lastInitAttempt >= REINIT_INTERVAL) {{
                for (uint8_t i = 0; i < 5; i++) {{
                    if (Usb.Init() == -1) {{
                        delay(500);
                    }} else {{
                        usbInitialized = true;
                        HidMouse.SetReportParser(0, &Prs);
                        break;
                    }}
                }}
                lastInitAttempt = millis();
            }}
            return;
        }}
        Usb.Task();
    }}
    """

        return sketch, "", ""

    def _copy_current(self):
        """Копирует текущий отображаемый файл в буфер обмена"""
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.file_editor.toPlainText())
        self.copy_btn.setText("✓ Скопировано")
        QTimer.singleShot(2000, lambda: self.copy_btn.setText("📋 Копировать текущий"))

    def _save_all(self):
        """Сохраняет все три файла в выбранную папку"""
        folder = QFileDialog.getExistingDirectory(
            self, "Выберите папку для сохранения",
            str(Path.home()), QFileDialog.ShowDirsOnly
        )
        if not folder:
            return

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        base_name = f"mouse_emulator_{timestamp}"

        try:
            # Сохраняем скетч
            sketch_path = Path(folder) / f"{base_name}.ino"
            with open(sketch_path, "w", encoding="utf-8") as f:
                f.write(self.generated_sketch)

            # Сохраняем .h
            h_path = Path(folder) / "mouse_config.h"
            with open(h_path, "w", encoding="utf-8") as f:
                f.write(self.generated_library_h)

            # Сохраняем .cpp
            cpp_path = Path(folder) / "mouse_config.cpp"
            with open(cpp_path, "w", encoding="utf-8") as f:
                f.write(self.generated_library_cpp)

            # Сохраняем README с инструкцией
            readme_path = Path(folder) / "README.txt"
            with open(readme_path, "w", encoding="utf-8") as f:
                f.write(f"""Mouse Emulator Files
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

FILES:
- {base_name}.ino - Main Arduino sketch
- mouse_config.h  - Custom library header
- mouse_config.cpp - Custom library implementation

SETUP INSTRUCTIONS:
1. Make sure you have USB Host Shield 2.0 library installed
2. For custom boards:
   - Copy the ENTIRE Mouse library folder from standard Arduino to /libs/
   - Structure must be: libs/Mouse/src/Mouse.cpp and Mouse.h
   - Also need library.properties file
3. Open {base_name}.ino in Arduino IDE
4. Upload to your board

The mouse_config files are specific to your mouse and must stay together with the sketch.
""")

            self.save_all_btn.setText(f"✓ Сохранено в {folder}")
            QTimer.singleShot(3000, lambda: self.save_all_btn.setText("💾 Сохранить всё"))

        except Exception as e:
            self.file_editor.setPlainText(f"Ошибка сохранения:\n{str(e)}")


class UploadPage(QWidget):
    def __init__(self, mw):
        super().__init__()
        self.mw = mw
        from arduino_uploader import ArduinoUploader
        self.uploader = ArduinoUploader()
        self._upload_thread = None
        self._current_board_id = None
        self._menu_combos = {}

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

        t = QLabel("Загрузка на Arduino")
        t.setObjectName("title")
        lay.addWidget(t)

        # CLI card
        cc, cl = make_card()
        cl.addWidget(QLabel("🔧  Arduino CLI"))
        self.cli_status = QLabel("Поиск...")
        self.cli_status.setStyleSheet("color:#8e9297;font-size:12px;")
        cl.addWidget(self.cli_status)
        cr = QHBoxLayout()
        self.cli_input = QLineEdit()
        self.cli_input.setPlaceholderText("Путь к arduino-cli.exe")
        cr.addWidget(self.cli_input, 1)
        bb = QPushButton("📂")
        bb.setFixedWidth(40)
        bb.clicked.connect(self._browse_cli)
        cr.addWidget(bb)
        cb = QPushButton("Проверить")
        cb.setObjectName("accent")
        cb.setFixedWidth(100)
        cb.clicked.connect(self._check_cli)
        cr.addWidget(cb)
        cl.addLayout(cr)
        lay.addWidget(cc)

        # Libraries card
        lc, ll = make_card()
        ll.addWidget(QLabel("📚  Библиотеки"))
        self.libs_status = QLabel("")
        self.libs_status.setStyleSheet("color:#8e9297;font-size:12px;")
        ll.addWidget(self.libs_status)
        self.libs_container = QVBoxLayout()
        self.libs_container.setSpacing(4)
        ll.addLayout(self.libs_container)
        ll.addWidget(QLabel(f"📁 {self.uploader.get_libs_dir()}"))
        lay.addWidget(lc)

        # Board card
        bc, bl = make_card()
        bl.addWidget(QLabel("🔩  Плата и прошивка"))
        self.hw_status = QLabel("")
        self.hw_status.setStyleSheet("color:#8e9297;font-size:12px;")
        self.hw_status.setWordWrap(True)
        bl.addWidget(self.hw_status)
        brow = QHBoxLayout()
        brow.addWidget(QLabel("Плата:"))
        self.board_combo = QComboBox()
        self.board_combo.currentIndexChanged.connect(self._on_board_selected)
        brow.addWidget(self.board_combo, 1)
        hr = QPushButton("🔄")
        hr.setFixedWidth(40)
        hr.clicked.connect(self._scan_hw)
        brow.addWidget(hr)
        bl.addLayout(brow)

        self.menu_frame = QFrame()
        self.menu_frame.setStyleSheet("QFrame{background:#17181c;border:1px solid #2e3035;border-radius:8px;}")
        self.menu_layout = QVBoxLayout(self.menu_frame)
        self.menu_layout.setContentsMargins(12, 8, 12, 8)
        self.menu_layout.setSpacing(6)
        self.menu_frame.setVisible(False)
        bl.addWidget(self.menu_frame)

        fr = QHBoxLayout()
        fr.addWidget(QLabel("FQBN:"))
        self.fqbn_label = QLabel("")
        self.fqbn_label.setStyleSheet("color:#6ab2f2;font-family:monospace;font-size:11px;background:#17181c;border-radius:4px;padding:4px 8px;")
        self.fqbn_label.setWordWrap(True)
        fr.addWidget(self.fqbn_label, 1)
        bl.addLayout(fr)
        self.hw_path = QLabel(f"📁 {self.uploader.get_hardware_dir()}")
        self.hw_path.setStyleSheet("color:#5d6066;font-size:10px;")
        self.hw_path.setWordWrap(True)
        bl.addWidget(self.hw_path)
        lay.addWidget(bc)

        # Upload card
        uc, ul = make_card()
        ul.addWidget(QLabel("📤  Загрузка"))
        pr = QHBoxLayout()
        pr.addWidget(QLabel("Порт:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(200)
        pr.addWidget(self.port_combo, 1)
        prb = QPushButton("🔄")
        prb.setFixedWidth(40)
        prb.clicked.connect(self._refresh_ports)
        pr.addWidget(prb)
        ul.addLayout(pr)

        ubr = QHBoxLayout()
        ubr.addStretch()
        self.upload_btn = QPushButton("🚀 Компилировать и загрузить")
        self.upload_btn.setObjectName("primary")
        self.upload_btn.setFixedHeight(44)
        self.upload_btn.setMinimumWidth(300)
        self.upload_btn.clicked.connect(self._start_upload)
        ubr.addWidget(self.upload_btn)
        ubr.addStretch()
        ul.addLayout(ubr)

        self.upload_progress = QProgressBar()
        self.upload_progress.setRange(0, 100)
        self.upload_progress.setVisible(False)
        ul.addWidget(self.upload_progress)

        self.upload_status = QLabel("")
        self.upload_status.setAlignment(Qt.AlignCenter)
        self.upload_status.setStyleSheet("font-size:14px;font-weight:600;")
        self.upload_status.setWordWrap(True)
        ul.addWidget(self.upload_status)
        lay.addWidget(uc)

        # Log card
        logc, logl = make_card()
        lh = QHBoxLayout()
        lh.addWidget(QLabel("📋  Лог"))
        lh.addStretch()
        clr = QPushButton("Очистить")
        clr.setObjectName("ghost")
        clr.setFixedHeight(28)
        clr.clicked.connect(lambda: self.log_view.clear())
        lh.addWidget(clr)
        logl.addLayout(lh)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(200)
        self.log_view.setFont(QFont("JetBrains Mono", 9))
        logl.addWidget(self.log_view)
        lay.addWidget(logc)
        lay.addSpacing(20)

    def on_enter(self):
        self._check_cli()
        self._check_libs()
        self._scan_hw()
        self._refresh_ports()

    def _browse_cli(self):
        f, _ = QFileDialog.getOpenFileName(self, "arduino-cli", str(self.uploader.app_dir), "Exe (*.exe);;All (*)")
        if f:
            self.cli_input.setText(f)
            self.uploader.cli_path = f
            self._check_cli()

    def _check_cli(self):
        m = self.cli_input.text().strip()
        if m and Path(m).exists():
            self.uploader.cli_path = m
        else:
            self.uploader.find_cli()
        if self.uploader.cli_path:
            v = self.uploader.get_version() or "?"
            self.cli_status.setText(f"✓ {self.uploader.cli_path}\n  {v}")
            self.cli_status.setStyleSheet("color:#4fae4e;font-size:12px;")
            self.cli_input.setText(self.uploader.cli_path)
            self.upload_btn.setEnabled(True)
        else:
            self.cli_status.setText("✗ не найден")
            self.cli_status.setStyleSheet("color:#eb5757;font-size:12px;")
            self.upload_btn.setEnabled(False)

    def _check_libs(self):
        while self.libs_container.count():
            w = self.libs_container.takeAt(0)
            if w.widget():
                w.widget().deleteLater()
        status = self.uploader.check_libraries()
        ok = True
        for lib, info in status.items():
            row = QFrame()
            row.setStyleSheet("QFrame{background:#17181c;border-radius:6px;}")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 5, 10, 5)
            rl.setSpacing(8)
            found = info["found"]
            color = "#4fae4e" if found else "#eb5757"
            if not found:
                ok = False
            ic = QLabel("✓" if found else "✗")
            ic.setStyleSheet(f"color:{color};font-weight:bold;font-size:14px;background:transparent;")
            ic.setFixedWidth(20)
            rl.addWidget(ic)
            nl = QLabel(lib)
            nl.setStyleSheet("color:#e4e6eb;font-weight:600;font-size:12px;background:transparent;")
            rl.addWidget(nl, 1)
            self.libs_container.addWidget(row)
        self.libs_status.setText("✓ OK" if ok else "⚠ Отсутствуют")
        self.libs_status.setStyleSheet(f"color:{'#4fae4e' if ok else '#e8a838'};font-size:12px;")

    def _scan_hw(self):
        parser = self.uploader.scan_hardware()
        self.board_combo.blockSignals(True)
        self.board_combo.clear()
        if parser and parser.boards:
            boards = parser.get_board_list()
            self.hw_status.setText(f"✓ {len(boards)} плат | vendor={self.uploader.get_hw_vendor()} arch={self.uploader.get_hw_arch()}")
            self.hw_status.setStyleSheet("color:#4fae4e;font-size:12px;")
            for b in boards:
                label = b["name"]
                if b["has_menus"]:
                    mnames = [m["label"] for m in b["menus"].values()]
                    label += f"  ({', '.join(mnames)})"
                self.board_combo.addItem(label, b["id"])
        else:
            self.hw_status.setText("hardware/ не найден — стандартные платы")
            self.hw_status.setStyleSheet("color:#5d6066;font-size:12px;")
            from constants import ARDUINO_BOARDS
            for name, fqbn in ARDUINO_BOARDS.items():
                self.board_combo.addItem(name, fqbn)
        self.board_combo.blockSignals(False)
        if self.board_combo.count() > 0:
            self._on_board_selected(0)

    def _on_board_selected(self, index=None):
        board_id = self.board_combo.currentData()
        if not board_id:
            return
        self._current_board_id = board_id
        self._menu_combos.clear()
        while self.menu_layout.count():
            item = self.menu_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                sub = item.layout()
                while sub.count():
                    si = sub.takeAt(0)
                    if si.widget():
                        si.widget().deleteLater()

        parser = self.uploader.get_boards_parser()
        if parser and board_id in parser.boards:
            menus = parser.get_board_menus(board_id)
            if menus:
                self.menu_frame.setVisible(True)
                for mid, mdata in menus.items():
                    row = QHBoxLayout()
                    row.setSpacing(8)
                    label = QLabel(f"{mdata['label']}:")
                    label.setFixedWidth(120)
                    label.setStyleSheet("color:#8e9297;font-size:12px;background:transparent;")
                    row.addWidget(label)
                    combo = QComboBox()
                    for oid, oname in mdata["options"].items():
                        combo.addItem(oname, oid)
                    combo.currentIndexChanged.connect(self._update_fqbn)
                    row.addWidget(combo, 1)
                    self._menu_combos[mid] = combo
                    self.menu_layout.addLayout(row)
            else:
                self.menu_frame.setVisible(False)
        else:
            self.menu_frame.setVisible(False)
        self._update_fqbn()

    def _update_fqbn(self):
        bid = self._current_board_id
        if not bid:
            self.fqbn_label.setText("")
            return
        parser = self.uploader.get_boards_parser()
        if parser and bid in parser.boards:
            ms = {mid: c.currentData() for mid, c in self._menu_combos.items() if c.currentData()}
            fqbn = self.uploader.build_fqbn(bid, ms)
        else:
            fqbn = bid
        self.fqbn_label.setText(fqbn)

    def _refresh_ports(self):
        self.port_combo.clear()
        ports = self.uploader.list_serial_ports()
        if not ports:
            self.port_combo.addItem("Нет портов")
            return
        for p in ports:
            label = p["port"]
            if p["is_arduino"]:
                label += f"  ★ {p['description']}"
            else:
                label += f"  • {p['description']}"
            if p["manufacturer"]:
                label += f" ({p['manufacturer']})"
            self.port_combo.addItem(label, p["port"])

    def _start_upload(self):
        if not self.uploader.cli_path:
            self._err("arduino-cli не найден")
            return
        port = self.port_combo.currentData()
        if not port:
            self._err("Выбери COM-порт")
            return
        fqbn = self.fqbn_label.text().strip()
        if not fqbn:
            self._err("Выбери плату")
            return

        # Получаем сгенерированные файлы из SketchGeneratorPage
        sketch_page = self.mw.pages[4]
        sketch = sketch_page.generated_sketch
        config_h = sketch_page.generated_library_h
        config_cpp = sketch_page.generated_library_cpp

        if not sketch:
            self._err("Скетч не сгенерирован")
            return

        self.upload_btn.setEnabled(False)
        self.upload_btn.setText("⏳ Загрузка...")
        self.upload_progress.setVisible(True)
        self.upload_progress.setValue(0)
        self.upload_status.setText("")
        self.log_view.clear()

        self._upload_thread = UploadThread(
            self.uploader, sketch, fqbn, port,
            config_h, config_cpp  # Передаём конфиги
        )
        self._upload_thread.log.connect(self._log)
        self._upload_thread.progress.connect(self._prog)
        self._upload_thread.finished.connect(self._done)
        self._upload_thread.start()

    def _err(self, msg):
        self.upload_status.setText(f"✗ {msg}")
        self.upload_status.setStyleSheet("color:#eb5757;font-size:14px;font-weight:600;")

    def _log(self, msg):
        self.log_view.append(msg)
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _prog(self, v):
        self.upload_progress.setValue(v)

    def _done(self, ok, msg):
        self.upload_btn.setEnabled(True)
        self.upload_btn.setText("🚀 Компилировать и загрузить")
        self.upload_progress.setValue(100 if ok else 0)
        if ok:
            self.upload_status.setText("✅ Скетч загружен!")
            self.upload_status.setStyleSheet("color:#4fae4e;font-size:14px;font-weight:600;")
            self._log("\n" + "═" * 50 + "\n✅ ГОТОВО!\n" + "═" * 50)
        else:
            self.upload_status.setText(f"✗ {msg}")
            self.upload_status.setStyleSheet("color:#eb5757;font-size:14px;font-weight:600;")
            self._log(f"\n❌ {msg}")
        QTimer.singleShot(3000, self._refresh_ports)
