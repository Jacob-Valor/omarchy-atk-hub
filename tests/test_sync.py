"""tools/sync-devices.py: extraction from minified hub code, and rendering.

The fixture mirrors the shapes found in the hub bundle: inline vendor IDs,
vendors spread from shared objects, boot objects with spreads, receiver flags,
group meta, and the placeholder usage page.
"""

import importlib.util
import json
import os
import sys
import unittest

sys.dont_write_bytecode = True

_spec = importlib.util.spec_from_file_location(
    "sync_devices", os.path.join(os.path.dirname(__file__), "..", "tools", "sync-devices.py")
)
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)

BUNDLE = (
    "var en={vendorId:14139,usagePage:65376,usage:97},Nn={vendorId:14139,usagePage:65280,usage:1},"
    'z2={layer:4,name:"ATK68RX",title:"ATK68 RX"},'
    "A$=[{controller:So,meta:{deviceType:ha.KEYBOARD,solutionProvider:ra.BITYUAN},"
    'filters:[{...en,productId:4544,custom:{...z2,groupName:"ATK68RX-4015"},'
    'boot:{...Nn,productId:8567,firmwareMark:"atk68rx"}}]}],'
    "Mm=[{meta:{deviceType:ha.MOUSE,solutionProvider:ra.COMPX},controller:Lr,"
    "filters:[{vendorId:14139,productId:4123,usagePage:65284,usage:2,receiver:!0,"
    'custom:{name:"ATK Mouse 8K Dongle",firmwareMark:"dongle"}},'
    '{vendorId:13652,productId:62860,usagePage:65282,usage:2,custom:{name:"VXE R1 PRO"}},'
    "{vendorId:14139,productId:4739,usagePage:65282,usage:2,"
    "boot:{vendorId:8137,productId:33,usagePage:65280,usage:1},receiver:!0,"
    'custom:{name:"Wireless mouse 8k dongle-U"}}]}],'
    "Cbe=[{vendorId:14139,productId:12304,usagePage:65285,usage:1,"
    'custom:{name:"ATK Prism Monitor 27",firmwareMark:"monitor"}}],'
    "Junk={vendorId:14139,productId:4608,usagePage:65280,usage:1};"
)


class ExtractTest(unittest.TestCase):
    def setUp(self):
        self.devices = {d["id"]: d for d in sync.build_catalog([BUNDLE])}

    def test_spread_vendor_name_and_boot_are_resolved(self):
        d = self.devices["373b:11c0"]
        self.assertEqual(
            (d["name"], d["kind"], d["provider"], d["boot"]),
            ("ATK68 RX", "keyboard", "bityuan", ["373b:2177"]),
        )

    def test_receiver_flag_wins_over_group_type(self):
        d = self.devices["373b:101b"]
        self.assertEqual((d["kind"], d["provider"]), ("receiver", "compx"))

    def test_other_vendor_and_boot_vendor_are_kept(self):
        self.assertEqual(self.devices["3554:f58c"]["name"], "VXE R1 PRO")
        self.assertEqual(self.devices["373b:1283"]["boot"], ["1fc9:0021"])

    def test_placeholders_and_plain_filters_are_skipped(self):
        self.assertNotIn("373b:3010", self.devices)  # 0xFF05 placeholder category
        self.assertNotIn("373b:1200", self.devices)  # no custom block: not a device entry

    def test_extra_devices_are_added(self):
        self.assertEqual(self.devices["373b:1216"]["kind"], "receiver")


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.devices = sync.build_catalog([BUNDLE])

    def test_policy_lists_devices_and_bootloaders(self):
        policy = json.loads(sync.render_policy(self.devices))
        entry = policy["WebHidAllowDevicesForUrls"][0]
        ids = {(d["vendor_id"], d["product_id"]) for d in entry["devices"]}
        self.assertIn((0x373B, 0x11C0), ids)
        self.assertIn((0x373B, 0x2177), ids)
        self.assertIn((0x1FC9, 0x0021), ids)
        self.assertEqual(entry["urls"], sync.HUB_ORIGINS)

    def test_rule_is_vendor_wide_only_for_atk(self):
        rules = [ln for ln in sync.render_rule(self.devices).splitlines() if "SUBSYSTEM" in ln]
        vendor_wide = [ln for ln in rules if "idProduct" not in ln]
        self.assertEqual(len(vendor_wide), 1)
        self.assertIn('"373b"', vendor_wide[0])
        self.assertIn('ATTRS{idVendor}=="3554", ATTRS{idProduct}=="f58c"', "\n".join(rules))
        self.assertIn('ATTRS{idVendor}=="1fc9", ATTRS{idProduct}=="0021"', "\n".join(rules))

    def test_catalog_round_trips(self):
        text = sync.render_catalog("test", self.devices)
        self.assertEqual(json.loads(text)["devices"], self.devices)

    def test_shipped_files_match_catalog(self):
        devices = json.loads(sync.CATALOG.read_text())["devices"]
        self.assertEqual(sync.POLICY.read_text(), sync.render_policy(devices))
        self.assertEqual(sync.RULE.read_text(), sync.render_rule(devices))


if __name__ == "__main__":
    unittest.main()
