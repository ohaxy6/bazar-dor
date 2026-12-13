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

import html as html_lib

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


BN_MONTHS = ["জানুয়ারি","ফেব্রুয়ারি","মার্চ","এপ্রিল","মে","জুন","জুলাই","আগস্ট","সেপ্টেম্বর","অক্টোবর","নভেম্বর","ডিসেম্বর"]
EN_TO_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

def bn_num(v):
    if float(v) == int(v):
        return str(int(v)).translate(EN_TO_BN)
    return f"{v:.2f}".rstrip("0").rstrip(".").translate(EN_TO_BN)

def bn_date(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {BN_MONTHS[int(m)-1]} {y}".translate(EN_TO_BN)

def price_range(it):
    if it["min"] == it["max"]:
        return f"৳{bn_num(it['min'])}"
    return f"৳{bn_num(it['min'])}–{bn_num(it['max'])}"

def build_seo_block(payload):
    date_bn = bn_date(payload["date"])
    rows = []
    for it in payload["items"]:
        rows.append(
            f"<tr><td>{html_lib.escape(it['name'])}</td>"
            f"<td>{html_lib.escape(it['unit'])}</td>"
            f"<td>{price_range(it)}</td></tr>"
        )
    return (
        f"<h1>আজকের বাজার দর — {date_bn}</h1>\n"
        f"<p>আজ ({date_bn}) চাল, ডাল, সয়াবিন তেল, পেঁয়াজ, রসুন, আদা, কাঁচা মরিচ, ডিম, ফার্মের মুরগি ও গরুর মাংসের দাম। "
        f"সূত্র: {html_lib.escape(payload['source'])} — {html_lib.escape(payload['source_note'])}। "
        f"দাম প্রতিদিন দুপুর ২টা ও সন্ধ্যা ৭টায় হালনাগাদ হয়। এলাকাভেদে দাম কমবেশি হতে পারে।</p>\n"
        "<table><thead><tr><th>পণ্য</th><th>একক</th><th>আজকের দাম</th></tr></thead><tbody>\n"
        + "\n".join(rows)
        + "\n</tbody></table>"
    )

def build_faq_jsonld(payload):
    by_name = {i["name"]: i for i in payload["items"]}
    def find(*keys):
        for k in keys:
            for name, it in by_name.items():
                if k in name:
                    return it
        return None
    date_bn = bn_date(payload["date"])
    rice = find("আমন চাল - মাঝারি", "চাল - মাঝারি")
    onion = find("পেঁয়াজ", "পেঁয়াজ")
    egg = find("ডিম")
    oil = find("সয়াবিন", "সয়াবিন")
    def ans(it, label):
        if not it:
            return f"আজকের {label}ের দাম অ্যাপের তালিকায় দেখুন।"
        return f"আজ ({date_bn}) {label}ের দাম {price_range(it)} ({it['unit']})। সূত্র: কৃষি বিপণন অধিদপ্তর (DAM), সারাদেশের গড় খুচরা দর।"
    faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": "আজ চালের দাম কত?",
             "acceptedAnswer": {"@type": "Answer", "text": ans(rice, "মাঝারি চাল")}},
            {"@type": "Question", "name": "আজ পেঁয়াজ ও ডিমের দাম কত?",
             "acceptedAnswer": {"@type": "Answer", "text": ans(onion, "পেঁয়াজ") + " " + ans(egg, "ডিম")}},
            {"@type": "Question", "name": "আজ সয়াবিন তেলের দাম কত?",
             "acceptedAnswer": {"@type": "Answer", "text": ans(oil, "সয়াবিন তেল")}},
            {"@type": "Question", "name": "বাজার দর কোথা থেকে আসে এবং কখন আপডেট হয়?",
             "acceptedAnswer": {"@type": "Answer", "text": "দাম আসে কৃষি বিপণন অধিদপ্তর (DAM)-এর প্রকাশিত দৈনিক তালিকা থেকে, সারাদেশের গড় খুচরা দর। অ্যাপে প্রতিদিন দুপুর ২টা ও সন্ধ্যা ৭টায় (ঢাকার সময়) দাম হালনাগাদ হয়।"}},
        ],
    }
    return '<script type="application/ld+json">\n' + json.dumps(faq, ensure_ascii=False) + "\n</script>"

def update_seo(payload):
    """Regenerate SEO price block + FAQ in index.html and sitemap lastmod."""
    index_path = os.path.join(ROOT, "index.html")
    if os.path.exists(index_path):
        text = open(index_path, encoding="utf-8").read()
        block = build_seo_block(payload)
        text = re.sub(
            r"(<!-- SEO-PRICE-START -->).*?(<!-- SEO-PRICE-END -->)",
            lambda m: m.group(1) + "\n" + block + "\n" + m.group(2),
            text, flags=re.S,
        )
        faq = build_faq_jsonld(payload)
        text = re.sub(
            r"(<!-- SEO-FAQ-START -->).*?(<!-- SEO-FAQ-END -->)",
            lambda m: m.group(1) + "\n" + faq + "\n" + m.group(2),
            text, flags=re.S,
        )
        open(index_path, "w", encoding="utf-8").write(text)
    sitemap_path = os.path.join(ROOT, "sitemap.xml")
    if os.path.exists(sitemap_path):
        text = open(sitemap_path, encoding="utf-8").read()
        text = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{payload['date']}</lastmod>", text)
        open(sitemap_path, "w", encoding="utf-8").write(text)
    print("SEO block regenerated for", payload["date"])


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

    update_seo(payload)
    print(f"OK: {len(items)} items for {today}")
    for it in items:
        print(f"  {it['name']}: {it['min']}-{it['max']} ({it['change_pct']}%)")
    return 0


if __name__ == "__main__":
    if "--seo-only" in sys.argv:
        with open(os.path.join(DATA_DIR, "prices.json"), encoding="utf-8") as f:
            update_seo(json.load(f))
        sys.exit(0)
    sys.exit(main())
