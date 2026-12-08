#!/bin/bash
# omarchy:summary=Verify ATK hidraw ACLs, udev rule and WebHID policy state
set -euo pipefail

# shellcheck source=lib/browsers.sh
source "$(cd "$(dirname "$0")/.." && pwd)/lib/browsers.sh"
require_linux

PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }
skip() { echo "SKIP: $1"; }

ME="$(id -un)"

# 1. udev rule installed
if [[ -f $RULE_DST ]]; then
  ok "udev rule installed"
else
  bad "udev rule missing ($RULE_DST) — run ./install.sh"
fi

# 2. every ATK hidraw node is tagged uaccess and grants the current user rw
found=0
for dev in /sys/class/hidraw/hidraw*; do
  [[ -r $dev/device/uevent ]] || continue
  grep -q '^HID_ID=0003:0000373B:' "$dev/device/uevent" || continue
  found=1
  node="$(basename "$dev")"
  tags="$(udevadm info "/dev/$node" 2>/dev/null || true)"
  if [[ $tags == *uaccess* ]]; then
    ok "$node has uaccess tag"
  else
    bad "$node missing uaccess tag — run: sudo udevadm control --reload-rules && sudo udevadm trigger --action=change --subsystem-match=hidraw"
  fi
  acl="$(getfacl -p "/dev/$node" 2>/dev/null || true)"
  if [[ $acl == *"user:$ME:rw"* ]]; then
    ok "$node ACL grants $ME"
  else
    bad "$node ACL missing for $ME (is this the active seat session?)"
  fi
done
(( found )) || skip "no ATK hidraw node present"

# 3. WebHID policies for installed browsers
for entry in "${BROWSER_POLICIES[@]}"; do
  cmd="${entry%%:*}"
  policy="${entry#*:}/$POLICY_FILE"
  if [[ ! -f $policy ]]; then
    if command -v "$cmd" >/dev/null; then
      skip "$policy not installed — $cmd will show the WebHID chooser"
    fi
    continue
  fi
  if ! command -v jq >/dev/null; then
    skip "$policy present (install jq to validate it)"
  elif jq -e '.WebHidAllowDevicesForUrls[0].devices | length > 0' "$policy" >/dev/null 2>&1; then
    ok "policy valid: $policy"
  else
    bad "policy invalid: $policy"
  fi
done

# 4. connected ATK devices
if command -v lsusb >/dev/null; then
  out="$(lsusb -d 373b: 2>/dev/null || true)"
  if [[ -n $out ]]; then
    ok "ATK devices connected:"
    while IFS= read -r line; do echo "      $line"; done <<<"$out"
  else
    skip "no ATK device connected right now"
  fi
fi

echo
echo "$PASS passed, $FAIL failed"
exit $((FAIL > 0))
