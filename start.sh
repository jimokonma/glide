#!/usr/bin/env bash
# Sets Glide up the first time, then starts it. Mac and Linux.
set -u
cd "$(dirname "$0")"
VENV=.venv
SYSTEM=$(uname -s)

say() { printf '\n%s\n' "$1"; }

if [ ! -f "$VENV/ready.txt" ]; then
  say "Setting Glide up. This takes several minutes the first time."
  PY=""
  for name in python3.12 python3.13 python3.11 python3.10 python3; do
    if command -v "$name" >/dev/null 2>&1 &&
       "$name" -c 'import sys, tkinter, venv; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then
      PY=$name
      break
    fi
  done
  if [ -z "$PY" ]; then
    if [ "$SYSTEM" = Darwin ]; then
      say "Glide needs Python 3.12 from https://www.python.org/downloads/macos/ . Install it, then run this again."
    else
      say "Glide needs Python 3.10 to 3.13 with a few system packages. On Ubuntu or Debian:"
      echo "sudo apt install python3-venv python3-tk python3-gi gir1.2-atspi-2.0 libportaudio2 espeak-ng xclip"
    fi
    exit 1
  fi
  if [ "$SYSTEM" = Darwin ]; then
    "$PY" -m venv "$VENV" || exit 1
  else
    for need in xclip espeak-ng; do
      command -v "$need" >/dev/null 2>&1 || echo "Note: install $need for full use (sudo apt install $need)."
    done
    # The window reading package only exists as a system package, so let Glide see those.
    "$PY" -m venv --system-site-packages "$VENV" || exit 1
  fi
  "$VENV/bin/python" -m pip install --disable-pip-version-check --log setup.log -r requirements.txt || {
    say "Installing the packages failed. The details are in setup.log."
    exit 1
  }
  say "Testing every part. The speech model downloads now, about 500 MB."
  "$VENV/bin/python" check.py || {
    say "Something did not pass. The details are in check.log."
    [ "$SYSTEM" = Darwin ] && echo "On a Mac, allow Terminal under System Settings, Privacy & Security: Accessibility, Input Monitoring, Screen Recording and Microphone. Then run this again."
    exit 1
  }
  echo ok > "$VENV/ready.txt"
fi

if [ "$SYSTEM" = Linux ]; then
  apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$apps"
  printf '[Desktop Entry]\nType=Application\nName=Glide\nComment=Glide by Jim Okonma\nExec="%s/start.sh"\nIcon=%s/logo.png\nTerminal=false\nCategories=Utility;\n' \
    "$PWD" "$PWD" > "$apps/glide.desktop"
fi

nohup "$VENV/bin/python" main.py > glide.log 2>&1 &
