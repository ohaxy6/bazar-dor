#!/usr/bin/env python3
"""Fetch district-wise prices from DAM larger-district retail report.

Honest behaviour: DAM's report endpoints currently return empty tables
(verified 2026-12-13 for multiple dates/reports), while the homepage
ticker (national average) is maintained. This script attempts the
official report daily; if rows appear they are published, otherwise
districts.json keeps the full district list with empty items and a
clear note, and the app falls back to national-average prices.
Never fabricates prices. Preserves previous non-empty data on failure.
"""
import html as html_lib
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

import requests

BASE = "https://market.dam.gov.bd"
PAGE = "larger_district_retail_price_report"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

DISTRICTS = [
    ("ঢাকা", "ঢাকা"), ("গাজীপুর", "ঢাকা"), ("নারায়ণগঞ্জ", "ঢাকা"),
    ("টাঙ্গাইল", "ঢাকা"), ("কিশোরগঞ্জ", "ঢাকা"), ("মানিকগঞ্জ", "ঢাকা"),
    ("মুন্সিগঞ্জ", "ঢাকা"), ("নরসিংদী", "ঢাকা"), ("ফরিদপুর", "ঢাকা"),
    ("গোপালগঞ্জ", "ঢাকা"), ("মাদারীপুর", "ঢাকা"), ("রাজবাড়ী", "ঢাকা"),
    ("শরীয়তপুর", "ঢাকা"),
    ("ময়মনসিংহ", "ময়মনসিংহ"), ("জামালপুর", "ময়মনসিংহ"),
    ("নেত্রকোণা", "ময়মনসিংহ"), ("শেরপুর", "ময়মনসিংহ"),
    ("চট্টগ্রাম", "চট্টগ্রাম"), ("কক্সবাজার", "চট্টগ্রাম"),
    ("বান্দরবান", "চট্টগ্রাম"), ("খাগড়াছড়ি", "চট্টগ্রাম"),
    ("রাঙ্গামাটি", "চট্টগ্রাম"), ("ফেনী", "চট্টগ্রাম"),
    ("নোয়াখালী", "চট্টগ্রাম"), ("লক্ষ্মীপুর", "চট্টগ্রাম"),
    ("চাঁদপুর", "চট্টগ্রাম"), ("কুমিল্লা", "চট্টগ্রাম"),
    ("ব্রাহ্মণবাড়িয়া", "চট্টগ্রাম"),
    ("রাজশাহী", "রাজশাহী"), ("বগুড়া", "রাজশাহী"),
    ("জয়পুরহাট", "রাজশাহী"), ("নওগাঁ", "রাজশাহী"),
    ("নাটোর", "রাজশাহী"), ("চাঁপাইনবাবগঞ্জ", "রাজশাহী"),
    ("পাবনা", "রাজশাহী"), ("সিরাজগঞ্জ", "রাজশাহী"),
    ("খুলনা", "খুলনা"), ("বাগেরহাট", "খুলনা"), ("চুয়াডাঙ্গা", "খুলনা"),
    ("যশোর", "খুলনা"), ("ঝিনাইদহ", "খুলনা"), ("কুষ্টিয়া", "খুলনা"),
    ("মাগুরা", "খুলনা"), ("মেহেরপুর", "খুলনা"), ("নড়াইল", "খুলনা"),
    ("সাতক্ষীরা", "খুলনা"),
    ("বরিশাল", "বরিশাল"), ("বরগুনা", "বরিশাল"), ("ভোলা", "বরিশাল"),
    ("ঝালকাঠি", "বরিশাল"), ("পটুয়াখালী", "বরিশাল"),
    ("পিরোজপুর", "বরিশাল"),
    ("সিলেট", "সিলেট"), ("হবিগঞ্জ", "সিলেট"),
    ("মৌলভীবাজার", "সিলেট"), ("সুনামগঞ্জ", "সিলেট"),
    ("রংপুর", "রংপুর"), ("দিনাজপুর", "রংপুর"), ("গাইবান্ধা", "রংপুর"),
    ("কুড়িগ্রাম", "রংপুর"), ("লালমনিরহাট", "রংপুর"),
    ("নীলফামারী", "রংপুর"), ("পঞ্চগড়", "রংপুর"),
    ("ঠাকুরগাঁও", "রংপুর"),
]

WANTED = [
    "আমন চাল - সরু", "আমন চাল - মাঝারি", "আমন চাল - মোটা",
    "বোরো চাল - সরু", "বোরো চাল - মাঝারি", "বোরো চাল - মোটা",
    "আটা (প্যাকেটজাত)", "মুগ ডাল", "ছোলা - গোটা", "সয়াবিন তেল",
    "আয়োডিনযুক্ত লবণ (প্যাকেটজাত)", "চিনি (দেশী)", "পেঁয়াজ - দেশী",
    "রসুন - দেশী", "রসুন - আমদানিকৃত", "কাঁচা মরিচ", "আদা - দেশী",
    "আদা - আমদানিকৃত", "খামারের মুরগী", "মাংসঃ– গরু", "খাসী",
    "ডিম ফার্ম - লাল",
]


def opts(text):
    return [
        (html_lib.unescape(v), html_lib.unescape(n).strip())
        for v, n in re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)', text)
        if v
    ]


def parse_report(text):
    """Generic table-row parse; returns {district_name: [items]}."""
    m = re.search(r'id="printArea">(.*?)<script', text, re.S)
    seg = m.group(1) if m else ""
    areas = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", seg, re.S):
        cells = [
            html_lib.unescape(re.sub(r"<[^>]+>", " ", c)).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        cells = [re.sub(r"\s+", " ", c) for c in cells if c.strip()]
        if len(cells) < 3:
            continue
        joined = " ".join(cells)
        district = next((d for d, _ in DISTRICTS if d in joined), None)
        item_name = next((w for w in WANTED if w in joined), None)
        nums = re.findall(r"[০-৯0-9]+(?:\.[০-৯0-9]+)?", joined)
        vals = []
        for n in nums:
            try:
                vals.append(float(n.translate(BN_DIGITS)))
            except ValueError:
                pass
        vals = [v for v in vals if 5 <= v <= 100000]
        if district and item_name and vals:
            lo, hi = min(vals[-2:]), max(vals[-2:])
            areas.setdefault(district, []).append(
                {"name": item_name, "min": lo, "max": hi}
            )
    return areas


def attempt(today):
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": f"{BASE}/{PAGE}",
    })
    r = s.get(f"{BASE}/{PAGE}", timeout=90)
    r.encoding = "utf-8"
    token = re.search(r'name="csrf_webspice_tkn" value="([^"]+)"', r.text).group(1)

    def post(path, data, timeout=180):
        rr = s.post(BASE + "/" + path,
                    data={**data, "csrf_webspice_tkn": token}, timeout=timeout)
        rr.encoding = "utf-8"
        return rr.text

    divisions = opts(post("get_division_list_ban", {}))
    districts = []
    for dv, _ in divisions:
        districts += opts(post("get_district_list_ban", {"data_id[]": [dv]}))
    commodities = []
    seen = set()
    for cid, name in re.findall(
            r'<option\s+value="(\d+)\|([^"]+)"\s*>', r.text):
        if name in WANTED and name not in seen:
            seen.add(name)
            commodities.append(f"{cid}|{name}")
    s.headers.pop("X-Requested-With", None)
    for date in [today, (datetime.fromisoformat(today) - timedelta(days=1)).date().isoformat()]:
        rr = s.post(
            f"{BASE}/{PAGE}",
            data={
                "csrf_webspice_tkn": token,
                "Division_id[]": [d[0] for d in divisions],
                "District_id[]": [d[0] for d in districts],
                "Commodity_id[]": commodities,
                "date": date,
                "filter": "Generate Report",
            },
            timeout=240,
        )
        rr.encoding = "utf-8"
        areas = parse_report(rr.text)
        total = sum(len(v) for v in areas.values())
        print(f"district report {date}: {len(areas)} districts, {total} rows")
        if total:
            return date, areas
    return today, {}


def main():
    dhaka = timezone(timedelta(hours=6))
    today = datetime.now(dhaka).date().isoformat()
    out_path = os.path.join(DATA_DIR, "districts.json")
    previous = None
    if os.path.exists(out_path):
        try:
            previous = json.load(open(out_path, encoding="utf-8"))
        except Exception:
            previous = None
    try:
        date, found = attempt(today)
    except Exception as e:
        print(f"district fetch failed: {e}", file=sys.stderr)
        date, found = today, {}

    if not found and previous and any(
            a.get("items") for a in previous.get("areas", [])):
        print("keeping previous district data")
        return 0

    areas = []
    for name, division in DISTRICTS:
        areas.append({
            "name": name,
            "division": division,
            "items": found.get(name, []),
        })
    payload = {
        "date": date,
        "source": "কৃষি বিপণন অধিদপ্তর (DAM)",
        "source_note": "জেলা সদর বাজারের খুচরা দর",
        "source_url": f"{BASE}/{PAGE}",
        "fetched_at": datetime.now(dhaka).isoformat(),
        "status": "ok" if found else "no_district_data",
        "note": "" if found else
            "DAM-এর জেলাভিত্তিক রিপোর্টে এখনো দাম পাওয়া যাচ্ছে না; জাতীয় গড় দাম দেখানো হচ্ছে।",
        "areas": areas,
    }
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"districts.json: {len(areas)} districts, "
          f"{sum(len(a['items']) for a in areas)} price rows, status={payload['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
