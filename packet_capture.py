# -*- coding: utf-8 -*-
"""
PacketCapture – live USB packet capture using USBPcap and tshark.
"""

import subprocess
import queue as queue_mod
import threading
import time
from data_structures import Packet
from utils import safe_float, safe_int

class PacketCapture:
    def __init__(self, usbpcap_path, tshark_path):
        self.usbpcap = usbpcap_path
        self.tshark = tshark_path
        self.p1 = None
        self.p2 = None
        self.packet_queue = queue_mod.Queue()
        self.is_capturing = False

    def start(self, usbpcap_device, device_address=None):
        df = "usb.transfer_type==0x01 && usb.data_len>0"
        if device_address:
            df += f" && usb.device_address=={device_address}"

        c1 = [self.usbpcap, "-d", usbpcap_device, "-A", "-o", "-"]
        c2 = [self.tshark, "-l", "-i", "-", "-Y", df, "-T", "fields", "-E", "separator=,",
              "-e", "frame.time_relative", "-e", "frame.time_delta", "-e", "usb.bus_id",
              "-e", "usb.device_address", "-e", "usb.endpoint_address", "-e", "usb.irp_id",
              "-e", "usb.data_len", "-e", "usb.capdata"]

        self.p1 = subprocess.Popen(c1, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.p2 = subprocess.Popen(c2, stdin=self.p1.stdout, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                   encoding="utf-8", errors="replace")
        self.p1.stdout.close()
        self.is_capturing = True
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for l in self.p2.stdout:
                l = l.strip()
                if not l:
                    continue
                try:
                    ps = l.split(",")
                    if len(ps) < 8:
                        continue
                    cd = ps[7].replace(":", "").replace(" ", "")
                    raw = bytes.fromhex(cd)
                    pkt = Packet(
                        safe_float(ps[0]), safe_float(ps[1]), safe_int(ps[2]),
                        safe_int(ps[3]), safe_int(ps[4]), ps[5], safe_int(ps[6]), raw
                    )
                    self.packet_queue.put(pkt)
                except:
                    continue
        except:
            pass
        finally:
            self.is_capturing = False

    def drain(self, timeout=0.05):
        pkts = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                pkts.append(self.packet_queue.get_nowait())
            except queue_mod.Empty:
                break
        return pkts

    def collect(self, duration, packet_cb=None):
        collected = []
        start = time.time()
        while time.time() - start < duration:
            for p in self.drain(0.02):
                collected.append(p)
                if packet_cb:
                    packet_cb(p, len(collected), duration - (time.time() - start))
            time.sleep(0.01)
        for p in self.drain(0.1):
            collected.append(p)
        return collected

    def stop(self):
        self.is_capturing = False
        for proc in (self.p2, self.p1):
            if proc is None:
                continue
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except:
                try:
                    proc.kill()
                except:
                    pass