"""FastAPI application for AKPS BSI Office Dashboard (TV Kiosk + PC Admin Control Panel)."""

import asyncio
import base64
import os
import platform
import re
import socket
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.calendar_service import (
    get_agenda_upcoming,
    get_hybrid_month_calendar,
    sync_google_ical_feeds,
)
from app.database import (
    DATA_DIR,
    MYT,
    get_all_settings,
    get_db,
    get_setting,
    get_today_myt,
    init_db,
    set_setting,
    set_settings_bulk,
)
from app.prayer_service import get_monthly_prayer_data, get_today_prayer_summary
from app.radio_service import list_pipewire_sinks, radio, set_pipewire_sink
from app.sse import broker
from app.zones import JAKIM_ZONES

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
BUNDLED_LOGO_DIR = STATIC_DIR / "img"
LOGO_MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}
LOGO_EXT_TO_MIME = {v: k for k, v in LOGO_MIME_TO_EXT.items()}

VALID_STAFF_STATUSES = {
    "hadir",
    "cuti",
    "ctr",
    "mc",
    "luar",
    "kursus",
    "kkp",
    "time_off",
    "tidak_hadir",
}

VALID_TASK_CATEGORIES = {
    "mesyuarat",
    "program",
    "tugasan",
    "penting",
    "cuti",
}


# ---------- Pydantic Schemas ----------

class TaskPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: Optional[str] = None
    start_time: str = ""
    end_time: str = ""
    category: str = "tugasan"
    location: str = ""
    notes: str = ""


class StaffPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    role: str = ""
    status: str = "hadir"
    note: str = ""
    leave_start: str = ""
    leave_end: str = ""
    sort_order: int = 50


class StaffStatusUpdate(BaseModel):
    status: str
    note: Optional[str] = None
    leave_start: Optional[str] = None
    leave_end: Optional[str] = None


class AnnouncementPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    body: str = Field(..., min_length=1, max_length=1000)
    priority: str = "biasa"
    active: bool = True
    expires_at: str = ""


class RadioStationPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    category: str = "Melayu"
    frequency: str = ""
    stream_url: str = Field(..., min_length=8)
    sort_order: int = 100


class RadioPlayPayload(BaseModel):
    station_id: int


class RadioVolumePayload(BaseModel):
    volume: int = Field(..., ge=0, le=100)


class RadioMutePayload(BaseModel):
    muted: bool


class SettingsPayload(BaseModel):
    office_name: Optional[str] = None
    office_subtitle: Optional[str] = None
    prayer_zone: Optional[str] = None
    clock_24h: Optional[bool] = None
    google_ical_urls: Optional[str] = None
    auto_reset_attendance: Optional[bool] = None
    auto_mute_azan: Optional[bool] = None
    azan_mute_minutes: Optional[int] = None
    notice_rotate_seconds: Optional[int] = None


# ---------- Helper Queries ----------

def _get_staff_list() -> Dict[str, Any]:
    today_iso = get_today_myt().isoformat()
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, name, role, status, note, leave_start, leave_end, sort_order, updated_at
            FROM staff
            ORDER BY sort_order ASC, id ASC
            """
        ).fetchall()

    items: List[Dict[str, Any]] = []
    counts = {k: 0 for k in VALID_STAFF_STATUSES}
    for r in rows:
        item = dict(r)
        # Check if scheduled leave range has already expired
        if item["status"] != "hadir" and item["leave_end"] and item["leave_end"] < today_iso:
            item["status"] = "hadir"
            item["note"] = ""
            item["leave_start"] = ""
            item["leave_end"] = ""
            with get_db() as conn:
                conn.execute(
                    "UPDATE staff SET status='hadir', note='', leave_start='', leave_end='', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (item["id"],),
                )
        counts[item["status"]] = counts.get(item["status"], 0) + 1
        items.append(item)

    return {
        "total": len(items),
        "counts": counts,
        "items": items,
    }


def _get_announcements(only_active: bool = False) -> List[Dict[str, Any]]:
    today_iso = get_today_myt().isoformat()
    with get_db() as conn:
        if only_active:
            rows = conn.execute(
                """
                SELECT id, title, body, priority, active, expires_at, created_at
                FROM announcements
                WHERE active = 1 AND (expires_at = '' OR expires_at >= ?)
                ORDER BY
                    CASE priority WHEN 'segera' THEN 1 WHEN 'penting' THEN 2 ELSE 3 END ASC,
                    id DESC
                """,
                (today_iso,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, body, priority, active, expires_at, created_at
                FROM announcements
                ORDER BY active DESC, id DESC
                """
            ).fetchall()
    return [{**dict(r), "active": bool(r["active"])} for r in rows]


def _get_radio_stations() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, name, category, frequency, stream_url, sort_order FROM radio_stations ORDER BY sort_order ASC, id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def _perform_daily_attendance_reset(force: bool = False) -> int:
    """Reset staff back to 'hadir' unless they have an active multi-day leave/MC/course covering today."""
    today_iso = get_today_myt().isoformat()
    if not force:
        if get_setting("auto_reset_attendance", "true") != "true":
            return 0
        if get_setting("last_attendance_reset", "") == today_iso:
            return 0

    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE staff
            SET status = 'hadir', note = '', leave_start = '', leave_end = '', updated_at = CURRENT_TIMESTAMP
            WHERE status != 'hadir'
              AND (leave_end = '' OR leave_end < ?)
            """,
            (today_iso,),
        )
        changed = cur.rowcount

    set_setting("last_attendance_reset", today_iso)
    return changed


def _get_lan_ips() -> List[str]:
    ips: List[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.append(ip)
    except Exception:
        pass
    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip and not hostname_ip.startswith("127.") and hostname_ip not in ips:
            ips.append(hostname_ip)
    except Exception:
        pass
    return ips


def _read_pi_temp() -> Optional[float]:
    thermal = Path("/sys/class/thermal/thermal_zone0/temp")
    if thermal.exists():
        try:
            return round(int(thermal.read_text().strip()) / 1000.0, 1)
        except Exception:
            return None
    return None


# ---------- Background Maintenance Loop ----------

async def _background_worker() -> None:
    last_ical_run = 0.0
    last_azan_trigger_key = ""

    while True:
        try:
            now = datetime.now(MYT)

            # 1. Midnight auto-reset attendance
            changed = await asyncio.to_thread(_perform_daily_attendance_reset, False)
            if changed > 0:
                broker.broadcast("attendance_updated", {"auto_reset": True})

            # 2. Periodic Google Calendar iCal sync every 5 minutes
            loop_time = asyncio.get_event_loop().time()
            if loop_time - last_ical_run >= 300:
                last_ical_run = loop_time
                urls = get_setting("google_ical_urls", "").strip()
                if urls:
                    res = await asyncio.to_thread(sync_google_ical_feeds)
                    if not res["errors"]:
                        broker.broadcast("calendar_updated", {"synced": res["synced"]})

            # 3. Optional Azan auto-mute check (on prayer entry minute)
            if get_setting("auto_mute_azan", "false") == "true":
                zone = get_setting("prayer_zone", "JHR02")
                prayer = await asyncio.to_thread(get_today_prayer_summary, zone)
                now_hhmm = now.strftime("%H:%M")
                for p in prayer["times"]:
                    if p["key"] in ("fajr", "dhuhr", "asr", "maghrib", "isha") and p["time"] == now_hhmm:
                        trigger_key = f"{prayer['date']}-{p['key']}"
                        if trigger_key != last_azan_trigger_key:
                            last_azan_trigger_key = trigger_key
                            mins = int(get_setting("azan_mute_minutes", "5") or "5")
                            radio.trigger_azan_mute(
                                mins,
                                on_restore=lambda: broker.broadcast("radio_updated", radio.get_state()),
                            )
                            broker.broadcast("radio_updated", radio.get_state())
            # 4. Radio playback watchdog (auto-recover mpv if stream/process dropped)
            restarted = await asyncio.to_thread(radio.ensure_playback_healthy)
            if restarted:
                broker.broadcast("radio_updated", radio.get_state())
        except Exception:
            pass

        await asyncio.sleep(20)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    radio.load_initial_volume()
    radio.restore_playback_if_needed()
    _perform_daily_attendance_reset(force=False)
    bg_task = asyncio.create_task(_background_worker())
    try:
        yield
    finally:
        bg_task.cancel()
        radio.shutdown()


app = FastAPI(
    title="AKPS BSI Office Dashboard API",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------- Page Routes ----------

@app.get("/", include_in_schema=False)
async def serve_tv_dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "tv.html")


@app.get("/admin", include_in_schema=False)
async def serve_admin_panel() -> FileResponse:
    return FileResponse(STATIC_DIR / "admin.html")


@app.get("/favicon.ico", include_in_schema=False)
async def serve_favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="8" fill="#12151a"/>'
        '<path d="M16 5l9 3.8v6.7c0 5.7-3.7 10-9 11.5-5.3-1.5-9-5.8-9-11.5V8.8L16 5z" '
        'fill="none" stroke="#e5bc6e" stroke-width="2.2"/>'
        '<path d="M12 16l2.6 2.6L20 13.2" fill="none" stroke="#e5bc6e" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


# ---------- Realtime SSE Endpoint ----------

@app.get("/api/events")
async def sse_events() -> StreamingResponse:
    return StreamingResponse(
        broker.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------- Bootstrap (Full Snapshot) ----------

@app.get("/api/bootstrap")
async def get_bootstrap(
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None),
) -> Dict[str, Any]:
    today = get_today_myt()
    y = year or today.year
    m = month or today.month
    settings = _settings_with_logo()
    zone = settings.get("prayer_zone", "JHR02")

    prayer_today = await asyncio.to_thread(get_today_prayer_summary, zone)
    cal = await asyncio.to_thread(get_hybrid_month_calendar, y, m, zone)
    agenda = await asyncio.to_thread(get_agenda_upcoming, 14)
    staff = await asyncio.to_thread(_get_staff_list)
    announcements = await asyncio.to_thread(_get_announcements, True)
    stations = await asyncio.to_thread(_get_radio_stations)

    port = os.environ.get("PORT", "8000")
    lan_ips = _get_lan_ips()
    admin_url = f"http://{lan_ips[0]}:{port}/admin" if lan_ips else ""

    return {
        "server_time": datetime.now(MYT).isoformat(),
        "admin_url": admin_url,
        "settings": settings,
        "prayer": prayer_today,
        "calendar": cal,
        "agenda": agenda,
        "attendance": staff,
        "announcements": announcements,
        "radio": {
            "state": radio.get_state(),
            "stations": stations,
        },
    }


# ---------- Calendar & Tasks Endpoints ----------

@app.get("/api/calendar")
async def api_get_calendar(
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None),
) -> Dict[str, Any]:
    today = get_today_myt()
    y = year or today.year
    m = month or today.month
    zone = get_setting("prayer_zone", "JHR02")
    cal = await asyncio.to_thread(get_hybrid_month_calendar, y, m, zone)
    agenda = await asyncio.to_thread(get_agenda_upcoming, 14)
    return {"calendar": cal, "agenda": agenda}


@app.post("/api/calendar/sync")
async def api_sync_ical() -> Dict[str, Any]:
    result = await asyncio.to_thread(sync_google_ical_feeds)
    broker.broadcast("calendar_updated", {"synced": result["synced"]})
    return result


@app.get("/api/tasks")
async def api_list_tasks() -> Dict[str, Any]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, title, start_date, end_date, start_time, end_time, category, location, notes FROM tasks ORDER BY start_date ASC, start_time ASC, id DESC"
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.post("/api/tasks")
async def api_create_task(payload: TaskPayload) -> Dict[str, Any]:
    end_date = payload.end_date or payload.start_date
    if end_date < payload.start_date:
        end_date = payload.start_date
    category = payload.category if payload.category in VALID_TASK_CATEGORIES else "tugasan"

    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO tasks (title, start_date, end_date, start_time, end_time, category, location, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.title.strip(),
                payload.start_date,
                end_date,
                payload.start_time.strip(),
                payload.end_time.strip(),
                category,
                payload.location.strip(),
                payload.notes.strip(),
            ),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone()

    broker.broadcast("calendar_updated", {"action": "created", "id": row["id"]})
    return dict(row)


@app.put("/api/tasks/{task_id}")
async def api_update_task(task_id: int, payload: TaskPayload) -> Dict[str, Any]:
    end_date = payload.end_date or payload.start_date
    if end_date < payload.start_date:
        end_date = payload.start_date
    category = payload.category if payload.category in VALID_TASK_CATEGORIES else "tugasan"

    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET title=?, start_date=?, end_date=?, start_time=?, end_time=?, category=?, location=?, notes=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (
                payload.title.strip(),
                payload.start_date,
                end_date,
                payload.start_time.strip(),
                payload.end_time.strip(),
                category,
                payload.location.strip(),
                payload.notes.strip(),
                task_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Tugasan tidak dijumpai.")
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()

    broker.broadcast("calendar_updated", {"action": "updated", "id": task_id})
    return dict(row)


@app.delete("/api/tasks/{task_id}")
async def api_delete_task(task_id: int) -> Dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Tugasan tidak dijumpai.")
    broker.broadcast("calendar_updated", {"action": "deleted", "id": task_id})
    return {"deleted": True, "id": task_id}


# ---------- Staff Attendance Endpoints ----------

@app.get("/api/staff")
async def api_list_staff() -> Dict[str, Any]:
    return await asyncio.to_thread(_get_staff_list)


@app.post("/api/staff")
async def api_create_staff(payload: StaffPayload) -> Dict[str, Any]:
    status = payload.status if payload.status in VALID_STAFF_STATUSES else "hadir"
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO staff (name, role, status, note, leave_start, leave_end, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.role.strip(),
                status,
                payload.note.strip(),
                payload.leave_start.strip(),
                payload.leave_end.strip(),
                payload.sort_order,
            ),
        )
        row = conn.execute("SELECT * FROM staff WHERE id = ?", (cur.lastrowid,)).fetchone()
    broker.broadcast("attendance_updated", {"action": "created", "id": row["id"]})
    return dict(row)


@app.put("/api/staff/{staff_id}")
async def api_update_staff(staff_id: int, payload: StaffPayload) -> Dict[str, Any]:
    status = payload.status if payload.status in VALID_STAFF_STATUSES else "hadir"
    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE staff
            SET name=?, role=?, status=?, note=?, leave_start=?, leave_end=?, sort_order=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (
                payload.name.strip(),
                payload.role.strip(),
                status,
                payload.note.strip(),
                payload.leave_start.strip(),
                payload.leave_end.strip(),
                payload.sort_order,
                staff_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Staf tidak dijumpai.")
        row = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
    broker.broadcast("attendance_updated", {"action": "updated", "id": staff_id})
    return dict(row)


@app.post("/api/staff/{staff_id}/status")
async def api_quick_staff_status(staff_id: int, payload: StaffStatusUpdate) -> Dict[str, Any]:
    if payload.status not in VALID_STAFF_STATUSES:
        raise HTTPException(status_code=400, detail="Status kehadiran tidak sah.")

    with get_db() as conn:
        existing = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Staf tidak dijumpai.")

        note = existing["note"] if payload.note is None else payload.note.strip()
        leave_start = existing["leave_start"] if payload.leave_start is None else payload.leave_start.strip()
        leave_end = existing["leave_end"] if payload.leave_end is None else payload.leave_end.strip()
        if payload.status == "hadir" and payload.leave_start is None and payload.leave_end is None:
            leave_start = ""
            leave_end = ""

        conn.execute(
            """
            UPDATE staff
            SET status=?, note=?, leave_start=?, leave_end=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (payload.status, note, leave_start, leave_end, staff_id),
        )
        row = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()

    broker.broadcast("attendance_updated", {"action": "status", "id": staff_id, "status": payload.status})
    return dict(row)


@app.post("/api/staff/reset")
async def api_reset_attendance() -> Dict[str, Any]:
    changed = await asyncio.to_thread(_perform_daily_attendance_reset, True)
    broker.broadcast("attendance_updated", {"action": "reset", "changed": changed})
    return {"reset": True, "changed": changed}


@app.delete("/api/staff/{staff_id}")
async def api_delete_staff(staff_id: int) -> Dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM staff WHERE id = ?", (staff_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Staf tidak dijumpai.")
    broker.broadcast("attendance_updated", {"action": "deleted", "id": staff_id})
    return {"deleted": True, "id": staff_id}


# ---------- Announcements Endpoints ----------

@app.get("/api/announcements")
async def api_list_announcements(only_active: bool = False) -> Dict[str, Any]:
    return {"items": await asyncio.to_thread(_get_announcements, only_active)}


@app.post("/api/announcements")
async def api_create_announcement(payload: AnnouncementPayload) -> Dict[str, Any]:
    priority = payload.priority if payload.priority in ("biasa", "penting", "segera") else "biasa"
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO announcements (title, body, priority, active, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.title.strip(),
                payload.body.strip(),
                priority,
                1 if payload.active else 0,
                payload.expires_at.strip(),
            ),
        )
        row = conn.execute("SELECT * FROM announcements WHERE id = ?", (cur.lastrowid,)).fetchone()
    broker.broadcast("announcements_updated", {"action": "created", "id": row["id"]})
    return {**dict(row), "active": bool(row["active"])}


@app.put("/api/announcements/{notice_id}")
async def api_update_announcement(notice_id: int, payload: AnnouncementPayload) -> Dict[str, Any]:
    priority = payload.priority if payload.priority in ("biasa", "penting", "segera") else "biasa"
    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE announcements
            SET title=?, body=?, priority=?, active=?, expires_at=?
            WHERE id=?
            """,
            (
                payload.title.strip(),
                payload.body.strip(),
                priority,
                1 if payload.active else 0,
                payload.expires_at.strip(),
                notice_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pengumuman tidak dijumpai.")
        row = conn.execute("SELECT * FROM announcements WHERE id = ?", (notice_id,)).fetchone()
    broker.broadcast("announcements_updated", {"action": "updated", "id": notice_id})
    return {**dict(row), "active": bool(row["active"])}


@app.delete("/api/announcements/{notice_id}")
async def api_delete_announcement(notice_id: int) -> Dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM announcements WHERE id = ?", (notice_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pengumuman tidak dijumpai.")
    broker.broadcast("announcements_updated", {"action": "deleted", "id": notice_id})
    return {"deleted": True, "id": notice_id}


# ---------- Radio Endpoints ----------

@app.get("/api/radio/state")
async def api_radio_state() -> Dict[str, Any]:
    return {
        "state": radio.get_state(),
        "stations": await asyncio.to_thread(_get_radio_stations),
    }


@app.post("/api/radio/play")
async def api_radio_play(payload: RadioPlayPayload) -> Dict[str, Any]:
    try:
        state = await asyncio.to_thread(radio.play_station, payload.station_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    broker.broadcast("radio_updated", state)
    return state


@app.post("/api/radio/stop")
async def api_radio_stop() -> Dict[str, Any]:
    state = await asyncio.to_thread(radio.stop)
    broker.broadcast("radio_updated", state)
    return state


@app.post("/api/radio/volume")
async def api_radio_volume(payload: RadioVolumePayload) -> Dict[str, Any]:
    state = await asyncio.to_thread(radio.set_volume, payload.volume)
    broker.broadcast("radio_updated", state)
    return state


class RadioModePayload(BaseModel):
    mode: str = Field(..., pattern="^(mpv|tv_browser)$")


class AudioOutputPayload(BaseModel):
    sink_id: int
    sink_name: str = ""


@app.post("/api/radio/mute")
async def api_radio_mute(payload: RadioMutePayload) -> Dict[str, Any]:
    state = await asyncio.to_thread(radio.set_mute, payload.muted)
    broker.broadcast("radio_updated", state)
    return state


@app.post("/api/radio/mode")
async def api_radio_mode(payload: RadioModePayload) -> Dict[str, Any]:
    state = await asyncio.to_thread(radio.set_audio_mode, payload.mode)
    broker.broadcast("radio_updated", state)
    return state


@app.post("/api/radio/test-sound")
async def api_radio_test_sound() -> Dict[str, Any]:
    return await asyncio.to_thread(radio.play_test_tone)


@app.get("/api/radio/outputs")
async def api_radio_outputs() -> Dict[str, Any]:
    return {"sinks": await asyncio.to_thread(list_pipewire_sinks)}


@app.post("/api/radio/output")
async def api_radio_set_output(payload: AudioOutputPayload) -> Dict[str, Any]:
    ok, detail = await asyncio.to_thread(set_pipewire_sink, payload.sink_id, payload.sink_name)
    if not ok:
        raise HTTPException(status_code=500, detail=f"Gagal menukar output audio PipeWire: {detail}")
    await asyncio.to_thread(radio.restart_if_playing)
    return {"ok": True, "detail": detail, "sinks": await asyncio.to_thread(list_pipewire_sinks)}


@app.get("/api/radio/debug")
async def api_radio_debug() -> Dict[str, Any]:
    return await asyncio.to_thread(radio.get_debug_info)


@app.post("/api/radio/stations")
async def api_create_station(payload: RadioStationPayload) -> Dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO radio_stations (name, category, frequency, stream_url, sort_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.category.strip() or "Melayu",
                payload.frequency.strip(),
                payload.stream_url.strip(),
                payload.sort_order,
            ),
        )
        row = conn.execute("SELECT * FROM radio_stations WHERE id = ?", (cur.lastrowid,)).fetchone()
    broker.broadcast("radio_updated", radio.get_state())
    return dict(row)


@app.delete("/api/radio/stations/{station_id}")
async def api_delete_station(station_id: int) -> Dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM radio_stations WHERE id = ?", (station_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Stesen radio tidak dijumpai.")
    if radio.get_state().get("station_id") == station_id:
        await asyncio.to_thread(radio.stop)
    broker.broadcast("radio_updated", radio.get_state())
    return {"deleted": True, "id": station_id}


# ---------- Prayer, Zones & Settings Endpoints ----------

@app.get("/api/prayer")
async def api_get_prayer(
    zone: Optional[str] = Query(default=None),
    force: bool = Query(default=False),
) -> Dict[str, Any]:
    z = zone or get_setting("prayer_zone", "JHR02")
    today = get_today_myt()
    if force:
        await asyncio.to_thread(get_monthly_prayer_data, z, today.year, today.month, True)
    return await asyncio.to_thread(get_today_prayer_summary, z)


@app.get("/api/zones")
async def api_list_zones() -> Dict[str, Any]:
    return {"zones": JAKIM_ZONES}


def _find_logo_path() -> Optional[Path]:
    """Return active logo file path (custom uploaded in DATA_DIR takes priority over repo-bundled static/img/office-logo.*)."""
    for directory in (DATA_DIR, BUNDLED_LOGO_DIR):
        for ext in (".png", ".webp", ".jpg", ".jpeg", ".svg"):
            candidate = directory / f"office-logo{ext}"
            if candidate.exists() and candidate.is_file():
                return candidate
    return None


def _settings_with_logo() -> Dict[str, str]:
    settings = get_all_settings()
    logo_path = _find_logo_path()
    if logo_path:
        mtime = int(logo_path.stat().st_mtime)
        settings["logo_url"] = f"/api/logo?v={mtime}"
    else:
        settings["logo_url"] = ""
    return settings


class LogoUploadPayload(BaseModel):
    data_url: str = Field(..., min_length=20)


@app.get("/api/logo", include_in_schema=False)
async def api_get_logo() -> Response:
    logo_path = _find_logo_path()
    if not logo_path:
        raise HTTPException(status_code=404, detail="Logo belum ditetapkan.")
    ext = logo_path.suffix.lower()
    mime = LOGO_EXT_TO_MIME.get(".jpg" if ext == ".jpeg" else ext, "image/png")
    return Response(
        content=logo_path.read_bytes(),
        media_type=mime,
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/api/logo")
async def api_upload_logo(payload: LogoUploadPayload) -> Dict[str, Any]:
    match = re.match(r"^data:(image/(?:png|jpeg|webp|svg\+xml));base64,(.+)$", payload.data_url.strip(), re.DOTALL)
    if not match:
        raise HTTPException(status_code=400, detail="Format logo tidak disokong. Gunakan PNG, JPG, WebP atau SVG.")
    mime, b64_data = match.groups()
    try:
        raw = base64.b64decode(b64_data, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Data gambar logo tidak sah.")
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Saiz fail logo melebihi had 2MB.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for old_ext in (".png", ".webp", ".jpg", ".jpeg", ".svg"):
        old_file = DATA_DIR / f"office-logo{old_ext}"
        if old_file.exists():
            old_file.unlink()

    ext = LOGO_MIME_TO_EXT[mime]
    target = DATA_DIR / f"office-logo{ext}"
    target.write_bytes(raw)

    settings = _settings_with_logo()
    broker.broadcast("settings_updated", {"settings": settings})
    return {"uploaded": True, "logo_url": settings["logo_url"]}


@app.delete("/api/logo")
async def api_delete_logo() -> Dict[str, Any]:
    for old_ext in (".png", ".webp", ".jpg", ".jpeg", ".svg"):
        old_file = DATA_DIR / f"office-logo{old_ext}"
        if old_file.exists():
            old_file.unlink()
    settings = _settings_with_logo()
    broker.broadcast("settings_updated", {"settings": settings})
    return {"deleted": True, "logo_url": settings["logo_url"]}


@app.get("/api/settings")
async def api_get_settings() -> Dict[str, str]:
    return _settings_with_logo()


@app.put("/api/settings")
async def api_update_settings(payload: SettingsPayload) -> Dict[str, Any]:
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    set_settings_bulk(updates)
    updated = _settings_with_logo()
    ical_result = None
    if "google_ical_urls" in updates:
        ical_result = await asyncio.to_thread(sync_google_ical_feeds)
    broker.broadcast("settings_updated", {"settings": updated})
    return {"settings": updated, "ical_sync": ical_result}


@app.get("/api/system/info")
async def api_system_info() -> Dict[str, Any]:
    port = os.environ.get("PORT", "8000")
    ips = _get_lan_ips()
    return {
        "hostname": socket.gethostname(),
        "ips": ips,
        "admin_urls": [f"http://{ip}:{port}/admin" for ip in ips],
        "platform": platform.platform(),
        "cpu_temp_c": _read_pi_temp(),
        "radio_backend": radio.get_state()["backend"],
        "server_time": datetime.now(MYT).isoformat(),
    }


def run_dualstack_server() -> None:
    """Bind both IPv4 (0.0.0.0) and IPv6 (::) so mDNS (.local) works on IPv6-enabled office networks."""
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    sockets_list: List[socket.socket] = []

    sock4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock4.bind(("0.0.0.0", port))
    sock4.listen(128)
    sockets_list.append(sock4)

    try:
        sock6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        sock6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "IPV6_V6ONLY"):
            sock6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock6.bind(("::", port))
        sock6.listen(128)
        sockets_list.append(sock6)
    except OSError:
        pass

    config = uvicorn.Config(app, host="0.0.0.0", port=port)
    uvicorn.Server(config).run(sockets=sockets_list)


if __name__ == "__main__":
    run_dualstack_server()
