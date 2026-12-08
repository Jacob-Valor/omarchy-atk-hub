#!/usr/bin/env python3
"""Regenerate the ATK device catalog from the official hub (hub.atk.pro).

The hub's JavaScript holds one WebHID filter per supported device:

    {vendorId, productId, usagePage, usage, receiver:!0,
     custom:{name, title, ...}, boot:{vendorId, productId}}

grouped as {meta:{deviceType, solutionProvider}, filters:[...]}. Values are
often spread from shared objects ({...en, productId:4545}). This script
downloads every bundle chunk, resolves those objects, asks ATK's firmware
server (as the hub does) for the newest firmware of every device with a
firmware tag, and writes:

  omarchy-plugin/jacob.atk-hub/devices.json        catalog the panel's probe reads
and in omarchy-plugin/jacob.atk-hub/setup/, which atk-hub-setup installs:
  policies/atk-webhid.json                         WebHID policy (installed by default)
  policies/atk-webhid.with-shared-ids.json         ... plus SHARED_IDS (--with-shared-ids)
  rules/71-atk-hidraw.rules                        udev rule (installed by default)
  rules/71-atk-hidraw-shared.rules                 SHARED_IDS only (--with-shared-ids)

Before writing a fetched list it checks it: known devices present, a sane
count, no sharp drop from the current list. --force writes it anyway.

Usage:
  tools/sync-devices.py [--cache DIR] [--force]   fetch the live hub, regenerate all
  tools/sync-devices.py --render        regenerate policies + rules from devices.json
  tools/sync-devices.py --check         fail if policies/rules are out of date
"""

import argparse
import bisect
import collections
import concurrent.futures
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "omarchy-plugin" / "jacob.atk-hub"
CATALOG = PLUGIN / "devices.json"
POLICY = PLUGIN / "setup" / "policies" / "atk-webhid.json"
POLICY_SHARED = PLUGIN / "setup" / "policies" / "atk-webhid.with-shared-ids.json"
RULE = PLUGIN / "setup" / "rules" / "71-atk-hidraw.rules"
RULE_SHARED = PLUGIN / "setup" / "rules" / "71-atk-hidraw-shared.rules"

HUB = "https://hub.atk.pro/"
HUB_ORIGINS = ["https://hub.atk.pro", "https://hub.atkgear.com", "https://v3-hub.atk.store"]
# ATK's firmware server, as the hub asks it: /firmware/<vid>/<pid>/<firmwareMark>
FIRMWARE_API = "https://api-hub-cloud.atk.pro/firmware"
ATK_VENDOR = "373b"  # ATK's own vendor ID; other vendors are shared with other brands
# The hub's 0xFF05 usage-page category (monitors, tablets, glasses, speakers...)
# uses round placeholder product IDs with no hardware evidence; it is skipped.
PLACEHOLDER_USAGE_PAGE = 0xFF05
# VIA raw HID, which BITYUAN keyboards such as the ATK68 RX answer
VIA_USAGE_PAGE, VIA_USAGE = 0xFF60, 0x61
KINDS = {"KEYBOARD": "keyboard", "MOUSE": "mouse", "HEADSET": "headset", "KEYLINKER": "keylinker"}
# Devices confirmed on hardware but missing from the hub's table.
EXTRA = [
    # lsusb reports, e.g. https://github.com/GuilhermeDosSantosSantana/atk-hub-linux
    {"id": "373b:1216", "name": "ATK NK mouse NANO dongle", "kind": "receiver", "provider": ""},
]
# IDs that other hardware also uses, so they are granted only on request
# (install.sh --with-shared-ids). id -> why it is shared.
SHARED_IDS = {
    "1fc9:0021": "NXP's generic USB bootloader ID",
    "0c45:7040": "a Sonix ID that other Sonix-based keyboards can carry",
}

# A fetched list is refused (without --force) unless it passes these checks.
REQUIRED_IDS = {"373b:101b", "373b:1119", "373b:11c0"}  # verified on real hardware
MIN_DEVICES = 300
MAX_SHRINK = 0.10  # largest drop from the current list, as a fraction

NUM = r"0x[0-9a-fA-F]+|\d+(?:\.\d+)?(?:e\d+)?"
IDENT = r"[A-Za-z_$][\w$]*"
LITERAL = rf'"[^"]*"|{NUM}|!0|!1'
MEMBER = rf"{IDENT}\.\w+"  # an enum reference: n.PAW3950Ultra


def to_int(literal):
    return int(literal, 16) if literal.startswith("0x") else int(float(literal))


def top_level(body):
    """Object body with every nested {...} / [...] removed."""
    inner = body[1:-1]
    while True:
        reduced = re.sub(r"\{[^{}\[\]]*\}|\[[^{}\[\]]*\]", "", inner)
        if reduced == inner:
            return inner
        inner = reduced


class Bundle:
    """One JavaScript file; object literals are resolved within it."""

    def __init__(self, src):
        self.src = src
        self.defs = collections.defaultdict(list)  # name -> [(pos, object text)]
        for m in re.finditer(rf"(?<![\w$.])({IDENT})=\{{", src):
            body = self.block(m.end() - 1)
            if len(body) <= 3000:
                self.defs[m.group(1)].append((m.start(), body))
        self.def_pos = {name: [p for p, _ in lst] for name, lst in self.defs.items()}

    def block(self, i):
        """Text of the {...} or [...] opening at src[i]."""
        depth = 0
        for j in range(i, min(len(self.src), i + 20000)):
            c = self.src[j]
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    return self.src[i : j + 1]
        return self.src[i : i + 20000]

    def opener(self, i):
        """Index of the unmatched { or [ enclosing src[i]."""
        depth = 0
        for j in range(i, max(-1, i - 20000), -1):
            c = self.src[j]
            if c in "}]":
                depth += 1
            elif c in "{[":
                if depth == 0:
                    return j
                depth -= 1
        return None

    def child(self, start, key):
        """Index of the object value of `key` at the top level of the object at start."""
        body = self.block(start)
        depth = 0
        for j, c in enumerate(body):
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
            elif (
                depth == 1
                and body.startswith(key + ":{", j)
                and not (body[j - 1].isalnum() or body[j - 1] in "_$")
            ):
                return start + j + len(key) + 1
        return None

    def var(self, name, pos):
        """Text of the nearest definition of `name` before pos."""
        i = bisect.bisect_left(self.def_pos.get(name, []), pos)
        return self.defs[name][i - 1][1] if i else ""

    def field(self, body, key, pos, depth=0, value=LITERAL):
        """Value of `key` in an object, following ...spreads: a literal, or with
        value=MEMBER the member name of an enum reference (sensor:n.PAW3395)."""
        flat = top_level(body)
        m = re.search(rf"(?<![\w$]){key}:({value})", flat)
        if m:
            found = m.group(1).strip('"')
            return found.rpartition(".")[2] if value == MEMBER else found
        found_value = None
        if depth < 3:
            for name in re.findall(rf"\.\.\.({IDENT})", flat):
                found = self.field(self.var(name, pos), key, pos, depth + 1, value)
                if found is not None:
                    found_value = found  # later spreads win, as in JavaScript
        return found_value

    def group_meta(self, start):
        """(deviceType, solutionProvider, exact) of the filter at start. exact:
        read from the group holding it; otherwise guessed from the nearest
        group before it in the code, which a group-read value always beats."""
        array = self.opener(start - 1)
        if array is not None and self.src.endswith("filters:", 0, array):
            group = self.opener(array - 1)
            meta = self.child(group, "meta") if group is not None else None
            if meta is not None:
                text = self.block(meta)
                kind = re.search(rf"deviceType:{IDENT}\.(\w+)", text)
                prov = re.search(rf"solutionProvider:{IDENT}\.(\w+)", text)
                return (kind and kind.group(1)), (prov and prov.group(1)), True
        before = self.src[max(0, start - 6000) : start]
        kinds = re.findall(rf"deviceType:{IDENT}\.(\w+)", before)
        provs = re.findall(rf"solutionProvider:{IDENT}\.(\w+)", before)
        return (kinds[-1] if kinds else None), (provs[-1] if provs else None), False

    def elements(self, array_start):
        """Start index of each object element of the [...] at array_start."""
        body = self.block(array_start)
        depth = 0
        for j, c in enumerate(body):
            if c in "{[":
                depth += 1
                if depth == 2 and c == "{":
                    yield array_start + j
            elif c in "}]":
                depth -= 1

    def filters(self):
        """Yield one dict per device filter in this file: every object with a
        literal productId, and every element of a `filters:[...]` list (those
        may take productId from a spread, as in {...mo, custom:{...}})."""
        starts = set()
        for m in re.finditer(rf"productId:(?:{NUM})", self.src):
            start = self.opener(m.start())
            if start is not None and self.src[start] == "{":
                starts.add(start)
        for m in re.finditer(r"(?<![\w$])filters:\[", self.src):
            starts.update(self.elements(m.end() - 1))
        for start in sorted(starts):
            f = self.filter_at(start)
            if f:
                yield f

    def filter_at(self, start):
        body = self.block(start)
        custom = self.child(start, "custom")
        pid = self.field(body, "productId", start)
        vid = self.field(body, "vendorId", start)
        if custom is None or pid is None or vid is None:
            return None
        custom_body = self.block(custom)
        names = [self.field(custom_body, k, start) for k in ("title", "name")]
        boot = None
        boot_at = self.child(start, "boot")
        if boot_at is not None:
            boot_body = self.block(boot_at)
            bpid = self.field(boot_body, "productId", start)
            bvid = self.field(boot_body, "vendorId", start) or vid
            if bpid is not None:
                boot = f"{to_int(bvid):04x}:{to_int(bpid):04x}"
        usage_page = self.field(body, "usagePage", start)
        usage = self.field(body, "usage", start)
        kind, provider, exact = self.group_meta(start)
        return {
            "id": f"{to_int(vid):04x}:{to_int(pid):04x}",
            "names": [n for n in names if n],
            "kind": kind,
            "provider": provider,
            "exact": exact,
            "receiver": self.field(body, "receiver", start) == "!0",
            "is_boot": self.field(custom_body, "isBoot", start) == "!0",
            "boot": boot,
            "placeholder": usage_page is not None and to_int(usage_page) == PLACEHOLDER_USAGE_PAGE,
            # mice: the sensor decides how DPI is stored; the CID/MID pair is how
            # a receiver says which mouse it is paired with
            "sensor": self.field(custom_body, "sensor", start, value=MEMBER),
            "cid_mid": self.field(custom_body, "mouseCidMid", start),
            "no_show_power": self.field(custom_body, "noShowPower", start) == "!0",
            "firmware_mark": self.field(custom_body, "firmwareMark", start),
            # keyboards answering VIA raw HID (usage page 0xFF60, usage 0x61)
            "via": usage_page is not None
            and to_int(usage_page) == VIA_USAGE_PAGE
            and usage is not None
            and to_int(usage) == VIA_USAGE,
        }


def name_key(name):
    return re.sub(r"\s+", "", name).lower()


def good_name(name):
    return re.search(r"[A-Za-z]", name) and not name.endswith(":") and len(name) <= 48


def build_catalog(sources):
    """Merge the filters of every bundle file into the catalog's device list."""
    merged = {}
    for src in sources:
        for f in Bundle(src).filters():
            d = merged.setdefault(
                f["id"],
                {
                    "names": [],
                    "kinds": collections.Counter(),
                    "providers": collections.Counter(),
                    "receiver": False,
                    "boot": set(),
                    "placeholder": True,
                    "is_boot": True,
                    "sensors": collections.Counter(),
                    "cid_mids": collections.Counter(),
                    "no_show_power": False,
                    "via": False,
                    "marks": collections.Counter(),
                },
            )
            for n in f["names"]:
                n = " ".join(n.split())
                # "ATK68 RX" and "ATK68RX" are one name
                if good_name(n) and name_key(n) not in map(name_key, d["names"]):
                    d["names"].append(n)
            # one vote read from the device's own group outweighs any guesses
            weight = 1000 if f["exact"] else 1
            if f["kind"]:
                d["kinds"][f["kind"]] += weight
            if f["provider"]:
                d["providers"][f["provider"]] += weight
            d["receiver"] |= f["receiver"]
            if f["boot"] and f["boot"] != f["id"]:
                d["boot"].add(f["boot"])
            d["placeholder"] &= f["placeholder"]
            d["is_boot"] &= f["is_boot"]
            if f["sensor"]:
                d["sensors"][f["sensor"]] += 1
            if f["cid_mid"]:
                d["cid_mids"][f["cid_mid"]] += 1
            d["no_show_power"] |= f["no_show_power"]
            d["via"] |= f["via"]
            if f["firmware_mark"]:
                d["marks"][f["firmware_mark"]] += 1

    # A boot-mode entry of its own ("ATK Headset (Boot Mode)") that is also some
    # device's bootloader belongs to that device: the probe names it from there.
    boot_ids = {b for d in merged.values() for b in d["boot"]}

    devices = []
    for dev_id, d in sorted(merged.items()):
        if d["placeholder"] or (d["is_boot"] and dev_id in boot_ids):
            continue
        if d["receiver"]:
            kind = "receiver"
        elif d["kinds"]:
            kind = KINDS.get(d["kinds"].most_common(1)[0][0], "device")
        else:
            kind = "device"
        device = {
            "id": dev_id,
            "name": " / ".join(d["names"][:3]) or f"ATK device {dev_id}",
            "kind": kind,
            "provider": d["providers"].most_common(1)[0][0].lower() if d["providers"] else "",
            "boot": sorted(d["boot"]),
        }
        # only where the hub says so, to keep the catalog small
        if d["sensors"]:
            device["sensor"] = d["sensors"].most_common(1)[0][0]
        if d["cid_mids"]:
            device["cidMid"] = d["cid_mids"].most_common(1)[0][0]
        if d["no_show_power"]:
            device["noShowPower"] = True
        if d["via"] and kind == "keyboard":
            device["via"] = True
        # the tag the firmware server knows the device by ("a9", "atk68rx")
        if d["marks"]:
            device["firmwareMark"] = d["marks"].most_common(1)[0][0]
        devices.append(device)
    known = {d["id"] for d in devices}
    devices += [dict(e, boot=[]) for e in EXTRA if e["id"] not in known]
    return sorted(devices, key=lambda d: d["id"])


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (omarchy-atk-hub)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def download_bundle(cache):
    """(hub version, [file texts]) of the live hub, crawling lazy chunks."""
    html = fetch(HUB)
    m = re.search(r'src="(https://[^"]+/production/([\d.]+)/static/)(index-[\w-]+\.js)"', html)
    if not m:
        sys.exit("sync-devices: hub page changed, no index-*.js script found")
    base, version, entry = m.groups()
    files, skipped, queue = {}, set(), [entry]
    while queue:
        name = queue.pop()
        if name in files or name in skipped:
            continue
        cached = cache / name if cache else None
        if cached and cached.exists():
            text = cached.read_text("utf-8", "replace")
        else:
            try:
                text = fetch(base + name)
            except urllib.error.HTTPError as e:
                # "./gif.js" in the hub is a script loaded from the page root,
                # not a chunk: a reference that isn't in the bundle is skipped,
                # the entry itself is not
                if e.code != 404 or name == entry:
                    raise
                skipped.add(name)
                continue
            if cached:
                cached.write_text(text, "utf-8")
        files[name] = text
        queue += [n for n in re.findall(r'"\./([\w.-]+\.js)"', text) if n not in files]
    print(f"hub {version}: {len(files)} files", file=sys.stderr)
    return version, [files[n] for n in sorted(files)]


def latest_firmware(dev_id, mark):
    """The newest firmware version ATK's server lists for a device ("3.01"), or
    None when it lists none."""
    vid, pid = (int(part, 16) for part in dev_id.split(":"))
    reply = json.loads(fetch(f"{FIRMWARE_API}/{vid}/{pid}/{urllib.parse.quote(mark, safe='')}"))
    data = reply.get("data") if isinstance(reply, dict) else None
    version = data.get("version") if isinstance(data, dict) else None
    return str(version) if version else None


def add_latest_firmware(devices, previous):
    """Set latestFw on every device with a firmware tag; the number set. When
    the server can't be asked about a device, its previous value stays."""
    before = {d["id"]: d.get("latestFw") for d in previous}
    marked = [d for d in devices if d.get("firmwareMark")]

    def look_up(d):
        try:
            return latest_firmware(d["id"], d["firmwareMark"])
        except (OSError, ValueError):  # unreachable, HTTP error, not JSON
            return before.get(d["id"])

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for d, version in zip(marked, pool.map(look_up, marked), strict=True):
            if version:
                d["latestFw"] = version
    return sum(1 for d in devices if d.get("latestFw"))


def render_catalog(version, devices):
    rows = ",\n".join("  " + json.dumps(d, ensure_ascii=False) for d in devices)
    return f'{{\n "hub": "{version}",\n "devices": [\n{rows}\n ]\n}}\n'


def all_ids(devices):
    return sorted({d["id"] for d in devices} | {b for d in devices for b in d["boot"]})


def id_names(devices):
    names = {d["id"]: d["name"] for d in devices}
    for d in devices:
        for b in d["boot"]:
            names.setdefault(b, f"{d['name']} (bootloader)")
    return names


def render_policy(devices, with_shared):
    ids = [i for i in all_ids(devices) if with_shared or i not in SHARED_IDS]
    rows = ",\n".join(
        f'        {{ "vendor_id": {int(v, 16)}, "product_id": {int(p, 16)} }}'
        for v, p in (i.split(":") for i in ids)
    )
    urls = ", ".join(f'"{u}"' for u in HUB_ORIGINS)
    return (
        '{\n  "WebHidAllowDevicesForUrls": [\n    {\n'
        f'      "urls": [{urls}],\n      "devices": [\n{rows}\n      ]\n    }}\n  ]\n}}\n'
    )


def rule_line(dev_id, name):
    vid, pid = dev_id.split(":")
    return [
        f"# {name}",
        f'SUBSYSTEM=="hidraw", ATTRS{{idVendor}}=="{vid}", ATTRS{{idProduct}}=="{pid}", '
        'MODE="0660", TAG+="uaccess"',
    ]


RULE_HEADER = [
    "# Generated by tools/sync-devices.py from devices.json; do not edit.",
    "# uaccess is processed by 73-seat-late.rules, so this file must sort BEFORE 73:",
    "# a 99- rule would set the tag after ACLs were applied and grant nothing.",
]


def render_rule(devices):
    names = id_names(devices)
    lines = [
        "# ATK peripherals: hidraw access for the logged-in seat user.",
        *RULE_HEADER,
        "",
        f"# Vendor {ATK_VENDOR} is ATK's own: every device.",
        f'SUBSYSTEM=="hidraw", ATTRS{{idVendor}}=="{ATK_VENDOR}", MODE="0660", TAG+="uaccess"',
        "",
        "# Vendor IDs shared with other brands: only the listed ATK products.",
        "# IDs other hardware also uses are in 71-atk-hidraw-shared.rules (opt-in).",
    ]
    for dev_id in all_ids(devices):
        if not dev_id.startswith(ATK_VENDOR + ":") and dev_id not in SHARED_IDS:
            lines += rule_line(dev_id, names[dev_id])
    return "\n".join(lines) + "\n"


def render_shared_rule(devices):
    names = id_names(devices)
    lines = [
        "# ATK peripherals on IDs that other hardware also uses; installed only by",
        "# install.sh --with-shared-ids.",
        *RULE_HEADER,
    ]
    for dev_id in all_ids(devices):
        if dev_id in SHARED_IDS:
            lines += ["", f"# shared: {SHARED_IDS[dev_id]}", *rule_line(dev_id, names[dev_id])]
    return "\n".join(lines) + "\n"


def sanity_problems(devices, previous):
    """Reasons a freshly fetched list looks broken; empty when it looks fine."""
    ids = {d["id"] for d in devices}
    problems = []
    missing = sorted(REQUIRED_IDS - ids)
    if missing:
        problems.append(f"known devices missing: {', '.join(missing)}")
    if len(devices) < MIN_DEVICES:
        problems.append(f"only {len(devices)} devices, expected at least {MIN_DEVICES}")
    if previous and len(devices) < len(previous) * (1 - MAX_SHRINK):
        problems.append(f"list shrank from {len(previous)} to {len(devices)} devices")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="regenerate policies + rules only")
    mode.add_argument("--check", action="store_true", help="fail if policies/rules are stale")
    ap.add_argument("--cache", type=Path, help="directory to cache downloaded bundle files")
    ap.add_argument("--force", action="store_true", help="write a fetched list that fails checks")
    args = ap.parse_args()

    if args.render or args.check:
        devices = json.loads(CATALOG.read_text())["devices"]
    else:
        if args.cache:
            args.cache.mkdir(parents=True, exist_ok=True)
        version, sources = download_bundle(args.cache)
        devices = build_catalog(sources)
        previous = json.loads(CATALOG.read_text())["devices"] if CATALOG.exists() else []
        problems = sanity_problems(devices, previous)
        if problems and not args.force:
            print("sync-devices: not writing the fetched list; the hub's code may have changed:")
            for p in problems:
                print(f"  - {p}")
            print("Check tools/sync-devices.py against the hub, or rerun with --force.")
            sys.exit(1)
        old, new = {d["id"] for d in previous}, {d["id"] for d in devices}
        print(f"{len(new - old)} added, {len(old - new)} removed")
        found = add_latest_firmware(devices, previous)
        print(f"newest firmware known for {found} devices")
        CATALOG.write_text(render_catalog(version, devices))

    outputs = {
        POLICY: render_policy(devices, with_shared=False),
        POLICY_SHARED: render_policy(devices, with_shared=True),
        RULE: render_rule(devices),
        RULE_SHARED: render_shared_rule(devices),
    }
    if args.check:
        stale = [p for p, text in outputs.items() if not p.exists() or p.read_text() != text]
        for p in stale:
            print(f"{p.relative_to(ROOT)} is out of date: run tools/sync-devices.py --render")
        sys.exit(1 if stale else 0)
    for path, text in outputs.items():
        path.write_text(text)
    kinds = collections.Counter(d["kind"] for d in devices)
    print(f"{len(devices)} devices ({dict(kinds)}), {len(all_ids(devices))} policy IDs")


if __name__ == "__main__":
    main()
