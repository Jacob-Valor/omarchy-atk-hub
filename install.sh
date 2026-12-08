#!/bin/bash
# omarchy:summary=Enable ATK peripherals (keyboard, mouse, 8K dongle) for WebHID/hub.atk.pro
# omarchy:requires-sudo=true
#
# Run as your user (`./install.sh`, escalates with sudo for /etc) or as
# `sudo ./install.sh`; either way the Omarchy plugin lands in your home.
# Device access (udev rule, WebHID policy) is set up by the plugin's own
# setup/atk-hub-setup, which takes the same options.

set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_SRC="$SRC/omarchy-plugin/jacob.atk-hub"
# shellcheck source=omarchy-plugin/jacob.atk-hub/setup/common.sh
source "$PLUGIN_SRC/setup/common.sh"

UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --no-policy|--with-shared-ids) ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help)
      echo "usage: install.sh [--no-policy] [--with-shared-ids] [--uninstall]"
      exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

require_linux

# The plugin goes to the invoking user's home, written as that user so
# nothing in $HOME ends up owned by root.
if (( EUID == 0 )); then
  TARGET_USER="${SUDO_USER:-}"
  [[ $TARGET_USER == root ]] && TARGET_USER=""
else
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

remove_legacy_link() {
  if [[ -n $LEGACY_PROBE_LINK && -L $LEGACY_PROBE_LINK ]]; then
    as_user rm -f "$LEGACY_PROBE_LINK"
  fi
}

# A plugin added with `omarchy plugin add` is a git checkout that Omarchy
# updates itself; this installer leaves it alone.
plugin_managed_by_omarchy() {
  [[ -n $PLUGIN_DIR && -d $PLUGIN_DIR/.git ]]
}

# 1. udev rule + WebHID policy (root)
"$PLUGIN_SRC/setup/atk-hub-setup" "$@"

if (( UNINSTALL )); then
  if plugin_managed_by_omarchy; then
    echo "plugin was added with omarchy plugin add; remove it with: omarchy plugin remove $PLUGIN_ID"
  elif [[ -n $PLUGIN_DIR ]]; then
    as_user rm -rf "$PLUGIN_DIR"
  fi
  remove_legacy_link
  exit 0
fi

# 2. Omarchy shell plugin (only if Omarchy's config dir exists)
if plugin_managed_by_omarchy; then
  echo "plugin: added with omarchy plugin add; update it with: omarchy plugin update $PLUGIN_ID"
elif [[ -n $PLUGIN_DIR ]]; then
  as_user mkdir -p "$(dirname "$PLUGIN_DIR")"
  as_user rm -rf "$PLUGIN_DIR"
  as_user cp -r "$PLUGIN_SRC" "$PLUGIN_DIR"
  remove_legacy_link
  echo "plugin: $PLUGIN_DIR"
fi

echo
echo "ATK devices found (add any missing PID to the policy):"
if command -v lsusb >/dev/null; then
  lsusb -d 373b: 2>/dev/null || echo "  (none connected right now)"
else
  echo "  (lsusb not installed; run tools/verify.sh)"
fi
