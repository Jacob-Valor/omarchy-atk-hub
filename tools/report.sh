#!/bin/bash
# omarchy:summary=Collect everything needed to debug atk-hub into one file to share
# Read-only: changes nothing, needs no sudo. Usage: tools/report.sh [output file]
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=omarchy-plugin/jacob.atk-hub/setup/common.sh
source "$ROOT/omarchy-plugin/jacob.atk-hub/setup/common.sh"
require_linux

OUT="${1:-atk-hub-report.txt}"
PLUGIN="$HOME/.config/omarchy/plugins/$PLUGIN_ID"
PROBE="$PLUGIN/atk-hub-probe"
[[ -x $PROBE ]] || PROBE="$ROOT/omarchy-plugin/$PLUGIN_ID/atk-hub-probe"

section() { printf '\n===== %s =====\n' "$1"; }

report() {
  section "system"
  echo "repo: $(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "kernel: $(uname -r)"
  # shellcheck source=/dev/null
  (. /etc/os-release 2>/dev/null && echo "os: ${PRETTY_NAME:-unknown}")
  command -v omarchy-version >/dev/null && echo "omarchy: $(omarchy-version 2>&1)"
  for c in quickshell qs; do
    command -v "$c" >/dev/null && { echo "quickshell: $("$c" --version 2>&1 | head -1)"; break; }
  done

  section "tools/verify.sh"
  "$ROOT/tools/verify.sh" 2>&1

  section "ATK hidraw nodes (udev)"
  for dev in /sys/class/hidraw/hidraw*; do
    [[ -e $dev ]] || continue
    local id
    id=$(grep -m1 '^HID_ID=' "$dev/device/uevent" 2>/dev/null)
    [[ $id == *:0000373B:* ]] || continue
    local node=/dev/${dev##*/}
    echo "$node $id $(grep -m1 '^HID_NAME=' "$dev/device/uevent")"
    echo "  mode: $(stat -c '%A %U:%G' "$node")"
    command -v getfacl >/dev/null && getfacl -cp "$node" 2>/dev/null | sed 's/^/  acl: /'
    udevadm info -q property -n "$node" 2>/dev/null | grep -E '^(TAGS|CURRENT_TAGS)=' | sed 's/^/  /'
  done

  section "lsusb (vendor 373b)"
  command -v lsusb >/dev/null && lsusb -d 373b: 2>&1

  section "plugin"
  if [[ -d $PLUGIN ]]; then
    grep -m1 '"version"' "$PLUGIN/manifest.json"
    diff -rq "$ROOT/omarchy-plugin/$PLUGIN_ID" "$PLUGIN" 2>&1 | grep -v __pycache__ \
      || echo "installed copy matches the repo"
  else
    echo "not installed at $PLUGIN"
  fi

  section "probe ($PROBE)"
  python3 "$PROBE" 2>&1

  section "probe --raw (read-only questions, answers in hex)"
  python3 "$PROBE" --raw 2>&1

  section "shell log (lines mentioning the plugin)"
  journalctl --user -b --no-pager 2>/dev/null | grep -iE 'atk|jacob' | tail -50
}

report > "$OUT" 2>&1
echo "Report written to $OUT. Paste it, plus a screenshot of the open panel."
