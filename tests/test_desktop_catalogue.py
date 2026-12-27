"""Read-only contracts for optional desktop consumers and signed batch planners."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gallery import desktop_catalogue as api
from gallery.formats import CORE_DEPENDENCIES, Inventory, MODULES
from gallery.modules import Registry
from gallery.transactions import Failure

VERSION = "0.1.0-71"


class DesktopCatalogue(unittest.TestCase):
    def test_one_state_and_no_private_data_in_any_consumer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"raster.json").write_text(json.dumps(dict(module="raster", abi=1, version=VERSION)))
            reg = Registry({"formats": ["png", "svg"], "features": ["editor"],
                            "folder": "/private/album", "unknown": "private"}, Inventory(root))
            out = api.describe(reg, VERSION)
            self.assertEqual(set(out["modules"]), set(MODULES))
            self.assertNotIn("private", json.dumps(out))
            self.assertNotIn(tmp, json.dumps(out))
            self.assertEqual(out["modules"]["raster"]["state"], "待验证")
            self.assertEqual(out["modules"]["raster"]["selected_formats"], ["png"])
            self.assertEqual(out["modules"]["editor"]["state"], "未安装")
            self.assertTrue(out["modules"]["editor"]["selected"])
            self.assertTrue(out["modules"]["design"]["selected"])
            reg.accepted("raster")
            row = api.describe(reg, VERSION)["modules"]["raster"]
            self.assertTrue(row["verified"])
            self.assertEqual(row["state"], "启用")
            reg.prefs["formats"] = []
            self.assertEqual(api.describe(reg, VERSION)["modules"]["raster"]["state"], "已安装停用")
            reg.problems["raster"] = "M-LOADER"
            row = api.describe(reg, VERSION)["modules"]["raster"]
            self.assertEqual(row["state"], "故障")
            self.assertFalse(row["verified"])

    def test_never_control_first_login_or_auto_install(self):
        state = "initial"
        notes = 0
        for event in ("offline", "offline", "online", "online", "offline", "online", "skip",
                      "online", "offline", "online", "continue", "offline", "online"):
            row = api.transition(state, event)
            state = row["state"]
            notes += row["hint"] == "inline"
            self.assertEqual(row["offer_catalogue"], event == "continue")
            self.assertFalse(row["install"] or row["owns_first_login"])
        self.assertEqual(notes, 1)
        skipped = api.transition("initial", "skip")["state"]
        self.assertEqual(api.transition(skipped, "online")["hint"], "none")
        for args in (("initial", "run"), ("not-a-state", "continue"), ("initial", "sudo")):
            with self.assertRaises(Failure):
                api.transition(*args)

    def test_checked_batch_refuses_mixed_sources_missing_pins_and_partial_updates(self):
        pinned = {"schema": 1, "repository": "staged", "core": VERSION,
                  "packages": {name: [v, digest*64] for name, v, digest in (
                      ("sky-gallery", VERSION, "1"), ("sky-gallery-extra", VERSION, "2"),
                      ("python-pillow", "13-2", "3"), ("openjpeg2", "2-4", "4"))}}
        pinned["packages"].update({k: ["1-1", "7"*64] for k in CORE_DEPENDENCIES})
        installed = {"sky-gallery": VERSION, "python-pillow": "13-2", **dict.fromkeys(CORE_DEPENDENCIES, "1-1")}
        rows = [("sky-gallery", VERSION, "staged", "1"*64),
                ("sky-gallery-extra", VERSION, "staged", "2"*64), ("openjpeg2", "2-4", "staged", "4"*64)]
        result = api.check_batch(pinned, "extra", rows, installed)
        self.assertEqual(result["repository"], "staged")
        self.assertEqual(result["packages"], ["openjpeg2", "sky-gallery-extra"])
        for fields in ({"schema": True}, {"repository": "unrelated"}, {"core": "0.0.1-1"},
                       {"run": "no"}, {"packages": {}}, {"repository": "../other"}):
            with self.subTest(fields=fields), self.assertRaises(Failure):
                api.check_batch(pinned | fields, "extra", rows, installed)
        for change in ([*rows[:2], ("openjpeg2", "2-4", "other", "4"*64)], rows[:2], rows[1:],
                       [*rows, rows[-1]], [*rows[:2], ("openjpeg2", "2-4", "staged", "9"*64)]):
            with self.assertRaises(Failure):
                api.check_batch(pinned, "extra", change, installed)
        for change in ({"sky-gallery": "0.0.1-1"}, {"openjpeg2": "1-1"}, {"python-pillow": "13-1"}, {"gtk4": "2-1"}):
            with self.assertRaises(Failure):
                api.check_batch(pinned, "extra", rows, installed | change)

    def test_unrecognized_calls_cannot_launch_the_desktop(self):
        with patch.object(api, "catalogue") as probe:
            for args in (["--catalogue-v1", "start"], ["--catalogue-v1", "--verify", "other"],
                         ["--check-batch-v1", "--unsafe"], ["--welcome-v1"]):
                with self.subTest(args=args), self.assertRaises(Failure):
                    api.request(args)
            probe.assert_not_called()

    def test_only_managed_packages_can_report_verified_state(self):
        with patch.object(Inventory, "system_probe", return_value=VERSION):
            with self.assertRaises(Failure):
                api.catalogue(True)

    def test_resolver_rejects_a_different_gallery_batch_even_without_a_declared_core_upgrade(self):
        from gallery.transactions import resolve
        entry = "|".join(("sky-gallery-extra", "0.1.0-72", "gallery-release", "extra.pkg.tar.zst",
                          "https://packages.example.invalid/extra.pkg.tar.zst", "2"*64, "A"*72))
        with patch("gallery.transactions.invoke", side_effect=[entry, "sky-gallery "+VERSION]), \
                patch("gallery.transactions.tarfile.open") as database:
            with self.assertRaisesRegex(Failure, "M-CONFLICT"):
                resolve("extra", "install")
            database.assert_not_called()
