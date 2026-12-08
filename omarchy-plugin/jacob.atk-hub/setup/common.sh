# shellcheck shell=bash
# Chromium-based browsers that read managed policies: "<command>:<policy dir>".
# Sourced by atk-hub-setup, install.sh, tools/verify.sh and tools/report.sh.
BROWSER_POLICIES=(
  "google-chrome-stable:/etc/opt/chrome/policies/managed"
  "chromium:/etc/chromium/policies/managed"
  "brave:/etc/brave/policies/managed"
  "microsoft-edge-stable:/etc/opt/edge/policies/managed"
)
POLICY_FILE=atk-webhid.json                      # name in the browsers' policy dirs
POLICY_SHARED_SRC=atk-webhid.with-shared-ids.json # policies/ file used with --with-shared-ids
RULE_DST=/etc/udev/rules.d/71-atk-hidraw.rules
RULE_SHARED_DST=/etc/udev/rules.d/71-atk-hidraw-shared.rules
PLUGIN_ID=jacob.atk-hub

# udev, hidraw and the policy paths are Linux-only.
require_linux() {
  if [[ $(uname -s) != Linux ]]; then
    echo "atk-hub only works on Linux (this is $(uname -s)); run it on your Omarchy machine" >&2
    exit 1
  fi
}
