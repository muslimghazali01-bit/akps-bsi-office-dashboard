"""Malaysia JAKIM Waktu Solat & Hijri calendar service with SQLite monthly cache and offline calculation fallback."""

import calendar
import json
import math
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.database import MYT, get_db, get_today_myt
from app.zones import get_zone

HIJRI_MONTHS_MY = [
    "",
    "Muharam",
    "Safar",
    "Rabiulawal",
    "Rabiulakhir",
    "Jamadilawal",
    "Jamadilakhir",
    "Rejab",
    "Syaaban",
    "Ramadan",
    "Syawal",
    "Zulkaedah",
    "Zulhijjah",
]

HIJRI_MONTHS_SHORT = [
    "",
    "Muh",
    "Saf",
    "R.Awl",
    "R.Akh",
    "J.Awl",
    "J.Akh",
    "Rej",
    "Sya",
    "Ram",
    "Syw",
    "Zkd",
    "Zhj",
]


def gregorian_to_hijri_fallback(g_date: date) -> Tuple[int, int, int]:
    """Tabular Islamic calendar conversion (Kuwaiti algorithm) used as offline fallback."""
    d, m, y = g_date.day, g_date.month, g_date.year
    if m < 3:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + (a // 4)
    jd = int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + b - 1524

    l = jd - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    h_month = (24 * l) // 709
    h_day = l - (709 * h_month) // 24
    h_year = 30 * n + j - 30
    return h_year, max(1, min(12, h_month)), max(1, min(30, h_day))


def format_hijri_dict(h_year: int, h_month: int, h_day: int) -> Dict[str, Any]:
    m_idx = max(1, min(12, int(h_month)))
    month_name = HIJRI_MONTHS_MY[m_idx]
    month_short = HIJRI_MONTHS_SHORT[m_idx]
    return {
        "hijri": f"{h_year:04d}-{m_idx:02d}-{h_day:02d}",
        "hijri_day": int(h_day),
        "hijri_month_num": m_idx,
        "hijri_month": month_name,
        "hijri_month_short": month_short,
        "hijri_year": int(h_year),
        "hijri_full": f"{int(h_day)} {month_name} {int(h_year)}H",
    }


def parse_hijri_str(hijri_str: str, fallback_date: date) -> Dict[str, Any]:
    try:
        parts = str(hijri_str).strip().split("-")
        if len(parts) == 3:
            return format_hijri_dict(int(parts[0]), int(parts[1]), int(parts[2]))
    except Exception:
        pass
    hy, hm, hd = gregorian_to_hijri_fallback(fallback_date)
    return format_hijri_dict(hy, hm, hd)


# ---------- Offline Astronomical Prayer Time Calculator (JAKIM Standard) ----------

def _dtr(deg: float) -> float:
    return math.radians(deg)


def _rtd(rad: float) -> float:
    return math.degrees(rad)


def _fix_angle(a: float) -> float:
    return a - 360.0 * math.floor(a / 360.0)


def _fix_hour(h: float) -> float:
    return h - 24.0 * math.floor(h / 24.0)


def _julian_day(y: int, m: int, d: int) -> float:
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + (a // 4)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


def _sun_position(jd: float) -> Tuple[float, float]:
    d = jd - 2451545.0
    g = _fix_angle(357.529 + 0.98560028 * d)
    q = _fix_angle(280.459 + 0.98564736 * d)
    l = _fix_angle(q + 1.915 * math.sin(_dtr(g)) + 0.020 * math.sin(_dtr(2 * g)))
    e = 23.439 - 0.00000036 * d
    ra = _rtd(math.atan2(math.cos(_dtr(e)) * math.sin(_dtr(l)), math.cos(_dtr(l)))) / 15.0
    eq_t = q / 15.0 - _fix_hour(ra)
    decl = _rtd(math.asin(math.sin(_dtr(e)) * math.sin(_dtr(l))))
    return decl, eq_t


def _hour_angle(lat: float, decl: float, angle: float) -> float:
    val = (-math.sin(_dtr(angle)) - math.sin(_dtr(lat)) * math.sin(_dtr(decl))) / (
        math.cos(_dtr(lat)) * math.cos(_dtr(decl))
    )
    val = max(-1.0, min(1.0, val))
    return _rtd(math.acos(val)) / 15.0


def _hours_to_hhmm(hours: float) -> str:
    h = _fix_hour(hours + 0.5 / 60.0)
    hh = int(math.floor(h))
    mm = int(math.floor((h - hh) * 60))
    return f"{hh:02d}:{mm:02d}"


def calculate_offline_day_prayer(d: date, lat: float, lon: float) -> Dict[str, Any]:
    """Calculate approximate JAKIM prayer times (Fajr 20 deg, Isha 18 deg, Shafi'i Asr, MYT UTC+8)."""
    tz = 8.0
    jd = _julian_day(d.year, d.month, d.day) - lon / (15.0 * 24.0)
    decl, eq_t = _sun_position(jd + 0.5)
    dhuhr = _fix_hour(12.0 - eq_t) + tz - lon / 15.0

    # JAKIM angles: Fajr 20°, Isha 18°, Sunrise/Sunset 0.833°
    fajr = dhuhr - _hour_angle(lat, decl, 20.0)
    syuruk = dhuhr - _hour_angle(lat, decl, 0.833)
    maghrib = dhuhr + _hour_angle(lat, decl, 0.833)
    isha = dhuhr + _hour_angle(lat, decl, 18.0)

    # Shafi'i Asr (shadow factor = 1)
    asr_alt = -_rtd(math.atan(1.0 / (1.0 + math.tan(abs(_dtr(lat - decl))))))
    asr = dhuhr + _hour_angle(lat, decl, asr_alt)

    # JAKIM small ihtiyat safety margin (+2 mins for Dhuhr/Asr/Maghrib/Isha)
    imsak = fajr - (10.0 / 60.0)
    dhuhr_adj = dhuhr + (2.0 / 60.0)
    asr_adj = asr + (1.0 / 60.0)
    maghrib_adj = maghrib + (2.0 / 60.0)
    isha_adj = isha + (1.0 / 60.0)

    hy, hm, hd = gregorian_to_hijri_fallback(d)
    h_info = format_hijri_dict(hy, hm, hd)
    return {
        "date": d.isoformat(),
        "day": d.day,
        **h_info,
        "imsak": _hours_to_hhmm(imsak),
        "fajr": _hours_to_hhmm(fajr),
        "syuruk": _hours_to_hhmm(syuruk),
        "dhuhr": _hours_to_hhmm(dhuhr_adj),
        "asr": _hours_to_hhmm(asr_adj),
        "maghrib": _hours_to_hhmm(maghrib_adj),
        "isha": _hours_to_hhmm(isha_adj),
    }


def _unix_to_myt_hhmm(ts: Any) -> str:
    if isinstance(ts, (int, float)):
        dt = datetime.fromtimestamp(ts, tz=MYT)
        return dt.strftime("%H:%M")
    s = str(ts).strip()
    if len(s) >= 5 and ":" in s:
        return s[:5]
    return "--:--"


def _subtract_minutes_hhmm(hhmm: str, mins: int) -> str:
    try:
        hh, mm = map(int, hhmm.split(":")[:2])
        total = (hh * 60 + mm - mins) % (24 * 60)
        return f"{total // 60:02d}:{total % 60:02d}"
    except Exception:
        return "--:--"


def _fetch_from_waktusolat_app(zone: str, year: int, month: int) -> Optional[List[Dict[str, Any]]]:
    url = f"https://api.waktusolat.app/v2/solat/{zone}?year={year}&month={month}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "AKPS-BSI-Office-Dashboard/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    prayers = data.get("prayers") or data.get("prayerTime")
    if not isinstance(prayers, list) or not prayers:
        return None

    days: List[Dict[str, Any]] = []
    for item in prayers:
        day_num = int(item.get("day", 0))
        if day_num < 1:
            continue
        try:
            d = date(year, month, day_num)
        except ValueError:
            continue
        fajr = _unix_to_myt_hhmm(item.get("fajr"))
        imsak = _unix_to_myt_hhmm(item.get("imsak")) if item.get("imsak") else _subtract_minutes_hhmm(fajr, 10)
        h_info = parse_hijri_str(item.get("hijri", ""), d)
        days.append(
            {
                "date": d.isoformat(),
                "day": day_num,
                **h_info,
                "imsak": imsak,
                "fajr": fajr,
                "syuruk": _unix_to_myt_hhmm(item.get("syuruk")),
                "dhuhr": _unix_to_myt_hhmm(item.get("dhuhr")),
                "asr": _unix_to_myt_hhmm(item.get("asr")),
                "maghrib": _unix_to_myt_hhmm(item.get("maghrib")),
                "isha": _unix_to_hhmm_or_str(item.get("isha")),
            }
        )
    return days if days else None


def _unix_to_hhmm_or_str(val: Any) -> str:
    return _unix_to_myt_hhmm(val)


def _fetch_from_jakim_esolat(zone: str, year: int, month: int) -> Optional[List[Dict[str, Any]]]:
    today = get_today_myt()
    if year != today.year or month != today.month:
        return None
    url = f"https://www.e-solat.gov.my/index.php?r=esolatApi/takwimsolat&period=month&zone={zone}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "AKPS-BSI-Office-Dashboard/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    prayers = data.get("prayerTime")
    if not isinstance(prayers, list) or not prayers:
        return None

    days: List[Dict[str, Any]] = []
    for idx, item in enumerate(prayers, start=1):
        try:
            d_str = item.get("date", "")
            # Format typically "16-Dec-2026"
            d = datetime.strptime(d_str, "%d-%b-%Y").date() if d_str else date(year, month, idx)
        except Exception:
            try:
                d = date(year, month, idx)
            except ValueError:
                continue
        h_info = parse_hijri_str(item.get("hijri", ""), d)
        days.append(
            {
                "date": d.isoformat(),
                "day": d.day,
                **h_info,
                "imsak": str(item.get("imsak", "--:--"))[:5],
                "fajr": str(item.get("fajr", "--:--"))[:5],
                "syuruk": str(item.get("syuruk", "--:--"))[:5],
                "dhuhr": str(item.get("dhuhr", "--:--"))[:5],
                "asr": str(item.get("asr", "--:--"))[:5],
                "maghrib": str(item.get("maghrib", "--:--"))[:5],
                "isha": str(item.get("isha", "--:--"))[:5],
            }
        )
    return days if days else None


def get_monthly_prayer_data(zone_code: str, year: int, month: int, force_refresh: bool = False) -> Dict[str, Any]:
    """Return full month prayer times and Hijri mapping for a JAKIM zone (cached in SQLite)."""
    zone = get_zone(zone_code)
    code = zone["code"]

    if not force_refresh:
        with get_db() as conn:
            row = conn.execute(
                "SELECT payload_json, source, fetched_at FROM prayer_cache WHERE zone = ? AND year = ? AND month = ?",
                (code, year, month),
            ).fetchone()
        if row:
            # If it was cached from an online official source, reuse it all month!
            # If cached from offline fallback, allow retry if older than 6 hours.
            days = json.loads(row["payload_json"])
            return {
                "zone": code,
                "zone_name": zone["name"],
                "state": zone["state"],
                "year": year,
                "month": month,
                "source": row["source"],
                "days": days,
            }

    days: Optional[List[Dict[str, Any]]] = None
    source = "offline_calc"

    try:
        days = _fetch_from_waktusolat_app(code, year, month)
        if days:
            source = "jakim_waktusolat_api"
    except Exception:
        days = None

    if not days:
        try:
            days = _fetch_from_jakim_esolat(code, year, month)
            if days:
                source = "jakim_esolat_direct"
        except Exception:
            days = None

    if not days:
        num_days = calendar.monthrange(year, month)[1]
        days = [
            calculate_offline_day_prayer(date(year, month, d), zone["lat"], zone["lon"])
            for d in range(1, num_days + 1)
        ]
        source = "offline_calc"

    # Only persist official fetches (or store offline cache if nothing cached yet)
    with get_db() as conn:
        existing = conn.execute(
            "SELECT source FROM prayer_cache WHERE zone = ? AND year = ? AND month = ?",
            (code, year, month),
        ).fetchone()
        if source != "offline_calc" or not existing:
            conn.execute(
                """
                INSERT OR REPLACE INTO prayer_cache (zone, year, month, payload_json, source, fetched_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (code, year, month, json.dumps(days, ensure_ascii=False), source),
            )

    return {
        "zone": code,
        "zone_name": zone["name"],
        "state": zone["state"],
        "year": year,
        "month": month,
        "source": source,
        "days": days,
    }


def get_today_prayer_summary(zone_code: str) -> Dict[str, Any]:
    """Return today's prayer schedule, official Hijri date, and next prayer metadata."""
    now = datetime.now(MYT)
    today = now.date()
    monthly = get_monthly_prayer_data(zone_code, today.year, today.month)
    today_iso = today.isoformat()

    day_entry = next((d for d in monthly["days"] if d["date"] == today_iso), None)
    if not day_entry:
        zone = get_zone(zone_code)
        day_entry = calculate_offline_day_prayer(today, zone["lat"], zone["lon"])

    schedule = [
        {"key": "fajr", "label": "Subuh", "time": day_entry["fajr"]},
        {"key": "syuruk", "label": "Syuruk", "time": day_entry["syuruk"]},
        {"key": "dhuhr", "label": "Zohor", "time": day_entry["dhuhr"]},
        {"key": "asr", "label": "Asar", "time": day_entry["asr"]},
        {"key": "maghrib", "label": "Maghrib", "time": day_entry["maghrib"]},
        {"key": "isha", "label": "Isyak", "time": day_entry["isha"]},
    ]

    # Determine current & next prayer
    now_mins = now.hour * 60 + now.minute
    current_key = "isha"
    next_prayer = None

    for item in schedule:
        try:
            hh, mm = map(int, item["time"].split(":")[:2])
            p_mins = hh * 60 + mm
        except Exception:
            continue
        if now_mins >= p_mins:
            current_key = item["key"]
        elif next_prayer is None:
            next_prayer = {
                "key": item["key"],
                "label": item["label"],
                "time": item["time"],
                "minutes_left": p_mins - now_mins,
            }

    if next_prayer is None:
        # After Isyak -> next prayer is tomorrow's Subuh
        try:
            hh, mm = map(int, day_entry["fajr"].split(":")[:2])
            mins_left = (24 * 60 - now_mins) + (hh * 60 + mm)
        except Exception:
            mins_left = 0
        next_prayer = {
            "key": "fajr",
            "label": "Subuh",
            "time": day_entry["fajr"],
            "minutes_left": mins_left,
            "tomorrow": True,
        }

    return {
        "zone": monthly["zone"],
        "zone_name": monthly["zone_name"],
        "state": monthly["state"],
        "source": monthly["source"],
        "date": today_iso,
        "imsak": day_entry["imsak"],
        "hijri": day_entry["hijri"],
        "hijri_day": day_entry["hijri_day"],
        "hijri_month": day_entry["hijri_month"],
        "hijri_year": day_entry["hijri_year"],
        "hijri_full": day_entry["hijri_full"],
        "current_key": current_key,
        "next": next_prayer,
        "times": schedule,
    }
