"""Probe tests against a fake /sys/class/hidraw, /dev and catalog; no hardware.

Run: python3 -m unittest discover -s tests
"""

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True  # keep __pycache__ out of the shipped plugin dir

PROBE = os.path.join(
    os.path.dirname(__file__), "..", "omarchy-plugin", "jacob.atk-hub", "atk-hub-probe"
)
_loader = importlib.machinery.SourceFileLoader("atk_hub_probe", PROBE)
probe = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(probe)

FOREIGN = "0003:0000046D:0000C52B"  # Logitech receiver
DONGLE = "0003:0000373B:0000101B"
OTHER_DONGLE = "0003:0000373B:0000111A"
KEYBOARD = "0003:0000373B:000011C0"
BOOTLOADER = "0003:0000373B:00002177"
SHARED_VENDOR = "0003:00003554:0000F58C"  # CompX vendor ID, listed ATK product
SHARED_UNLISTED = "0003:00003554:0000F001"  # CompX vendor ID, another brand
UNKNOWN_ATK = "0003:0000373B:00009999"

CATALOG = {
    "hub": "test",
    "devices": [
        {
            "id": "373b:101b",
            "name": "ATK Mouse 8K Dongle",
            "kind": "receiver",
            "provider": "compx",
            "boot": [],
        },
        {
            "id": "373b:111a",
            "name": "Wireless mouse -8K NANO dongle",
            "kind": "receiver",
            "provider": "compx",
            "boot": [],
        },
        {
            "id": "373b:11c0",
            "name": "ATK68 RX",
            "kind": "keyboard",
            "provider": "bityuan",
            "boot": ["373b:2177"],
        },
        {"id": "3554:f58c", "name": "VXE R1 PRO", "kind": "mouse", "provider": "compx", "boot": []},
        # two models that share one bootloader ID
        {
            "id": "373b:1254",
            "name": "ATK RS8 Neo",
            "kind": "keyboard",
            "provider": "",
            "boot": ["373b:21be"],
        },
        {
            "id": "373b:126a",
            "name": "RS 63 Air",
            "kind": "keyboard",
            "provider": "",
            "boot": ["373b:21bd", "373b:21be"],
        },
    ],
}


def reply(cmd, b6, b7=0):
    return bytes([8, cmd, 0, 0, 0, 2, b6, b7] + [0] * 9)


def awake_mouse(node, fw, battery):
    return {
        (node, probe.CMD_DONGLE_FW): reply(probe.CMD_DONGLE_FW, 2, 16),
        (node, probe.CMD_MOUSE_ONLINE): reply(probe.CMD_MOUSE_ONLINE, 1),
        (node, probe.CMD_MOUSE_FW): reply(probe.CMD_MOUSE_FW, *fw),
        (node, probe.CMD_MOUSE_BATTERY): reply(probe.CMD_MOUSE_BATTERY, battery),
    }


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sysfs = os.path.join(self.tmp.name, "sys")
        self.dev = os.path.join(self.tmp.name, "dev")
        os.makedirs(self.dev)
        catalog = os.path.join(self.tmp.name, "devices.json")
        with open(catalog, "w") as f:
            json.dump(CATALOG, f)
        self.replies = {}
        self.queried = set()

        def fake_query(path, cmd, timeout=1.0):
            node = os.path.basename(path)
            self.queried.add(node)
            return self.replies.get((node, cmd))

        self._saved = (probe.SYSFS, probe.DEV, probe.CATALOG, probe.query)
        probe.SYSFS, probe.DEV, probe.CATALOG, probe.query = (
            self.sysfs,
            self.dev,
            catalog,
            fake_query,
        )

    def tearDown(self):
        probe.SYSFS, probe.DEV, probe.CATALOG, probe.query = self._saved
        self.tmp.cleanup()

    def add(self, node, hid_id, mode=0o600):
        os.makedirs(os.path.join(self.sysfs, node, "device"))
        with open(os.path.join(self.sysfs, node, "device", "uevent"), "w") as f:
            f.write(f"DRIVER=hid-generic\nHID_ID={hid_id}\nHID_NAME=x\n")
        path = os.path.join(self.dev, node)
        open(path, "w").close()
        os.chmod(path, mode)

    def devices(self, state=None):
        state = state or probe.probe()
        return {d["id"]: d for d in state["devices"]}

    def test_ignores_devices_of_other_brands(self):
        self.add("hidraw0", FOREIGN)
        self.add("hidraw1", SHARED_UNLISTED)
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.assertEqual(list(self.devices()), ["373b:101b"])
        self.assertEqual(self.queried, {"hidraw4"})

    def test_nothing_connected(self):
        self.add("hidraw0", FOREIGN)
        state = probe.probe()
        self.assertEqual(state["devices"], [])
        self.assertIs(state["updateAvailable"], False)

    def test_listed_product_of_shared_vendor_is_recognised(self):
        self.add("hidraw2", SHARED_VENDOR)
        d = self.devices()["3554:f58c"]
        self.assertEqual((d["name"], d["kind"], d["state"]), ("VXE R1 PRO", "mouse", "connected"))

    def test_unknown_atk_product_is_listed_generically(self):
        self.add("hidraw2", UNKNOWN_ATK)
        d = self.devices()["373b:9999"]
        self.assertEqual((d["name"], d["kind"]), ("ATK device 373b:9999", "device"))

    def test_keyboard_is_named_and_never_queried(self):
        self.add("hidraw3", KEYBOARD)
        self.add("hidraw4", KEYBOARD)  # second interface of the same keyboard
        state = probe.probe()
        self.assertEqual([d["name"] for d in state["devices"]], ["ATK68 RX"])
        self.assertEqual(self.queried, set())
        self.assertIs(state["updateAvailable"], False)

    def test_bootloader_is_reported_as_its_device(self):
        self.add("hidraw3", BOOTLOADER)
        d = self.devices()["373b:2177"]
        self.assertEqual((d["name"], d["state"]), ("ATK68 RX", "bootloader"))

    def test_shared_bootloader_names_every_model_it_serves(self):
        self.add("hidraw3", "0003:0000373B:000021BE")
        d = self.devices()["373b:21be"]
        self.assertEqual((d["name"], d["state"]), ("ATK RS8 Neo / RS 63 Air", "bootloader"))

    def test_unreadable_node_reports_denied(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores file modes")
        self.add("hidraw3", KEYBOARD, mode=0o000)
        self.assertEqual(probe.probe()["access"], "denied")

    def test_receiver_with_mouse_asleep(self):
        self.add("hidraw4", DONGLE)
        self.replies = {
            ("hidraw4", probe.CMD_DONGLE_FW): reply(probe.CMD_DONGLE_FW, 2, 16),
            ("hidraw4", probe.CMD_MOUSE_ONLINE): reply(probe.CMD_MOUSE_ONLINE, 0),
        }
        d = self.devices()["373b:101b"]
        self.assertEqual((d["receiverFw"], d["mouseState"], d["mouseFw"]), ("V2.16", "asleep", ""))

    def test_old_mouse_firmware_flags_update(self):
        # the receiver's second interface is the one that answers
        self.add("hidraw4", DONGLE)
        self.add("hidraw5", DONGLE)
        self.replies = awake_mouse("hidraw5", (3, 0), 9)
        state = probe.probe()
        d = self.devices(state)["373b:101b"]
        self.assertEqual(
            (d["mouseState"], d["mouseFw"], d["mouseLatestFw"], d["battery"]),
            ("awake", "V3.00", "V3.01", 9),
        )
        self.assertIs(d["mouseUpdate"], True)
        self.assertIs(state["updateAvailable"], True)

    def test_current_mouse_firmware_no_update(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", probe.LATEST_MOUSE_FW["373b:101b"], 80)
        state = probe.probe()
        self.assertIs(state["updateAvailable"], False)
        self.assertEqual(self.devices(state)["373b:101b"]["battery"], 80)

    def test_receiver_without_known_latest_never_flags_update(self):
        self.add("hidraw6", OTHER_DONGLE)
        self.replies = awake_mouse("hidraw6", (1, 0), 50)
        state = probe.probe()
        d = self.devices(state)["373b:111a"]
        self.assertEqual((d["mouseFw"], d["mouseLatestFw"]), ("V1.00", ""))
        self.assertIs(state["updateAvailable"], False)

    def test_unreadable_mouse_firmware_no_update(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 0), 50)
        del self.replies[("hidraw4", probe.CMD_MOUSE_FW)]
        d = self.devices()["373b:101b"]
        self.assertEqual(d["mouseFw"], "")
        self.assertIs(d["mouseUpdate"], False)

    def test_out_of_range_battery_is_unknown(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 255)
        self.assertEqual(self.devices()["373b:101b"]["battery"], -1)

    def test_devices_sorted_by_kind(self):
        self.add("hidraw2", SHARED_VENDOR)
        self.add("hidraw3", KEYBOARD)
        self.add("hidraw4", DONGLE)
        kinds = [d["kind"] for d in probe.probe()["devices"]]
        self.assertEqual(kinds, ["keyboard", "mouse", "receiver"])

    def test_frame_checksum(self):
        f = probe.frame(probe.CMD_DONGLE_FW)
        self.assertEqual(len(f), 17)
        self.assertEqual(sum(f) & 0xFF, 0x55)

    def test_shipped_catalog_loads(self):
        probe.CATALOG = self._saved[2]
        devices, boots = probe.load_catalog()
        self.assertIn("373b:101b", devices)
        self.assertEqual([d["id"] for d in boots["373b:2177"]], ["373b:11c0"])


if __name__ == "__main__":
    unittest.main()
