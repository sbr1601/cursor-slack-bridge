#!/usr/bin/env bash
set -euo pipefail

BRIDGE_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_NAME="com.cursor-slack-bridge.plist"
PLIST_SRC="${BRIDGE_DIR}/${PLIST_NAME}"
LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_DST="${LAUNCH_AGENTS_DIR}/${PLIST_NAME}"
VENV_DIR="${BRIDGE_DIR}/.venv"
LOG_DIR="${BRIDGE_DIR}/logs"

echo "=== Cursor Slack Bridge Setup ==="
echo ""

# --- Python venv -----------------------------------------------------------
if [ ! -d "${VENV_DIR}" ]; then
    echo "Creating Python virtual environment..."
    python3 -m venv "${VENV_DIR}"
fi

echo "Installing dependencies..."
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip
"${VENV_DIR}/bin/pip" install --quiet -r "${BRIDGE_DIR}/requirements.txt"

# --- Logs dir ---------------------------------------------------------------
mkdir -p "${LOG_DIR}"

# --- .env check -------------------------------------------------------------
if [ ! -f "${BRIDGE_DIR}/.env" ]; then
    echo ""
    echo "No .env file found. Creating from .env.example..."
    cp "${BRIDGE_DIR}/.env.example" "${BRIDGE_DIR}/.env"
    echo ""
    echo ">>> IMPORTANT: Edit ${BRIDGE_DIR}/.env with your Slack tokens <<<"
    echo "    Then re-run this script."
    echo ""
    exit 0
fi

# --- Update plist paths for this user ---------------------------------------
echo "Configuring launchd plist for $(whoami)..."

sed_safe_dir=$(printf '%s' "${BRIDGE_DIR}" | sed 's/[&/\]/\\&/g')
sed_safe_venv=$(printf '%s' "${VENV_DIR}" | sed 's/[&/\]/\\&/g')

# Create a user-specific plist from the template
cat > "${PLIST_DST}" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.cursor-slack-bridge</string>

    <key>ProgramArguments</key>
    <array>
        <string>${VENV_DIR}/bin/python</string>
        <string>${BRIDGE_DIR}/bot.py</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${BRIDGE_DIR}</string>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>

    <key>ThrottleInterval</key>
    <integer>10</integer>

    <key>StandardOutPath</key>
    <string>${LOG_DIR}/stdout.log</string>

    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/stderr.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin</string>
    </dict>
</dict>
</plist>
PLIST_EOF

# --- Load / reload ----------------------------------------------------------
if launchctl list | grep -q "com.cursor-slack-bridge"; then
    echo "Unloading existing service..."
    launchctl unload "${PLIST_DST}" 2>/dev/null || true
fi

echo "Loading service..."
launchctl load "${PLIST_DST}"

echo ""
echo "=== Setup complete ==="
echo ""
echo "The bridge is now running and will auto-start on login."
echo ""
echo "Useful commands:"
echo "  View logs:    tail -f ${LOG_DIR}/stdout.log"
echo "  View errors:  tail -f ${LOG_DIR}/stderr.log"
echo "  Stop:         launchctl unload ${PLIST_DST}"
echo "  Start:        launchctl load ${PLIST_DST}"
echo "  Restart:      launchctl unload ${PLIST_DST} && launchctl load ${PLIST_DST}"
echo ""
