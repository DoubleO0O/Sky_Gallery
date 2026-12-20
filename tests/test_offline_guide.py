"""The offline first-run instructions must match this exact set of packages."""
import base64
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from offline_guide import MODULES, create, install, names, plain, rollback_notice, sections, volume_notice


def example():
    files = {name+"-0.1.0-25-x86_64.pkg.tar.zst": hashlib.sha256(name.encode()).hexdigest()
             for name in names()}
    return dict(schema=1, source="f"*40, version="0.1.0-25", epoch=1710000000,
                sources={"PKGBUILD": "a"*64}, packages=files)


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.links, self.packages, self.sources = [], [], [], []
        self.fieldset = None
        self.options = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if "href" in attrs:
            self.links.append(attrs["href"])
        if "src" in attrs:
            self.sources.append(attrs["src"])
        if "data-package" in attrs:
            self.packages.append(attrs["data-package"])
        if tag == "fieldset":
            self.fieldset = attrs.get("id")
        if tag == "input":
            self.options.append((attrs["value"], self.fieldset == "formats", "checked" in attrs))

    def handle_endtag(self, tag):
        if tag == "fieldset":
            self.fieldset = None


class GuideTests(unittest.TestCase):
    def test_format_group_excludes_optional_tools_and_starts_with_raster_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            create(example(), out)
            parser = Elements()
            parser.feed((out/"index.html").read_text())
            self.assertCountEqual(parser.options, [(key, bool(module.formats), key == "raster")
                                                   for key, module in MODULES.items()])

    def test_rollback_warning_is_visible_without_opening_the_full_manual(self):
        manual = (Path(__file__).resolve().parents[1]/"docs/GUIDE.md").read_text()
        warning, = [p for p in manual.split("\n\n") if p.startswith("请勿回退到")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            create(example(), out)
            page = (out/"index.html").read_text()
            section = page.split('<section id="remove">')[1].split("</section>")[0]
            for instructions in (section, (out/"README.txt").read_text()):
                with self.subTest(instructions=instructions[:30]):
                    self.assertIn(warning, instructions)
                    for note in volume_notice(manual):
                        self.assertIn(note, instructions)
                    for phrase in ("0.1.0-32", "Btrfs", "0.1.0-31", "意外索引", "复合图片", "暂停回退", "注销前", "草稿"):
                        self.assertIn(phrase, instructions)
            for instructions in (page.split('<section id="manual">')[1], (out/"README.txt").read_text()):
                self.assertIn("入库后才能评分或整理", instructions)
                self.assertIn("旧记录来自上一次开机", instructions)

    def test_both_upgrade_paths_are_required_in_their_original_order(self):
        manual = (Path(__file__).resolve().parents[1]/"docs/GUIDE.md").read_text()
        first, second = volume_notice(manual)
        for bad in (manual.replace(first, ""), manual.replace(second, ""),
                    manual.replace(second, second+"\n\n"+second),
                    manual.replace(first+"\n\n"+second, second+"\n\n"+first)):
            with self.assertRaisesRegex(ValueError, "volume"):
                volume_notice(bad)

    def test_rollback_notice_requires_one_complete_warning_in_the_right_section(self):
        heading = "## 升级、回退与卸载\n"
        warning = "\n请勿回退到早期版本。请暂停回退。\n"
        for manual in (warning, heading, heading+warning*2, heading+warning+heading,
                       heading+"\n## 其他\n"+warning, heading+"\n请勿回退到"):
            with self.subTest(manual=manual), self.assertRaisesRegex(ValueError, "rollback"):
                rollback_notice(manual)

    def test_manual_and_readme_use_the_export_root_and_offer_local_repair(self):
        manual = (Path(__file__).resolve().parents[1]/"docs/GUIDE.md").read_text()
        self.assertIn("sha256sum -c SHA256SUMS\n(cd packages && sha256sum -c packages.sha256)", manual)
        self.assertNotIn("\nsha256sum -c packages.sha256", manual)
        self.assertNotRegex(manual, r"\./sky-gallery-")
        self.assertIn("sky-gallery -- './samples/01 云海 #1.png'", manual)
        command = "sudo pacman -U ./packages/sky-gallery-raster-0.1.0-25-x86_64.pkg.tar.zst"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            create(example(), out)
            for name in ("README.txt", "index.html"):
                instructions = (out/name).read_text()
                with self.subTest(name=name):
                    self.assertEqual(instructions.count(command), 1)
                    for words in ("核心版本", "重新检测", "请勿覆盖原图", r"\xff", "反斜杠", "0.1.0-26", "错误图片",
                                  "0.1.0-27", "混合多选", "Harbor"):
                        self.assertIn(words, instructions)

    def test_version_locked_install_and_no_unknown_selection(self):
        ref = example()
        self.assertEqual(shlex.split(install(ref, ["raster"])), ["sudo", "pacman", "-U",
            "./packages/sky-gallery-0.1.0-25-x86_64.pkg.tar.zst",
            "./packages/sky-gallery-raster-0.1.0-25-x86_64.pkg.tar.zst"])
        self.assertEqual(len(shlex.split(install(ref, []))), 4)
        for bad in (["fake"], ["../raster"], ["editor", "editor"], ["raw;ls"]):
            with self.assertRaises(ValueError):
                install(ref, bad)
        for invalid in ({"packages": {}}, {"version": "0.1.0-25;ls"}, {"source": "HEAD"}):
            with self.assertRaises(ValueError):
                plain(ref | invalid)

    def test_offline_navigation_hashes_and_original_sample_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            data = example()
            create(data, out)
            page = (out/"index.html").read_text()
            parser = Elements()
            parser.feed(page)
            self.assertEqual(len(parser.ids), len(set(parser.ids)))
            self.assertTrue(all(link[1:] in parser.ids for link in parser.links if link.startswith("#")))
            self.assertTrue(all(link.startswith(("#", "docs/", "README.txt", "BUILD.json", "packages/"))
                                and ".." not in link for link in parser.links))
            self.assertEqual(set(parser.packages), set(data["packages"]))
            self.assertEqual(len(parser.packages), 13)
            self.assertEqual(len(parser.sources), 2)
            samples = list(sorted((out/"samples").iterdir()))
            self.assertEqual([p.name for p in samples], ["01 云海 #1.png", "02 山谷 (青).png"])
            for path, src in zip(samples, parser.sources):
                self.assertEqual(src, "data:image/png;base64,"+base64.b64encode(path.read_bytes()).decode())
            for tag in ("style", "script"):
                body, = re.findall("<"+tag+">(.*?)</"+tag+">", page, re.S)
                self.assertIn("'sha256-"+base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()+"'", page)
            self.assertIn("default-src 'none'", page)
            self.assertNotIn("unsafe-inline", page)
            self.assertNotIn("版本-发行号", page)
            self.assertNotIn("%%", page)
            for content in (page, (out/"README.txt").read_text()):
                for phrase in ("未通过稳定版验收", "sha256sum -c SHA256SUMS", "sudo pacman -R",
                               "sky-gallery-raster-0.1.0-25-x86_64.pkg.tar.zst", "验证", "01 云海 #1.png",
                               "回退", "签名", "普通用户"):
                    self.assertIn(phrase, content)
            with self.assertRaises(FileExistsError):
                create(data, out)

    def test_guide_text_is_never_html_or_script(self):
        rendered = sections("## 测试\n\n说明 <img src=x> 和 `</script>`\n\n- 恢复 **摘要**\n")
        self.assertNotIn("<img", rendered)
        self.assertNotIn("</script>", rendered)
        self.assertIn("<code>&lt;/script&gt;</code>", rendered)
        self.assertIn("<strong>摘要</strong>", rendered)
