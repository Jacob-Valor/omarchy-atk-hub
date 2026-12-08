#!/bin/bash
# omarchy:summary=Enable ATK peripherals (keyboard, mouse, 8K dongle) for WebHID/hub.atk.pro
# omarchy:requires-sudo=true
#
# Run as your user (`./install.sh`, escalates with sudo for /etc) or as
# `sudo ./install.sh`; either way the Omarchy plugin lands in your home.

set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/common.sh
source "$SRC/lib/common.sh"

NO_POLICY=0
UNINSTALL=0
WITH_SHARED_IDS=0
for arg in "$@"; do
  case "$arg" in
    --no-policy) NO_POLICY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --with-shared-ids) WITH_SHARED_IDS=1 ;;
    -h|--help)
      echo "usage: install.sh [--no-policy] [--with-shared-ids] [--uninstall]"
      exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

require_linux

# Root work goes through $SUDO; user files are written as the invoking user so
# nothing in $HOME ends up owned by root.
if (( EUID == 0 )); then
  SUDO=()
  TARGET_USER="${SUDO_USER:-}"
  [[ $TARGET_USER == root ]] && TARGET_USER=""
else
  SUDO=(sudo)
  TARGET_USER="$USER"
fi

as_user() {
  if (( EUID == 0 )); then sudo -u "$TARGET_USER" -- "$@"; else "$@"; fi
}

PLUGIN_DIR=""
LEGACY_PROBE_LINK=""
if [[ -n $TARGET_USER ]]; then
  if (( EUID == 0 )); then
    TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
    CONFIG_HOME="$TARGET_HOME/.config"
  else
    TARGET_HOME="$HOME"
    CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
  fi
  [[ -d $CONFIG_HOME/omarchy ]] && PLUGIN_DIR="$CONFIG_HOME/omarchy/plugins/$PLUGIN_ID"
  # older versions symlinked the probe into ~/.local/bin
  LEGACY_PROBE_LINK="$TARGET_HOME/.local/bin/atk-hub-probe"
fi

reload_udev() {
  "${SUDO[@]}" udevadm control --reload-rules
  "${SUDO[@]}" udevadm trigger --action=change --subsystem-match=hidraw
}

remove_legacy_link() {
  if [[ -n $LEGACY_PROBE_LINK && -L $LEGACY_PROBE_LINK ]]; then
    as_user rm -f "$LEGACY_PROBE_LINK"
  fi
}

if (( UNINSTALL )); then
  "${SUDO[@]}" rm -f "$RULE_DST" "$RULE_SHARED_DST"
  for entry in "${BROWSER_POLICIES[@]}"; do
    "${SUDO[@]}" rm -f "${entry#*:}/$POLICY_FILE"
  done
  reload_udev
  [[ -n $PLUGIN_DIR ]] && as_user rm -rf "$PLUGIN_DIR"
  remove_legacy_link
  echo "atk-hub removed (replug devices to drop leftover ACLs)"
  exit 0
fi

if [[ ! -e /sys/class/hidraw ]]; then
  echo "no hidraw subsystem on this kernel; nothing to do" >&2
  exit 1
fi

installed=()

# 1. udev rule: hidraw nodes accessible to the logged-in seat user. IDs that
#    other hardware also uses (rules/71-atk-hidraw-shared.rules) only on request;
#    rerunning without --with-shared-ids takes them away again.
"${SUDO[@]}" install -D -m 0644 "$SRC/rules/71-atk-hidraw.rules" "$RULE_DST"
installed+=("$RULE_DST")
if (( WITH_SHARED_IDS )); then
  "${SUDO[@]}" install -D -m 0644 "$SRC/rules/71-atk-hidraw-shared.rules" "$RULE_SHARED_DST"
  installed+=("$RULE_SHARED_DST")
  policy_src="$SRC/policies/$POLICY_SHARED_SRC"
else
  "${SUDO[@]}" rm -f "$RULE_SHARED_DST"
  policy_src="$SRC/policies/$POLICY_FILE"
fi

# 2. WebHID policy for every installed Chromium-based browser
if (( NO_POLICY )); then
  echo "policy skipped (--no-policy): click 'Add Device' in the hub and pick"
  echo "each device once per browser profile"
else
  policies=0
  for entry in "${BROWSER_POLICIES[@]}"; do
    command -v "${entry%%:*}" >/dev/null || continue
    dst="${entry#*:}/$POLICY_FILE"
    "${SUDO[@]}" install -D -m 0644 "$policy_src" "$dst"
    installed+=("$dst")
    policies=$((policies + 1))
  done
  if (( policies == 0 )); then
    echo "warning: no supported browser found; WebHID policy not installed" >&2
    echo "         (see 'Other browsers' in README.md to place it by hand)" >&2
  fi
fi

reload_udev

# 3. Omarchy shell plugin (only if Omarchy's config dir exists)
if [[ -n $PLUGIN_DIR ]]; then
  as_user mkdir -p "$(dirname "$PLUGIN_DIR")"
  as_user rm -rf "$PLUGIN_DIR"
  as_user cp -r "$SRC/omarchy-plugin/$PLUGIN_ID" "$PLUGIN_DIR"
  remove_legacy_link
  installed+=("$PLUGIN_DIR")
fi

echo
echo "installed:"
printf '  %s\n' "${installed[@]}"
echo
echo "ATK devices found (add any missing PID to the policy):"
if command -v lsusb >/dev/null; then
  lsusb -d 373b: 2>/dev/null || echo "  (none connected right now)"
else
  echo "  (lsusb not installed; run tools/verify.sh)"
fi
echo
echo "restart your browser, then open https://hub.atk.pro/"
