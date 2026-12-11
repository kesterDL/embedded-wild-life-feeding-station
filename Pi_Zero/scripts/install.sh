#!/bin/bash
# ==============================================================================
# SquirrelFeeder MVP: Deployment and Installation Script
# ==============================================================================

set -e

if [ "$EUID" -ne 0 ]; then
  echo "Error: Please run as root (sudo ./install.sh)"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/squirrelfeeder"
SERVICE_SRC="${SCRIPT_DIR}/squirrel-record.service"
SERVICE_DEST="/etc/systemd/system/squirrel-record.service"

echo "======================================================================"
echo "=== Installing SquirrelFeeder Media Node                           ==="
echo "======================================================================"

echo "[1/6] Activating Bench / Developer Mode (prevents auto-shutdown)..."
# Automatically activate Bench Mode so that enabling the service during development
# does not trigger auto-poweroff after recording. Field mode must be activated explicitly.
if [ -f "${SCRIPT_DIR}/maintenance.sh" ]; then
  bash "${SCRIPT_DIR}/maintenance.sh" bench || true
fi
for BOOT_DIR in /boot/firmware /boot /Volumes/bootfs /Volumes/boot; do
  if [ -d "$BOOT_DIR" ]; then
    touch "${BOOT_DIR}/maintenance" "${BOOT_DIR}/no_shutdown" 2>/dev/null || true
    break
  fi
done

echo "[2/6] Copying files to ${INSTALL_DIR}..."
mkdir -p "${INSTALL_DIR}/Pi_Zero"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cp -r "${PROJECT_ROOT}/Pi_Zero/." "${INSTALL_DIR}/Pi_Zero/"


echo "[3/6] Preparing ext4 Wild_Life_Recordings directory..."
TARGET_USER="${SUDO_USER:-$(logname 2>/dev/null || echo "$USER")}"
if [ -n "$TARGET_USER" ] && [ "$TARGET_USER" != "root" ] && [ -d "/home/${TARGET_USER}" ]; then
  RECORDINGS_DIR="/home/${TARGET_USER}/Wild_Life_Recordings"
elif id "david" &>/dev/null && [ -d "/home/david" ]; then
  RECORDINGS_DIR="/home/david/Wild_Life_Recordings"
elif [ -d "/home/david" ]; then
  RECORDINGS_DIR="/home/david/Wild_Life_Recordings"
else
  RECORDINGS_DIR="/var/media/Wild_Life_Recordings"
fi

# Remove legacy symlink if it previously pointed to bootfs
if [ -L "${RECORDINGS_DIR}" ]; then
  rm -f "${RECORDINGS_DIR}"
fi

mkdir -p "${RECORDINGS_DIR}"
chmod 775 "${RECORDINGS_DIR}" || true
if id "david" &>/dev/null; then
  chown -R david:david "${RECORDINGS_DIR}" 2>/dev/null || true
elif [ -n "$TARGET_USER" ] && [ "$TARGET_USER" != "root" ]; then
  chown -R "${TARGET_USER}:${TARGET_USER}" "${RECORDINGS_DIR}" 2>/dev/null || true
fi
# Also ensure maintenance flags exist in the recordings directory
touch "${RECORDINGS_DIR}/maintenance" "${RECORDINGS_DIR}/no_shutdown" 2>/dev/null || true

echo "[4/6] Ensuring MP4 muxer (ffmpeg or MP4Box) is installed for MP4 encapsulation..."
if ! command -v ffmpeg &>/dev/null && ! command -v MP4Box &>/dev/null; then
  apt-get update && (apt-get install -y --no-install-recommends ffmpeg || apt-get install -y --no-install-recommends gpac) || echo "Warning: Could not install ffmpeg/gpac. Raw .h264 fallback will be used."
fi


echo "[5/6] Installing systemd service..."
cp "${SERVICE_SRC}" "${SERVICE_DEST}"
chmod 644 "${SERVICE_DEST}"

echo "[6/6] Enabling service..."
# Remove temporary boot mask from cmdline.txt if present
for CMDLINE in /boot/firmware/cmdline.txt /boot/cmdline.txt; do
  if [ -f "$CMDLINE" ]; then
    sed -i 's/ systemd.mask=squirrel-record.service//' "$CMDLINE"
  fi
done

systemctl daemon-reload
systemctl unmask squirrel-record.service 2>/dev/null || true
systemctl enable squirrel-record.service

echo ""
echo "======================================================================"
echo "=== SquirrelFeeder service installed successfully!                 ==="
echo "======================================================================"
echo "Recordings directory ready at: ${RECORDINGS_DIR}"
echo ""
echo ">>> Device is currently in BENCH / DEVELOPER MODE <<<"
echo "  - Auto-Shutdown : DISABLED (Pi will stay online after recordings)"
echo "  - SSH / Wi-Fi   : ACTIVE for testing and configuration"
echo ""
echo "When ready for outdoor deployment on battery power, switch to field mode:"
echo "  sudo ./Pi_Zero/scripts/maintenance.sh field"
echo "======================================================================"

