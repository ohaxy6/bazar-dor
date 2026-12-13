#!/usr/bin/env python3
"""Fetch daily market prices from official Bangladesh sources.

Primary (verified working): Department of Agricultural Marketing (DAM),
market.dam.gov.bd homepage ticker — national average retail prices for
~22 staple items, updated daily by DAM.

Output: data/prices.json (latest) + data/history.json (append per day).
Never fabricates prices: if the source cannot be parsed, exits non-zero
and leaves existing data untouched.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

import requests

DAM_URL = "https://market.dam.gov.bd/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# item name -> (category, unit)
ITEM_META = {
    "আমন চাল - সরু": ("চাল-আটা", "প্রতি কেজি"),
    "আমন চাল - মাঝারি": ("চাল-আটা", "প্রতি কেজি"),
    "আমন চাল - মোটা": ("চাল-আটা", "প্রতি কেজি"),
    "বোরো চাল - সরু": ("চাল-আটা", "প্রতি কেজি"),
    "বোরো চাল - মাঝারি": ("চাল-আটা", "প্রতি কেজি"),
    "বোরো চাল - মোটা": ("চাল-আটা", "প্রতি কেজি"),
    "আটা (প্যাকেটজাত)": ("চাল-আটা", "প্রতি কেজি"),
    "মুগ ডাল": ("ডাল", "প্রতি কেজি"),
    "ছোলা - গোটা": ("ডাল", "প্রতি কেজি"),
    "সয়াবিন তেল": ("তেল-মসলা", "প্রতি লিটার"),
    "সয়াবিন তেল": ("তেল-মসলা", "প্রতি লিটার"),
    "আয়োডিনযুক্ত লবণ (প্যাকেটজাত)": ("তেল-মসলা", "প্রতি কেজি"),
    "চিনি (দেশী)": ("তেল-মসলা", "প্রতি কেজি"),
    "পেঁয়াজ - দেশী": ("সবজি", "প্রতি কেজি"),
    "পেঁয়াজ - দেশী": ("সবজি", "প্রতি কেজি"),
    "রসুন - দেশী": ("সবজি", "প্রতি কেজি"),
    "রসুন - আমদানিকৃত": ("সবজি", "প্রতি কেজি"),
    "কাঁচা মরিচ": ("সবজি", "প্রতি কেজি"),
    "আদা - দেশী": ("সবজি", "প্রতি কেজি"),
    "আদা - আমদানিকৃত": ("সবজি", "প্রতি কেজি"),
    "খামারের মুরগী": ("মাছ-মাংস", "প্রতি কেজি"),
    "মাংসঃ– গরু": ("মাছ-মাংস", "প্রতি কেজি"),
    "খাসী": ("মাছ-মাংস", "প্রতি কেজি"),
    "ডিম ফার্ম - লাল": ("ডিম-দুধ", "প্রতি হালি"),
}

DISPLAY_NAME = {
    "মাংসঃ– গরু": "গরুর মাংস",
    "খামারের মুরগী": "ফার্মের মুরগি",
    "খাসী": "খাসির মাংস",
    "ডিম ফার্ম - লাল": "ডিম (ফার্ম, লাল)",
}

CATEGORY_ORDER = ["চাল-আটা", "ডাল", "তেল-মসলা", "সবজি", "মাছ-মাংস", "ডিম-দুধ", "অন্যান্য"]


def bn_to_float(s):
    return float(s.translate(BN_DIGITS).replace(",", ""))


def parse_dam_ticker(html):
    # Ticker entries look like:
    #   আমন চাল - সরু :&nbsp;৭২.০০ - ৭৫.০০ &#x25B2;০.০০%
    pattern = re.compile(
        r'<span class="stockbox"><a href="#[^"]*">([^<]+)</a>\s*:\s*(?:&nbsp;|\s)*'
        r'([০-৯,]+\.[০-৯]{2})\s*[-–]\s*([০-৯,]+\.[০-৯]{2})'
        r'\s*<span[^>]*>(&#x25B2;|&#x25BC;|▲|▼)\s*([০-৯]+\.[০-৯]{2})%</span>'
    )
    items = {}
    for m in pattern.finditer(html):
        name = re.sub(r"\s+", " ", m.group(1)).strip(" -")
        lo, hi = bn_to_float(m.group(2)), bn_to_float(m.group(3))
        change = bn_to_float(m.group(5))
        # direction: check arrow entity just before the percent value
        if "25BC" in m.group(4) or "▼" in m.group(4):
            change = -change
        if lo <= 0 or hi < lo or hi > 100000:
            continue
        cat, unit = ITEM_META.get(name, ("অন্যান্য", "প্রতি কেজি"))
        name = DISPLAY_NAME.get(name, name)
        items[name] = {
            "name": name,
            "category": cat,
            "unit": unit,
            "min": lo,
            "max": hi,
            "change_pct": change,
        }
    return list(items.values())


def main():
    dhaka = timezone(timedelta(hours=6))
    today = datetime.now(dhaka).date().isoformat()

    resp = requests.get(
        DAM_URL,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
        timeout=60,
    )
    resp.raise_for_status()
    resp.encoding = "utf-8"
    items = parse_dam_ticker(resp.text)
    if len(items) < 10:
        print(f"ERROR: only {len(items)} items parsed from DAM; refusing to publish", file=sys.stderr)
        return 1

    items.sort(key=lambda i: (CATEGORY_ORDER.index(i["category"]), i["name"]))

    os.makedirs(DATA_DIR, exist_ok=True)
    prices_path = os.path.join(DATA_DIR, "prices.json")
    history_path = os.path.join(DATA_DIR, "history.json")

    history = []
    if os.path.exists(history_path):
        with open(history_path, encoding="utf-8") as f:
            history = json.load(f)

    # change vs previous recorded day (midpoint), if ticker change is 0
    prev = None
    for entry in reversed(history):
        if entry.get("date") != today:
            prev = {i["name"]: i for i in entry.get("items", [])}
            break
    if prev:
        for it in items:
            p = prev.get(it["name"])
            if p and it["change_pct"] == 0:
                old_mid = (p["min"] + p["max"]) / 2
                new_mid = (it["min"] + it["max"]) / 2
                if old_mid > 0:
                    it["change_pct"] = round((new_mid - old_mid) / old_mid * 100, 2)

    payload = {
        "date": today,
        "source": "কৃষি বিপণন অধিদপ্তর (DAM)",
        "source_note": "সারাদেশের গড় খুচরা দর",
        "source_url": DAM_URL,
        "fetched_at": datetime.now(dhaka).isoformat(),
        "items": items,
    }
    with open(prices_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    history = [e for e in history if e.get("date") != today]
    history.append({"date": today, "items": items})
    history = history[-90:]
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=1)

    print(f"OK: {len(items)} items for {today}")
    for it in items:
        print(f"  {it['name']}: {it['min']}-{it['max']} ({it['change_pct']}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
