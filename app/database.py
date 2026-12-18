"""SQLite database setup, schema management, and initial seed data for AKPS BSI Office Dashboard."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

MYT = timezone(timedelta(hours=8))

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DASHBOARD_DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "dashboard.db"

DEFAULT_SETTINGS: Dict[str, str] = {
    "office_name": "UNIT KOMUNIKASI DAN KORPORAT",
    "office_subtitle": "AKPS BSI · Bangunan Sultan Iskandar, Johor Bahru",
    "prayer_zone": "JHR02",
    "clock_24h": "false",
    "google_ical_urls": "",
    "auto_reset_attendance": "true",
    "auto_mute_azan": "false",
    "azan_mute_minutes": "5",
    "notice_rotate_seconds": "10",
    "radio_volume": "65",
    "radio_audio_mode": "mpv",
    "radio_active_station_id": "",
    "last_attendance_reset": "",
    "last_ical_sync": "",
}

# 30 top Malaysian radio stations (canonical permanent stream URLs)
DEFAULT_RADIO_STATIONS: List[Dict[str, Any]] = [
    {"name": "Era FM", "category": "Melayu", "frequency": "104.5 FM (JB)", "stream_url": "https://stream.rcs.revma.com/crec9cmbv4uvv", "sort_order": 1},
    {"name": "Sinar FM", "category": "Melayu", "frequency": "87.8 FM (JB)", "stream_url": "https://stream.rcs.revma.com/azatk0tbv4uvv", "sort_order": 2},
    {"name": "Hot FM", "category": "Melayu", "frequency": "90.1 FM (JB)", "stream_url": "https://stream.rcs.revma.com/drakdf8mtd3vv", "sort_order": 3},
    {"name": "Suria FM", "category": "Melayu", "frequency": "101.4 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/SURIA_FMAAC", "sort_order": 4},
    {"name": "Best FM", "category": "Melayu", "frequency": "104.1 FM (JB)", "stream_url": "https://stream.rcs.revma.com/h34x4kgg9hhvv", "sort_order": 5},
    {"name": "Johor FM (RTM)", "category": "RTM / Negeri", "frequency": "101.9 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/JOHOR_FMAAC", "sort_order": 6},
    {"name": "Zayan FM", "category": "Islamik", "frequency": "92.8 FM (JB)", "stream_url": "https://stream.rcs.revma.com/7ww2a4tbv4uvv", "sort_order": 7},
    {"name": "IKIM FM", "category": "Islamik", "frequency": "106.2 FM (JB)", "stream_url": "https://ais-sa8.cdnstream1.com/5035/playlist.m3u8", "sort_order": 8},
    {"name": "Radio An-Nur (MAINJ)", "category": "Islamik", "frequency": "Johor Online", "stream_url": "https://listen.radioannurmainj.my/proxy/radioannur/stream", "sort_order": 9},
    {"name": "Gegar FM", "category": "Melayu", "frequency": "Pantai Timur", "stream_url": "https://stream.rcs.revma.com/cn0zcqsbv4uvv", "sort_order": 10},
    {"name": "Kool 101", "category": "Melayu", "frequency": "101.3 FM", "stream_url": "https://stream.rcs.revma.com/3930238mtd3vv", "sort_order": 11},
    {"name": "Molek FM", "category": "Melayu", "frequency": "Pantai Timur", "stream_url": "https://stream.rcs.revma.com/z56xa78mtd3vv", "sort_order": 12},
    {"name": "Nasional FM (RTM)", "category": "RTM / Negeri", "frequency": "105.7 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/NASIONAL_FMAAC", "sort_order": 13},
    {"name": "Radio Klasik (RTM)", "category": "RTM / Negeri", "frequency": "106.7 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/RADIO_KLASIKAAC", "sort_order": 14},
    {"name": "KL FM (RTM)", "category": "RTM / Negeri", "frequency": "97.2 FM", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/KL_FMAAC", "sort_order": 15},
    {"name": "Bernama Radio", "category": "Berita", "frequency": "107.5 FM (JB)", "stream_url": "https://live.mana2.my/BernamaRadio/index.m3u8", "sort_order": 16},
    {"name": "BFM 89.9", "category": "Berita", "frequency": "89.9 FM", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/BFMAAC", "sort_order": 17},
    {"name": "Hitz FM", "category": "English", "frequency": "97.6 FM (JB)", "stream_url": "https://stream.rcs.revma.com/488kt4sbv4uvv", "sort_order": 18},
    {"name": "Fly FM", "category": "English", "frequency": "102.5 FM (JB)", "stream_url": "https://stream.rcs.revma.com/q17aka9mtd3vv", "sort_order": 19},
    {"name": "Mix FM", "category": "English", "frequency": "99.1 FM (JB)", "stream_url": "https://stream.rcs.revma.com/v5pq3htbv4uvv", "sort_order": 20},
    {"name": "Lite FM", "category": "English", "frequency": "94.6 FM (JB)", "stream_url": "https://stream.rcs.revma.com/bn4ex8sbv4uvv", "sort_order": 21},
    {"name": "Traxx FM (RTM)", "category": "English", "frequency": "102.9 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/TRAXX_FMAAC", "sort_order": 22},
    {"name": "MY FM", "category": "Mandarin & Tamil", "frequency": "95.4 FM (JB)", "stream_url": "https://stream.rcs.revma.com/hc3unrtbv4uvv", "sort_order": 23},
    {"name": "Melody FM", "category": "Mandarin & Tamil", "frequency": "103.3 FM (JB)", "stream_url": "https://stream.rcs.revma.com/2u1n6dtbv4uvv", "sort_order": 24},
    {"name": "988 FM", "category": "Mandarin & Tamil", "frequency": "99.9 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/988_FMAAC", "sort_order": 25},
    {"name": "Eight FM", "category": "Mandarin & Tamil", "frequency": "105.3 FM (JB)", "stream_url": "https://stream.rcs.revma.com/qp0xrd9mtd3vv", "sort_order": 26},
    {"name": "Ai FM (RTM)", "category": "Mandarin & Tamil", "frequency": "104.9 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/AI_FMAAC", "sort_order": 27},
    {"name": "Raaga FM", "category": "Mandarin & Tamil", "frequency": "103.7 FM (JB)", "stream_url": "https://stream.rcs.revma.com/1ut6qwtbv4uvv", "sort_order": 28},
    {"name": "Minnal FM (RTM)", "category": "Mandarin & Tamil", "frequency": "101.1 FM (JB)", "stream_url": "https://playerservices.streamtheworld.com/api/livestream-redirect/MINNAL_FMAAC", "sort_order": 29},
    {"name": "Manis FM", "category": "Melayu", "frequency": "Pantai Timur", "stream_url": "https://stream.rcs.revma.com/nzgauqq1v7zuv", "sort_order": 30},
]


def get_today_myt() -> date:
    return datetime.now(MYT).date()


@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if needed and populate clean initial data on first launch."""
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                start_time TEXT DEFAULT '',
                end_time TEXT DEFAULT '',
                category TEXT DEFAULT 'tugasan',
                location TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS external_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uid TEXT NOT NULL,
                feed_url TEXT NOT NULL,
                title TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                start_time TEXT DEFAULT '',
                end_time TEXT DEFAULT '',
                location TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                synced_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_ext_dates ON external_events(start_date, end_date);
            CREATE INDEX IF NOT EXISTS idx_task_dates ON tasks(start_date, end_date);

            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                role TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'hadir',
                note TEXT DEFAULT '',
                leave_start TEXT DEFAULT '',
                leave_end TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'biasa',
                active INTEGER NOT NULL DEFAULT 1,
                expires_at TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS radio_stations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Melayu',
                frequency TEXT DEFAULT '',
                stream_url TEXT NOT NULL,
                sort_order INTEGER DEFAULT 100
            );

            CREATE TABLE IF NOT EXISTS prayer_cache (
                zone TEXT NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                source TEXT NOT NULL,
                fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (zone, year, month)
            );
            """
        )

        # Ensure default settings exist
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )

        # Seed Malaysian radio stations if table is empty
        station_count = conn.execute("SELECT COUNT(*) FROM radio_stations").fetchone()[0]
        if station_count == 0:
            conn.executemany(
                """
                INSERT INTO radio_stations (name, category, frequency, stream_url, sort_order)
                VALUES (:name, :category, :frequency, :stream_url, :sort_order)
                """,
                DEFAULT_RADIO_STATIONS,
            )

        today = get_today_myt()
        iso = lambda d: d.isoformat()

        default_staff_20 = [
            ("En. Ahmad Faizal", "Ketua Unit Korporat", "hadir", "", "", "", 1),
            ("Pn. Nurul Ain", "Pegawai Komunikasi", "hadir", "Meja Media", "", "", 2),
            ("En. Muhammad Haziq", "Penolong Pegawai Media", "luar", "Liputan Laluan Bas BSI", iso(today), iso(today), 3),
            ("Cik Siti Aisyah", "Pereka Grafik & Digital", "hadir", "", "", "", 4),
            ("En. Khairul Anuar", "Jurufoto & Videografi", "kursus", "Bengkel Media Rasmi", iso(today), iso(today + timedelta(days=1)), 5),
            ("Pn. Farah Nadia", "Pembantu Tadbir", "cuti", "Cuti Rehat", iso(today), iso(today + timedelta(days=2)), 6),
            ("En. Syafiq Hakim", "Pegawai Perhubungan Awam", "mc", "Klinik Kesihatan", iso(today), iso(today), 7),
            ("Cik Nur Izzati", "Penyelaras Sosial Media", "hadir", "", "", "", 8),
            ("En. Mohd Azlan", "Pegawai Protokol", "ctr", "Cuti Tanpa Rekod", iso(today), iso(today), 9),
            ("Pn. Siti Hajar", "Pegawai Penerbitan", "hadir", "", "", "", 10),
            ("En. Amirul Mukminin", "Juruteknik Audio Visual", "hadir", "", "", "", 11),
            ("Cik Nurul Syuhada", "Pegawai Pengurusan Acara", "hadir", "", "", "", 12),
            ("En. Zulkifli Razak", "Penolong Pegawai Korporat", "hadir", "", "", "", 13),
            ("Pn. Rozita Othman", "Pembantu Tadbir Kanan", "hadir", "", "", "", 14),
            ("En. Hafizuddin Salleh", "Jurufoto Rasmi", "hadir", "", "", "", 15),
            ("Cik Aina Sofea", "Penyelaras Kandungan", "hadir", "", "", "", 16),
            ("En. Firdaus Ismail", "Pegawai Aduan Awam", "hadir", "", "", "", 17),
            ("Pn. Norazlina Hassan", "Pegawai Khidmat Pelanggan", "hadir", "", "", "", 18),
            ("En. Danial Hakim", "Pembantu Media Digital", "hadir", "", "", "", 19),
            ("Cik Batrisyia Iman", "Pembantu Komunikasi", "hadir", "", "", "", 20),
        ]

        # Seed initial starter content ONLY on very first run (tracked by setting)
        seeded = conn.execute(
            "SELECT value FROM settings WHERE key = '_initial_seeded'"
        ).fetchone()
        if not seeded:
            conn.executemany(
                """
                INSERT INTO staff (name, role, status, note, leave_start, leave_end, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                default_staff_20,
            )

            sample_tasks = [
                ("Taklimat Pagi Unit Korporat", iso(today), iso(today), "08:30", "09:15", "mesyuarat", "Bilik Mesyuarat UKK", "Semakan jadual liputan mingguan"),
                ("Liputan Operasi Laluan BSI", iso(today), iso(today), "10:30", "12:30", "program", "Kompleks BSI", "Rakaman video & foto rasmi"),
                ("Siaran Media Bulanan AKPS", iso(today), iso(today), "15:00", "16:30", "tugasan", "Pejabat UKK", "Semakan akhir draf kenyataan media"),
                ("Mesyuarat Penyelarasan Korporat", iso(today + timedelta(days=1)), iso(today + timedelta(days=1)), "09:30", "11:30", "mesyuarat", "Bilik Gerakan BSI", "Kehadiran wajib pegawai unit"),
                ("Audit Aset & Peralatan Media", iso(today + timedelta(days=2)), iso(today + timedelta(days=2)), "14:00", "16:00", "tugasan", "Stor Media", "Semakan kamera dan mikrofon"),
                ("Lawatan Rasmi Delegasi", iso(today + timedelta(days=5)), iso(today + timedelta(days=5)), "09:00", "13:00", "penting", "Lobi Utama BSI", "Protokol dan liputan penuh"),
                ("Laporan Prestasi Media Sosial", iso(today + timedelta(days=8)), iso(today + timedelta(days=8)), "16:00", "17:00", "tugasan", "Pejabat UKK", "Hantar ringkasan bulanan"),
            ]
            conn.executemany(
                """
                INSERT INTO tasks (title, start_date, end_date, start_time, end_time, category, location, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_tasks,
            )

            sample_announcements = [
                (
                    "Mesyuarat Penyelarasan Unit Minggu Ini",
                    "Semua pegawai dan anggota Unit Komunikasi dan Korporat dimohon mengemaskini status laporan aktiviti sebelum jam 4:00 petang hari ini.",
                    "penting",
                    1,
                    "",
                ),
                (
                    "Kemaskini Kehadiran & Pergerakan",
                    "Sila maklumkan pergerakan tugas luar, cuti rehat, cuti tanpa rekod (CTR) atau MC kepada pentadbir unit untuk paparan papan maklumat harian AKPS BSI.",
                    "biasa",
                    1,
                    "",
                ),
            ]
            conn.executemany(
                """
                INSERT INTO announcements (title, body, priority, active, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                sample_announcements,
            )

            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('_initial_seeded', '1')"
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('_staff_expanded_20', '1')"
            )
        else:
            # One-time safe top-up for existing installations upgrading from 8 -> 20 staff
            expanded = conn.execute(
                "SELECT value FROM settings WHERE key = '_staff_expanded_20'"
            ).fetchone()
            if not expanded:
                existing_count = conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]
                if existing_count < 20:
                    existing_names = {
                        r["name"] for r in conn.execute("SELECT name FROM staff").fetchall()
                    }
                    to_add = [s for s in default_staff_20 if s[0] not in existing_names]
                    needed = 20 - existing_count
                    batch = to_add[:needed]
                    # If custom names overlapped, fill any remainder cleanly
                    idx = existing_count + len(batch) + 1
                    while len(batch) < needed:
                        batch.append((f"Pegawai UKK {idx}", "Unit Komunikasi dan Korporat", "hadir", "", "", "", idx))
                        idx += 1
                    conn.executemany(
                        """
                        INSERT INTO staff (name, role, status, note, leave_start, leave_end, sort_order)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        batch,
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('_staff_expanded_20', '1')"
                )

        # Migrate legacy BDR/WFH status to Kebenaran Keluar Pejabat (KKP)
        conn.execute("UPDATE staff SET status = 'kkp' WHERE status = 'wfh'")


def get_all_settings() -> Dict[str, str]:
    with get_db() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    result = dict(DEFAULT_SETTINGS)
    for r in rows:
        if not r["key"].startswith("_"):
            result[r["key"]] = r["value"]
    return result


def get_setting(key: str, default: str = "") -> str:
    with get_db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else DEFAULT_SETTINGS.get(key, default)


def set_setting(key: str, value: str) -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(value)),
        )


def set_settings_bulk(updates: Dict[str, Any]) -> Dict[str, str]:
    with get_db() as conn:
        for k, v in updates.items():
            if k.startswith("_"):
                continue
            val = "true" if v is True else ("false" if v is False else str(v))
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (k, val),
            )
    return get_all_settings()
