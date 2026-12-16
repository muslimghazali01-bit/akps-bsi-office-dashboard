"""Headless mpv audio controller for Raspberry Pi 3 HDMI / 3.5mm radio streaming."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from typing import Any, Dict, Optional

from app.database import get_db, get_setting, set_setting

MPV_SOCKET_PATH = os.environ.get("DASHBOARD_MPV_SOCKET", "/tmp/akps_dashboard_mpv.sock")
AUDIO_DEVICE = os.environ.get("RADIO_AUDIO_DEVICE", "")  # Optional e.g. alsa/hdmi:CARD=vc4hdmi,DEV=0


class RadioController:
    """Manages internet radio playback via headless mpv IPC (ultra-low CPU/RAM on Raspberry Pi 3)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[Any]] = None
        self._mpv_bin: Optional[str] = shutil.which("mpv")
        self._is_playing: bool = False
        self._station_id: Optional[int] = None
        self._station_name: str = ""
        self._station_category: str = ""
        self._station_frequency: str = ""
        self._stream_url: str = ""
        self._volume: int = 65
        self._muted: bool = False
        self._azan_muted: bool = False
        self._error: str = ""
        self._azan_timer: Optional[threading.Timer] = None

    def load_initial_volume(self) -> None:
        try:
            v = int(get_setting("radio_volume", "65"))
            self._volume = max(0, min(100, v))
        except Exception:
            self._volume = 65

    def _ensure_mpv_running(self) -> bool:
        if not self._mpv_bin:
            return False

        if self._proc is not None and self._proc.poll() is None and os.path.exists(MPV_SOCKET_PATH):
            return True

        # Clean up stale socket
        if os.path.exists(MPV_SOCKET_PATH):
            try:
                os.unlink(MPV_SOCKET_PATH)
            except OSError:
                pass

        cmd = [
            self._mpv_bin,
            "--no-video",
            "--no-terminal",
            "--idle=yes",
            "--audio-display=no",
            "--ytdl=no",
            "--cache=yes",
            "--demuxer-max-bytes=2MiB",
            "--network-timeout=15",
            "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            f"--volume={self._volume}",
            f"--input-ipc-server={MPV_SOCKET_PATH}",
        ]
        if AUDIO_DEVICE:
            cmd.append(f"--audio-device={AUDIO_DEVICE}")

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            # Wait briefly for IPC socket
            for _ in range(25):
                if os.path.exists(MPV_SOCKET_PATH):
                    return True
                time.sleep(0.1)
            return os.path.exists(MPV_SOCKET_PATH)
        except Exception as exc:
            self._error = f"Gagal melancarkan mpv: {exc}"
            return False

    def _send_ipc(self, command: list[Any]) -> Optional[Dict[str, Any]]:
        if not os.path.exists(MPV_SOCKET_PATH):
            return None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(2.0)
                sock.connect(MPV_SOCKET_PATH)
                payload = (json.dumps({"command": command}) + "\n").encode("utf-8")
                sock.sendall(payload)
                data = sock.recv(4096).decode("utf-8", errors="ignore").splitlines()
                if data:
                    return json.loads(data[0])
        except Exception:
            return None
        return None

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "is_playing": self._is_playing,
                "station_id": self._station_id,
                "station_name": self._station_name,
                "station_category": self._station_category,
                "station_frequency": self._station_frequency,
                "stream_url": self._stream_url,
                "volume": self._volume,
                "muted": self._muted,
                "azan_muted": self._azan_muted,
                "backend": "mpv" if self._mpv_bin else "web_preview",
                "error": self._error,
            }

    def play_station(self, station_id: int) -> Dict[str, Any]:
        with get_db() as conn:
            row = conn.execute(
                "SELECT id, name, category, frequency, stream_url FROM radio_stations WHERE id = ?",
                (station_id,),
            ).fetchone()
        if not row:
            raise ValueError("Stesen radio tidak dijumpai.")

        with self._lock:
            self._station_id = int(row["id"])
            self._station_name = str(row["name"])
            self._station_category = str(row["category"])
            self._station_frequency = str(row["frequency"] or "")
            self._stream_url = str(row["stream_url"])
            self._is_playing = True
            self._error = ""

            if self._mpv_bin:
                if self._ensure_mpv_running():
                    self._send_ipc(["loadfile", self._stream_url, "replace"])
                    self._send_ipc(["set_property", "volume", self._volume])
                    self._send_ipc(["set_property", "mute", self._muted or self._azan_muted])
                else:
                    self._error = "Enjin audio mpv tidak dapat dimulakan."

        return self.get_state()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._is_playing = False
            self._error = ""
            if self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                self._send_ipc(["stop"])
        return self.get_state()

    def set_volume(self, volume: int) -> Dict[str, Any]:
        vol = max(0, min(100, int(volume)))
        with self._lock:
            self._volume = vol
            if self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                self._send_ipc(["set_property", "volume", vol])
        set_setting("radio_volume", str(vol))
        return self.get_state()

    def set_mute(self, muted: bool) -> Dict[str, Any]:
        with self._lock:
            self._muted = bool(muted)
            if self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                self._send_ipc(["set_property", "mute", self._muted or self._azan_muted])
        return self.get_state()

    def trigger_azan_mute(self, minutes: int = 5, on_restore=None) -> None:
        """Temporarily mute TV radio audio when prayer time enters, then restore automatically."""
        with self._lock:
            if not self._is_playing:
                return
            self._azan_muted = True
            if self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                self._send_ipc(["set_property", "mute", True])
            if self._azan_timer:
                self._azan_timer.cancel()

            def _restore() -> None:
                with self._lock:
                    self._azan_muted = False
                    if self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                        self._send_ipc(["set_property", "mute", self._muted])
                if on_restore:
                    on_restore()

            self._azan_timer = threading.Timer(max(1, minutes) * 60.0, _restore)
            self._azan_timer.daemon = True
            self._azan_timer.start()

    def shutdown(self) -> None:
        with self._lock:
            if self._azan_timer:
                self._azan_timer.cancel()
            if self._proc and self._proc.poll() is None:
                try:
                    self._send_ipc(["quit"])
                    self._proc.wait(timeout=2)
                except Exception:
                    self._proc.kill()
            if os.path.exists(MPV_SOCKET_PATH):
                try:
                    os.unlink(MPV_SOCKET_PATH)
                except OSError:
                    pass


radio = RadioController()
