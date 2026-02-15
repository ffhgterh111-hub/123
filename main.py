# -*- coding: utf-8 -*-
"""
Main window and application entry point.
"""

import sys
import ctypes
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QFrame, QLabel, QPushButton
from PySide6.QtCore import Qt, QPoint, QRect, QPropertyAnimation, QEasingCurve, Property
from PySide6.QtGui import QPainter, QPainterPath, QColor, QCursor, QPalette, QFont

from constants import DEFAULT_CONFIG, BORDER_RADIUS, MAIN_STYLE
from usb_scanner import USBScanner
from packet_capture import PacketCapture
from protocol_analyzer import ProtocolAnalyzer
from calibrator import Calibrator
from gui_pages import (
    WelcomePage, ScanPage, CalibratePage, ResultsPage,
    SketchGeneratorPage, UploadPage
)
from serial_monitor import SerialMonitorPage


class TitleBar(QFrame):
    def __init__(self, parent_window):
        super().__init__()
        self.window = parent_window
        self._drag_pos = None
        self.setFixedHeight(40)
        self.setStyleSheet(
            f"QFrame{{background-color:#17181c;border-top-left-radius:{BORDER_RADIUS}px;"
            f"border-top-right-radius:{BORDER_RADIUS}px;border:none;}}"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 8, 0)
        layout.setSpacing(8)

        self.icon_label = QLabel("🖱️")
        self.icon_label.setStyleSheet("font-size:14px;background:transparent;")
        layout.addWidget(self.icon_label)

        self.title_label = QLabel("Mouse Analyzer")
        self.title_label.setStyleSheet("font-size:13px;font-weight:600;color:#e4e6eb;background:transparent;")
        layout.addWidget(self.title_label)
        layout.addStretch()

        self.step_label = QLabel("Step 1/6")
        self.step_label.setStyleSheet("font-size:11px;color:#5d6066;background:transparent;")
        layout.addWidget(self.step_label)
        layout.addSpacing(12)

        # Window control buttons
        for text, color, hover, cb in [
            ("─", "#5d6066", "#3e4249", self.window.showMinimized),
            ("□", "#5d6066", "#3e4249", self._toggle_max),
            ("✕", "#5d6066", "#eb5757", self.window.close)
        ]:
            btn = QPushButton(text)
            btn.setFixedSize(32, 28)
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.setStyleSheet(
                f"QPushButton{{background:transparent;border:none;border-radius:6px;"
                f"color:{color};font-size:13px;font-weight:bold;padding:0;min-height:0;}}"
                f"QPushButton:hover{{background:{hover};color:#e4e6eb;}}"
            )
            btn.clicked.connect(cb)
            layout.addWidget(btn)

    def _toggle_max(self):
        if self.window.isMaximized():
            self.window.showNormal()
        else:
            self.window.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.window.pos()
            e.accept()

    def mouseMoveEvent(self, e):
        if self._drag_pos and e.buttons() & Qt.LeftButton:
            if self.window.isMaximized():
                self.window.showNormal()
            self.window.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def mouseDoubleClickEvent(self, e):
        self._toggle_max()


class MainWindow(QMainWindow):
    RESIZE_MARGIN = 6

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(820, 560)
        self.resize(1000, 720)

        self.config = dict(DEFAULT_CONFIG)
        self.scanner = USBScanner(self.config["usbpcap"], self.config["tshark"])
        self.capture = PacketCapture(self.config["usbpcap"], self.config["tshark"])
        self.analyzer = ProtocolAnalyzer()
        self.calibrator = Calibrator()
        self.selected_filter = None
        self.selected_device = None
        self.device_info = {}

        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geo = None
        self.setMouseTracking(True)

        container = QWidget()
        container.setObjectName("mainContainer")
        container.setStyleSheet(
            f"#mainContainer{{background-color:#212327;border-radius:{BORDER_RADIUS}px;border:1px solid #2e3035;}}"
        )
        self.setCentralWidget(container)

        main_layout = QVBoxLayout(container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.titlebar = TitleBar(self)
        main_layout.addWidget(self.titlebar)

        content = QWidget()
        content.setStyleSheet(MAIN_STYLE)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.pages = [
            WelcomePage(self),      # 0
            ScanPage(self),         # 1
            CalibratePage(self),    # 2
            ResultsPage(self),      # 3
            SketchGeneratorPage(self),  # 4
            UploadPage(self),       # 5
            SerialMonitorPage(self) # 6
        ]
        for p in self.pages:
            self.stack.addWidget(p)
        content_layout.addWidget(self.stack)

        # Bottom bar with back/next
        bottom_bar = QFrame()
        bottom_bar.setStyleSheet(
            f"QFrame{{background-color:#17181c;border-bottom-left-radius:{BORDER_RADIUS}px;"
            f"border-bottom-right-radius:{BORDER_RADIUS}px;border-top:1px solid #2e3035;}}"
        )
        bottom_bar.setFixedHeight(50)
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(16, 0, 16, 0)

        self.btn_back = QPushButton("← Назад")
        self.btn_back.setObjectName("ghost")
        self.btn_back.clicked.connect(self.go_back)
        self.btn_back.setVisible(False)
        bottom_layout.addWidget(self.btn_back)

        bottom_layout.addStretch()
        self.status_l = QLabel("")
        self.status_l.setStyleSheet("color:#5d6066;font-size:11px;")
        bottom_layout.addWidget(self.status_l)
        bottom_layout.addStretch()

        self.btn_next = QPushButton("Далее →")
        self.btn_next.setObjectName("primary")
        self.btn_next.clicked.connect(self.go_next)
        bottom_layout.addWidget(self.btn_next)

        content_layout.addWidget(bottom_bar)
        main_layout.addWidget(content)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), BORDER_RADIUS, BORDER_RADIUS)
        painter.setClipPath(path)
        painter.fillPath(path, QColor("#212327"))
        painter.end()

    def _edge_at(self, pos):
        m = self.RESIZE_MARGIN
        r = self.rect()
        edge = 0
        if pos.x() < m:
            edge |= 1
        if pos.x() > r.width() - m:
            edge |= 2
        if pos.y() < m:
            edge |= 4
        if pos.y() > r.height() - m:
            edge |= 8
        return edge

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            edge = self._edge_at(event.position().toPoint())
            if edge and not self.isMaximized():
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = self.geometry()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resize_edge and self._resize_start_pos:
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            g = QRect(self._resize_start_geo)
            if self._resize_edge & 1:
                g.setLeft(g.left() + delta.x())
            if self._resize_edge & 2:
                g.setRight(g.right() + delta.x())
            if self._resize_edge & 4:
                g.setTop(g.top() + delta.y())
            if self._resize_edge & 8:
                g.setBottom(g.bottom() + delta.y())
            if g.width() >= self.minimumWidth() and g.height() >= self.minimumHeight():
                self.setGeometry(g)
            event.accept()
            return

        edge = self._edge_at(event.position().toPoint())
        if edge in (1, 2):
            self.setCursor(QCursor(Qt.SizeHorCursor))
        elif edge in (4, 8):
            self.setCursor(QCursor(Qt.SizeVerCursor))
        elif edge in (5, 10):
            self.setCursor(QCursor(Qt.SizeFDiagCursor))
        elif edge in (6, 9):
            self.setCursor(QCursor(Qt.SizeBDiagCursor))
        else:
            self.setCursor(QCursor(Qt.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geo = None
        super().mouseReleaseEvent(event)

    def go_next(self):
        current = self.stack.currentIndex()
        if current < self.stack.count() - 1:
            self.stack.setCurrentIndex(current + 1)
            self._update_ui()
            page = self.stack.currentWidget()
            if hasattr(page, "on_enter"):
                page.on_enter()

    def go_back(self):
        current = self.stack.currentIndex()
        if current > 0:
            self.stack.setCurrentIndex(current - 1)
            self._update_ui()

    def _update_ui(self):
        current = self.stack.currentIndex()
        total = self.stack.count()
        self.titlebar.step_label.setText(f"Step {current+1}/{total}")
        self.btn_back.setVisible(current > 0)
        texts = {
            0: "Далее →",
            1: "Калибровка →",
            2: "Далее →",
            3: "Скетч →",
            4: "Загрузка →",
            5: "Монитор →",
            6: "Завершить",
        }
        self.btn_next.setText(texts.get(current, "Далее →"))

    def closeEvent(self, event):
        try:
            self.capture.stop()
        except:
            pass
        if len(self.pages) > 6:
            monitor = self.pages[6]
            if hasattr(monitor, "cleanup"):
                monitor.cleanup()
        super().closeEvent(event)


def main():
    try:
        ctypes.windll.kernel32.SetConsoleMode(ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except:
        pass
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))

    # Dark palette
    from PySide6.QtGui import QPalette
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#212327"))
    pal.setColor(QPalette.WindowText, QColor("#e4e6eb"))
    pal.setColor(QPalette.Base, QColor("#17181c"))
    pal.setColor(QPalette.AlternateBase, QColor("#1e2127"))
    pal.setColor(QPalette.Text, QColor("#e4e6eb"))
    pal.setColor(QPalette.Button, QColor("#21262d"))
    pal.setColor(QPalette.ButtonText, QColor("#e4e6eb"))
    pal.setColor(QPalette.Highlight, QColor("#3390ec"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()