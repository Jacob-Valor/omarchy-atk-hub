"""tools/sync-devices.py: extraction from minified hub code, and rendering.

The fixture mirrors the shapes found in the hub bundle: inline vendor IDs,
vendors spread from shared objects, boot objects with spreads, receiver flags,
group meta, and the placeholder usage page.
"""

import contextlib
import importlib.util
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

SYNC = os.path.join(os.path.dirname(__file__), "..", "tools", "sync-devices.py")
_spec = importlib.util.spec_from_file_location("sync_devices", SYNC)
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
    "Junk={vendorId:14139,productId:4608,usagePage:65280,usage:1},"
    # a filter whose productId only comes from a spread (kafka108 in the hub)
    'mo={vendorId:12815,productId:20565,usagePage:65308,custom:{title:"kafka108 2.4G"}},'
    "cbe=[{controller:Uo,meta:{deviceType:ha.KEYBOARD,solutionProvider:ra.EVISION},"
    'filters:[{...mo,custom:{title:"kafka108 2.4G"}}]}],'
    # a boot-mode entry of its own that is also a headset's bootloader
    'r8=[{vendorId:1638,productId:2184,custom:{title:"ATK Headset (Boot Mode)",isBoot:!0}}],'
    "mp=[{meta:{deviceType:ha.HEADSET},filters:[{vendorId:14139,productId:4620,"
    'custom:{name:"ATK Horizon"},boot:{vendorId:1638,productId:2184}}]}];'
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

    def test_filter_with_spread_product_id_gets_its_group(self):
        self.assertEqual(self.devices["320f:5055"]["kind"], "keyboard")

    def test_boot_mode_entry_belongs_to_its_device(self):
        self.assertNotIn("0666:0888", self.devices)
        self.assertEqual(self.devices["373b:120c"]["boot"], ["0666:0888"])


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.devices = sync.build_catalog([BUNDLE])

    def ids(self, policy_text):
        entry = json.loads(policy_text)["WebHidAllowDevicesForUrls"][0]
        self.assertEqual(entry["urls"], sync.HUB_ORIGINS)
        return {(d["vendor_id"], d["product_id"]) for d in entry["devices"]}

    def test_policy_lists_devices_and_bootloaders(self):
        ids = self.ids(sync.render_policy(self.devices, with_shared=False))
        self.assertIn((0x373B, 0x11C0), ids)
        self.assertIn((0x373B, 0x2177), ids)
        self.assertIn((0x0666, 0x0888), ids)  # bootloader of the Horizon headset

    def test_shared_ids_only_in_the_opt_in_policy(self):
        self.assertNotIn((0x1FC9, 0x0021), self.ids(sync.render_policy(self.devices, False)))
        self.assertIn((0x1FC9, 0x0021), self.ids(sync.render_policy(self.devices, True)))

    def test_rule_is_vendor_wide_only_for_atk(self):
        rules = [ln for ln in sync.render_rule(self.devices).splitlines() if "SUBSYSTEM" in ln]
        vendor_wide = [ln for ln in rules if "idProduct" not in ln]
        self.assertEqual(len(vendor_wide), 1)
        self.assertIn('"373b"', vendor_wide[0])
        self.assertIn('ATTRS{idVendor}=="3554", ATTRS{idProduct}=="f58c"', "\n".join(rules))

    def test_shared_ids_only_in_the_opt_in_rule(self):
        shared = 'ATTRS{idVendor}=="1fc9", ATTRS{idProduct}=="0021"'
        self.assertNotIn(shared, sync.render_rule(self.devices))
        opt_in = sync.render_shared_rule(self.devices)
        self.assertIn(shared, opt_in)
        self.assertNotIn('"373b"', opt_in)

    def test_catalog_round_trips(self):
        text = sync.render_catalog("test", self.devices)
        self.assertEqual(json.loads(text)["devices"], self.devices)

    def test_shipped_files_match_catalog(self):
        devices = json.loads(sync.CATALOG.read_text())["devices"]
        self.assertEqual(sync.POLICY.read_text(), sync.render_policy(devices, False))
        self.assertEqual(sync.POLICY_SHARED.read_text(), sync.render_policy(devices, True))
        self.assertEqual(sync.RULE.read_text(), sync.render_rule(devices))
        self.assertEqual(sync.RULE_SHARED.read_text(), sync.render_shared_rule(devices))


class SanityTest(unittest.TestCase):
    def devices(self, n, ids=sync.REQUIRED_IDS):
        known = [{"id": i} for i in sorted(ids)]
        return known + [{"id": f"373b:{0x2000 + i:04x}"} for i in range(n - len(known))]

    def test_a_healthy_list_passes(self):
        self.assertEqual(sync.sanity_problems(self.devices(380), self.devices(381)), [])

    def test_missing_known_device_is_refused(self):
        problems = sync.sanity_problems(self.devices(380, ids={"373b:101b"}), [])
        self.assertTrue(any("373b:11c0" in p for p in problems))

    def test_a_tiny_list_is_refused(self):
        self.assertTrue(sync.sanity_problems(self.devices(40), []))

    def test_a_sharp_drop_is_refused(self):
        problems = sync.sanity_problems(self.devices(320), self.devices(381))
        self.assertTrue(any("shrank" in p for p in problems))


# Mice: sensor and CID/MID inline or spread from a shared object, a model the hub
# shows no battery for when wired, and a keyboard on the VIA interface.
MICE = (
    'var pq={sensor:n.PAW3950Ultra,mouseCidMid:"2,87"},'
    "Mx=[{meta:{deviceType:ha.MOUSE,solutionProvider:ra.COMPX},filters:["
    "{vendorId:14139,productId:4377,usagePage:65284,usage:2,"
    'custom:{name:"ATK A9 Ultra",...pq,firmwareMark:"a9"}},'
    "{vendorId:14139,productId:4327,usagePage:65284,usage:2,"
    'custom:{name:"VXE V3 NK",sensor:u.PAW3395,mouseCidMid:"5,1",noShowPower:!0}}]}];'
)
# Shapes the parser must survive: a group without meta, nothing to guess a kind
# from, a boot object without productId, spreads nested too deep, a shared
# object too big to be a device's, a productId outside any object, and a file
# that ends mid-object.
ODD = (
    's1={...s2},s2={...s3},s3={...s4},s4={name:"Too Deep"},'
    'Big={name:"Huge",pad:"' + "x" * 3000 + '"},'
    "G=[{controller:X,filters:[{vendorId:14139,productId:20481,"
    'custom:{...s1,...Big,title:"No Meta"},boot:{vendorId:14139}}]}];'
)


class MouseFieldsTest(unittest.TestCase):
    def setUp(self):
        self.devices = {d["id"]: d for d in sync.build_catalog([BUNDLE, MICE])}

    def test_sensor_and_cid_mid_inline_or_spread(self):
        a9, nk = self.devices["373b:1119"], self.devices["373b:10e7"]
        self.assertEqual((a9["sensor"], a9["cidMid"]), ("PAW3950Ultra", "2,87"))
        self.assertEqual((nk["sensor"], nk["cidMid"], nk["noShowPower"]), ("PAW3395", "5,1", True))
        self.assertNotIn("noShowPower", a9)

    def test_via_only_on_keyboards(self):
        self.assertIs(self.devices["373b:11c0"]["via"], True)
        self.assertNotIn("via", self.devices["373b:101b"])
        self.assertNotIn("sensor", self.devices["373b:11c0"])

    def test_firmware_tag(self):
        self.assertEqual(self.devices["373b:1119"]["firmwareMark"], "a9")
        self.assertEqual(self.devices["373b:101b"]["firmwareMark"], "dongle")
        self.assertNotIn("firmwareMark", self.devices["3554:f58c"])


class LatestFirmwareTest(unittest.TestCase):
    """Asking ATK's firmware server, as the hub does."""

    def answer(self, url):
        self.asked.append(url)
        reply = self.replies[url.rsplit("/firmware/", 1)[1]]
        if isinstance(reply, BaseException):
            raise reply
        return reply

    def setUp(self):
        self.asked = []
        self.replies = {
            "14139/4377/a9": '{"statusCode":200,"data":{"version":"3.01","file":"x.bin"}}',
            "14139/4123/dongle": '{"statusCode":200,"data":{}}',  # lists none
            "14139/4544/atk68rx": OSError("unreachable"),
            "14139/4545/odd%2Fmark": '{"statusCode":200,"data":[]}',
            "14139/4546/bad": "<html>gateway error</html>",
            "14139/4547/null": "null",
        }
        patcher = mock.patch.object(sync, "fetch", self.answer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_version_from_the_server(self):
        self.assertEqual(sync.latest_firmware("373b:1119", "a9"), "3.01")
        self.assertEqual(self.asked, [f"{sync.FIRMWARE_API}/14139/4377/a9"])

    def test_no_version_listed(self):
        self.assertIsNone(sync.latest_firmware("373b:101b", "dongle"))
        self.assertIsNone(sync.latest_firmware("373b:11c1", "odd/mark"))  # tag is escaped
        self.assertIsNone(sync.latest_firmware("373b:11c3", "null"))

    def test_every_tagged_device_is_looked_up(self):
        devices = [
            {"id": "373b:1119", "firmwareMark": "a9"},
            {"id": "373b:101b", "firmwareMark": "dongle"},
            {"id": "373b:11c0", "firmwareMark": "atk68rx"},  # server unreachable
            {"id": "373b:11c2", "firmwareMark": "bad"},  # not JSON
            {"id": "373b:2000"},  # no tag: not asked
        ]
        previous = [{"id": "373b:11c0", "latestFw": "2.10"}, {"id": "373b:11c2"}]
        self.assertEqual(sync.add_latest_firmware(devices, previous), 2)
        self.assertEqual([d.get("latestFw") for d in devices], ["3.01", None, "2.10", None, None])
        self.assertEqual(len(self.asked), 4)


class OddShapesTest(unittest.TestCase):
    def test_odd_shapes(self):
        sources = [ODD, "x?productId:7:0", "Tail={vendorId:14139,productId:20482"]
        d = {d["id"]: d for d in sync.build_catalog(sources)}["373b:5001"]
        # no meta, nothing before it: a generic device; the boot object names
        # no product; neither the too-deep nor the too-big name is taken
        self.assertEqual(
            (d["name"], d["kind"], d["provider"], d["boot"]), ("No Meta", "device", "", [])
        )


class DownloadTest(unittest.TestCase):
    HTML = '<script src="https://cdn.test/production/3.2.35/static/index-ab1.js"></script>'
    FILES = {
        # a.js is named twice before it is fetched: fetched once
        "index-ab1.js": 'import("./a.js");import("./a.js");import("./b.js")',
        # a script the page loads from its root, named twice: not a chunk, 404
        "a.js": 'import("./b.js");s.src="./gif.js";t.src="./gif.js"',
        "b.js": "B",
    }

    def fake_fetch(self, url):
        self.fetched.append(url)
        if url == sync.HUB:
            return self.HTML
        name = url.rsplit("/", 1)[1]
        if name in self.errors:
            raise urllib.error.HTTPError(url, self.errors[name], "error", {}, None)
        return self.FILES[name]

    errors = {"gif.js": 404}

    def download(self, cache=None):
        self.fetched = []
        with (
            mock.patch.object(sync, "fetch", self.fake_fetch),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return sync.download_bundle(cache)

    def test_crawls_every_chunk_once(self):
        version, sources = self.download()
        self.assertEqual(version, "3.2.35")
        self.assertEqual(sorted(sources), sorted(self.FILES.values()))
        self.assertEqual(len(self.fetched), 1 + len(self.FILES) + 1)  # gif.js asked once

    def test_cache_is_filled_then_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.download(Path(tmp))
            self.assertEqual(sorted(os.listdir(tmp)), sorted(self.FILES))
            self.assertEqual(self.download(Path(tmp)), first)
            # only the page itself, and the reference that isn't a chunk
            self.assertEqual(
                self.fetched, [sync.HUB, "https://cdn.test/production/3.2.35/static/gif.js"]
            )

    def test_changed_hub_page_stops(self):
        self.HTML = "<html>new design</html>"
        with self.assertRaises(SystemExit) as e:
            self.download()
        self.assertIn("no index-*.js", str(e.exception))

    def test_missing_entry_stops(self):
        self.errors = {"index-ab1.js": 404}
        with self.assertRaises(urllib.error.HTTPError):
            self.download()

    def test_server_error_stops(self):
        self.errors = {"gif.js": 404, "b.js": 503}
        with self.assertRaises(urllib.error.HTTPError):
            self.download()

    def test_fetch_sends_a_user_agent_and_decodes(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = "héllo".encode()
        with mock.patch.object(sync.urllib.request, "urlopen", return_value=response) as urlopen:
            self.assertEqual(sync.fetch("https://hub.test/"), "héllo")
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://hub.test/")
        self.assertIn("omarchy-atk-hub", request.get_header("User-agent"))
        self.assertEqual(urlopen.call_args.kwargs, {"timeout": 60})


class CommandTest(unittest.TestCase):
    """tools/sync-devices.py's command line, writing into a temporary tree."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        paths = {
            "ROOT": self.root,
            "CATALOG": self.root / "devices.json",
            "POLICY": self.root / "policy.json",
            "POLICY_SHARED": self.root / "policy-shared.json",
            "RULE": self.root / "71.rules",
            "RULE_SHARED": self.root / "71-shared.rules",
        }
        for name, path in paths.items():
            patcher = mock.patch.object(sync, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.downloads = []

        def download(cache):
            self.downloads.append(cache)
            return "9.9", [BUNDLE, MICE]

        patcher = mock.patch.object(sync, "download_bundle", download)
        patcher.start()
        self.addCleanup(patcher.stop)
        # the firmware server, offline: the A9 Ultra's newest is 3.01
        patcher = mock.patch.object(
            sync, "latest_firmware", lambda dev_id, mark: "3.01" if mark == "a9" else None
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_sync(self, *args):
        out = io.StringIO()
        code = 0
        with (
            mock.patch.object(sys, "argv", ["sync-devices.py", *args]),
            contextlib.redirect_stdout(out),
        ):
            try:
                sync.main()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_a_list_failing_the_checks_is_not_written(self):
        code, out = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("not writing the fetched list", out)
        self.assertFalse(sync.CATALOG.exists())

    def test_force_writes_catalog_policies_and_rules(self):
        cache = self.root / "cache"
        code, out = self.run_sync("--force", "--cache", str(cache))
        self.assertEqual((code, self.downloads), (0, [cache]))
        self.assertTrue(cache.is_dir())
        catalog = json.loads(sync.CATALOG.read_text())
        self.assertEqual(catalog["hub"], "9.9")
        self.assertIn(f"{len(catalog['devices'])} added, 0 removed", out)
        for path in (sync.POLICY, sync.POLICY_SHARED, sync.RULE, sync.RULE_SHARED):
            self.assertTrue(path.exists(), path)
        a9 = next(d for d in catalog["devices"] if d["id"] == "373b:1119")
        self.assertEqual(a9["latestFw"], "3.01")
        self.assertIn("newest firmware known for 1 devices", out)

    def test_a_healthy_list_compares_with_the_previous_one(self):
        self.run_sync("--force")
        with mock.patch.object(sync, "sanity_problems", return_value=[]):
            code, out = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("0 added, 0 removed", out)

    def test_check_finds_stale_files_until_rendered(self):
        self.run_sync("--force")
        sync.RULE.write_text("edited by hand\n")
        sync.POLICY.unlink()
        code, out = self.run_sync("--check")
        self.assertEqual(code, 1)
        self.assertIn("71.rules is out of date", out)
        self.assertIn("policy.json is out of date", out)
        self.assertEqual(self.run_sync("--render")[0], 0)
        self.assertEqual(self.run_sync("--check"), (0, ""))

    def test_script_entry_point_checks_the_shipped_files(self):
        with mock.patch.object(sys, "argv", [SYNC, "--check"]), self.assertRaises(SystemExit) as e:
            runpy.run_path(SYNC, run_name="__main__")
        self.assertEqual(e.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
