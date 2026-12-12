"""Daily data pulls: mandi rates and weather. Pure data, no AI."""
import datetime as dt
import re
import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "barwani-daily-bot/1.0"}
HI_MONTHS = {"जनवरी": 1, "फरवरी": 2, "फ़रवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6,
             "जुलाई": 7, "अगस्त": 8, "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "नवंबर": 11,
             "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12}
DATE_RE = re.compile(r"(\d{1,2})\s+(" + "|".join(HI_MONTHS) + r")\s+(\d{4})")


def parse_hi_date(text):
    m = DATE_RE.search(text or "")
    if not m:
        return None
    return dt.date(int(m.group(3)), HI_MONTHS[m.group(2)], int(m.group(1)))


def _num(cell):
    digits = re.sub(r"[^\d]", "", cell)
    return int(digits) if digits else None


def fetch_mandi(url, today, max_age_days=2):
    """Return {'date': date, 'rows': [(crop, min, max, modal, date)]}, dropping stale rows."""
    html = requests.get(url, headers=UA, timeout=30).text
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for table in soup.find_all("table"):
        # table date = nearest preceding text containing a Hindi date
        table_date = None
        for prev in table.find_all_previous(string=DATE_RE, limit=1):
            table_date = parse_hi_date(prev)
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cells) < 4 or _num(cells[1]) is None:
                continue
            row_date = parse_hi_date(cells[0]) or table_date
            crop = re.sub(r"\(.*?\)", "", cells[0]).strip()
            if row_date is None or (today - row_date).days > max_age_days:
                continue
            rows.append((crop, _num(cells[1]), _num(cells[2]), _num(cells[3]), row_date))
    if not rows:  # some versions of the page render tables as plain "|" text
        table_date = None
        for line in soup.get_text("\n").splitlines():
            if DATE_RE.search(line) and "|" not in line:
                table_date = parse_hi_date(line)
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and _num(cells[1]) is not None:
                row_date = parse_hi_date(cells[0]) or table_date
                if row_date and (today - row_date).days <= max_age_days:
                    rows.append((re.sub(r"\(.*?\)", "", cells[0]).strip(), _num(cells[1]),
                                 _num(cells[2]), _num(cells[3]), row_date))
    if not rows:
        raise RuntimeError("No fresh mandi rows found; page layout may have changed")
    return {"date": max(r[4] for r in rows), "rows": rows}


def fetch_weather(lat, lon, days=7):
    """Open-Meteo forecast (free, no key, CC BY 4.0: credit Open-Meteo on the post)."""
    r = requests.get("https://api.open-meteo.com/v1/forecast", headers=UA, timeout=30, params={
        "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata", "forecast_days": days,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    })
    r.raise_for_status()
    d = r.json()["daily"]
    return [
        {"date": dt.date.fromisoformat(t), "max": round(mx), "min": round(mn), "rain": p}
        for t, mx, mn, p in zip(d["time"], d["temperature_2m_max"], d["temperature_2m_min"],
                                d["precipitation_probability_max"])
    ]
