# -*- coding: utf-8 -*-
"""
ProtocolAnalyzer – determines report format from calibration data.
"""

import json
from collections import defaultdict
import struct
from pathlib import Path
from datetime import datetime

class ProtocolAnalyzer:
    def __init__(self):
        self.endpoints = {}
        self.all_packets = []
        self.report_format = {}

    def ingest(self, pkt):
        self.all_packets.append(pkt)
        ep = pkt.endpoint
        if ep not in self.endpoints:
            from data_structures import EndpointAnalyzer
            self.endpoints[ep] = EndpointAnalyzer(ep)
        self.endpoints[ep].add_packet(pkt)

    def ingest_many(self, pkts):
        for p in pkts:
            self.ingest(p)

    def analyze(self, cal_data):
        idle = cal_data.get("idle", [])
        idle_by_ep = defaultdict(lambda: defaultdict(list))
        for p in idle:
            for i, b in enumerate(p.raw_data):
                idle_by_ep[p.endpoint][i].append(b)

        ep_count = defaultdict(int)
        for act, pkts in cal_data.items():
            for p in pkts:
                ep_count[p.endpoint] += 1
        dom_ep = max(ep_count, key=ep_count.get) if ep_count else 0

        scroll_info = self._detect_scroll(cal_data, idle_by_ep, dom_ep)
        button_info = self._detect_buttons(cal_data, idle_by_ep, dom_ep, scroll_info)

        reserved = set()
        if scroll_info:
            reserved.add(scroll_info["offset"])
        if button_info:
            reserved.add(button_info["offset"])

        axes_info = self._detect_axes(cal_data, idle_by_ep, dom_ep, reserved)
        self.report_format = self._build_format(dom_ep, button_info, scroll_info, axes_info)
        return self.report_format

    def _detect_scroll(self, cal_data, idle_by_ep, dom_ep):
        best = None
        best_score = 0
        for act in ["scroll_up", "scroll_down"]:
            pkts = [p for p in cal_data.get(act, []) if p.endpoint == dom_ep]
            if len(pkts) < 3:
                continue
            max_len = max(len(p.raw_data) for p in pkts)
            idle_vals = idle_by_ep.get(dom_ep, {})
            for bi in range(max_len):
                vals = [struct.unpack("b", bytes([p.raw_data[bi]]))[0]
                        for p in pkts if bi < len(p.raw_data)]
                nz = [v for v in vals if v != 0]
                if len(nz) < 3:
                    continue
                idle_nz = [v for v in idle_vals.get(bi, []) if v != 0]
                if len(idle_nz) > len(idle_vals.get(bi, [])) * 0.3:
                    continue
                max_abs = max(abs(v) for v in nz)
                if max_abs > 30:
                    continue
                if act == "scroll_up":
                    correct = sum(1 for v in nz if v > 0)
                else:
                    correct = sum(1 for v in nz if v < 0)
                conf = correct / len(nz)
                if conf < 0.7:
                    continue
                score = conf * len(nz)
                if score > best_score:
                    best_score = score
                    best = {"offset": bi, "confidence": conf, "max_abs": max_abs}
        return best

    def _detect_buttons(self, cal_data, idle_by_ep, dom_ep, scroll_info):
        scroll_bi = scroll_info["offset"] if scroll_info else -1
        best = None
        best_score = 0
        click_acts = ["click_left", "click_right", "click_middle", "click_back", "click_forward"]
        candidates = defaultdict(lambda: {"actions": set(), "pressed_vals": set(), "total_pkts": 0})

        for act in click_acts:
            pkts = [p for p in cal_data.get(act, []) if p.endpoint == dom_ep]
            if len(pkts) < 3:
                continue
            max_len = max(len(p.raw_data) for p in pkts)
            for bi in range(max_len):
                if bi == scroll_bi:
                    continue
                vals = [p.raw_data[bi] for p in pkts if bi < len(p.raw_data)]
                pressed = [v for v in vals if v != 0]
                released = [v for v in vals if v == 0]
                if pressed and released and len(pressed) >= 2:
                    candidates[bi]["actions"].add(act)
                    candidates[bi]["pressed_vals"].update(pressed)
                    candidates[bi]["total_pkts"] += len(pkts)

        for bi, info in candidates.items():
            score = len(info["actions"]) * 10 + info["total_pkts"]
            if score > best_score:
                best_score = score
                bits = {}
                for act in info["actions"]:
                    btn_name = act.replace("click_", "")
                    pkts = [p for p in cal_data.get(act, []) if p.endpoint == dom_ep]
                    pressed_vals = [p.raw_data[bi] for p in pkts
                                    if bi < len(p.raw_data) and p.raw_data[bi] != 0]
                    if pressed_vals:
                        for bit in range(8):
                            mask = 1 << bit
                            same = sum(1 for v in pressed_vals if v & mask)
                            if same > len(pressed_vals) * 0.5 and str(bit) not in bits:
                                bits[str(bit)] = btn_name
                best = {"offset": bi, "bits": bits}
        return best

    def _detect_axes(self, cal_data, idle_by_ep, dom_ep, reserved):
        i16_cands = self._score_axes_16(cal_data, dom_ep, reserved)
        i8_cands = self._score_axes_8(cal_data, idle_by_ep, dom_ep, reserved)
        return self._select_best_axes(i16_cands, i8_cands, reserved)

    def _score_axes_16(self, cal_data, dom_ep, reserved):
        candidates = []
        for act in ["move_right", "move_left", "move_down", "move_up"]:
            pkts = [p for p in cal_data.get(act, []) if p.endpoint == dom_ep]
            if len(pkts) < 5:
                continue
            max_len = max(len(p.raw_data) for p in pkts)
            for start in range(max_len - 1):
                if start in reserved or (start + 1) in reserved:
                    continue
                vals = []
                for p in pkts:
                    if start + 1 < len(p.raw_data):
                        vals.append(struct.unpack_from("<h", p.raw_data, start)[0])
                nz = [v for v in vals if v != 0]
                if len(nz) < len(vals) * 0.2:
                    continue
                avg = sum(nz) / len(nz)
                max_abs = max(abs(v) for v in nz)
                axis = "x" if act in ("move_right", "move_left") else "y"
                if act in ("move_right", "move_down"):
                    correct = sum(1 for v in nz if v > 0)
                else:
                    correct = sum(1 for v in nz if v < 0)
                conf = correct / len(nz) if nz else 0
                candidates.append({
                    "offset": start,
                    "type": "int16_le",
                    "size": 2,
                    "axis": axis,
                    "action": act,
                    "avg": avg,
                    "max_abs": max_abs,
                    "confidence": conf,
                    "sign": "normal",
                    "n_nz": len(nz),
                    "n_total": len(vals)
                })
        return candidates

    def _score_axes_8(self, cal_data, idle_by_ep, dom_ep, reserved):
        candidates = []
        for act in ["move_right", "move_left", "move_down", "move_up"]:
            pkts = [p for p in cal_data.get(act, []) if p.endpoint == dom_ep]
            if len(pkts) < 5:
                continue
            max_len = max(len(p.raw_data) for p in pkts)
            for bi in range(max_len):
                if bi in reserved:
                    continue
                vals = []
                for p in pkts:
                    if bi < len(p.raw_data):
                        vals.append(struct.unpack("b", bytes([p.raw_data[bi]]))[0])
                nz = [v for v in vals if v != 0]
                if len(nz) < len(vals) * 0.2:
                    continue
                avg = sum(nz) / len(nz)
                max_abs = max(abs(v) for v in nz)
                axis = "x" if act in ("move_right", "move_left") else "y"
                if act in ("move_right", "move_down"):
                    correct = sum(1 for v in nz if v > 0)
                else:
                    correct = sum(1 for v in nz if v < 0)
                conf = correct / len(nz) if nz else 0
                candidates.append({
                    "offset": bi,
                    "type": "int8",
                    "size": 1,
                    "axis": axis,
                    "action": act,
                    "avg": avg,
                    "max_abs": max_abs,
                    "confidence": conf,
                    "sign": "normal",
                    "n_nz": len(nz),
                    "n_total": len(vals)
                })
        return candidates

    def _select_best_axes(self, i16_cands, i8_cands, reserved):
        def group(cands):
            groups = defaultdict(list)
            for c in cands:
                groups[(c["offset"], c["type"], c["axis"])].append(c)
            agg = {}
            for (o, t, a), items in groups.items():
                avg_conf = sum(c["confidence"] for c in items) / len(items)
                max_abs = max(c["max_abs"] for c in items)
                n_nz = sum(c["n_nz"] for c in items)
                right_avg = next((c["avg"] for c in items if c["action"] == "move_right"), None)
                down_avg = next((c["avg"] for c in items if c["action"] == "move_down"), None)
                sign = "normal"
                if a == "x" and right_avg and right_avg > 0:
                    sign = "normal"
                elif a == "x" and right_avg and right_avg < 0:
                    sign = "inverted"
                elif a == "y" and down_avg and down_avg > 0:
                    sign = "normal"
                elif a == "y" and down_avg and down_avg < 0:
                    sign = "inverted"
                agg[(o, t, a)] = {
                    "offset": o,
                    "type": t,
                    "axis": a,
                    "size": 2 if t == "int16_le" else 1,
                    "avg_conf": avg_conf,
                    "max_abs": max_abs,
                    "n_nz": n_nz,
                    "sign": sign,
                    "n_actions": len(items)
                }
            return agg

        def pairs(groups, typ):
            x_cands = {k: v for k, v in groups.items() if v["axis"] == "x" and v["type"] == typ}
            y_cands = {k: v for k, v in groups.items() if v["axis"] == "y" and v["type"] == typ}
            pairs_list = []
            for xk, xv in x_cands.items():
                for yk, yv in y_cands.items():
                    x_range = set(range(xv["offset"], xv["offset"] + xv["size"]))
                    y_range = set(range(yv["offset"], yv["offset"] + yv["size"]))
                    if x_range & y_range or x_range & reserved or y_range & reserved:
                        continue
                    if xv["avg_conf"] < 0.5 or yv["avg_conf"] < 0.5:
                        continue
                    score = (xv["avg_conf"] + yv["avg_conf"]) * (xv["n_nz"] + yv["n_nz"])
                    pairs_list.append((score, xv, yv))
            pairs_list.sort(key=lambda t: t[0], reverse=True)
            return pairs_list

        g16 = group(i16_cands)
        g8 = group(i8_cands)
        p16 = pairs(g16, "int16_le")
        p8 = pairs(g8, "int8")

        best = p16[0] if p16 else None
        if best is None and p8:
            best = p8[0]
        if best and p8 and best[1]["type"] == "int16_le" and p8[0][0] > best[0] * 2:
            best = p8[0]

        result = {}
        if best:
            _, xv, yv = best
            result["x"] = {
                "offset": xv["offset"],
                "type": xv["type"],
                "size": xv["size"],
                "sign": xv["sign"]
            }
            result["y"] = {
                "offset": yv["offset"],
                "type": yv["type"],
                "size": yv["size"],
                "sign": yv["sign"]
            }
        return result

    def _build_format(self, dom_ep, button_info, scroll_info, axes_info):
        fmt = {
            "fields": [],
            "total_size": 0,
            "endpoint": f"0x{dom_ep:02X}"
        }
        if button_info:
            fmt["fields"].append({
                "name": "buttons",
                "type": "uint8_bitmask",
                "offset": button_info["offset"],
                "size": 1,
                "bits": button_info.get("bits", {}),
                "description": "Buttons bitmask"
            })
        if scroll_info:
            fmt["fields"].append({
                "name": "wheel",
                "type": "int8",
                "offset": scroll_info["offset"],
                "size": 1,
                "description": "Scroll wheel"
            })
        if "x" in axes_info:
            ax = axes_info["x"]
            fmt["fields"].append({
                "name": "x_axis",
                "type": ax["type"],
                "offset": ax["offset"],
                "size": ax["size"],
                "axis": "x",
                "sign": ax["sign"],
                "description": f"X ({ax['type']}, {ax['sign']})"
            })
        if "y" in axes_info:
            ax = axes_info["y"]
            fmt["fields"].append({
                "name": "y_axis",
                "type": ax["type"],
                "offset": ax["offset"],
                "size": ax["size"],
                "axis": "y",
                "sign": ax["sign"],
                "description": f"Y ({ax['type']}, {ax['sign']})"
            })
        fmt["fields"].sort(key=lambda f: f["offset"])
        if fmt["fields"]:
            last = fmt["fields"][-1]
            fmt["total_size"] = last["offset"] + last["size"]
        for ea in self.endpoints.values():
            dl = ea.get_dominant_length()
            if dl > fmt["total_size"]:
                fmt["total_size"] = dl
        return fmt

    def save_report(self, output_dir, device_info=None, calibrator=None):
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        report = {
            "timestamp": datetime.now().isoformat(),
            "device_info": device_info or {},
            "report_format": self.report_format,
            "endpoints": {f"0x{ep:02X}": ea.to_dict() for ep, ea in sorted(self.endpoints.items())}
        }
        if calibrator:
            truth = calibrator.get_truth_summary()
            report["calibration"] = {
                "overall_confidence": calibrator.get_overall_confidence(),
                "actions": {
                    n: {
                        "is_valid": r.is_valid,
                        "confidence": r.confidence,
                        "needs_recalibration": r.needs_recalibration,
                        "validation_details": r.validation_details,
                        "packet_count": len(r.packets)
                    }
                    for n, r in calibrator.results.items()
                },
                "failed_actions": calibrator.get_failed_actions()
            }
            report["truth_packets"] = {n: (t["data"] if t else None) for n, t in truth.items()}
        json_path = out / f"mouse_analysis_{ts}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False, default=str)
        return json_path