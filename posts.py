"""Turns today's calendar slot into a post dict (data posts are built by code; the rest come
from the approved content bank)."""
import datetime as dt
import glob
import json
import os

import sources

HI_DAYS = ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]
HI_MONTHS = ["जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
             "अक्टूबर", "नवंबर", "दिसंबर"]
WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
TAGS = {"mandi": "आज का मंडी भाव", "mausam": "हफ्ते का मौसम", "itihas": "बड़वानी का इतिहास",
        "sehat": "डॉक्टर की सलाह", "jagah": "बड़वानी की जगहें", "tyohar": "त्योहार और मेले",
        "quiz": "बड़वानी GK", "jankari": "काम की जानकारी", "sach": "सच या झूठ?",
        "yojana": "योजना 1 मिनट में", "aankde": "बड़वानी आँकड़ों में", "poll": "आप बताओ",
        "video": "बड़वानी की झलक"}
CROP_PRIORITY = ["कपास", "गेहूं", "सोयाबीन", "मक्का", "चना", "प्याज", "हरी मिर्च", "टमाटर", "मटर"]
BANK_DIR = os.path.join(os.path.dirname(__file__), "bank")


def hi_date(d, year=True):
    return f"{d.day} {HI_MONTHS[d.month - 1]}" + (f" {d.year}" if year else "")


def rupees(n):
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + parts) + "," + tail


def load_bank():
    items = []
    for path in sorted(glob.glob(os.path.join(BANK_DIR, "*.json"))):
        with open(path, encoding="utf-8") as fh:
            for item in json.load(fh):
                item["_file"] = path
                items.append(item)
    return items


def mark_used(item, day):
    with open(item["_file"], encoding="utf-8") as fh:
        data = json.load(fh)
    for it in data:
        if it["id"] == item["id"]:
            it["used_on"] = day.isoformat()
    with open(item["_file"], "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def mandi_post(cfg, day):
    data = sources.fetch_mandi(cfg["mandi_url"], day, cfg["mandi_max_age_days"])
    rows = sorted(data["rows"], key=lambda r: (CROP_PRIORITY.index(r[0]) if r[0] in CROP_PRIORITY else 99))
    if len(rows) < cfg.get("mandi_min_rows", 4):
        return None  # too few fresh rates to be worth a post
    table = []
    for crop, lo, hi, modal, _ in rows[:8]:
        table.append((crop, f"₹{rupees(lo)}" if lo == hi else f"₹{rupees(lo)} – {rupees(hi)}"))
    dates = sorted({r[4] for r in rows[:8]})
    note = "भाव " + ", ".join(hi_date(d, False) for d in dates) + " के"
    return {"category": "mandi", "layout": "table", "tag": TAGS["mandi"], "title": "बड़वानी कृषि उपज मंडी",
            "subtitle": "भाव ₹ प्रति क्विंटल", "rows": table, "note": note,
            "source": "Agmarknet / मंडी समिति (mkisan.net)", "date_label": hi_date(day),
            "facts": {"rows": table, "dates": [d.isoformat() for d in dates]}}


def weather_post(cfg, day):
    days = sources.fetch_weather(cfg["location"]["lat"], cfg["location"]["lon"])
    table = [(f"{HI_DAYS[w['date'].weekday()]} {w['date'].day}",
              f"{w['max']}° / {w['min']}°  ·  बारिश {w['rain']}%") for w in days]
    return {"category": "mausam", "layout": "table", "tag": TAGS["mausam"], "title": "बड़वानी का मौसम",
            "subtitle": "अधिकतम / न्यूनतम तापमान, बारिश की संभावना", "rows": table,
            "source": "Open-Meteo पूर्वानुमान", "date_label": hi_date(day), "facts": {"rows": table}}


def bank_post(item, cfg, day):
    post = {"category": item["category"], "layout": item.get("layout", "bullets"),
            "tag": TAGS[item["category"]], "title": item.get("title", ""), "subtitle": item.get("subtitle"),
            "items": item.get("items", []), "closing": item.get("closing"), "source": item.get("source"),
            "date_label": item.get("date_label") or hi_date(day), "bank_id": item["id"],
            "answer": item.get("answer"), "question": item.get("question"), "rows": item.get("rows"),
            "facts": {k: item.get(k) for k in ("title", "subtitle", "items", "rows", "question", "closing", "answer")}}
    if item["category"] == "quiz":
        post["layout"] = "quiz"
        post["title"] = item.get("title") or "आज का सवाल"
    if item["category"] == "poll":
        post["layout"] = "quiz"
        post["title"] = item.get("title") or "आप बताओ"
        post["closing"] = item.get("closing") or "कमेंट में A, B, C या D लिखें!"
    if item["category"] == "aankde":
        post["layout"] = "table"
    if item["category"] == "video":
        post["layout"] = "video"
        post["clip"] = item["clip"]
    if item["category"] == "sehat":
        if cfg.get("doctor_signature"):
            post["signature"] = cfg["doctor_signature"]
        post["layout"] = "numbered"
    return post


def pick(cfg, day):
    """Return (post, bank_item_or_None) for the given date, or (None, None) for no post."""
    bank = [b for b in load_bank() if b.get("approved")]
    # 1. date-pinned items (anniversaries, festivals) win
    for b in bank:
        if b.get("date") == day.isoformat() or b.get("pin_date") == day.strftime("%m-%d"):
            return bank_post(b, cfg, day), b
    category = cfg["calendar"][WEEKDAY_KEYS[day.weekday()]]
    if category == "mandi":
        post = mandi_post(cfg, day)
        if post:
            return post, None
        print("Too few fresh mandi rates; using the fallback post instead.")
        category = cfg["fallback_category"]
    if category == "mausam":
        return weather_post(cfg, day), None
    for cat in (category, cfg["fallback_category"]):
        options = [b for b in bank if b["category"] == cat and not b.get("date") and not b.get("pin_date")
                   and not b.get("used_on")]  # each bank post goes out once
        if options:
            item = min(options, key=lambda b: b.get("used_on") or "0000")
            return bank_post(item, cfg, day), item
    return None, None


# ---------- weekly plan: 3 to 4 posts a day, one approval per week ----------
SLOTS = {  # slot: (IST time shown to him, what goes there)
    "weather": "8:00 AM", "subah": "9:30 AM", "dopahar": "1:00 PM", "shaam": "6:30 PM"}
MORNING_CATS = ["jagah", "itihas", "jankari", "tyohar", "yojana", "aankde"]


def _free(bank, cats):
    return [b for b in bank if b["category"] in cats and not b.get("date") and not b.get("pin_date")
            and not b.get("used_on") and not b.get("hold")]


def plan_week(cfg, monday):
    """Return [(day, slot, kind, item_or_None)] for Mon..Sun. kind is mandi, mausam or bank.
    Bank items are reserved here; data cards are built live on the day."""
    bank = load_bank()
    taken, entries = set(), []
    cycle = ["jagah", "yojana", "itihas", "aankde", "jankari", "jagah", "yojana", "itihas", "tyohar", "aankde"]
    turn = (monday.toordinal() // 7) % len(cycle)  # so each week starts at a different point

    def take(cats):
        pool = [b for b in _free(bank, cats) if b["id"] not in taken]
        if not pool:
            return None
        taken.add(pool[0]["id"])
        return pool[0]

    def morning():
        nonlocal turn
        for _ in range(len(cycle)):
            cat = cycle[turn % len(cycle)]
            turn += 1
            item = take([cat])
            if item:
                return item
        return None

    for i in range(7):
        day = monday + dt.timedelta(days=i)
        wd = day.weekday()
        if wd in (0, 3):
            entries.append((day, "weather", "mausam", None))
        pinned = next((b for b in bank if not b.get("hold") and
                       (b.get("date") == day.isoformat() or b.get("pin_date") == day.strftime("%m-%d"))), None)
        item = pinned or take(["video"]) or morning()   # his own clips go first, one a day
        if item:
            taken.add(item["id"])
            entries.append((day, "subah", "bank", item))
        # 1 PM: health tip Mon/Wed/Fri, myth-or-fact Tue, poll Sat, quiz Thu/Sun (quiz if one runs out)
        want = {0: "sehat", 1: "sach", 2: "sehat", 3: "quiz", 4: "sehat", 5: "poll", 6: "quiz"}[wd]
        item = take([want]) or (take(["quiz"]) if want in ("sach", "poll") else None)
        if item:
            entries.append((day, "dopahar", "bank", item))
        if wd < 6:
            entries.append((day, "shaam", "mandi", None))
        else:
            item = take(["poll"]) or morning()
            if item:
                entries.append((day, "shaam", "bank", item))
    return entries


def bank_left():
    bank = load_bank()
    return {c: len(_free(bank, [c])) for c in MORNING_CATS + ["sehat", "quiz", "sach", "poll", "video"]}
