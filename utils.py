# -*- coding: utf-8 -*-
"""
Utility functions.
"""

from collections import Counter

def safe_int(val, default=0):
    if not val or not val.strip():
        return default
    v = val.strip()
    try:
        return int(v, 16) if v.lower().startswith("0x") else int(v)
    except ValueError:
        return default

def safe_float(val, default=0.0):
    if not val or not val.strip():
        return default
    try:
        return float(val.strip())
    except ValueError:
        return default

def deep_to_plain(obj):
    from collections import defaultdict
    if isinstance(obj, defaultdict):
        obj = dict(obj)
    if isinstance(obj, dict):
        return {k: deep_to_plain(v) for k, v in obj.items()}
    if isinstance(obj, set):
        return sorted(obj)
    if isinstance(obj, list):
        return [deep_to_plain(v) for v in obj]
    return obj

def find_truth_by_action(packets, action_name, threshold=0.70):
    if not packets:
        return None
    if action_name.startswith("click_"):
        pressed = [p for p in packets if len(p.raw_data) > 0 and p.raw_data[0] != 0]
        if pressed:
            counter = Counter(p.hex_str() for p in pressed)
            most, cnt = counter.most_common(1)[0]
            pct = cnt / len(pressed)
            return {"data": most, "count": cnt, "total": len(pressed),
                    "percentage": round(pct * 100, 1), "is_truth": pct >= threshold}
    counter = Counter(p.hex_str() for p in packets)
    most, cnt = counter.most_common(1)[0]
    pct = cnt / len(packets)
    return {"data": most, "count": cnt, "total": len(packets),
            "percentage": round(pct * 100, 1), "is_truth": pct >= threshold}