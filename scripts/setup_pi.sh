#!/usr/bin/env bash
# ============================================================================
# Pemasang Automatik Raspberry Pi 3 — Dashboard Pejabat AKPS BSI
# Jalankan sekali sahaja pada Raspberry Pi 3 (Raspberry Pi OS Desktop):
#   bash scripts/setup_pi.sh
# ============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CURRENT_USER="$(whoami)"
PORT="${PORT:-8000}"

echo "================================================================"
echo " Pemasangan Dashboard Pejabat — UNIT KOMUNIKASI & KORPORAT AKPS BSI"
echo " Direktori : ${PROJECT_DIR}"
echo " Pengguna  : ${CURRENT_USER}"
echo "================================================================"

echo "[1/6] Memasang pakej sistem (python3-venv, mpv, unclutter, x11-xserver-utils & browser)..."
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip mpv curl unclutter x11-xserver-utils

if ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1 && ! command -v firefox >/dev/null 2>&1 && ! command -v firefox-esr >/dev/null 2>&1; then
  echo "Tiada browser dijumpai — memasang Chromium (atau Firefox fallback)..."
  sudo apt-get install -y chromium || sudo apt-get install -y chromium-browser || sudo apt-get install -y firefox-esr
fi

echo "[2/6] Menetapkan zon masa Malaysia (Asia/Kuala_Lumpur)..."
sudo timedatectl set-timezone Asia/Kuala_Lumpur || true

echo "[3/6] Menyediakan persekitaran Python (.venv) dan memasang kebergantungan..."
cd "${PROJECT_DIR}"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "[4/6] Menyediakan servis systemd (akps-dashboard.service) supaya auto-mula semasa boot..."
sudo usermod -aG audio "${CURRENT_USER}" || true
USER_UID="$(id -u)"
SERVICE_FILE="/etc/systemd/system/akps-dashboard.service"
sudo tee "${SERVICE_FILE}" >/dev/null <<EOF
[Unit]
Description=AKPS BSI Office Dashboard Server
After=network-online.target sound.target
Wants=network-online.target

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${PROJECT_DIR}
Environment="PORT=${PORT}"
Environment="PYTHONUNBUFFERED=1"
Environment="XDG_RUNTIME_DIR=/run/user/${USER_UID}"
Environment="PIPEWIRE_RUNTIME_DIR=/run/user/${USER_UID}"
Environment="PULSE_SERVER=unix:/run/user/${USER_UID}/pulse/native"
Environment="DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${USER_UID}/bus"
ExecStart=${PROJECT_DIR}/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable akps-dashboard.service
sudo systemctl restart akps-dashboard.service

echo "[5/6] Menyediakan Mod Kiosk Skrin Penuh automatik (Wayland labwc & X11)..."
chmod +x "${PROJECT_DIR}/scripts/kiosk.sh"

# Register single autostart hook matching the active Raspberry Pi OS compositor
AUTOSTART_DIR="${HOME}/.config/autostart"
if command -v labwc >/dev/null 2>&1; then
  mkdir -p "${HOME}/.config/labwc"
  LABWC_AUTOSTART="${HOME}/.config/labwc/autostart"
  touch "${LABWC_AUTOSTART}"
  sed -i '/akps-bsi-office-dashboard\/scripts\/kiosk\.sh/d' "${LABWC_AUTOSTART}" || true
  echo "/bin/bash ${PROJECT_DIR}/scripts/kiosk.sh >> ${HOME}/akps-kiosk.log 2>&1 &" >> "${LABWC_AUTOSTART}"
  rm -f "${AUTOSTART_DIR}/akps-kiosk.desktop" || true
else
  mkdir -p "${AUTOSTART_DIR}"
  cat > "${AUTOSTART_DIR}/akps-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=AKPS BSI Office Dashboard Kiosk
Exec=${PROJECT_DIR}/scripts/kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
fi

# Disable screen blanking via raspi-config non-interactive helper if available
if command -v raspi-config >/dev/null 2>&1; then
  sudo raspi-config nonint do_blanking 1 || true
fi

echo "[6/6] Semakan status pelayan..."
sleep 2
sudo systemctl --no-pager status akps-dashboard.service | head -n 12 || true

LAN_IP="$(hostname -I | awk '{print $1}')"
echo ""
echo "================================================================"
echo " PEMASANGAN SELESAI!"
echo "----------------------------------------------------------------"
echo " Paparan TV (Pi 3)  : http://127.0.0.1:${PORT}/"
echo " Panel Admin (PC)   : http://${LAN_IP:-<IP-PI3>}:${PORT}/admin"
echo "----------------------------------------------------------------"
echo " Jalankan 'sudo reboot' supaya skrin TV terus buka Mod Kiosk."
echo "================================================================"
