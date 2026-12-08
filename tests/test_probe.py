"""Probe tests against a fake /sys/class/hidraw, /dev and catalog; no hardware.

Run: python3 -m unittest discover -s tests
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from unittest import mock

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


def mouse(dev_id, name, sensor, cid_mid):
    """A CompX mouse catalog entry."""
    return {
        "id": dev_id,
        "name": name,
        "kind": "mouse",
        "provider": "compx",
        "boot": [],
        "sensor": sensor,
        "cidMid": cid_mid,
    }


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
            "via": True,
            "latestFw": "2.10",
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
        # keeps its polling rate elsewhere: its settings memory is not read
        {
            "id": "373b:1085",
            "name": "Wireless mouse 1k dongle",
            "kind": "receiver",
            "provider": "compx",
            "boot": [],
        },
        # mice, by the CID/MID a receiver reports and the sensor deciding DPI
        {
            "id": "373b:1119",
            "name": "ATK A9 Ultra",
            "kind": "mouse",
            "provider": "compx",
            "boot": [],
            "sensor": "PAW3950Ultra",
            "cidMid": "2,87",
            "latestFw": "3.01",
        },
        # one pair, two models, DPI stored the same way, newest firmware differs
        dict(mouse("373b:2001", "Mouse 3395", "PAW3395", "2,1"), latestFw="1.10"),
        dict(mouse("373b:2002", "Mouse 3395 Ultra", "PAW3395Ultra", "2,1"), latestFw="1.20"),
        # one pair, two models, DPI stored differently
        mouse("373b:2003", "Mouse 3950", "PAW3950", "3,6"),
        mouse("373b:2004", "Mouse 3311 B", "PAW3311", "3,6"),
        # a sensor the hub decodes from a lookup table
        mouse("373b:2005", "Mouse 3311", "PAW3311", "3,5"),
        mouse("373b:2006", "Mouse 3955", "PAW3955MASTER", "4,1"),
        # wired, the hub hides its battery
        dict(mouse("373b:10e7", "VXE V3 NK", "PAW3395", "5,1"), noShowPower=True),
    ],
}


def reply(cmd, b6, b7=0):
    return bytes([8, cmd, 0, 0, 0, 2, b6, b7] + [0] * 9)


def flash_reply(data, status=0):
    """Memory-read reply carrying `data` (at most 10 bytes)."""
    data = list(data)
    return bytes([8, probe.CMD_READ_FLASH, status, 0, 0, len(data)] + data + [0] * (11 - len(data)))


def settings_reply(rate, stages, stage, broken_check=False):
    """Memory-read reply for 0x0000, 6 bytes: three value/check pairs."""
    data = []
    for value in (rate, stages, stage):
        data += [value, (0x55 - value) & 0xFF]
    if broken_check:
        data[1] ^= 1
    return flash_reply(data)


def stage(x, y, ex):
    """A 4-byte DPI stage with its check byte."""
    return [x, y, ex, (0x55 - x - y - ex) & 0xFF]


# A9 Ultra (PAW3950Ultra: (v + 1) * 10): stage 1 800 DPI, stage 2 1600 DPI
A9_STAGES = stage(79, 79, 0) + stage(159, 159, 0)


def awake_mouse(
    node, fw, battery, charging=0, settings=(0x40, 6, 1), who=(2, 87), stages=A9_STAGES
):
    """Receiver replies for an awake mouse; settings: polling code, stage count,
    current stage (0-based), so DPI stage 2 of 6 by default."""
    return {
        (node, probe.CMD_DONGLE_FW): reply(probe.CMD_DONGLE_FW, 0x02, 0x16),
        (node, probe.CMD_MOUSE_ONLINE): reply(probe.CMD_MOUSE_ONLINE, 1),
        (node, probe.CMD_MOUSE_FW): reply(probe.CMD_MOUSE_FW, *fw),
        (node, probe.CMD_MOUSE_BATTERY): reply(probe.CMD_MOUSE_BATTERY, battery, charging),
        (node, probe.CMD_WHO): reply(probe.CMD_WHO, *who),
        (node, probe.CMD_READ_FLASH, 0x0000): settings_reply(*settings),
        (node, probe.CMD_READ_FLASH, 0x000C): flash_reply(stages),
    }


def wired_mouse(node, fw, battery):
    """A mouse on its cable: no receiver firmware, no online question."""
    replies = awake_mouse(node, fw, battery)
    del replies[(node, probe.CMD_DONGLE_FW)], replies[(node, probe.CMD_MOUSE_ONLINE)]
    return replies


READ_ONLY_COMMANDS = {
    probe.CMD_DONGLE_FW,
    probe.CMD_DONGLE_FW_HRTZ,
    probe.CMD_MOUSE_ONLINE,
    probe.CMD_MOUSE_BATTERY,
    probe.CMD_READ_FLASH,
    probe.CMD_WHO,
    probe.CMD_MOUSE_FW,
}
# A VIA report descriptor's vendor collection: Usage Page 0xFF60, Usage 0x61
VIA_DESCRIPTOR = bytes.fromhex("0660ff0961a1010962150026ff00950875088102c0")
VIA_FIRMWARE_V105 = bytes([0x02, 0x96, 0x00, 0x00, 0x00, 0x01, 0x05]) + bytes(25)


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
        self.calls = []

        def fake_query(path, cmd, addr=0, length=0, timeout=1.0):
            node = os.path.basename(path)
            self.queried.add(node)
            self.calls.append((node, cmd, addr, length))
            return self.replies.get((node, cmd, addr), self.replies.get((node, cmd)))

        def fake_via_query(path, timeout=1.0):
            node = os.path.basename(path)
            self.queried.add(node)
            self.calls.append((node, "via", 0, 0))
            return self.replies.get((node, "via"))

        self.rule = os.path.join(self.tmp.name, "71-atk-hidraw.rules")
        self._saved = (
            probe.SYSFS,
            probe.DEV,
            probe.CATALOG,
            probe.query,
            probe.via_query,
            probe.RULE_INSTALLED,
        )
        (
            probe.SYSFS,
            probe.DEV,
            probe.CATALOG,
            probe.query,
            probe.via_query,
            probe.RULE_INSTALLED,
        ) = (self.sysfs, self.dev, catalog, fake_query, fake_via_query, self.rule)

    def tearDown(self):
        (
            probe.SYSFS,
            probe.DEV,
            probe.CATALOG,
            probe.query,
            probe.via_query,
            probe.RULE_INSTALLED,
        ) = self._saved
        self.tmp.cleanup()

    def test_access_set_up_follows_the_installed_rule(self):
        self.assertIs(probe.probe()["accessSetUp"], False)
        open(self.rule, "w").close()
        self.assertIs(probe.probe()["accessSetUp"], True)

    def add(self, node, hid_id, mode=0o600, descriptor=None):
        os.makedirs(os.path.join(self.sysfs, node, "device"))
        with open(os.path.join(self.sysfs, node, "device", "uevent"), "w") as f:
            f.write(f"DRIVER=hid-generic\nHID_ID={hid_id}\nHID_NAME=x\n")
        if descriptor is not None:
            with open(os.path.join(self.sysfs, node, "device", "report_descriptor"), "wb") as f:
                f.write(descriptor)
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

    def test_keyboard_is_only_asked_on_its_via_interface(self):
        self.add("hidraw3", KEYBOARD)  # its keys: never written to
        self.add("hidraw4", KEYBOARD, descriptor=VIA_DESCRIPTOR)
        self.replies[("hidraw4", "via")] = VIA_FIRMWARE_V105
        state = probe.probe()
        d = self.devices(state)["373b:11c0"]
        # V1.05 installed, 2.10 the newest the catalog knows
        self.assertEqual(
            (d["firmware"], d["firmwareLatest"], d["firmwareUpdate"]), ("V1.05", "V2.10", True)
        )
        self.assertEqual(self.calls, [("hidraw4", "via", 0, 0)])
        self.assertIs(state["updateAvailable"], True)

    def test_keyboard_on_the_newest_firmware(self):
        self.add("hidraw4", KEYBOARD, descriptor=VIA_DESCRIPTOR)
        self.replies[("hidraw4", "via")] = bytes([0x02, 0x96, 0, 0, 0, 0x02, 0x10]) + bytes(25)
        state = probe.probe()
        d = self.devices(state)["373b:11c0"]
        self.assertEqual((d["firmware"], d["firmwareUpdate"]), ("V2.10", False))
        self.assertIs(state["updateAvailable"], False)

    def test_keyboard_without_via_interface_is_never_written_to(self):
        self.add("hidraw3", KEYBOARD, descriptor=bytes.fromhex("05010906a101c0"))  # keys
        self.add("hidraw4", KEYBOARD)
        d = self.devices()["373b:11c0"]
        self.assertEqual((d["name"], d["firmware"]), ("ATK68 RX", ""))
        self.assertEqual(self.queried, set())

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
            ("hidraw4", probe.CMD_DONGLE_FW): reply(probe.CMD_DONGLE_FW, 0x02, 0x16),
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
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        state = probe.probe()
        self.assertIs(state["updateAvailable"], False)
        d = self.devices(state)["373b:101b"]
        self.assertEqual((d["mouseFw"], d["mouseLatestFw"], d["battery"]), ("V3.01", "V3.01", 80))

    def test_unknown_mouse_never_flags_update(self):
        self.add("hidraw6", OTHER_DONGLE)
        self.replies = awake_mouse("hidraw6", (1, 0), 50, who=(9, 9))
        state = probe.probe()
        d = self.devices(state)["373b:111a"]
        self.assertEqual((d["mouseFw"], d["mouseLatestFw"]), ("V1.00", ""))
        self.assertIs(state["updateAvailable"], False)

    def test_models_disagreeing_on_newest_firmware_claim_none(self):
        self.add("hidraw4", DONGLE)
        stages = stage(15, 15, 0) + stage(31, 31, 0)
        self.replies = awake_mouse("hidraw4", (1, 0), 50, who=(2, 1), stages=stages)
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseLatestFw"], d["mouseUpdate"]), ("", False))

    def test_wired_mouse_gets_its_own_newest_firmware(self):
        self.add("hidraw9", "0003:0000373B:00001119")
        self.replies = wired_mouse("hidraw9", (3, 0), 70)
        state = probe.probe()
        d = self.devices(state)["373b:1119"]
        self.assertEqual(
            (d["mouseFw"], d["mouseLatestFw"], d["mouseUpdate"]), ("V3.00", "V3.01", True)
        )
        self.assertIs(state["updateAvailable"], True)

    def test_newer_compares_like_the_hub(self):
        cases = [
            ("3.01", "3.00", True),
            ("3.01", "3.01", False),
            ("3.01", "3.1", False),  # numbers, not text: 3.01 is 3.1
            ("2.10", "2.9", True),
            ("v3.02", "3.01", True),  # one leading v is ignored
            ("3.0.1", "3.0", True),  # missing parts count as 0
            ("3.0", "3.0.0", False),
            ("3.01", "3.0a", False),  # not plain numbers: never an update
            ("beta", "1.00", False),
        ]
        for latest, current, want in cases:
            with self.subTest(latest=latest, current=current):
                self.assertIs(probe.newer(latest, current), want)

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

    def test_reads_polling_rate_dpi_stage_and_charging(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, charging=1, settings=(0x40, 6, 1))
        d = self.devices()["373b:101b"]
        self.assertEqual(
            (d["pollingRate"], d["dpiStage"], d["dpiStages"], d["charging"]), (8000, 2, 6, True)
        )
        # the settings memory is read at 0x0000, six bytes (three value/check pairs)
        self.assertIn(("hidraw4", probe.CMD_READ_FLASH, 0x0000, 6), self.calls)

    def test_only_read_commands_are_sent(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        probe.probe()
        self.assertLessEqual({cmd for _, cmd, _, _ in self.calls}, READ_ONLY_COMMANDS)

    def test_settings_with_a_wrong_check_byte_are_not_shown(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0)] = settings_reply(0x40, 6, 1, True)
        d = self.devices()["373b:101b"]
        self.assertEqual((d["pollingRate"], d["dpiStage"], d["dpiStages"]), (0, 0, 0))

    def test_unknown_polling_code_and_impossible_stage_are_not_shown(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, settings=(0x03, 6, 7))
        d = self.devices()["373b:101b"]
        self.assertEqual((d["pollingRate"], d["dpiStage"], d["dpiStages"]), (0, 0, 0))

    def test_not_charging_by_default(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.assertIs(self.devices()["373b:101b"]["charging"], False)

    def test_receiver_keeping_settings_elsewhere_is_not_read(self):
        self.add("hidraw7", "0003:0000373B:00001085")
        self.replies = awake_mouse("hidraw7", (3, 1), 80)
        d = self.devices()["373b:1085"]
        self.assertEqual((d["battery"], d["pollingRate"]), (80, 0))
        self.assertNotIn(probe.CMD_READ_FLASH, {cmd for _, cmd, _, _ in self.calls})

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

    def test_raw_dump_asks_only_read_only_questions(self):
        self.add("hidraw3", KEYBOARD)  # not its VIA interface: never asked
        self.add("hidraw4", DONGLE)  # answers nothing: not the settings interface
        self.add("hidraw5", DONGLE)
        self.add("hidraw8", "0003:00003554:0000F58C")  # wired CompX mouse
        self.replies = awake_mouse("hidraw5", (3, 1), 80)
        self.replies.update(wired_mouse("hidraw8", (1, 2), 50))
        lines = probe.raw_dump()
        self.assertLessEqual({cmd for _, cmd, _, _ in self.calls}, READ_ONLY_COMMANDS)
        self.assertNotIn("hidraw3", self.queried)
        self.assertIn("hidraw3 373b:11c0: not the VIA interface", lines)
        self.assertEqual(sum(node == "hidraw4" for node, *_ in self.calls), 2)
        self.assertIn("hidraw4 373b:101b: not the settings interface", lines)
        for node in ("hidraw5", "hidraw8"):
            asked = [c for c in self.calls if c[0] == node]
            self.assertEqual(len(asked), len(probe.RAW_READS))
            # both receiver firmware questions, and the DPI stages from 0x0C
            self.assertIn((node, probe.CMD_DONGLE_FW_HRTZ, 0, 0), asked)
            self.assertIn((node, probe.CMD_READ_FLASH, 0x000C, 8), asked)
        self.assertIn(
            "hidraw5 373b:101b cmd=0x12 addr=0x0000 len=0: 08 12 00 00 00 02 03 01" + " 00" * 9,
            lines,
        )

    def test_raw_dump_asks_a_via_keyboard_on_its_via_interface(self):
        self.add("hidraw4", KEYBOARD, descriptor=VIA_DESCRIPTOR)
        self.replies[("hidraw4", "via")] = VIA_FIRMWARE_V105
        lines = probe.raw_dump()
        self.assertEqual(lines, ["hidraw4 373b:11c0 via 02 96: " + VIA_FIRMWARE_V105.hex(" ")])

    def test_paired_mouse_is_named_and_its_dpi_decoded(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)  # A9 Ultra, stage 2 of 6
        d = self.devices()["373b:101b"]
        self.assertEqual(
            (d["mouseName"], d["dpiStage"], d["dpi"], d["dpiY"]), ("ATK A9 Ultra", 2, 1600, 1600)
        )
        # stages 1 and 2 are the first 8 bytes from 0x0C
        self.assertIn(("hidraw4", probe.CMD_READ_FLASH, 0x000C, 8), self.calls)

    def test_odd_stages_come_from_their_own_read(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, settings=(0x40, 6, 2))  # stage 3
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0x0014)] = flash_reply(
            stage(255, 255, 0b0100_0100) + stage(0, 0, 0)  # bit 8 of x and y: 511 -> 5120 DPI
        )
        d = self.devices()["373b:101b"]
        self.assertEqual((d["dpiStage"], d["dpi"], d["dpiY"]), (3, 5120, 5120))

    def test_dpi_stage_with_a_wrong_check_byte_is_not_decoded(self):
        self.add("hidraw4", DONGLE)
        broken = stage(79, 79, 0) + stage(159, 159, 0)
        broken[7] ^= 1
        self.replies = awake_mouse("hidraw4", (3, 1), 80, stages=broken)
        d = self.devices()["373b:101b"]
        self.assertEqual((d["dpiStage"], d["dpi"]), (2, 0))

    def test_failed_memory_read_is_not_decoded(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0x000C)] = flash_reply(A9_STAGES, status=1)
        self.assertEqual(self.devices()["373b:101b"]["dpi"], 0)

    def test_two_models_storing_dpi_alike_give_dpi_but_no_name(self):
        self.add("hidraw4", DONGLE)
        stages = stage(15, 15, 0) + stage(31, 31, 0)  # PAW3395: (v + 1) * 50
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(2, 1), stages=stages)
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpi"]), ("", 1600))

    def test_two_models_storing_dpi_differently_give_neither(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(3, 6))
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpiStage"], d["dpi"]), ("", 2, 0))

    def test_table_sensor_is_named_but_its_dpi_not_read(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(3, 5))
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpi"]), ("Mouse 3311", 0))
        self.assertNotIn(("hidraw4", probe.CMD_READ_FLASH, 0x000C, 8), self.calls)

    def test_unknown_mouse_gives_no_name_and_no_dpi(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(9, 9))
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpiStage"], d["dpi"]), ("", 2, 0))

    def test_paw3955_stage_is_read_from_its_own_area(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(4, 1))
        x = y = 1599  # (v + 1) DPI
        data = [x & 0xFF, x >> 8, y & 0xFF, y >> 8, 0]
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0x1B06)] = flash_reply(
            data + [(0x55 - sum(data)) & 0xFF]
        )
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpi"], d["dpiY"]), ("Mouse 3955", 1600, 1600))

    def test_wired_mouse_reports_firmware_battery_and_dpi(self):
        self.add("hidraw9", "0003:0000373B:00001119")
        self.replies = wired_mouse("hidraw9", (3, 1), 70)
        d = self.devices()["373b:1119"]
        self.assertEqual(
            (d["mouseFw"], d["mouseState"], d["battery"], d["pollingRate"], d["dpi"]),
            ("V3.01", "", 70, 8000, 1600),
        )

    def test_wired_mouse_the_hub_shows_no_battery_for(self):
        self.add("hidraw9", "0003:0000373B:000010E7")
        stages = stage(15, 15, 0) + stage(31, 31, 0)
        self.replies = wired_mouse("hidraw9", (1, 0), 70)
        self.replies[("hidraw9", probe.CMD_READ_FLASH, 0x000C)] = flash_reply(stages)
        d = self.devices()["373b:10e7"]
        self.assertEqual((d["mouseFw"], d["battery"], d["dpi"]), ("V1.00", -1, 1600))

    def test_versions_read_as_the_hub_shows_them(self):
        self.assertEqual(probe.fmt((0x02, 0x17)), "V2.17")
        self.assertEqual(probe.fmt((0x10, 0x0A)), "V10.0a")

    def test_stage_dpi_per_sensor(self):
        cases = [
            # PAW3950Ultra: (v + 1) * 10, or v * 50 + 10050 in its second range
            (("PAW3950Ultra", 159, 159, 0), (1600, 1600)),
            (("PAW3950Ultra", 0, 0, 0x22), (10050, 10050)),
            (("PAW3950Ultra", 159, 79, 0x01), (3200, 800)),  # x doubled
            (("PAW3950Ultra", 0xE7, 0, 0b0000_0100), (4880, 10)),  # x bit 8
            # PAW3395 and its kin: (v + 1) * 50
            (("PAW3395", 31, 15, 0), (1600, 800)),
            (("PAW3950", 31, 31, 0x10), (1600, 3200)),  # y doubled
            # CORE26K: steps of 50, or 100 in its second range
            (("CORE26K", 15, 15, 0x02), (1600, 800)),
            # lookup-table sensors are not decoded
            (("PAW3311", 31, 31, 0), None),
        ]
        for args, want in cases:
            with self.subTest(args=args):
                self.assertEqual(probe.stage_dpi(*args), want)

    def test_shipped_catalog_loads(self):
        probe.CATALOG = self._saved[2]
        devices, boots = probe.load_catalog()
        self.assertIn("373b:101b", devices)
        self.assertEqual([d["id"] for d in boots["373b:2177"]], ["373b:11c0"])

    def test_malformed_uevent_and_missing_device_are_skipped(self):
        os.makedirs(os.path.join(self.sysfs, "hidraw1", "device"))
        with open(os.path.join(self.sysfs, "hidraw1", "device", "uevent"), "w") as f:
            f.write("HID_ID=garbage\n")
        os.makedirs(os.path.join(self.sysfs, "hidraw2"))  # no device/uevent at all
        os.makedirs(os.path.join(self.sysfs, "hidraw3", "device"))
        with open(os.path.join(self.sysfs, "hidraw3", "device", "uevent"), "w") as f:
            f.write("DRIVER=hid-generic\n")  # no HID_ID line
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.assertEqual(list(self.devices()), ["373b:101b"])

    def test_short_memory_read_is_not_used(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0)] = bytes([8, 8, 0, 0, 0, 6, 0x40, 0x15])
        self.assertEqual(self.devices()["373b:101b"]["pollingRate"], 0)

    def test_unanswered_dpi_read_gives_no_dpi(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80)
        del self.replies[("hidraw4", probe.CMD_READ_FLASH, 0x000C)]
        d = self.devices()["373b:101b"]
        self.assertEqual((d["dpiStage"], d["dpi"]), (2, 0))

    def test_paw3955_stage_with_a_wrong_check_byte_gives_no_dpi(self):
        self.add("hidraw4", DONGLE)
        self.replies = awake_mouse("hidraw4", (3, 1), 80, who=(4, 1))
        self.replies[("hidraw4", probe.CMD_READ_FLASH, 0x1B06)] = flash_reply([1, 2, 3, 4, 0, 0])
        d = self.devices()["373b:101b"]
        self.assertEqual((d["mouseName"], d["dpi"]), ("Mouse 3955", 0))

    def test_wired_mouse_with_a_table_sensor_gives_stage_but_no_dpi(self):
        self.add("hidraw9", "0003:0000373B:00002005")  # PAW3311
        self.replies = wired_mouse("hidraw9", (1, 0), 70)
        d = self.devices()["373b:2005"]
        self.assertEqual((d["mouseFw"], d["dpiStage"], d["dpi"]), ("V1.00", 2, 0))
        self.assertNotIn(("hidraw9", probe.CMD_READ_FLASH, 0x000C, 8), self.calls)

    def test_wired_mouse_answering_nothing_shows_nothing(self):
        self.add("hidraw9", "0003:0000373B:00001119")
        d = self.devices()["373b:1119"]
        self.assertEqual((d["mouseFw"], d["battery"], d["dpi"]), ("", -1, 0))

    def test_via_keyboard_answering_nothing_shows_no_firmware(self):
        self.add("hidraw4", KEYBOARD, descriptor=VIA_DESCRIPTOR)
        self.assertEqual(self.devices()["373b:11c0"]["firmware"], "")
        self.assertEqual(self.calls, [("hidraw4", "via", 0, 0)])

    def test_raw_dump_leaves_other_devices_alone(self):
        self.add("hidraw2", UNKNOWN_ATK)
        self.assertEqual(probe.raw_dump(), [])
        self.assertEqual(self.queried, set())

    def run_as_command(self, *args):
        """The probe as the panel and tools/report.sh run it."""
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", [PROBE, *args]),
            mock.patch("glob.glob", return_value=[]),  # no hidraw nodes
            contextlib.redirect_stdout(out),
        ):
            runpy.run_path(PROBE, run_name="__main__")
        return out.getvalue()

    def test_command_prints_json(self):
        state = json.loads(self.run_as_command())
        self.assertEqual((state["devices"], state["updateAvailable"]), ([], False))

    def test_command_raw_with_nothing_connected(self):
        self.assertEqual(self.run_as_command("--raw"), "no CompX device connected\n")


class ExchangeTest(unittest.TestCase):
    """The only code that touches /dev/hidraw, with the system calls faked."""

    def exchange(self, reads=(), ready=True, open_error=None, write_error=None, clock=None):
        reads = list(reads)

        def read(fd, size):
            item = reads.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

        self.write, self.close = mock.Mock(side_effect=write_error), mock.Mock()
        with (
            mock.patch.object(probe.os, "open", side_effect=open_error, return_value=7),
            mock.patch.object(probe.os, "write", self.write),
            mock.patch.object(probe.os, "read", side_effect=read),
            mock.patch.object(probe.os, "close", self.close),
            mock.patch.object(probe.select, "select", return_value=([7] if ready else [], [], [])),
            mock.patch.object(probe.time, "sleep"),
            mock.patch.object(probe.time, "monotonic", side_effect=clock or (lambda: 0.0)),
        ):
            return probe.exchange("/dev/hidraw4", b"ask", lambda r: r == b"yes", 1.0)

    def test_first_accepted_reply_is_returned(self):
        # another program's report, then nothing to read yet, then the answer
        self.assertEqual(self.exchange([b"other", BlockingIOError(), b"yes"]), b"yes")
        self.write.assert_called_once_with(7, b"ask")
        self.close.assert_called_once_with(7)

    def test_no_answer_in_time(self):
        self.assertIsNone(self.exchange(ready=False))
        self.close.assert_called_once_with(7)

    def test_only_unrelated_reports_until_the_deadline(self):
        self.assertIsNone(self.exchange([b"other"], clock=iter([0.0, 0.5, 2.0]).__next__))

    def test_no_access(self):
        self.assertIsNone(self.exchange(open_error=PermissionError()))
        self.close.assert_not_called()

    def test_device_gone_while_writing(self):
        self.assertIsNone(self.exchange(write_error=OSError(19, "No such device")))
        self.close.assert_called_once_with(7)

    def test_query_sends_a_frame_and_takes_the_reply_to_that_command(self):
        with mock.patch.object(probe, "exchange", return_value=b"r") as exchange:
            self.assertEqual(probe.query("/dev/hidraw4", probe.CMD_READ_FLASH, 0x000C, 8), b"r")
        path, packet, is_reply, timeout = exchange.call_args.args
        self.assertEqual((path, packet, timeout), ("/dev/hidraw4", probe.frame(8, 0x000C, 8), 1.0))
        self.assertTrue(is_reply(flash_reply(A9_STAGES)))
        self.assertFalse(is_reply(reply(probe.CMD_MOUSE_BATTERY, 80)))  # another command
        self.assertFalse(is_reply(bytes([8, 8, 0])))  # too short

    def test_via_query_sends_report_zero_and_takes_the_firmware_reply(self):
        with mock.patch.object(probe, "exchange", return_value=b"r") as exchange:
            self.assertEqual(probe.via_query("/dev/hidraw4"), b"r")
        path, packet, is_reply, timeout = exchange.call_args.args
        self.assertEqual(packet, bytes([0, 0x02, 0x96]) + bytes(30))
        self.assertTrue(is_reply(VIA_FIRMWARE_V105))
        self.assertFalse(is_reply(bytes([0x02, 0x96, 0x01]) + bytes(29)))  # a sub-command
        self.assertFalse(is_reply(bytes([0x03, 0x96, 0x00]) + bytes(29)))  # a write's echo


if __name__ == "__main__":
    unittest.main()
