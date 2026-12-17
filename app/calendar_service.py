"""Hybrid calendar engine combining local SQLite tasks, Google Calendar iCal (.ics) feeds, and Hijri dates."""

import calendar
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.database import MYT, get_db, get_setting, get_today_myt, set_setting
from app.prayer_service import format_hijri_dict, get_monthly_prayer_data, gregorian_to_hijri_fallback


def _unfold_ical_lines(raw_text: str) -> List[str]:
    """Unfold RFC 5545 folded lines (CRLF/LF followed by single space or tab)."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines: List[str] = []
    for line in normalized.split("\n"):
        if (line.startswith(" ") or line.startswith("\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _unescape_ical(val: str) -> str:
    return (
        val.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _parse_ical_datetime(val: str, params: str) -> Tuple[Optional[date], str, bool]:
    """Parse iCal DATE or DATE-TIME value into (date_in_MYT, HH:MM or '', is_all_day)."""
    raw = val.strip()
    if "VALUE=DATE" in params.upper() or (len(raw) == 8 and raw.isdigit()):
        try:
            d = datetime.strptime(raw[:8], "%Y%m%d").date()
            return d, "", True
        except ValueError:
            return None, "", True

    m = re.match(r"^(\d{8})T(\d{6})(Z?)$", raw)
    if not m:
        return None, "", False
    ymd, hms, is_utc = m.groups()
    try:
        dt = datetime.strptime(f"{ymd}{hms}", "%Y%m%d%H%M%S")
    except ValueError:
        return None, "", False

    if is_utc == "Z":
        dt_myt = dt.replace(tzinfo=timezone.utc).astimezone(MYT)
    else:
        # Assume local/Malaysia time unless explicitly UTC
        dt_myt = dt.replace(tzinfo=MYT)
    return dt_myt.date(), dt_myt.strftime("%H:%M"), False


def _expand_simple_rrule(
    ev: Dict[str, Any], rrule: str, window_start: date, window_end: date
) -> List[Dict[str, Any]]:
    """Expand common YEARLY / MONTHLY / WEEKLY rules within a bounded display window."""
    parts = dict(p.split("=", 1) for p in rrule.upper().split(";") if "=" in p)
    freq = parts.get("FREQ")
    if freq not in ("YEARLY", "MONTHLY", "WEEKLY"):
        return [ev]

    interval = max(1, int(parts.get("INTERVAL", "1") or "1"))
    count_limit = int(parts.get("COUNT", "100") or "100")
    until_date = window_end
    if "UNTIL" in parts:
        u_date, _, _ = _parse_ical_datetime(parts["UNTIL"], "")
        if u_date and u_date < until_date:
            until_date = u_date

    start_d = date.fromisoformat(ev["start_date"])
    end_d = date.fromisoformat(ev["end_date"])
    span = (end_d - start_d).days

    instances: List[Dict[str, Any]] = []
    cur = start_d
    occurrences = 0

    while cur <= until_date and occurrences < min(count_limit, 200):
        cur_end = cur + timedelta(days=span)
        if cur_end >= window_start and cur <= window_end:
            clone = dict(ev)
            clone["start_date"] = cur.isoformat()
            clone["end_date"] = cur_end.isoformat()
            instances.append(clone)
        occurrences += 1

        if freq == "YEARLY":
            try:
                cur = date(cur.year + interval, cur.month, cur.day)
            except ValueError:
                cur = date(cur.year + interval, cur.month, 28)
        elif freq == "MONTHLY":
            total_m = (cur.year * 12 + (cur.month - 1)) + interval
            ny, nm = total_m // 12, (total_m % 12) + 1
            max_day = calendar.monthrange(ny, nm)[1]
            cur = date(ny, nm, min(cur.day, max_day))
        elif freq == "WEEKLY":
            cur = cur + timedelta(days=7 * interval)

    return instances or [ev]


def parse_ics_content(raw_text: str, feed_url: str) -> List[Dict[str, Any]]:
    """Parse an iCal (.ics) string into normalized event dictionaries."""
    lines = _unfold_ical_lines(raw_text)
    today = get_today_myt()
    window_start = today - timedelta(days=90)
    window_end = today + timedelta(days=365)

    events: List[Dict[str, Any]] = []
    in_event = False
    in_alarm = False
    cur: Dict[str, Any] = {}

    for line in lines:
        if line == "BEGIN:VEVENT":
            in_event = True
            in_alarm = False
            cur = {}
            continue
        if line == "BEGIN:VALARM":
            in_alarm = True
            continue
        if line == "END:VALARM":
            in_alarm = False
            continue
        if line == "END:VEVENT":
            in_event = False
            in_alarm = False
            if cur.get("status") != "CANCELLED" and cur.get("title") and cur.get("start_date"):
                if not cur.get("end_date"):
                    cur["end_date"] = cur["start_date"]
                # Keep events relevant to display window
                rrule = cur.pop("rrule", "")
                cur.pop("status", None)
                if rrule:
                    expanded = _expand_simple_rrule(cur, rrule, window_start, window_end)
                    events.extend(expanded)
                else:
                    s_d = date.fromisoformat(cur["start_date"])
                    e_d = date.fromisoformat(cur["end_date"])
                    if e_d >= window_start and s_d <= window_end:
                        events.append(cur)
            cur = {}
            continue
        if not in_event or in_alarm or ":" not in line:
            continue

        key_part, val = line.split(":", 1)
        if ";" in key_part:
            prop, params = key_part.split(";", 1)
        else:
            prop, params = key_part, ""
        prop = prop.upper().strip()

        if prop == "UID":
            cur["uid"] = val.strip()
        elif prop == "STATUS":
            cur["status"] = val.strip().upper()
        elif prop == "SUMMARY":
            cur["title"] = _unescape_ical(val)
        elif prop == "LOCATION":
            cur["location"] = _unescape_ical(val)
        elif prop == "DESCRIPTION":
            cur["notes"] = _unescape_ical(val)[:300]
        elif prop == "RRULE":
            cur["rrule"] = val.strip()
        elif prop == "DTSTART":
            d, t, is_all_day = _parse_ical_datetime(val, params)
            if d:
                cur["start_date"] = d.isoformat()
                cur["start_time"] = t
                cur["_all_day"] = is_all_day
        elif prop == "DTEND":
            d, t, is_all_day = _parse_ical_datetime(val, params)
            if d:
                # RFC 5545: all-day DTEND is exclusive (subtract 1 day)
                if is_all_day or cur.get("_all_day"):
                    s_iso = cur.get("start_date")
                    adj = d - timedelta(days=1)
                    if s_iso and adj < date.fromisoformat(s_iso):
                        adj = date.fromisoformat(s_iso)
                    cur["end_date"] = adj.isoformat()
                    cur["end_time"] = ""
                else:
                    cur["end_date"] = d.isoformat()
                    cur["end_time"] = t

    cleaned: List[Dict[str, Any]] = []
    for idx, ev in enumerate(events):
        ev.pop("_all_day", None)
        cleaned.append(
            {
                "uid": ev.get("uid") or f"ics-{idx}-{ev['start_date']}",
                "feed_url": feed_url,
                "title": ev["title"],
                "start_date": ev["start_date"],
                "end_date": ev.get("end_date") or ev["start_date"],
                "start_time": ev.get("start_time", ""),
                "end_time": ev.get("end_time", ""),
                "location": ev.get("location", ""),
                "notes": ev.get("notes", ""),
            }
        )
    return cleaned


def sync_google_ical_feeds() -> Dict[str, Any]:
    """Fetch all configured Google Calendar / iCal URLs and update SQLite cache."""
    raw_urls = get_setting("google_ical_urls", "")
    urls = [u.strip() for u in raw_urls.splitlines() if u.strip().startswith(("http://", "https://"))]

    if not urls:
        with get_db() as conn:
            conn.execute("DELETE FROM external_events")
        return {"synced": 0, "feeds": 0, "errors": []}

    all_events: List[Dict[str, Any]] = []
    errors: List[str] = []

    for url in urls:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "AKPS-BSI-Office-Dashboard/1.0"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_bytes = resp.read()
                text = raw_bytes.decode("utf-8", errors="replace")
            parsed = parse_ics_content(text, url)
            all_events.extend(parsed)
        except Exception as exc:
            errors.append(f"{url[:48]}...: {exc}")

    # Replace cached events only if at least one feed succeeded or all feeds had 0 errors
    if all_events or not errors:
        with get_db() as conn:
            conn.execute("DELETE FROM external_events")
            conn.executemany(
                """
                INSERT INTO external_events (uid, feed_url, title, start_date, end_date, start_time, end_time, location, notes)
                VALUES (:uid, :feed_url, :title, :start_date, :end_date, :start_time, :end_time, :location, :notes)
                """,
                all_events,
            )
        set_setting("last_ical_sync", datetime.now(MYT).strftime("%Y-%m-%d %H:%M"))

    return {"synced": len(all_events), "feeds": len(urls), "errors": errors}


def get_hybrid_month_calendar(year: int, month: int, zone_code: str) -> Dict[str, Any]:
    """Build complete hybrid calendar payload for (year, month) with local tasks, Google iCal events, and Hijri dates."""
    num_days = calendar.monthrange(year, month)[1]
    first_day = date(year, month, 1)
    last_day = date(year, month, num_days)

    # Monday-start calendar grid padding (includes leading/trailing days so 7-col grid is complete)
    start_pad = first_day.weekday()  # 0 = Mon .. 6 = Sun
    grid_start = first_day - timedelta(days=start_pad)
    total_cells = 35 if (start_pad + num_days) <= 35 else 42
    grid_end = grid_start + timedelta(days=total_cells - 1)

    grid_start_iso = grid_start.isoformat()
    grid_end_iso = grid_end.isoformat()

    # Fetch Hijri map from prayer_service for target month + adjacent padding months (all SQLite-cached)
    months_to_load = {(year, month)}
    if (grid_start.year, grid_start.month) != (year, month):
        months_to_load.add((grid_start.year, grid_start.month))
    if (grid_end.year, grid_end.month) != (year, month):
        months_to_load.add((grid_end.year, grid_end.month))

    hijri_by_date: Dict[str, Dict[str, Any]] = {}
    for my, mm in months_to_load:
        p_month = get_monthly_prayer_data(zone_code, my, mm)
        for d in p_month["days"]:
            hijri_by_date[d["date"]] = {
                "hijri": d["hijri"],
                "hijri_day": d["hijri_day"],
                "hijri_month": d["hijri_month"],
                "hijri_month_short": d["hijri_month_short"],
                "hijri_year": d["hijri_year"],
                "hijri_full": d["hijri_full"],
            }

    # Fetch local tasks & external Google Calendar events overlapping the visible grid
    with get_db() as conn:
        local_rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, start_time, end_time, category, location, notes
            FROM tasks
            WHERE end_date >= ? AND start_date <= ?
            ORDER BY start_date ASC, start_time ASC, id ASC
            """,
            (grid_start_iso, grid_end_iso),
        ).fetchall()

        ext_rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, start_time, end_time, location, notes
            FROM external_events
            WHERE end_date >= ? AND start_date <= ?
            ORDER BY start_date ASC, start_time ASC, id ASC
            """,
            (grid_start_iso, grid_end_iso),
        ).fetchall()

    events: List[Dict[str, Any]] = []
    for r in local_rows:
        events.append({**dict(r), "source": "local"})
    for r in ext_rows:
        events.append({**dict(r), "category": "google", "source": "google"})

    # Map events onto each date cell
    events_by_day: Dict[str, List[Dict[str, Any]]] = {}
    for ev in events:
        s_d = max(grid_start, date.fromisoformat(ev["start_date"]))
        e_d = min(grid_end, date.fromisoformat(ev["end_date"]))
        cur = s_d
        while cur <= e_d:
            iso = cur.isoformat()
            events_by_day.setdefault(iso, []).append(ev)
            cur += timedelta(days=1)

    today_iso = get_today_myt().isoformat()
    cells: List[Dict[str, Any]] = []
    hijri_months_seen: List[str] = []
    hijri_years_seen: List[int] = []

    cur = grid_start
    while cur <= grid_end:
        iso = cur.isoformat()
        in_month = cur.month == month
        h = hijri_by_date.get(iso)
        if not h:
            hy, hm, hd = gregorian_to_hijri_fallback(cur)
            h = format_hijri_dict(hy, hm, hd)

        if in_month:
            if h["hijri_month"] not in hijri_months_seen:
                hijri_months_seen.append(h["hijri_month"])
            if h["hijri_year"] not in hijri_years_seen:
                hijri_years_seen.append(h["hijri_year"])

        day_events = sorted(
            events_by_day.get(iso, []),
            key=lambda x: (x["start_time"] == "", x["start_time"], x["source"]),
        )
        cells.append(
            {
                "date": iso,
                "day": cur.day,
                "in_month": in_month,
                "is_today": iso == today_iso,
                "is_weekend": cur.weekday() >= 5,
                "hijri_day": h["hijri_day"],
                "hijri_month": h["hijri_month"],
                "hijri_month_short": h["hijri_month_short"],
                "hijri_year": h["hijri_year"],
                "hijri_full": h["hijri_full"],
                "events": day_events,
            }
        )
        cur += timedelta(days=1)

    if len(hijri_years_seen) > 1:
        hijri_header = f"{hijri_months_seen[0]} {hijri_years_seen[0]}H – {hijri_months_seen[-1]} {hijri_years_seen[-1]}H"
    elif len(hijri_months_seen) > 1:
        hijri_header = f"{hijri_months_seen[0]} – {hijri_months_seen[-1]} {hijri_years_seen[0]}H"
    elif hijri_months_seen:
        hijri_header = f"{hijri_months_seen[0]} {hijri_years_seen[0]}H"
    else:
        hijri_header = ""

    return {
        "year": year,
        "month": month,
        "hijri_header": hijri_header,
        "weeks": total_cells // 7,
        "cells": cells,
        "last_ical_sync": get_setting("last_ical_sync", ""),
    }


def get_agenda_upcoming(days_ahead: int = 14) -> Dict[str, Any]:
    """Return today's events, upcoming events, and 3 grouped day cards for the TV Agenda strip."""
    today = get_today_myt()
    today_iso = today.isoformat()
    end_date = today + timedelta(days=days_ahead)
    end_iso = end_date.isoformat()

    with get_db() as conn:
        local_rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, start_time, end_time, category, location, notes
            FROM tasks
            WHERE end_date >= ? AND start_date <= ?
            ORDER BY start_date ASC, start_time ASC
            """,
            (today_iso, end_iso),
        ).fetchall()
        ext_rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, start_time, end_time, location, notes
            FROM external_events
            WHERE end_date >= ? AND start_date <= ?
            ORDER BY start_date ASC, start_time ASC
            """,
            (today_iso, end_iso),
        ).fetchall()

    merged = [{**dict(r), "source": "local"} for r in local_rows] + [
        {**dict(r), "category": "google", "source": "google"} for r in ext_rows
    ]
    merged.sort(key=lambda x: (x["start_date"], x["start_time"] == "", x["start_time"]))

    today_items = [e for e in merged if e["start_date"] <= today_iso <= e["end_date"]]
    upcoming_items = [e for e in merged if e["start_date"] > today_iso][:12]

    # Expand events onto each date in [today, today + days_ahead]
    events_by_day: Dict[str, List[Dict[str, Any]]] = {}
    for ev in merged:
        s_d = max(today, date.fromisoformat(ev["start_date"]))
        e_d = min(end_date, date.fromisoformat(ev["end_date"]))
        cur = s_d
        while cur <= e_d:
            events_by_day.setdefault(cur.isoformat(), []).append(ev)
            cur += timedelta(days=1)

    for iso, evs in events_by_day.items():
        evs.sort(key=lambda x: (x["start_time"] == "", x["start_time"], x["source"]))

    # Always show 3 days: Today + next 2 upcoming days with events (falling back to Esok & Lusa)
    selected_dates: List[date] = [today]
    for offset in range(1, days_ahead + 1):
        d = today + timedelta(days=offset)
        if events_by_day.get(d.isoformat()):
            selected_dates.append(d)
            if len(selected_dates) == 3:
                break

    for offset in range(1, 3):
        if len(selected_dates) >= 3:
            break
        d = today + timedelta(days=offset)
        if d not in selected_dates:
            selected_dates.append(d)

    selected_dates.sort()

    days_payload: List[Dict[str, Any]] = []
    for d in selected_dates:
        iso = d.isoformat()
        offset = (d - today).days
        days_payload.append(
            {
                "date": iso,
                "day_offset": offset,
                "is_today": offset == 0,
                "events": events_by_day.get(iso, []),
            }
        )

    return {
        "today": today_items,
        "upcoming": upcoming_items,
        "days": days_payload,
    }
