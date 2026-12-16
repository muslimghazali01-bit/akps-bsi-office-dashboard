#!/usr/bin/env bash
# ============================================================================
# AKPS BSI Office Dashboard — Raspberry Pi 3 Kiosk Launcher
# Supports Chromium (Wayland & X11) and Firefox on Raspberry Pi OS
# ============================================================================
set -euo pipefail

DASHBOARD_URL="${DASHBOARD_URL:-http://127.0.0.1:8000}"

# Single-instance lock so labwc + XDG autostart never collide on boot
exec 200>/tmp/akps-kiosk.lock
flock -n 200 || exit 0

# Auto-detect active Wayland socket if launched from SSH or early boot
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -S "${XDG_RUNTIME_DIR}/wayland-0" ]; then
  export WAYLAND_DISPLAY="wayland-0"
fi

# Give desktop compositor a moment to finish initializing on Pi 3
sleep 2

# Wait up to 60s for local FastAPI server to be ready
for _ in $(seq 1 60); do
  if curl -fsS "${DASHBOARD_URL}/api/settings" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Disable screen blanking / DPMS when running under pure X11
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -n "${DISPLAY:-}" ] && command -v xset >/dev/null 2>&1; then
  xset s off || true
  xset -dpms || true
  xset s noblank || true
fi

# Hide mouse cursor after 2s idle on pure X11
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -n "${DISPLAY:-}" ] && command -v unclutter >/dev/null 2>&1; then
  unclutter -idle 2 -root >/dev/null 2>&1 &
fi

# Detect available browser (Chromium preferred, Firefox fallback)
BROWSER=""
BROWSER_TYPE=""
for bin in chromium chromium-browser google-chrome; do
  if command -v "$bin" >/dev/null 2>&1; then
    BROWSER="$bin"
    BROWSER_TYPE="chromium"
    break
  fi
done

if [ -z "$BROWSER" ]; then
  for bin in firefox firefox-esr; do
    if command -v "$bin" >/dev/null 2>&1; then
      BROWSER="$bin"
      BROWSER_TYPE="firefox"
      break
    fi
  done
fi

if [ -z "$BROWSER" ]; then
  echo "RALAT: Tiada browser (chromium atau firefox) dijumpai. Pasang dengan: sudo apt install -y chromium" >&2
  exit 1
fi

if [ "$BROWSER_TYPE" = "chromium" ]; then
  # If a Chromium kiosk window is already running, do not spawn a duplicate
  if pgrep -f "chromium.*${DASHBOARD_URL}" >/dev/null 2>&1; then
    exit 0
  fi

  # Clean stale SingletonLock left behind after sudden power off (only if no chromium is running)
  if ! pgrep -x chromium >/dev/null 2>&1 && ! pgrep -x chromium-browser >/dev/null 2>&1; then
    rm -f "$HOME/.config/chromium/SingletonLock" \
          "$HOME/.config/chromium/SingletonCookie" \
          "$HOME/.config/chromium/SingletonSocket" || true
  fi

  # Clear unclean crash flags so Chromium never shows "Restore pages?" popup on TV
  PREFS_FILE="$HOME/.config/chromium/Default/Preferences"
  if [ -f "$PREFS_FILE" ]; then
    sed -i 's/"exited_cleanly":false/"exited_cleanly":true/' "$PREFS_FILE" || true
    sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/' "$PREFS_FILE" || true
  fi

  OZONE_FLAGS=()
  if [ -n "${WAYLAND_DISPLAY:-}" ]; then
    OZONE_FLAGS+=(--ozone-platform=wayland --enable-features=UseOzonePlatform)
  fi

  exec "$BROWSER" \
    "${OZONE_FLAGS[@]}" \
    --kiosk \
    --start-fullscreen \
    --noerrdialogs \
    --disable-infobars \
    --no-first-run \
    --password-store=basic \
    --disable-session-crashed-bubble \
    --disable-features=TranslateUI,CrashRecoveryBubble \
    --disable-component-update \
    --check-for-update-interval=31536000 \
    --overscroll-history-navigation=0 \
    --autoplay-policy=no-user-gesture-required \
    "${DASHBOARD_URL}"
else
  if pgrep -f "firefox.*${DASHBOARD_URL}" >/dev/null 2>&1; then
    exit 0
  fi
  export MOZ_ENABLE_WAYLAND=1
  exec "$BROWSER" --kiosk "${DASHBOARD_URL}"
fi
