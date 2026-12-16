#!/usr/bin/env bash
# ============================================================================
# AKPS BSI Office Dashboard — Raspberry Pi 3 Chromium Kiosk Launcher
# ============================================================================
set -euo pipefail

DASHBOARD_URL="${DASHBOARD_URL:-http://127.0.0.1:8000}"

# Wait up to 60s for local FastAPI server to be ready
for _ in $(seq 1 60); do
  if curl -fsS "${DASHBOARD_URL}/api/settings" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Disable screen blanking / DPMS when running under X11
if [ -n "${DISPLAY:-}" ] && command -v xset >/dev/null 2>&1; then
  xset s off || true
  xset -dpms || true
  xset s noblank || true
fi

# Hide mouse cursor after 2s idle on X11
if [ -n "${DISPLAY:-}" ] && command -v unclutter >/dev/null 2>&1; then
  unclutter -idle 2 -root >/dev/null 2>&1 &
fi

# Detect Chromium binary on Raspberry Pi OS
BROWSER=""
for bin in chromium-browser chromium google-chrome; do
  if command -v "$bin" >/dev/null 2>&1; then
    BROWSER="$bin"
    break
  fi
done

if [ -z "$BROWSER" ]; then
  echo "RALAT: Chromium tidak dijumpai. Pasang dengan: sudo apt install -y chromium-browser" >&2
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
  --noerrdialogs \
  --disable-infobars \
  --no-first-run \
  --disable-session-crashed-bubble \
  --disable-features=TranslateUI \
  --disable-component-update \
  --check-for-update-interval=31536000 \
  --overscroll-history-navigation=0 \
  --autoplay-policy=no-user-gesture-required \
  --app="${DASHBOARD_URL}"
