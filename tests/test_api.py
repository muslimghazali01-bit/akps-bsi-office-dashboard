"""Automated end-to-end tests for AKPS BSI Office Dashboard."""

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

# Isolate test database before importing app
_TMP_DIR = tempfile.mkdtemp(prefix="akps_dashboard_test_")
os.environ["DASHBOARD_DATA_DIR"] = _TMP_DIR

import uvicorn  # noqa: E402
from app.calendar_service import parse_ics_content  # noqa: E402
from app.database import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.prayer_service import calculate_offline_day_prayer, gregorian_to_hijri_fallback  # noqa: E402
from app.radio_service import _parse_wpctl_status  # noqa: E402
from datetime import date  # noqa: E402


class TestAKPSDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        init_db()
        cls.port = 18943
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        config = uvicorn.Config(app, host="127.0.0.1", port=cls.port, log_level="error")
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()

        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{cls.base_url}/api/settings", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.should_exit = True
        cls.thread.join(timeout=3)

    def _req(self, path: str, method: str = "GET", data=None):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "application/json" in ctype else raw)

    def test_pages_render(self) -> None:
        status_tv, html_tv = self._req("/")
        self.assertEqual(status_tv, 200)
        self.assertIn("UNIT KOMUNIKASI DAN KORPORAT", html_tv)

        status_admin, html_admin = self._req("/admin")
        self.assertEqual(status_admin, 200)
        self.assertIn("Panel Admin UKK", html_admin)

    def test_bootstrap_and_defaults(self) -> None:
        status, data = self._req("/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(data["settings"]["office_name"], "UNIT KOMUNIKASI DAN KORPORAT")
        self.assertEqual(data["settings"]["prayer_zone"], "JHR02")
        self.assertGreaterEqual(len(data["radio"]["stations"]), 25)
        self.assertEqual(data["attendance"]["total"], 20)
        self.assertIn("ctr", data["attendance"]["counts"])
        self.assertIn("kkp", data["attendance"]["counts"])
        self.assertIn("time_off", data["attendance"]["counts"])
        self.assertNotIn("wfh", data["attendance"]["counts"])
        self.assertEqual(len(data["prayer"]["times"]), 6)
        self.assertTrue(data["prayer"]["hijri_full"].endswith("H"))
        self.assertGreaterEqual(len(data["calendar"]["cells"]), 35)
        self.assertEqual(len(data["agenda"]["days"]), 3)
        self.assertTrue(data["agenda"]["days"][0]["is_today"])
        # Ensure every calendar cell carries Hijri date fields
        for cell in data["calendar"]["cells"]:
            self.assertIn("hijri_day", cell)
            self.assertIn("hijri_month", cell)

    def test_tasks_crud(self) -> None:
        status, created = self._req(
            "/api/tasks",
            "POST",
            {
                "title": "Ujian Mesyuarat AKPS",
                "start_date": "2026-12-20",
                "end_date": "2026-12-21",
                "start_time": "10:00",
                "end_time": "11:30",
                "category": "mesyuarat",
                "location": "Bilik Gerakan BSI",
                "notes": "Ujian automatik",
            },
        )
        self.assertEqual(status, 200)
        tid = created["id"]

        status, updated = self._req(
            f"/api/tasks/{tid}",
            "PUT",
            {
                "title": "Ujian Mesyuarat Dikemaskini",
                "start_date": "2026-12-20",
                "end_date": "2026-12-20",
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "penting",
                "location": "BSI",
                "notes": "",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["title"], "Ujian Mesyuarat Dikemaskini")

        status, deleted = self._req(f"/api/tasks/{tid}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_staff_attendance_flow(self) -> None:
        status, st = self._req(
            "/api/staff",
            "POST",
            {"name": "En. Test Pegawai", "role": "Pegawai Ujian", "status": "hadir"},
        )
        self.assertEqual(status, 200)
        sid = st["id"]

        status, changed = self._req(
            f"/api/staff/{sid}/status",
            "POST",
            {"status": "ctr", "note": "Cuti Tanpa Rekod (Urusan Keluarga)", "leave_start": "2026-12-16", "leave_end": "2026-12-17"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(changed["status"], "ctr")
        self.assertEqual(changed["note"], "Cuti Tanpa Rekod (Urusan Keluarga)")

        status, changed_kkp = self._req(
            f"/api/staff/{sid}/status",
            "POST",
            {"status": "kkp", "note": "Urusan Bank (10:00 - 11:30)", "leave_start": "", "leave_end": ""},
        )
        self.assertEqual(status, 200)
        self.assertEqual(changed_kkp["status"], "kkp")
        self.assertEqual(changed_kkp["note"], "Urusan Bank (10:00 - 11:30)")

        status, changed_to = self._req(
            f"/api/staff/{sid}/status",
            "POST",
            {"status": "time_off", "note": "Time Off 2 Jam", "leave_start": "", "leave_end": ""},
        )
        self.assertEqual(status, 200)
        self.assertEqual(changed_to["status"], "time_off")
        self.assertEqual(changed_to["note"], "Time Off 2 Jam")

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req(f"/api/staff/{sid}/status", "POST", {"status": "wfh"})
        self.assertEqual(ctx.exception.code, 400)

        status, deleted = self._req(f"/api/staff/{sid}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_announcements_crud(self) -> None:
        status, notice = self._req(
            "/api/announcements",
            "POST",
            {
                "title": "Makluman Ujian",
                "body": "Ini ialah pengumuman ujian rasmi.",
                "priority": "segera",
                "active": True,
                "expires_at": "",
            },
        )
        self.assertEqual(status, 200)
        nid = notice["id"]

        status, deleted = self._req(f"/api/announcements/{nid}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_radio_controls(self) -> None:
        status, rad = self._req("/api/radio/state")
        self.assertEqual(status, 200)
        first_station_id = rad["stations"][0]["id"]

        status, play_state = self._req("/api/radio/play", "POST", {"station_id": first_station_id})
        self.assertEqual(status, 200)
        self.assertTrue(play_state["is_playing"])
        self.assertEqual(play_state["station_id"], first_station_id)

        status, vol_state = self._req("/api/radio/volume", "POST", {"volume": 80})
        self.assertEqual(status, 200)
        self.assertEqual(vol_state["volume"], 80)

        status, mute_state = self._req("/api/radio/mute", "POST", {"muted": True})
        self.assertEqual(status, 200)
        self.assertTrue(mute_state["muted"])

        status, stop_state = self._req("/api/radio/stop", "POST")
        self.assertEqual(status, 200)
        self.assertFalse(stop_state["is_playing"])

        # Audio engine mode switching (mpv <-> tv_browser)
        status, mode_browser = self._req("/api/radio/mode", "POST", {"mode": "tv_browser"})
        self.assertEqual(status, 200)
        self.assertEqual(mode_browser["audio_mode"], "tv_browser")

        status, mode_mpv = self._req("/api/radio/mode", "POST", {"mode": "mpv"})
        self.assertEqual(status, 200)
        self.assertEqual(mode_mpv["audio_mode"], "mpv")

        # Outputs, debug, and test sound endpoints
        status, outputs = self._req("/api/radio/outputs")
        self.assertEqual(status, 200)
        self.assertIsInstance(outputs["sinks"], list)

        status, debug = self._req("/api/radio/debug")
        self.assertEqual(status, 200)
        self.assertIn("state", debug)
        self.assertIn("sinks", debug)
        self.assertIn("env", debug)
        self.assertIn("mpv_log_tail", debug)

        status, tone = self._req("/api/radio/test-sound", "POST")
        self.assertEqual(status, 200)
        self.assertIn("ok", tone)
        self.assertIn("player", tone)
        self.assertIn("detail", tone)

        # Verify wpctl status parsing against actual Raspberry Pi 3 PipeWire output
        sample_wpctl = (
            "Audio\n"
            " ├─ Devices:\n"
            " │      48. Built-in Audio                      [alsa]\n"
            " ├─ Sinks:\n"
            " │      45. Built-in Audio Digital Stereo (HDMI) [vol: 0.40]\n"
            " │  *   53. Built-in Audio Stereo               [vol: 0.40]\n"
            " ├─ Sources:\n"
            "Video\n"
            " ├─ Sinks:\n"
        )
        parsed_sinks = _parse_wpctl_status(sample_wpctl)
        self.assertEqual(len(parsed_sinks), 2)
        self.assertEqual(parsed_sinks[0]["id"], 45)
        self.assertIn("HDMI", parsed_sinks[0]["name"])
        self.assertFalse(parsed_sinks[0]["is_default"])
        self.assertEqual(parsed_sinks[0]["volume_pct"], 40)
        self.assertEqual(parsed_sinks[1]["id"], 53)
        self.assertEqual(parsed_sinks[1]["name"], "Built-in Audio Stereo")
        self.assertTrue(parsed_sinks[1]["is_default"])

    def test_ical_parser_and_offline_prayer(self) -> None:
        sample_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:evt-1@google.com\r\n"
            "DTSTART;VALUE=DATE:20261225\r\n"
            "DTEND;VALUE=DATE:20261226\r\n"
            "SUMMARY:Cuti Hari Krismas\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:evt-2@google.com\r\n"
            "DTSTART:20261218T020000Z\r\n"
            "DTEND:20261218T033000Z\r\n"
            "SUMMARY:Mesyuarat Google\\, BSI\r\n"
            "LOCATION:Bilik Mesyuarat Utama\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        events = parse_ics_content(sample_ics, "https://example.com/test.ics")
        self.assertEqual(len(events), 2)
        # All-day DTEND exclusive adjustment: 2026-12-25..2026-12-25
        self.assertEqual(events[0]["start_date"], "2026-12-25")
        self.assertEqual(events[0]["end_date"], "2026-12-25")
        # UTC 02:00Z -> MYT 10:00
        self.assertEqual(events[1]["start_time"], "10:00")
        self.assertEqual(events[1]["title"], "Mesyuarat Google, BSI")

        # Offline prayer calculation sanity for Johor Bahru
        p = calculate_offline_day_prayer(date(2026, 12, 16), 1.4655, 103.7578)
        self.assertTrue(p["fajr"].startswith("05:"))
        self.assertTrue(p["dhuhr"].startswith("12:") or p["dhuhr"].startswith("13:"))
        self.assertTrue(p["maghrib"].startswith("18:") or p["maghrib"].startswith("19:"))
        hy, hm, hd = gregorian_to_hijri_fallback(date(2026, 12, 16))
        self.assertEqual(hy, 1448)

    def test_logo_upload_and_delete(self) -> None:
        # 1x1 transparent PNG
        tiny_png_b64 = (
            "data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
        )
        status, up = self._req("/api/logo", "POST", {"data_url": tiny_png_b64})
        self.assertEqual(status, 200)
        self.assertTrue(up["uploaded"])
        self.assertTrue(up["logo_url"].startswith("/api/logo?v="))

        # Retrieve uploaded logo
        with urllib.request.urlopen(f"{self.base_url}/api/logo", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Type"), "image/png")

        status, deleted = self._req("/api/logo", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_wfh_migration_and_radio_reliability(self) -> None:
        import asyncio
        import socket
        from unittest.mock import patch
        from app import radio_service
        from app.database import get_db, get_setting, set_setting
        from app.sse import SSEBroker

        # 1. Verify legacy 'wfh' rows migrate cleanly to 'kkp' on init_db()
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO staff (name, role, status) VALUES (?, ?, ?)",
                ("En. Legacy WFH", "Pegawai Ujian", "wfh"),
            )
            legacy_id = cur.lastrowid
        init_db()
        with get_db() as conn:
            row = conn.execute("SELECT status FROM staff WHERE id = ?", (legacy_id,)).fetchone()
            self.assertEqual(row["status"], "kkp")
            conn.execute("DELETE FROM staff WHERE id = ?", (legacy_id,))

        # 2. Verify radio_active_station_id persistence & restore_playback_if_needed()
        status, rad = self._req("/api/radio/state")
        self.assertEqual(status, 200)
        first_id = rad["stations"][0]["id"]
        self._req("/api/radio/play", "POST", {"station_id": first_id})
        self.assertEqual(get_setting("radio_active_station_id"), str(first_id))

        fresh_ctrl = radio_service.RadioController()
        fresh_ctrl._mpv_bin = None  # Avoid launching real mpv in test sandbox
        self.assertTrue(fresh_ctrl.restore_playback_if_needed())
        self.assertTrue(fresh_ctrl.get_state()["is_playing"])
        self.assertEqual(fresh_ctrl.get_state()["station_id"], first_id)

        self._req("/api/radio/stop", "POST")
        self.assertEqual(get_setting("radio_active_station_id"), "")

        # 3. Verify _send_ipc skips async event lines and returns matching request_id response
        sock_path = os.path.join(_TMP_DIR, "mock_mpv.sock")
        if os.path.exists(sock_path):
            os.unlink(sock_path)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        srv.listen(1)

        def _mock_mpv_server() -> None:
            conn_sock, _ = srv.accept()
            with conn_sock:
                req = json.loads(conn_sock.recv(4096).decode("utf-8").strip())
                rid = req["request_id"]
                conn_sock.sendall(
                    (
                        json.dumps({"event": "start-file"})
                        + "\n"
                        + json.dumps({"request_id": rid, "data": True, "error": "success"})
                        + "\n"
                    ).encode("utf-8")
                )

        t = threading.Thread(target=_mock_mpv_server, daemon=True)
        t.start()
        try:
            with patch.object(radio_service, "MPV_SOCKET_PATH", sock_path):
                res = fresh_ctrl._send_ipc(["get_property", "idle-active"])
            self.assertIsNotNone(res)
            self.assertTrue(res["data"])
            self.assertEqual(res["error"], "success")
        finally:
            t.join(timeout=2)
            srv.close()
            if os.path.exists(sock_path):
                os.unlink(sock_path)

        # 4. Verify watchdog restarts when process died
        wd_ctrl = radio_service.RadioController()
        wd_ctrl._mpv_bin = "/usr/bin/mpv"
        wd_ctrl._is_playing = True
        wd_ctrl._audio_mode = "mpv"
        wd_ctrl._stream_url = "https://example.com/live.mp3"
        wd_ctrl._proc = None
        with patch.object(wd_ctrl, "_play_current_mpv_locked") as mock_play:
            self.assertTrue(wd_ctrl.ensure_playback_healthy())
            mock_play.assert_called_once()

        # 5. Verify SSEBroker.broadcast is thread-safe from background threads
        local_broker = SSEBroker()

        async def _check_sse_threadsafe() -> str:
            gen = local_broker.subscribe()
            handshake = await gen.__anext__()
            self.assertIn("event: connected", handshake)

            def _bg_emit() -> None:
                local_broker.broadcast("radio_updated", {"is_playing": True})

            bg = threading.Thread(target=_bg_emit, daemon=True)
            bg.start()
            bg.join(timeout=2)
            msg = await asyncio.wait_for(gen.__anext__(), timeout=2.0)
            await gen.aclose()
            return msg

        delivered = asyncio.run(_check_sse_threadsafe())
        self.assertIn("event: radio_updated", delivered)
        self.assertIn('"is_playing": true', delivered)


if __name__ == "__main__":
    unittest.main()
