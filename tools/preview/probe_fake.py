"""Run the real atk-hub-probe against a fake /sys/class/hidraw and /dev.

Usage: probe_fake.py SCENARIO   (prints the probe's JSON, like the real thing)
Used by render.py so the preview exercises probe -> JSON -> panel end to end.
"""

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PROBE = Path(__file__).resolve().parents[2] / "omarchy-plugin" / "jacob.atk-hub" / "atk-hub-probe"
_loader = importlib.machinery.SourceFileLoader("atk_hub_probe", str(PROBE))
probe = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(probe)

KEYBOARD = "0003:0000373B:000011C0"
BOOTLOADER = "0003:0000373B:00002177"
DONGLE = "0003:0000373B:0000101B"
A9_WIRED = "0003:0000373B:00001119"
FOREIGN = "0003:0000046D:0000C52B"  # another brand's receiver: must be ignored
# the keyboard's VIA interface (usage page 0xFF60, usage 0x61), and its answer
# to the firmware question: V2.10, the newest devices.json knows for the ATK68 RX
VIA_DESCRIPTOR = bytes.fromhex("0660ff0961a1010962150026ff00950875088102c0")


def via_firmware(major, minor):
    return bytes([0x02, 0x96, 0x00, 0x00, 0x00, major, minor]) + bytes(25)


VIA_FIRMWARE = via_firmware(0x02, 0x10)


def reply(cmd, a, b=0):
    return bytes([8, cmd, 0, 0, 0, 2, a, b] + [0] * 9)


def flash_reply(data):
    return bytes([8, probe.CMD_READ_FLASH, 0, 0, 0, len(data)] + data + [0] * (11 - len(data)))


def settings_reply(rate, stages, stage):
    """Memory-read reply: polling rate code, DPI stage count, current stage, each
    as a value/check pair."""
    data = []
    for value in (rate, stages, stage):
        data += [value, (0x55 - value) & 0xFF]
    return flash_reply(data)


def stage(x, y, ex):
    return [x, y, ex, (0x55 - x - y - ex) & 0xFF]


def mouse(node, fw=None, battery=0, charging=0, wired=False):
    """CompX replies; fw=None means the mouse is asleep. Awake, it is an A9
    Ultra at 8000 Hz on DPI stage 2 of 6, 1600 DPI (stage 1: 800)."""
    replies = {}
    if not wired:
        replies[(node, probe.CMD_DONGLE_FW)] = reply(probe.CMD_DONGLE_FW, 0x02, 0x16)
        replies[(node, probe.CMD_MOUSE_ONLINE)] = reply(
            probe.CMD_MOUSE_ONLINE, 0 if fw is None else 1
        )
    if fw is not None:
        replies[(node, probe.CMD_MOUSE_FW)] = reply(probe.CMD_MOUSE_FW, *fw)
        replies[(node, probe.CMD_MOUSE_BATTERY)] = reply(probe.CMD_MOUSE_BATTERY, battery, charging)
        replies[(node, probe.CMD_WHO)] = reply(probe.CMD_WHO, 2, 87)
        replies[(node, probe.CMD_READ_FLASH, 0x0000)] = settings_reply(0x40, 6, 1)
        replies[(node, probe.CMD_READ_FLASH, 0x000C)] = flash_reply(
            stage(79, 79, 0) + stage(159, 159, 0)
        )
    return replies


RW, NO_ACCESS = 0o600, 0o000
# name -> ({hidraw node: (HID_ID, mode)}, replies by (node, command))
SCENARIOS = {
    "update": (
        {
            "hidraw0": (FOREIGN, RW),
            "hidraw3": (KEYBOARD, RW),
            "hidraw4": (DONGLE, RW),
            "hidraw5": (DONGLE, RW),
        },
        mouse("hidraw5", (3, 0), 80),  # the receiver's second interface answers
    ),
    "asleep": ({"hidraw3": (KEYBOARD, RW), "hidraw4": (DONGLE, RW)}, mouse("hidraw4")),
    "denied": ({"hidraw3": (KEYBOARD, RW), "hidraw4": (DONGLE, NO_ACCESS)}, mouse("hidraw4")),
    "flashing": (
        {"hidraw3": (BOOTLOADER, RW), "hidraw4": (DONGLE, RW)},
        mouse("hidraw4", (3, 1), 9),
    ),
    "empty": ({"hidraw0": (FOREIGN, RW)}, {}),
    # 15% but charging: shows "charging", sends no low-battery notification
    "charging": (
        {"hidraw3": (KEYBOARD, RW), "hidraw4": (DONGLE, RW)},
        mouse("hidraw4", (3, 1), 15, charging=1),
    ),
    # added with omarchy plugin add, setup not run yet: no rule, no access
    "notsetup": ({"hidraw3": (KEYBOARD, NO_ACCESS), "hidraw4": (DONGLE, NO_ACCESS)}, {}),
    # the A9 Ultra on its cable, charging
    "wired": (
        {"hidraw3": (KEYBOARD, RW), "hidraw6": (A9_WIRED, RW)},
        mouse("hidraw6", (3, 1), 64, charging=1, wired=True),
    ),
    # the keyboard on V2.05 while 2.10 is out; the mouse asleep
    "kbupdate": (
        {"hidraw3": (KEYBOARD, RW), "hidraw4": (DONGLE, RW)},
        {**mouse("hidraw4"), ("hidraw3", "via"): via_firmware(0x02, 0x05)},
    ),
}
# scenarios without the udev rule installed
NOT_SET_UP = {"notsetup"}


def main(name):
    if name == "broken":  # a crashing probe: the panel must say so
        print("Traceback (most recent call last): ...")
        return 1
    nodes, replies = SCENARIOS[name]
    tmp = tempfile.mkdtemp()
    probe.SYSFS, probe.DEV = os.path.join(tmp, "sys"), os.path.join(tmp, "dev")
    os.makedirs(probe.DEV)
    probe.RULE_INSTALLED = os.path.join(tmp, "71-atk-hidraw.rules")
    if name not in NOT_SET_UP:
        open(probe.RULE_INSTALLED, "w").close()
    for node, (hid_id, mode) in nodes.items():
        os.makedirs(os.path.join(probe.SYSFS, node, "device"))
        with open(os.path.join(probe.SYSFS, node, "device", "uevent"), "w") as f:
            f.write(f"HID_ID={hid_id}\n")
        if hid_id == KEYBOARD:  # its VIA interface
            with open(os.path.join(probe.SYSFS, node, "device", "report_descriptor"), "wb") as f:
                f.write(VIA_DESCRIPTOR)
        path = os.path.join(probe.DEV, node)
        open(path, "w").close()
        os.chmod(path, mode)

    def accessible(path):
        return os.access(path, os.R_OK | os.W_OK)  # as os.open fails without the ACL

    def fake_query(path, cmd, addr=0, length=0, timeout=1.0):
        if not accessible(path):
            return None
        node = os.path.basename(path)
        return replies.get((node, cmd, addr), replies.get((node, cmd)))

    def fake_via_query(path, timeout=1.0):
        if not accessible(path):
            return None
        return replies.get((os.path.basename(path), "via"), VIA_FIRMWARE)

    probe.query, probe.via_query = fake_query, fake_via_query
    print(json.dumps(probe.probe()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
