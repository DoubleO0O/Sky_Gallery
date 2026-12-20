"""Generate an offline Chinese guide with verified package names and two original sample images."""
import argparse
import base64
import hashlib
from html import escape
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
from gallery.formats import MODULES
from payloads import manifest, require
from samples import generate

CORE = "sky-gallery"
OPEN = "sky-gallery -- './samples/01 云海 #1.png'"
LIST = "pacman -Qq | grep -E '^sky-gallery(-|$)'"
REMOVE = "sudo pacman -R sky-gallery-raster sky-gallery"
CHECK = "sha256sum -c SHA256SUMS"
RECHECK = "(cd packages && sha256sum -c packages.sha256)"
CONDITION = "开发候选，未通过稳定版验收。请在隔离桌面使用样图或副本，请勿覆盖原图。"
LOGOUT = "注销前请另存草稿并正常关闭所有窗口。“保存浏览会话”记录浏览位置和列表，不会保存编辑。"
LIBRARY = "图片入库后才能评分或整理。请启用本地图库，添加图片目录，或按 F 首次收藏时核对并确认索引范围。"
FILENAMES = (r"标题中的 \xff 表示一个无法直接显示的字节，\\ 表示文件名原有的反斜杠。"
             "按显示名称搜索图库。编辑、删除前先核对图片和文件名。")


def names():
    return [CORE, *(m.package for m in MODULES.values())]


def upgrade_blocks(manual):
    section = manual.split("## 升级、回退与卸载\n")
    require(len(section) == 2, "missing or ambiguous rollback section")
    return [p.strip() for p in section[1].split("\n## ")[0].strip().split("\n\n")]


def volume_notice(manual):
    """Keep the same boot and previous boot instructions in both formats."""
    blocks = upgrade_blocks(manual)
    notes = [p for p in blocks if p.startswith(("从旧开发包升级时", "如果旧记录来自上一次开机"))]
    require(len(notes) == 2 and "Btrfs" in notes[0] and "Ctrl+Shift+S" in notes[0]
            and "SG-CHANGED" in notes[1], "missing or ambiguous volume instructions")
    return notes


def rollback_notice(manual):
    """Use the packaged guide as the source for both visible rollback warnings."""
    warnings = [p for p in upgrade_blocks(manual) if p.startswith("请勿回退到")]
    require(len(warnings) == 1 and "暂停回退" in warnings[0], "missing or ambiguous rollback warning")
    return warnings[0]


def install(build, selection):
    mapping = manifest(build)
    require(len(selection) == len(set(selection)) and all(key in MODULES for key in selection), "unknown selection")
    packages = [CORE, *(m.package for key, m in MODULES.items() if key in selection)]
    return "sudo pacman -U " + " ".join("./packages/"+mapping[key] for key in packages)


def repair(build):
    return "sudo pacman -U ./packages/"+manifest(build)["sky-gallery-raster"]


def plain(build):
    command = install(build, ["raster"])
    manual = (ROOT/"docs/GUIDE.md").read_text(encoding="utf-8")
    volume = "\n\n".join(volume_notice(manual))
    return f"""天空画廊 {build['version']} 离线使用说明（Arch Linux x86_64）

{CONDITION}
源码 {build['source']}
完整操作手册见 index.html。此文件在没有浏览器或脚本时也可阅读。
下列命令都从含有此说明和 SHA256SUMS 的目录执行。每步核对输出后再继续。

1. 校验来源和文件

先用交付方独立提供的摘要核对压缩包或 SHA256SUMS。仅有同目录的清单无法证明来源。
解压后在该目录中打开终端，依次执行

    {CHECK}
    {RECHECK}

任何摘要不符都要停止。此目录不带测试密钥、测试签名仓或系统依赖。
安装需要管理员授权和相容的 Arch 软件源。缺依赖且本机没有缓存时需联网。
本机签名策略拒绝这些本地包时，停止并获取受信任的签名版本，切勿关闭校验。

2. 首次安装

先查看是否已有 Gallery，首次安装时可以没有输出。

    {LIST}

如果已有包，请先看第 5 步。首次看图只需要核心和常规图像。
确认系统和软件源一致后，检查提示中的软件包和依赖，再批准安装。

    {command}

3. 用普通用户打开

从应用菜单打开“天空画廊”，选择 samples 目录的“01 云海 #1.png”，也可以运行

    {OPEN}

应看到暖色云海和浅黄色太阳。按右方向键切换到“02 山谷 (青).png”，按左方向键回去。
按 0 适应窗口，1 看原大，F11 切换全屏，Esc 退出全屏。Ctrl+K 搜索操作。
仅安装核心无法解码这两张图。若未启用 PNG，请在“更多 → 格式与组件 → 图片格式”
选择“常规”并应用。安装不会主动改变默认打开方式。
{FILENAMES}
{LIBRARY}

4. 选择和修复组件

查看 index.html 的选装清单，或打开“更多 → 格式与组件 → 安装说明”。
手动加装时，只把本目录 packages 中所需的同版本组件包交给 pacman -U。
安装后点“重新检测”，在功能或格式页启用并应用，用“验证”读取组件样本。
图形安装另需可信签名仓、polkit 和授权代理。本目录不配置仓库。
离线时使用已装功能。拒绝授权或故障后先看诊断。请勿强删锁或终止系统事务。
需重启时先另存全部草稿，正常关闭窗口后重新打开。详细排错见 docs/GUIDE.md。

常规图像缺失或需要重装时，先保存工作并退出。检查核心版本

    pacman -Q sky-gallery

只有核心版本正好是 {build['version']} 时才可单独修复。重新执行第 1 步的两项校验，再运行

    {repair(build)}

重新打开“格式与组件”，点“重新检测”，在“功能与安装”里验证常规图像。
必要时重新启用 PNG。按第 3 步打开两张样图检查结果。

5. 升级、回退和卸载

{LOGOUT}
切换版本或卸载前，先保存工作并关闭应用。备份个人配置、图库和原图。用第 2 步的查询核对全部已装包。
升级或回退时，在目标版本目录重新执行校验。用同一条 sudo pacman -U 命令指定
该批核心与每个已装组件的完整文件名。缺包或版本不一致时先停止。
此目录仅有一个候选。回退需要另存的可信完整旧批次，没有旧批次时不要混用版本。

{volume}

{rollback_notice(manual)}
若只装了第 2 步的两个包，核对移除列表后再确认

    {REMOVE}

还有其他组件时将所有已装组件名加入同一条移除命令。只有核心时用 sudo pacman -R sky-gallery。
移除程序不会主动删除共享依赖、个人设置、图库或图片。重装前再次校验。

当前验收结果见 docs/ACCEPTANCE.md，已知限制与环境见 docs/TEST_REPORT.md 及 docs/INTEGRATION.md。
重建资料见 docs/HANDOFF.md 和 BUILD.json。项目发行许可未指定，请勿公开分发。
"""


def inline(text):
    parts = re.split(r"(`[^`]+`|\*\*[^*]+\*\*)", text)
    return "".join(("<code>"+escape(word[1:-1])+"</code>" if word.startswith("`")
                    else "<strong>"+escape(word[2:-2])+"</strong>" if word.startswith("**") else escape(word))
                   for word in parts)


def sections(markdown):
    """Render only the guide's headings, paragraphs, bullet lists and inline spans. Raw HTML is text."""
    result = []
    for piece in markdown.strip().split("\n\n"):
        if piece.startswith("## "):
            if result:
                result.append("</details>")
            result.append("<details><summary>"+escape(piece[3:])+"</summary>")
        elif piece.startswith("- "):
            require(all(line.startswith("- ") for line in piece.splitlines()), "mixed list")
            result.append("<ul>"+"".join("<li>"+inline(line[2:])+"</li>" for line in piece.splitlines())+"</ul>")
        else:
            require(result and not piece.startswith(("#", "```")), "unexpected guide section")
            result.append("<p>"+inline(piece)+"</p>")
    return "\n".join([*result, "</details>"])


def choices(build, formats):
    mapping = manifest(build)
    rows = []
    for key, module in MODULES.items():
        if bool(module.formats) != formats:
            continue
        checked = " checked" if key == "raster" else ""
        note = "、".join(f.name for f in module.formats) if formats else module.note
        rows.append(f'<label><input type="checkbox" value="{key}" data-package="{mapping[module.package]}"'
                    f'{checked}><span><b>{escape(module.title)}</b><small>{escape(note)}</small></span></label>')
    return "\n".join(rows)


def integrity(text):
    return "sha256-"+base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def render(build, images):
    mapping = manifest(build)
    require(set(names()) == mapping.keys(), "guide catalogue and package names differ")
    text = (ROOT/"docs/GUIDE.md").read_text(encoding="utf-8")
    before, marker, after = text.partition("## 看懂特殊文件名")
    require(marker and "## 安装与打开" in before and "## 窗口和工具栏" in after
            and len(images) == 2, "guide contents")
    template = (HERE/"offline_guide.html").read_text(encoding="utf-8")
    style = (HERE/"offline_guide.css").read_text(encoding="utf-8")
    script = (HERE/"offline_guide.js").read_text(encoding="utf-8")
    icon = (ROOT/"packaging/arch/io.github.DoubleO0O.SkyGallery.svg").read_text(encoding="utf-8")
    content = dict(style=style, script=script, icon=icon, css_hash=integrity(style), js_hash=integrity(script),
                   first=images[0], second=images[1], status=CONDITION, version=build["version"],
                   core=mapping[CORE], formats=choices(build, True), features=choices(build, False),
                   install=install(build, ["raster"]), start=OPEN, check=CHECK, recheck=RECHECK, remove=REMOVE,
                   listing=LIST, instructions=sections(marker+after), source=build["source"],
                   repair=repair(build), older=escape(rollback_notice(text)), logout=escape(LOGOUT),
                   volume="".join("<p>"+escape(note)+"</p>" for note in volume_notice(text)),
                   library=escape(LIBRARY))
    require(set(re.findall(r"%%([a-z_]+)%%", template)) == content.keys(), "guide template fields")
    return re.sub(r"%%([a-z_]+)%%", lambda m: content[m[1]], template)


def create(build, folder):
    intro = plain(build)
    paths = [folder/"samples", folder/"README.txt", folder/"index.html"]
    if any(p.exists() or p.is_symlink() for p in paths):
        raise FileExistsError("guide output already exists")
    with tempfile.TemporaryDirectory(prefix="sg-guide-") as temp:
        samples = generate(Path(temp))
        files = {s["name"]: (Path(temp)/s["name"]).read_bytes() for s in samples}
    require(list(files) == ["01 云海 #1.png", "02 山谷 (青).png"], "sample set changed")
    document = render(build, ["data:image/png;base64,"+base64.b64encode(data).decode() for data in files.values()])
    paths[0].mkdir()
    for name, data in files.items():
        with (paths[0]/name).open("xb") as out:
            out.write(data)
    for path, content in zip(paths[1:], (intro, document)):
        with path.open("x", encoding="utf-8", newline="\n") as out:
            out.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="verified local BUILD.json")
    parser.add_argument("output", type=Path, help="new preview directory")
    args = parser.parse_args()
    ref = json.loads(args.build.read_bytes())
    args.output.mkdir(mode=0o700)
    create(ref, args.output)
