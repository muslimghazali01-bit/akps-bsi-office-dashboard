#!/usr/bin/env bash
# ============================================================================
# AKPS BSI Office Dashboard — Raspberry Pi 3 Chromium Kiosk Launcher
# Compatible with Raspberry Pi OS Wayland (labwc) and X11
# ============================================================================
set -euo pipefail

DASHBOARD_URL="${DASHBOARD_URL:-http://127.0.0.1:8000}"

# Avoid launching duplicate kiosk windows if both .desktop and labwc autostart trigger
if pgrep -f "chromium.*${DASHBOARD_URL}" >/dev/null 2>&1; then
  exit 0
fi

# Give desktop compositor a moment to finish initializing on Pi 3
sleep 3

# Wait up to 60s for local FastAPI server to be ready
for _ in $(seq 1 60); do
  if curl -fsS "${DASHBOARD_URL}/api/settings" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Disable screen blanking / DPMS when running under X11
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -n "${DISPLAY:-}" ] && command -v xset >/dev/null 2>&1; then
  xset s off || true
  xset -dpms || true
  xset s noblank || true
fi

# Hide mouse cursor after 2s idle on X11
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -n "${DISPLAY:-}" ] && command -v unclutter >/dev/null 2>&1; then
  unclutter -idle 2 -root >/dev/null 2>&1 &
fi

# Detect Chromium binary on Raspberry Pi OS (Bookworm/Trixie uses 'chromium')
BROWSER=""
for bin in chromium chromium-browser google-chrome; do
  if command -v "$bin" >/dev/null 2>&1; then
    BROWSER="$bin"
    break
  fi
done

if [ -z "$BROWSER" ]; then
  echo "RALAT: Chromium tidak dijumpai. Pasang dengan: sudo apt install -y chromium" >&2
  exit 1
fi

# Clear unclean crash flags so Chromium never shows "Restore pages?" popup on TV
PREFS_FILE="$HOME/.config/chromium/Default/Preferences"
if [ -f "$PREFS_FILE" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/' "$PREFS_FILE" || true
  sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/' "$PREFS_FILE" || true
fi

exec "$BROWSER" \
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
