# -*- coding: utf-8 -*-
"""
Calibrator – validates recorded actions against expected patterns.
"""

from collections import defaultdict
import struct
from data_structures import CalibrationResult
from utils import find_truth_by_action
from constants import VALIDATION_THRESHOLD

class Calibrator:
    def __init__(self):
        self.results = {}
        self.raw_packets = {}

    def store_action_data(self, name, packets):
        self.raw_packets[name] = packets

    def validate_action(self, action_name, packets):
        r = CalibrationResult(action_name, packets)

        if action_name == "idle":
            r.is_valid = True
            r.confidence = 1.0
            if packets:
                r.validation_details = f"Baseline: {len(packets)} пакетов"
                r.truth = find_truth_by_action(packets, action_name)
            else:
                r.validation_details = "Baseline: 0 пакетов ✓"
                r.truth = {"data": "00 00 00 00 00 00 00 00", "count": 0, "total": 0,
                           "percentage": 100.0, "is_truth": True}
            self.results[action_name] = r
            return r

        if not packets:
            r.needs_recalibration = True
            r.validation_details = "Нет пакетов"
            self.results[action_name] = r
            return r

        r.truth = find_truth_by_action(packets, action_name)

        ep_count = defaultdict(int)
        for p in packets:
            ep_count[p.endpoint] += 1
        if not ep_count:
            r.needs_recalibration = True
            r.validation_details = "Нет endpoint"
            self.results[action_name] = r
            return r

        dom_ep = max(ep_count, key=ep_count.get)
        ep_pkts = [p for p in packets if p.endpoint == dom_ep]

        if action_name.startswith("click_"):
            r = self._val_click(action_name, ep_pkts)
        elif action_name.startswith("move_"):
            r = self._val_move(action_name, ep_pkts)
        elif action_name.startswith("scroll_"):
            r = self._val_scroll(action_name, ep_pkts)
        else:
            r.is_valid = True
            r.confidence = 1.0

        r.action = action_name
        r.packets = packets
        r.truth = find_truth_by_action(packets, action_name)
        self.results[action_name] = r
        return r

    def _val_click(self, name, pkts):
        r = CalibrationResult(name, pkts)
        if len(pkts) < 4:
            r.needs_recalibration = True
            r.validation_details = f"Мало: {len(pkts)}"
            return r

        bm = {
            "click_left": 0x01,
            "click_right": 0x02,
            "click_middle": 0x04,
            "click_back": 0x08,
            "click_forward": 0x10
        }
        bit = bm.get(name, 0)
        pressed = sum(1 for p in pkts if len(p.raw_data) > 0 and p.raw_data[0] & bit)
        released = sum(1 for p in pkts if len(p.raw_data) > 0 and not (p.raw_data[0] & bit))
        if pressed > 0 and released > 0:
            c = min(1.0, min(pressed, released) / max(pressed, released) * 1.5)
        else:
            c = 0.5 if pressed > 0 else 0.0
        r.confidence = c
        r.is_valid = c >= VALIDATION_THRESHOLD
        r.needs_recalibration = not r.is_valid
        r.validation_details = f"bit=0x{bit:02X} pr={pressed} rel={released} conf={c:.0%}"
        return r

    def _val_move(self, name, pkts):
        r = CalibrationResult(name, pkts)
        if len(pkts) < 10:
            r.needs_recalibration = True
            r.validation_details = f"Мало: {len(pkts)}"
            return r

        max_len = max(len(p.raw_data) for p in pkts)
        best_c = 0.0
        best_d = ""

        for start in range(max_len - 1):
            vals = []
            for p in pkts:
                if start + 1 < len(p.raw_data):
                    vals.append(struct.unpack_from("<h", p.raw_data, start)[0])
            nz = [v for v in vals if v != 0]
            if not nz:
                continue
            correct = 0
            if name in ("move_right", "move_down"):
                correct = sum(1 for v in nz if v > 0)
            else:
                correct = sum(1 for v in nz if v < 0)
            c = correct / len(nz)
            if c > best_c:
                best_c = c
                avg = sum(nz) / len(nz)
                best_d = f"i16[{start}:{start+2}] {correct}/{len(nz)} avg={avg:+.1f} {c:.0%}"

        for bi in range(max_len):
            vals = []
            for p in pkts:
                if bi < len(p.raw_data):
                    vals.append(struct.unpack("b", bytes([p.raw_data[bi]]))[0])
            nz = [v for v in vals if v != 0]
            if not nz:
                continue
            correct = 0
            if name in ("move_right", "move_down"):
                correct = sum(1 for v in nz if v > 0)
            else:
                correct = sum(1 for v in nz if v < 0)
            c = correct / len(nz)
            if c > best_c:
                best_c = c
                avg = sum(nz) / len(nz)
                best_d = f"i8[{bi}] {correct}/{len(nz)} avg={avg:+.1f} {c:.0%}"

        r.confidence = best_c
        r.is_valid = best_c >= VALIDATION_THRESHOLD
        r.needs_recalibration = not r.is_valid
        r.validation_details = best_d or "No axis"
        return r

    def _val_scroll(self, name, pkts):
        r = CalibrationResult(name, pkts)
        if len(pkts) < 5:
            r.needs_recalibration = True
            r.validation_details = f"Мало: {len(pkts)}"
            return r

        max_len = max(len(p.raw_data) for p in pkts)
        best_c = 0.0
        best_d = ""

        for bi in range(max_len):
            vals = []
            for p in pkts:
                if bi < len(p.raw_data):
                    vals.append(struct.unpack("b", bytes([p.raw_data[bi]]))[0])
            nz = [v for v in vals if v != 0]
            if not nz:
                continue
            correct = 0
            if name == "scroll_up":
                correct = sum(1 for v in nz if v > 0)
            else:
                correct = sum(1 for v in nz if v < 0)
            c = correct / len(nz)
            if c > best_c:
                best_c = c
                best_d = f"b[{bi}] {correct}/{len(nz)} {c:.0%}"

        r.confidence = best_c
        r.is_valid = best_c >= VALIDATION_THRESHOLD
        r.needs_recalibration = not r.is_valid
        r.validation_details = best_d or "No scroll"
        return r

    def get_failed_actions(self):
        return [n for n, r in self.results.items() if r.needs_recalibration]

    def get_overall_confidence(self):
        if not self.results:
            return 0.0
        return sum(r.confidence for r in self.results.values()) / len(self.results)

    def get_truth_summary(self):
        summary = {}
        for n, r in self.results.items():
            if r.truth and r.truth.get("data"):
                summary[n] = r.truth
            else:
                summary[n] = None
        return summary