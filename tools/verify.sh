#!/bin/bash
# omarchy:summary=Verify ATK hidraw ACLs, udev rule and WebHID policy state
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=omarchy-plugin/jacob.atk-hub/setup/common.sh
source "$ROOT/omarchy-plugin/jacob.atk-hub/setup/common.sh"
require_linux

PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }
skip() { echo "SKIP: $1"; }

ME="$(id -un)"

# 1. udev rule installed (and the opt-in rule for shared IDs, if chosen)
if [[ -f $RULE_DST ]]; then
  ok "udev rule installed"
else
  bad "udev rule missing ($RULE_DST) — run ./install.sh"
fi
if [[ -f $RULE_SHARED_DST ]]; then
  echo "INFO: shared IDs enabled ($RULE_SHARED_DST, from --with-shared-ids)"
fi

# 2. every ATK hidraw node is tagged uaccess and grants the current user rw.
# ATK nodes: vendor 373b, plus the exact IDs the installed rules list (the
# repo's rule when nothing is installed yet), so other brands' devices that
# share an opt-in ID are not counted unless that opt-in is installed.
rule_files=()
for f in "$RULE_DST" "$RULE_SHARED_DST"; do [[ -f $f ]] && rule_files+=("$f"); done
(( ${#rule_files[@]} )) || rule_files=("$ROOT/omarchy-plugin/jacob.atk-hub/setup/rules/71-atk-hidraw.rules")
mapfile -t LISTED_IDS < <(sed -nE \
  's/.*idVendor\}=="([0-9a-f]{4})", ATTRS\{idProduct\}=="([0-9a-f]{4})".*/\1:\2/p' \
  "${rule_files[@]}")
is_atk() {
  local id
  [[ ${1%%:*} == 373b ]] && return 0
  for id in "${LISTED_IDS[@]}"; do [[ $id == "$1" ]] && return 0; done
  return 1
}

found=0
for dev in /sys/class/hidraw/hidraw*; do
  [[ -r $dev/device/uevent ]] || continue
  hid="$(sed -n 's/^HID_ID=//p' "$dev/device/uevent")"   # 0003:0000373B:000011C0
  [[ ${#hid} -eq 22 ]] || continue
  id="${hid:9:4}:${hid:18:4}"
  is_atk "${id,,}" || continue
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
