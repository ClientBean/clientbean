#!/usr/bin/env bash
# Runs on the user's server during `clientbean cloud deploy`. Safe to run again.
set -euo pipefail

BASE="$HOME/.clientbean"
PORT=4747
say() { printf '    %s\n' "$*"; }

SUDO=""
if [ "$(id -u)" = 0 ]; then
  SUDO="env"
elif command -v sudo >/dev/null && sudo -n true 2>/dev/null; then
  SUDO="sudo"
fi

find_python() {
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys, ensurepip, venv; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      command -v "$c"
      return
    fi
  done
  return 1
}

make_venv() {
  if [ -x "$BASE/venv/bin/python" ] && "$BASE/venv/bin/python" -m pip --version >/dev/null 2>&1; then return; fi
  rm -rf "$BASE/venv"
  if PY=$(find_python); then
    "$PY" -m venv "$BASE/venv"
    return
  fi
  if [ -n "$SUDO" ]; then
    say "Installing Python"
    if command -v apt-get >/dev/null; then
      $SUDO apt-get update -qq && $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv >/dev/null
      $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3.11 python3.11-venv >/dev/null 2>&1 || true
    elif command -v dnf >/dev/null; then
      $SUDO dnf install -y -q python3.12 >/dev/null 2>&1 || $SUDO dnf install -y -q python3.11 >/dev/null
    fi
    if PY=$(find_python); then
      "$PY" -m venv "$BASE/venv"
      return
    fi
  fi
  echo "    This server needs Python 3.11 or newer with the venv module." >&2
  echo "    On Ubuntu 24.04 or Debian 12:  sudo apt install python3 python3-venv" >&2
  exit 1
}

make_venv
say "Installing the engine"
"$BASE/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$BASE/package/requirements.txt"

unit() {
  cat <<EOF
[Unit]
Description=ClientBean
After=network-online.target
Wants=network-online.target

[Service]
${1:-}
WorkingDirectory=$BASE
Environment=CLIENTBEAN_HOME=$BASE
Environment=PYTHONPATH=$BASE/package
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$BASE/venv/bin/python -m app.server --host 127.0.0.1 --port $PORT
Restart=always
RestartSec=5
TimeoutStopSec=15

[Install]
WantedBy=${2}
EOF
}

say "Turning on the service"
if [ -n "$SUDO" ]; then
  unit "User=$(id -un)" multi-user.target | $SUDO tee /etc/systemd/system/clientbean.service >/dev/null
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable --quiet clientbean
  $SUDO systemctl restart clientbean
else
  # No admin rights: run as a user service instead, and keep it alive after logout.
  mkdir -p "$HOME/.config/systemd/user"
  unit "" default.target > "$HOME/.config/systemd/user/clientbean.service"
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  systemctl --user daemon-reload
  systemctl --user enable --quiet clientbean
  systemctl --user restart clientbean
  loginctl enable-linger "$(id -un)" 2>/dev/null || say "Note: ask an admin to run 'loginctl enable-linger $(id -un)', or it will stop when you log out."
fi

for _ in $(seq 1 40); do
  if "$BASE/venv/bin/python" -c "import urllib.request as u; u.urlopen('http://127.0.0.1:$PORT/api/health', timeout=2)" 2>/dev/null; then
    exit 0
  fi
  sleep 1
done
echo "    ClientBean did not start. See:  clientbean cloud logs" >&2
exit 1
