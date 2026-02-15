# -*- coding: utf-8 -*-
"""
USBScanner – enumerates USB devices using USBPcap and tshark.
"""

import subprocess
import time
import queue as queue_mod
import threading
from utils import safe_int

class USBScanner:
    def __init__(self, usbpcap_path, tshark_path):
        self.usbpcap = usbpcap_path
        self.tshark = tshark_path

    def list_filters(self, progress_cb=None):
        filters = []
        for i in range(1, 11):
            d = rf"\\.\USBPcap{i}"
            if progress_cb:
                progress_cb(i, 10, f"Checking {d}")
            try:
                p = subprocess.Popen([self.usbpcap, "-d", d, "-A", "-o", "-"],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                time.sleep(0.5)
                p.terminate()
                try:
                    p.wait(timeout=3)
                except:
                    p.kill()
                se = p.stderr.read().decode("utf-8", errors="ignore")
                if "error" not in se.lower() and "fail" not in se.lower():
                    filters.append(d)
            except:
                pass
        return filters

    def scan_devices(self, usbpcap_device, duration=7, progress_cb=None):
        c1 = [self.usbpcap, "-d", usbpcap_device, "-A", "-o", "-"]
        c2 = [self.tshark, "-l", "-i", "-", "-Y", "usb.transfer_type==0x01 && usb.data_len>0",
              "-T", "fields", "-E", "separator=,", "-e", "usb.device_address", "-e", "usb.endpoint_address",
              "-e", "usb.data_len", "-e", "usb.capdata"]

        try:
            p1 = subprocess.Popen(c1, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            p2 = subprocess.Popen(c2, stdin=p1.stdout, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                  encoding="utf-8", errors="replace")
            p1.stdout.close()
        except:
            return {}

        devices = {}
        rq = queue_mod.Queue()

        def reader():
            try:
                for l in p2.stdout:
                    rq.put(l.strip())
            except:
                pass

        threading.Thread(target=reader, daemon=True).start()

        start = time.time()
        while time.time() - start < duration:
            try:
                l = rq.get(timeout=0.3)
                if not l:
                    continue
                ps = l.split(",")
                if len(ps) < 4:
                    continue
                dv = safe_int(ps[0])
                ep = safe_int(ps[1])
                dl = safe_int(ps[2])
                cd = ps[3].replace(":", "").replace(" ", "")
                if dv == 0:
                    continue
                if dv not in devices:
                    devices[dv] = {"endpoints": {}, "total_packets": 0}
                devices[dv]["total_packets"] += 1
                if ep not in devices[dv]["endpoints"]:
                    devices[dv]["endpoints"][ep] = {"packet_count": 0, "lengths": [], "samples": []}
                ei = devices[dv]["endpoints"][ep]
                ei["packet_count"] += 1
                if dl not in ei["lengths"]:
                    ei["lengths"].append(dl)
                if len(ei["samples"]) < 5:
                    try:
                        raw = bytes.fromhex(cd)
                        ei["samples"].append(" ".join(f"{b:02x}" for b in raw))
                    except:
                        pass
                if progress_cb:
                    progress_cb(time.time() - start, duration, len(devices),
                                sum(d["total_packets"] for d in devices.values()))
            except queue_mod.Empty:
                continue

        try:
            p2.terminate()
        except:
            pass
        try:
            p1.terminate()
        except:
            pass

        return dict(devices)