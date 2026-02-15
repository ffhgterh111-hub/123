# -*- coding: utf-8 -*-
"""
Data structures for packets, analysis, and calibration.
"""

import struct
from collections import defaultdict

class Packet:
    __slots__ = ('time_rel', 'time_delta', 'bus', 'device', 'endpoint', 'irp', 'length', 'raw_data')
    def __init__(self, time_rel, time_delta, bus, device, endpoint, irp, length, raw_data):
        self.time_rel = time_rel
        self.time_delta = time_delta
        self.bus = bus
        self.device = device
        self.endpoint = endpoint
        self.irp = irp
        self.length = length
        self.raw_data = raw_data

    def hex_str(self):
        return ' '.join(f'{b:02x}' for b in self.raw_data)


class ReportFieldAnalysis:
    def __init__(self, byte_index):
        self.byte_index = byte_index
        self.values_seen = set()
        self.min_signed = 127
        self.max_signed = -128
        self.min_unsigned = 255
        self.max_unsigned = 0
        self.is_constant = True
        self.first_value = None
        self.change_count = 0
        self.last_value = None

    def update(self, value):
        if self.first_value is None:
            self.first_value = value
            self.last_value = value
        if value != self.first_value:
            self.is_constant = False
        if value != self.last_value:
            self.change_count += 1
        self.last_value = value
        self.values_seen.add(value)
        s = struct.unpack('b', bytes([value]))[0]
        self.min_signed = min(self.min_signed, s)
        self.max_signed = max(self.max_signed, s)
        self.min_unsigned = min(self.min_unsigned, value)
        self.max_unsigned = max(self.max_unsigned, value)

    def to_dict(self):
        return {
            "byte_index": self.byte_index,
            "unique_values": len(self.values_seen),
            "is_constant": self.is_constant,
            "constant_value": f"0x{self.first_value:02X}" if self.is_constant and self.first_value is not None else None,
            "min_signed": self.min_signed,
            "max_signed": self.max_signed,
            "min_unsigned": self.min_unsigned,
            "max_unsigned": self.max_unsigned,
            "change_count": self.change_count
        }


class EndpointAnalyzer:
    def __init__(self, ep_addr):
        self.endpoint_addr = ep_addr
        self.packets = []
        self.report_lengths = defaultdict(int)
        self.byte_analysis = {}
        self.total_packets = 0
        self.intervals = []

    def add_packet(self, pkt):
        self.packets.append(pkt)
        self.total_packets += 1
        self.report_lengths[pkt.length] += 1
        if pkt.time_delta > 0:
            self.intervals.append(pkt.time_delta)
        for i, b in enumerate(pkt.raw_data):
            if i not in self.byte_analysis:
                self.byte_analysis[i] = ReportFieldAnalysis(i)
            self.byte_analysis[i].update(b)

    def get_dominant_length(self):
        return max(self.report_lengths, key=self.report_lengths.get) if self.report_lengths else 0

    def get_avg_interval_ms(self):
        return (sum(self.intervals) / len(self.intervals)) * 1000 if self.intervals else 0

    def get_polling_rate_hz(self):
        avg = self.get_avg_interval_ms()
        return (1000.0 / avg) if avg > 0 else 0

    def to_dict(self):
        return {
            "endpoint": f"0x{self.endpoint_addr:02X}",
            "total_packets": self.total_packets,
            "report_lengths": dict(self.report_lengths),
            "dominant_length": self.get_dominant_length(),
            "avg_interval_ms": round(self.get_avg_interval_ms(), 3),
            "polling_rate_hz": round(self.get_polling_rate_hz(), 1),
            "bytes": {i: b.to_dict() for i, b in sorted(self.byte_analysis.items())}
        }


class CalibrationResult:
    def __init__(self, action="", packets=None):
        self.action = action
        self.packets = packets or []
        self.is_valid = False
        self.confidence = 0.0
        self.needs_recalibration = False
        self.validation_details = ""
        self.truth = None