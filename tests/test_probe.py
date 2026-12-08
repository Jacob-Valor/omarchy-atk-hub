"""Probe tests against a fake /sys/class/hidraw and /dev; no hardware needed.

Run: python3 -m unittest discover -s tests
"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True  # keep __pycache__ out of the shipped plugin dir

PROBE = os.path.join(os.path.dirname(__file__), "..", "omarchy-plugin",
                     "jacob.atk-hub", "atk-hub-probe")
_loader = importlib.machinery.SourceFileLoader("atk_hub_probe", PROBE)
probe = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(probe)

FOREIGN = "0003:0000046D:0000C52B"     # Logitech receiver
DONGLE = "0003:0000373B:0000101B"
KEYBOARD = "0003:0000373B:000011C0"
BOOTLOADER = "0003:0000373B:00002177"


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
        self.replies = {}
        self.opened = set()

        def fake_query(path, cmd, timeout=1.0):
            node = os.path.basename(path)
            self.opened.add(node)
            return self.replies.get((node, cmd))

        self._saved = (probe.SYSFS, probe.DEV, probe.query)
        probe.SYSFS, probe.DEV, probe.query = self.sysfs, self.dev, fake_query

    def tearDown(self):
        probe.SYSFS, probe.DEV, probe.query = self._saved
        self.tmp.cleanup()

    def add(self, node, hid_id, mode=0o600):
        os.makedirs(os.path.join(self.sysfs, node, "device"))
        with open(os.path.join(self.sysfs, node, "device", "uevent"), "w") as f:
            f.write(f"DRIVER=hid-generic\nHID_ID={hid_id}\nHID_NAME=x\n")
        path = os.path.join(self.dev, node)
        open(path, "w").close()
        os.chmod(path, mode)

    def test_never_opens_foreign_devices(self):
        self.add("hidraw0", FOREIGN)
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        probe.probe()
        self.assertNotIn("hidraw0", self.opened)

    def test_nothing_connected(self):
        self.add("hidraw0", FOREIGN)
        s = probe.probe()
        self.assertEqual(s["keyboardState"], "missing")
        self.assertEqual(s["dongleState"], "missing")
        self.assertIs(s["updateAvailable"], False)

    def test_keyboard_alone_is_not_an_update(self):
        self.add("hidraw3", KEYBOARD)
        s = probe.probe()
        self.assertEqual(s["keyboardState"], "connected")
        self.assertEqual(s["keyboardName"], "ATK 68 RX")
        self.assertIs(s["updateAvailable"], False)

    def test_keyboard_in_bootloader(self):
        self.add("hidraw3", BOOTLOADER)
        self.assertEqual(probe.probe()["keyboardState"], "bootloader")

    def test_unreadable_node_reports_denied(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores file modes")
        self.add("hidraw3", KEYBOARD, mode=0o000)
        self.assertEqual(probe.probe()["access"], "denied")

    def test_receiver_present_mouse_asleep(self):
        self.add("hidraw4", DONGLE)
        self.replies = {
            ("hidraw4", probe.CMD_DONGLE_FW): reply(probe.CMD_DONGLE_FW, 2, 16),
            ("hidraw4", probe.CMD_MOUSE_ONLINE): reply(probe.CMD_MOUSE_ONLINE, 0),
        }
        s = probe.probe()
        self.assertEqual((s["dongleState"], s["mouseState"], s["dongleFw"]),
                         ("present", "asleep", "V2.16"))

    def test_old_mouse_firmware_flags_update(self):
        # the receiver's second interface is the one that answers
        self.add("hidraw4", DONGLE)
        self.add("hidraw5", DONGLE)
        self.replies = awake_mouse("hidraw5", (3, 0), 9)
        s = probe.probe()
        self.assertEqual((s["mouseState"], s["mouseFw"], s["mouseBattery"]), ("awake", "V3.00", 9))
        self.assertIs(s["mouseUpdate"], True)
        self.assertIs(s["updateAvailable"], True)

    def test_current_mouse_firmware_no_update(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", probe.LATEST_MOUSE, 80)
        s = probe.probe()
        self.assertIs(s["updateAvailable"], False)
        self.assertEqual(s["mouseBattery"], 80)

    def test_unreadable_mouse_firmware_no_update(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 0), 50)
        del self.replies[("hidraw4", probe.CMD_MOUSE_FW)]
        s = probe.probe()
        self.assertEqual(s["mouseFw"], "")
        self.assertIs(s["updateAvailable"], False)

    def test_out_of_range_battery_is_unknown(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", probe.LATEST_MOUSE, 255)
        self.assertEqual(probe.probe()["mouseBattery"], -1)

    def test_frame_checksum(self):
        f = probe.frame(probe.CMD_DONGLE_FW)
        self.assertEqual(len(f), 17)
        self.assertEqual(sum(f) & 0xFF, 0x55)


if __name__ == "__main__":
    unittest.main()
