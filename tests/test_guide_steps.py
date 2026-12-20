"""The rehearsal must use exactly the reviewed local packages, messages and sample files."""
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from test_offline_guide import example

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from arch_guide import COLORS, SAMPLES, actions, commands, installed_payloads, operation, paired, preflight
    from offline_guide import create
    from record_guide import TOPICS, browser_checks, check_operation, desktop
    from record_modules import digest
    from payloads import installed_file


class GuideSteps(unittest.TestCase):
    def test_checksum_receipts_cover_every_file_with_legacy_or_quoted_sample_names(self):
        folder = Path("/private/export")
        names = ["samples/"+name for name in SAMPLES]
        package = "sky-gallery-0.1.0-31-x86_64.pkg.tar.zst"
        sums = dict.fromkeys([*names, "packages/"+package, "packages/packages.sha256"], "a"*64)
        plain = [name+": OK" for name in sums]
        quoted = ["'"+name+"': OK" for name in names]+plain[2:]

        def check(lines, warning=b"", inner=package+": OK"):
            results = [CompletedProcess([], 0, ("\n".join(lines)+"\n").encode(), warning),
                       CompletedProcess([], 0, (inner+"\n").encode(), b"")]
            with patch("arch_guide.inputs", return_value=sums), patch("arch_guide.sp.run", side_effect=results):
                return preflight(folder, "b"*64, sums)

        self.assertEqual(check(plain), [4, 1])
        self.assertEqual(check(quoted), [4, 1])
        for invalid in (quoted[:-1], quoted+[quoted[0]], [quoted[1], *quoted[1:]],
                        ["'samples/other.png': OK", *quoted[1:]], [plain[0], *quoted[1:]],
                        [quoted[0].replace(": OK", ": FAILED"), *quoted[1:]]):
            with self.subTest(lines=invalid), self.assertRaises(ValueError):
                check(invalid)
        with self.assertRaises(ValueError):
            check(quoted, b"malformed checksum\n")
        with self.assertRaises(ValueError):
            check(quoted, inner="another.pkg.tar.zst: OK")

    def test_browser_requires_named_topics_and_unique_verified_captures(self):
        with tempfile.TemporaryDirectory() as tmp, patch("record_guide.SCREENS", [(108, 80, False)]):
            root = Path(tmp).resolve()
            pins = {}
            for n, step in enumerate(("open", "names", "repair", "status")):
                photo = Image.new("RGB", (108, 80), (n*12, 75, 184))
                for x in range(45):
                    photo.putpixel((x, 24), (x*3, 102, 79))
                file = root/f"108-{step}.png"
                photo.save(file)
                pins[file.name] = digest(file)
            view = dict(width=108, height=80, scripting=False, sections=TOPICS, images=2, repair="repair", cases=10)

            def verify(row=view, hashes=pins):
                browser_checks(root, dict(checks=[row], captures=hashes), "repair", cases=10)

            verify()
            for change in (dict(sections=TOPICS[1:]), dict(sections=TOPICS[::-1]), dict(scripting=0), dict(cases=9)):
                with self.assertRaises(ValueError):
                    verify(view | change)
            for hashes in (dict(list(pins.items())[1:]), pins | {"108-names.png": pins["108-open.png"]}):
                with self.assertRaises(ValueError):
                    verify(hashes=hashes)
            Image.new("RGB", (108, 80)).save(root/"108-names.png")
            with self.assertRaises(ValueError):
                verify()
            with self.assertRaises(ValueError):
                verify(hashes=pins | {"108-names.png": digest(root/"108-names.png")})

    def test_replacement_after_preview_stops_before_privilege_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            name = "packages/sky-gallery-raster-0.1.0-26-x86_64.pkg.tar.zst"
            package = folder/name
            package.parent.mkdir()
            package.write_bytes(b"approved")
            pins = {name: digest(package)}
            args = ["sudo", "pacman", "-U", "./"+name]

            def preview(argv, **opts):
                self.assertEqual(argv[0], "/usr/bin/pacman")
                package.write_bytes(b"other")
                return type("Preview", (), {"stdout": b"sky-gallery-raster 0.1.0-26\n"})

            with (patch("arch_guide.LOCK", folder/"db.lck"),
                  patch("arch_guide.sp.run", side_effect=preview) as run, self.assertRaises(ValueError)):
                operation("repair", args, folder, "0.1.0-26", folder, pins)
            self.assertEqual(run.call_count, 1)
            self.assertFalse((folder/"repair.log").exists())

    def test_read_back_installed_files_before_each_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            name = "usr/bin/sky-gallery"
            path = root/name
            path.parent.mkdir(parents=True)
            path.write_bytes(b"original")
            listing = {"sky-gallery": {name: installed_file(path)}}
            installed_payloads(root, listing, ["sky-gallery"])
            for changed in ("content", "mode", "link"):
                with self.subTest(changed=changed), self.assertRaises(ValueError):
                    if changed == "content":
                        path.write_bytes(b"other")
                    elif changed == "mode":
                        path.write_bytes(b"original")
                        path.chmod(0o711)
                    else:
                        path.rename(root/"other")
                        path.symlink_to(root/"other")
                    installed_payloads(root, listing, ["sky-gallery"])

    def test_both_readers_agree_on_every_operation(self):
        build = example()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            create(build, root)
            plan = commands(root, build)
            self.assertEqual(plan["open"], ["sky-gallery", "--", "./samples/01 云海 #1.png"])
            self.assertEqual(plan["install"][3:], ["./packages/sky-gallery-0.1.0-25-x86_64.pkg.tar.zst",
                                                   "./packages/sky-gallery-raster-0.1.0-25-x86_64.pkg.tar.zst"])
            self.assertEqual(plan["repair"][3:], plan["install"][4:])
            self.assertEqual(plan["remove"], ["sudo", "pacman", "-R", "sky-gallery-raster", "sky-gallery"])
            pins = {file: digest(root/file) for file in ("README.txt", "index.html")}
            self.assertEqual(commands(root, build, sums=pins), plan)
            for file in ("README.txt", "index.html"):
                path = root/file
                original = path.read_text()
                path.write_text(original+"\n")
                with self.assertRaises(ValueError):
                    commands(root, build, sums=pins)
                for wrong, replacement in (("sha256sum -c SHA256SUMS", "true"), ("./packages/", "../"),
                                           ("sky-gallery --", "sky-gallery -v"),
                                           ("sudo pacman -U", "sudo pacman -U --noscriptlet"),
                                           ("sudo pacman -R sky-gallery-raster", "sudo pacman -Rs sky-gallery-raster"),
                                           ("sky-gallery-raster-0.1.0-25", "sky-gallery-raster-0.1.0-26")):
                    with self.subTest(file=file, change=wrong), self.assertRaises(ValueError):
                        path.write_text(original.replace(wrong, replacement))
                        commands(root, build)
                path.write_text(original)

    def test_recent_prior_guide_must_still_include_its_exact_repair_command(self):
        older = example()
        build = older | {"version": "0.1.0-26", "packages": {
            k.replace("0.1.0-25", "0.1.0-26"): v for k, v in older["packages"].items()}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            create(build, root)
            expected = commands(root, build)
            self.assertEqual(commands(root, build, prior=True), expected)
            command = " ".join(expected["repair"])
            for name in ("README.txt", "index.html"):
                path = root/name
                document = path.read_text()
                self.assertEqual(document.count(command), 1)
                for replacement in ("", command.replace("0.1.0-26", "0.1.0-25")):
                    with self.subTest(name=name, replacement=replacement), self.assertRaises(ValueError):
                        path.write_text(document.replace(command, replacement))
                        commands(root, build, prior=True)
                path.write_text(document)

    def test_demonstrate_rollback_only_with_distinct_releases(self):
        old = example()
        new = old | {"version": "0.1.0-26", "source": "b"*40,
                     "packages": {k.replace("0.1.0-25", "0.1.0-26"): "0"*64 for k in old["packages"]}}
        paired(new, old)
        for a, b in ((new, new), (old, new), (new, old | {"source": new["source"]}),
                     (new, old | {"version": "0.1.0-27"})):
            with self.assertRaises(ValueError):
                paired(a, b)

    def test_unrequested_installations_and_false_repairs_are_rejected(self):
        self.assertEqual(list(actions()), ["install", "missing", "repair", "rollback", "upgrade", "remove"])
        section = ":: Processing package changes...\n"
        transaction = "installing sky-gallery-raster...\n"
        check_operation("repair", section+transaction)
        for log in ("", section, section+transaction*2, section+transaction+"installing other...\n",
                    section+transaction+"error: failed\n", section+transaction+section,
                    section+"reinstalling sky-gallery-raster...\n", section+"installing sky-gallery...\n"):
            with self.subTest(log=log), self.assertRaises(ValueError):
                check_operation("repair", log)

    def test_first_run_requires_two_real_screen_colors_and_keyboard_return(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            launch = ["sky-gallery", "--", "./samples/"+SAMPLES[0]]
            sums = {"samples/"+name: sha256(name.encode()).hexdigest() for name in SAMPLES}
            log = folder/"install-app.log"
            log.write_bytes(b"")
            data = dict(status=0, command=launch, pid=77, samples=[], captures=[], log=digest(log),
                        message="", controls=None)
            for n, key, name in ((0, "", "first"), (1, "Right", "second"), (0, "Left", "back")):
                path = folder/("install-"+name+".png")
                Image.new("RGB", (1920, 1080), COLORS[n]).save(path)
                data["captures"].append(dict(name=path.name, sha256=digest(path)))
                data["samples"].append(dict(title=SAMPLES[n]+" — Sky Gallery", key=key,
                                             input=sums["samples/"+SAMPLES[n]], rgb=list(COLORS[n])))
            self.assertEqual(desktop(folder, "install", data, launch, sums), 77)
            log.write_bytes(b"unexpected output")
            with self.assertRaises(ValueError):
                desktop(folder, "install", data, launch, sums)
            log.write_bytes(b"")
            for key, value in (("key", "Right"), ("title", "changed"), ("rgb", list(COLORS[1])),
                               ("input", sums["samples/"+SAMPLES[1]])):
                bad = deepcopy(data)
                bad["samples"][2][key] = value
                with self.assertRaises(ValueError):
                    desktop(folder, "install", bad, launch, sums)
            path = folder/"install-back.png"
            path.write_bytes((folder/"install-second.png").read_bytes())
            data["captures"][2]["sha256"] = digest(path)
            with self.assertRaisesRegex(ValueError, "different landscape"):
                desktop(folder, "install", data, launch, sums)
