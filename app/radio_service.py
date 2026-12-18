"""Headless mpv audio controller for Raspberry Pi 3 PipeWire / PulseAudio / ALSA radio streaming."""

import itertools
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.database import DATA_DIR, get_db, get_setting, set_setting

MPV_SOCKET_PATH = os.environ.get("DASHBOARD_MPV_SOCKET", f"/tmp/akps_mpv_{os.getuid()}.sock")
AUDIO_DEVICE = os.environ.get("RADIO_AUDIO_DEVICE", "")  # Optional override
MPV_LOG_PATH = DATA_DIR / "mpv.log"
TEST_WAV_PATH = Path("/tmp/akps_test_tone.wav")


def _build_audio_env() -> Dict[str, str]:
    """Ensure subprocesses under systemd can reach the user's live PipeWire / PulseAudio session."""
    env = os.environ.copy()
    uid = os.getuid()
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    env["XDG_RUNTIME_DIR"] = runtime_dir
    env.setdefault("PIPEWIRE_RUNTIME_DIR", runtime_dir)

    pulse_sock = Path(runtime_dir) / "pulse" / "native"
    if pulse_sock.exists():
        env["PULSE_SERVER"] = f"unix:{pulse_sock}"

    dbus_sock = Path(runtime_dir) / "bus"
    if dbus_sock.exists():
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={dbus_sock}")

    return env


def _ensure_test_wav() -> Path:
    """Generate a pleasant 2-tone chime WAV file offline using Python stdlib (no external deps)."""
    if TEST_WAV_PATH.exists() and TEST_WAV_PATH.stat().st_size > 1000:
        return TEST_WAV_PATH

    sample_rate = 44100
    notes = [(523.25, 0.35), (659.25, 0.45)]  # C5 -> E5 chime
    frames = bytearray()
    for freq, dur in notes:
        total = int(sample_rate * dur)
        for i in range(total):
            env_fade = min(1.0, i / 800.0, (total - i) / 2500.0)
            sample = int(20000 * env_fade * math.sin(2.0 * math.pi * freq * i / sample_rate))
            frames.extend(struct.pack("<h", sample))

    with wave.open(str(TEST_WAV_PATH), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return TEST_WAV_PATH


def _parse_wpctl_status(out: str) -> List[Dict[str, Any]]:
    """Parse Audio Sinks from `wpctl status` text output."""
    sinks: List[Dict[str, Any]] = []
    in_audio = False
    in_sinks = False
    for line in out.splitlines():
        if line.strip() == "Audio":
            in_audio = True
            continue
        if in_audio and line and not line[0].isspace():
            break
        if in_audio and "Sinks:" in line:
            in_sinks = True
            continue
        if in_sinks:
            if "Sources:" in line or "Filters:" in line or "Streams:" in line:
                break
            m = re.search(r"(\*)?\s*(\d+)\.\s+(.+?)(?:\s+\[vol:\s*([0-9.]+).*?\])?$", line)
            if m:
                is_default = bool(m.group(1))
                sink_id = int(m.group(2))
                name = m.group(3).strip()
                vol_pct = int(round(float(m.group(4)) * 100)) if m.group(4) else 100
                sinks.append(
                    {
                        "id": sink_id,
                        "name": name,
                        "is_default": is_default,
                        "volume_pct": vol_pct,
                    }
                )
    return sinks


def list_pipewire_sinks() -> List[Dict[str, Any]]:
    """Parse available PipeWire audio sinks via wpctl status (HDMI vs 3.5mm Audio Jack)."""
    if not shutil.which("wpctl"):
        return []
    try:
        out = subprocess.check_output(
            ["wpctl", "status"],
            env=_build_audio_env(),
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        )
    except Exception:
        return []

    return _parse_wpctl_status(out)


def _get_sink_node_name(sink_id: int) -> str:
    """Read PipeWire node.name for a sink id via `wpctl inspect` or `pactl list short sinks`."""
    env = _build_audio_env()
    if shutil.which("wpctl"):
        try:
            out = subprocess.check_output(
                ["wpctl", "inspect", str(sink_id)],
                env=env,
                stderr=subprocess.DEVNULL,
                timeout=3,
                text=True,
            )
            m = re.search(r'node\.name\s*=\s*"([^"]+)"', out)
            if m:
                return m.group(1).strip()
        except Exception:
            pass

    if shutil.which("pactl"):
        try:
            out = subprocess.check_output(
                ["pactl", "list", "short", "sinks"],
                env=env,
                stderr=subprocess.DEVNULL,
                timeout=3,
                text=True,
            )
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0] == str(sink_id):
                    return parts[1].strip()
        except Exception:
            pass

    return ""


def set_pipewire_sink(sink_id: int, sink_name: str = "") -> tuple[bool, str]:
    """Switch active PipeWire/Pulse default output (HDMI or 3.5mm Jack), unmute at 100%, and sync mpv."""
    env = _build_audio_env()

    # PipeWire node IDs change across reboots; auto-resolve stale IDs by live sink list + name
    live_sinks = list_pipewire_sinks()
    resolved_id = sink_id
    if live_sinks and not any(s["id"] == sink_id for s in live_sinks):
        needle = sink_name.lower()
        match = None
        if "hdmi" in needle:
            match = next((s for s in live_sinks if "hdmi" in s["name"].lower()), None)
        elif "stereo" in needle or "jack" in needle or "analog" in needle or "headphone" in needle:
            match = next((s for s in live_sinks if "hdmi" not in s["name"].lower()), None)
        elif needle:
            match = next((s for s in live_sinks if needle in s["name"].lower()), None)
        if match:
            resolved_id = match["id"]

    node_name = _get_sink_node_name(resolved_id)
    errors: List[str] = []
    switched = False

    if shutil.which("wpctl"):
        try:
            r1 = subprocess.run(["wpctl", "set-default", str(resolved_id)], env=env, capture_output=True, text=True, timeout=3)
            if r1.returncode == 0:
                switched = True
            elif r1.stderr.strip():
                errors.append(f"wpctl: {r1.stderr.strip()}")
            subprocess.run(["wpctl", "set-mute", str(resolved_id), "0"], env=env, capture_output=True, text=True, timeout=3)
            subprocess.run(["wpctl", "set-volume", str(resolved_id), "1.0"], env=env, capture_output=True, text=True, timeout=3)
        except Exception as exc:
            errors.append(f"wpctl: {exc}")

    if shutil.which("pactl"):
        target = node_name or str(resolved_id)
        try:
            r2 = subprocess.run(["pactl", "set-default-sink", target], env=env, capture_output=True, text=True, timeout=3)
            if r2.returncode == 0:
                switched = True
            elif r2.stderr.strip():
                errors.append(f"pactl: {r2.stderr.strip()}")
            subprocess.run(["pactl", "set-sink-mute", target, "0"], env=env, capture_output=True, text=True, timeout=3)
            subprocess.run(["pactl", "set-sink-volume", target, "100%"], env=env, capture_output=True, text=True, timeout=3)
            # Move any currently active playback streams to the selected sink
            inp = subprocess.run(["pactl", "list", "short", "sink-inputs"], env=env, capture_output=True, text=True, timeout=3)
            if inp.returncode == 0:
                for line in inp.stdout.splitlines():
                    cols = line.split()
                    if cols and cols[0].isdigit():
                        subprocess.run(["pactl", "move-sink-input", cols[0], target], env=env, capture_output=True, text=True, timeout=2)
        except Exception as exc:
            errors.append(f"pactl: {exc}")

    if node_name:
        set_setting("radio_sink_node", node_name)
        switched = True

    if switched:
        time.sleep(0.25)
        detail = f"Output audio ditukar ({node_name or f'sink {resolved_id}'}) & volume 100%."
        if errors:
            detail += f" Nota: {'; '.join(errors)}"
        return True, detail

    return False, "; ".join(errors) if errors else "wpctl/pactl tidak tersedia pada mesin ini."


def _read_mpv_log_tail(max_lines: int = 25) -> str:
    if not MPV_LOG_PATH.exists():
        return ""
    try:
        lines = MPV_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except Exception:
        return ""


class RadioController:
    """Manages internet radio playback via headless mpv (IPC + direct fallback) or TV Browser audio."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[Any]] = None
        self._log_fh: Optional[Any] = None
        self._mpv_bin: Optional[str] = shutil.which("mpv")
        self._direct_mode: bool = False
        self._is_playing: bool = False
        self._station_id: Optional[int] = None
        self._station_name: str = ""
        self._station_category: str = ""
        self._station_frequency: str = ""
        self._stream_url: str = ""
        self._volume: int = 65
        self._muted: bool = False
        self._azan_muted: bool = False
        self._audio_mode: str = "mpv"
        self._error: str = ""
        self._azan_timer: Optional[threading.Timer] = None
        self._ipc_req_counter = itertools.count(1)
        self._last_play_ts: float = 0.0

    def load_initial_volume(self) -> None:
        try:
            v = int(get_setting("radio_volume", "65"))
            self._volume = max(0, min(100, v))
        except Exception:
            self._volume = 65
        mode = get_setting("radio_audio_mode", "mpv")
        self._audio_mode = mode if mode in ("mpv", "tv_browser") else "mpv"

    def restore_playback_if_needed(self) -> bool:
        """Resume the last playing radio station automatically after a server restart or reboot."""
        saved_id = get_setting("radio_active_station_id", "").strip()
        if not saved_id.isdigit():
            return False
        try:
            self.play_station(int(saved_id))
            return True
        except ValueError:
            set_setting("radio_active_station_id", "")
            return False

    def ensure_playback_healthy(self) -> bool:
        """Watchdog: auto-recover mpv playback if the process died or the live stream dropped to idle."""
        with self._lock:
            if (
                not self._is_playing
                or self._audio_mode != "mpv"
                or not self._mpv_bin
                or not self._stream_url
                or self._muted
                or self._azan_muted
            ):
                return False

            # Process exited or missing
            if self._proc is None or self._proc.poll() is not None:
                self._play_current_mpv_locked()
                return True

            # In IPC mode, check if stream hit EOF/network drop and fell back to idle
            if not self._direct_mode and (time.monotonic() - self._last_play_ts) >= 10.0:
                res = self._send_ipc(["get_property", "idle-active"])
                if res is None or res.get("data") is True:
                    self._play_current_mpv_locked()
                    return True

            return False

    def _audio_env_with_sink(self) -> Dict[str, str]:
        env = _build_audio_env()
        sink_node = get_setting("radio_sink_node", "").strip()
        if sink_node:
            env["PULSE_SINK"] = sink_node
        return env

    def _base_mpv_args(self) -> List[str]:
        assert self._mpv_bin is not None
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        cmd = [
            self._mpv_bin,
            "--no-config",
            "--load-scripts=no",
            "--osd-level=0",
            "--no-video",
            "--no-terminal",
            "--audio-display=no",
            "--no-sub",
            "--ytdl=no",
            f"--log-file={MPV_LOG_PATH}",
            "--ao=pulse,pipewire,alsa",
            "--user-agent=Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 Chrome/120.0.0.0",
            "--cache=yes",
            "--demuxer-max-bytes=2MiB",
            "--network-timeout=15",
            "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_delay_max=5",
            "--force-seekable=no",
            f"--volume={self._volume}",
        ]
        if self._muted or self._azan_muted:
            cmd.append("--mute=yes")
        if AUDIO_DEVICE:
            cmd.append(f"--audio-device={AUDIO_DEVICE}")
        return cmd

    def _stop_mpv_process_locked(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if not self._direct_mode and os.path.exists(MPV_SOCKET_PATH):
                    self._send_ipc(["quit"])
                else:
                    self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
        self._direct_mode = False
        if self._log_fh:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None

    def _start_mpv_direct_locked(self, stream_url: str) -> bool:
        """Fallback launcher that plays stream_url directly via mpv without needing an IPC socket."""
        if not self._mpv_bin:
            return False
        self._stop_mpv_process_locked()
        cmd = self._base_mpv_args() + [stream_url]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._audio_env_with_sink(),
                start_new_session=True,
            )
            self._direct_mode = True
            self._last_play_ts = time.monotonic()
            time.sleep(0.4)
            if self._proc.poll() is not None:
                tail = _read_mpv_log_tail(3).replace("\n", " | ")
                self._error = f"mpv berhenti sendiri (kod {self._proc.returncode}): {tail}"
                return False
            self._error = ""
            return True
        except Exception as exc:
            self._error = f"Gagal melancarkan mpv: {exc}"
            return False

    def _ensure_mpv_ipc_running_locked(self) -> bool:
        if not self._mpv_bin:
            return False

        if (
            not self._direct_mode
            and self._proc is not None
            and self._proc.poll() is None
            and os.path.exists(MPV_SOCKET_PATH)
        ):
            return True

        # Clean up stale socket and previous process
        self._stop_mpv_process_locked()
        if os.path.exists(MPV_SOCKET_PATH):
            try:
                os.unlink(MPV_SOCKET_PATH)
            except OSError:
                pass

        cmd = self._base_mpv_args() + [
            "--idle=yes",
            f"--input-ipc-server={MPV_SOCKET_PATH}",
        ]

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._audio_env_with_sink(),
                start_new_session=True,
            )
            # Wait up to 10s for Pi 3 SD-card cold start
            for _ in range(100):
                if self._proc.poll() is not None:
                    tail = _read_mpv_log_tail(3).replace("\n", " | ")
                    self._error = f"mpv berhenti sendiri (kod {self._proc.returncode}): {tail}"
                    return False
                if os.path.exists(MPV_SOCKET_PATH):
                    return True
                time.sleep(0.1)
            self._error = "mpv lewat membuka soket IPC — beralih ke mod terus."
            return False
        except Exception as exc:
            self._error = f"Gagal melancarkan mpv: {exc}"
            return False

    def _play_current_mpv_locked(self) -> None:
        if not self._mpv_bin or not self._stream_url:
            return
        self._last_play_ts = time.monotonic()
        if self._ensure_mpv_ipc_running_locked():
            res = self._send_ipc(["loadfile", self._stream_url, "replace"])
            self._send_ipc(["set_property", "volume", self._volume])
            self._send_ipc(["set_property", "mute", self._muted or self._azan_muted])
            if res and res.get("error") in (None, "success"):
                self._error = ""
                return
        # Seamless fallback: launch mpv directly on the stream URL (no IPC required)
        self._start_mpv_direct_locked(self._stream_url)

    def _send_ipc(self, command: list[Any]) -> Optional[Dict[str, Any]]:
        if not os.path.exists(MPV_SOCKET_PATH):
            return None
        req_id = next(self._ipc_req_counter)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(2.0)
                sock.connect(MPV_SOCKET_PATH)
                payload = (json.dumps({"command": command, "request_id": req_id}) + "\n").encode("utf-8")
                sock.sendall(payload)
                buf = ""
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8", errors="ignore")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            msg = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(msg, dict) and msg.get("request_id") == req_id:
                            return msg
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
                "audio_mode": self._audio_mode,
                "backend": "mpv" if self._mpv_bin else "web_preview",
                "mpv_mode": "direct" if self._direct_mode else "ipc",
                "mpv_alive": bool(self._proc is not None and self._proc.poll() is None),
                "error": self._error,
            }

    def set_audio_mode(self, mode: str) -> Dict[str, Any]:
        clean_mode = mode if mode in ("mpv", "tv_browser") else "mpv"
        with self._lock:
            self._audio_mode = clean_mode
            self._error = ""
            if clean_mode == "tv_browser":
                self._stop_mpv_process_locked()
            elif clean_mode == "mpv" and self._is_playing and self._stream_url and self._mpv_bin:
                self._play_current_mpv_locked()
        set_setting("radio_audio_mode", clean_mode)
        return self.get_state()

    def restart_if_playing(self) -> None:
        """Restart active mpv stream after switching HDMI / 3.5mm PipeWire sink."""
        with self._lock:
            if self._is_playing and self._audio_mode == "mpv" and self._stream_url and self._mpv_bin:
                self._stop_mpv_process_locked()
                self._play_current_mpv_locked()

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

            if self._audio_mode == "mpv" and self._mpv_bin:
                self._play_current_mpv_locked()

        set_setting("radio_active_station_id", str(self._station_id))
        return self.get_state()

    def play_test_tone(self) -> Dict[str, Any]:
        """Play a short local chime to verify HDMI / 3.5mm speaker output independently of radio streams."""
        wav = _ensure_test_wav()
        env = self._audio_env_with_sink()
        sink_node = env.get("PULSE_SINK", "")

        if shutil.which("wpctl"):
            try:
                subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, check=False, timeout=2)
            except Exception:
                pass

        if shutil.which("pw-play"):
            try:
                pw_cmd = ["pw-play"]
                if sink_node:
                    pw_cmd.extend(["--target", sink_node])
                pw_cmd.append(str(wav))
                proc = subprocess.run(
                    pw_cmd,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if proc.returncode == 0:
                    target_note = f" ({sink_node})" if sink_node else ""
                    return {"ok": True, "player": "pw-play", "detail": f"Bunyi ujian dimainkan melalui PipeWire{target_note}."}
                return {"ok": False, "player": "pw-play", "detail": proc.stderr.strip() or f"Kod {proc.returncode}"}
            except Exception as exc:
                return {"ok": False, "player": "pw-play", "detail": str(exc)}

        if self._mpv_bin:
            try:
                proc = subprocess.run(
                    [
                        self._mpv_bin,
                        "--no-config",
                        "--load-scripts=no",
                        "--no-video",
                        "--ao=pulse,pipewire,alsa",
                        "--volume=90",
                        str(wav),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if proc.returncode == 0:
                    return {"ok": True, "player": "mpv", "detail": "Bunyi ujian dimainkan melalui mpv."}
                return {"ok": False, "player": "mpv", "detail": proc.stderr.strip()[-300:] or f"Kod {proc.returncode}"}
            except Exception as exc:
                return {"ok": False, "player": "mpv", "detail": str(exc)}

        return {"ok": False, "player": "none", "detail": "Tiada pw-play atau mpv di mesin ini (gunakan Uji di Browser PC)."}

    def get_debug_info(self) -> Dict[str, Any]:
        env = self._audio_env_with_sink()
        mpv_props: Dict[str, Any] = {}
        if self._mpv_bin and not self._direct_mode and os.path.exists(MPV_SOCKET_PATH):
            for prop in ("current-ao", "idle-active", "pause", "media-title", "volume", "mute"):
                res = self._send_ipc(["get_property", prop])
                if res and "data" in res:
                    mpv_props[prop] = res["data"]
        return {
            "state": self.get_state(),
            "sinks": list_pipewire_sinks(),
            "target_sink_node": env.get("PULSE_SINK", ""),
            "mpv_props": mpv_props,
            "env": {
                "XDG_RUNTIME_DIR": env.get("XDG_RUNTIME_DIR", ""),
                "PIPEWIRE_RUNTIME_DIR": env.get("PIPEWIRE_RUNTIME_DIR", ""),
                "PULSE_SERVER": env.get("PULSE_SERVER", ""),
                "PULSE_SINK": env.get("PULSE_SINK", ""),
                "DBUS_SESSION_BUS_ADDRESS": env.get("DBUS_SESSION_BUS_ADDRESS", ""),
            },
            "mpv_log_tail": _read_mpv_log_tail(30),
        }

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._is_playing = False
            self._error = ""
            if self._direct_mode:
                self._stop_mpv_process_locked()
            elif self._mpv_bin and os.path.exists(MPV_SOCKET_PATH):
                self._send_ipc(["stop"])
        set_setting("radio_active_station_id", "")
        return self.get_state()

    def set_volume(self, volume: int) -> Dict[str, Any]:
        vol = max(0, min(100, int(volume)))
        with self._lock:
            self._volume = vol
            if self._audio_mode == "mpv" and self._mpv_bin:
                if self._direct_mode and self._is_playing and self._stream_url:
                    self._start_mpv_direct_locked(self._stream_url)
                elif os.path.exists(MPV_SOCKET_PATH):
                    self._send_ipc(["set_property", "volume", vol])
        set_setting("radio_volume", str(vol))
        return self.get_state()

    def set_mute(self, muted: bool) -> Dict[str, Any]:
        with self._lock:
            self._muted = bool(muted)
            if self._audio_mode == "mpv" and self._mpv_bin:
                if self._direct_mode and self._is_playing and self._stream_url:
                    if self._muted or self._azan_muted:
                        self._stop_mpv_process_locked()
                    else:
                        self._start_mpv_direct_locked(self._stream_url)
                elif os.path.exists(MPV_SOCKET_PATH):
                    self._send_ipc(["set_property", "mute", self._muted or self._azan_muted])
        return self.get_state()

    def trigger_azan_mute(self, minutes: int = 5, on_restore=None) -> None:
        """Temporarily mute TV radio audio when prayer time enters, then restore automatically."""
        with self._lock:
            if not self._is_playing:
                return
            self._azan_muted = True
            if self._audio_mode == "mpv" and self._mpv_bin:
                if self._direct_mode:
                    self._stop_mpv_process_locked()
                elif os.path.exists(MPV_SOCKET_PATH):
                    self._send_ipc(["set_property", "mute", True])
            if self._azan_timer:
                self._azan_timer.cancel()

            def _restore() -> None:
                with self._lock:
                    self._azan_muted = False
                    if self._audio_mode == "mpv" and self._mpv_bin:
                        if self._direct_mode and self._is_playing and not self._muted and self._stream_url:
                            self._start_mpv_direct_locked(self._stream_url)
                        elif os.path.exists(MPV_SOCKET_PATH):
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
            self._stop_mpv_process_locked()
            if os.path.exists(MPV_SOCKET_PATH):
                try:
                    os.unlink(MPV_SOCKET_PATH)
                except OSError:
                    pass


radio = RadioController()
