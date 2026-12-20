"""One catalogue for format preferences, Arch package IDs and backend probes."""
from dataclasses import dataclass
from pathlib import Path
from functools import cached_property
import json
import re
import shutil

from .raster import BROWSE, FAMILIES, variant

LEVELS = ("常规", "高级", "专业", "终极", "全部")
CORE_DEPENDENCIES = ("glibc", "libgcc", "gtk4", "python", "python-gobject", "python-cairo",
                     "bubblewrap", "util-linux", "adwaita-icon-theme", "pacman", "gnupg")


@dataclass(frozen=True)
class Format:
    key: str
    name: str
    level: int
    module: str
    extensions: tuple
    tools: tuple

    def matches(self, query):
        needle = query.strip().lower().lstrip(".")
        return not needle or any(needle in s.lower() for s in (self.key, self.name, *self.extensions))


@dataclass(frozen=True)
class Module:
    key: str
    title: str
    packages: tuple
    probe: str
    note: str

    @property
    def package(self):
        return "sky-gallery-" + self.key

    @cached_property
    def formats(self):
        return tuple(f for f in FORMATS.values() if f.module == self.key)


MODULES = {m.key: m for m in (
    Module("raster", "常规图像", ("python-pillow", "libwebp", "python-pyvips"), "png",
           "照片、大图分块、位图与 GIF 播放"),
    Module("modern", "高级图像", ("python-pillow", "libwebp", "libavif", "libheif", "libjxl"),
           "apng", "HEIF、JPEG XL 与新式动图"),
    Module("raw", "相机原片", ("python-pillow", "libraw"), "dng", "RAW 显影与内嵌预览"),
    Module("design", "设计与矢量", ("python-pillow", "imagemagick", "librsvg", "ghostscript"),
           "svg", "合成图、内嵌预览和矢量栅格化"),
    Module("hdr", "高动态范围", ("python-pillow", "imagemagick", "openexr"), "hdr", "以 SDR 映射展示"),
    Module("extra", "其他位图", ("python-pillow", "openjpeg2"), "qoi", "纹理和专业位图"),
    Module("pages", "多页文档", ("python-pillow", "poppler", "python-pyvips"), "pdf", "PDF 和多页 TIFF 阅读"),
    Module("archives", "压缩包直览", ("python-pillow", "libarchive"), "zip", "逐项只读，不执行归档内容"),
    Module("metadata", "专业信息", ("python-pillow", "perl-image-exiftool"),
           "jpg", "读取扩展拍摄信息，不上传"),
    Module("editor", "轻编辑", ("python-pillow", "libwebp", "fontconfig"), "png", "裁剪、标注与批量导出"),
    Module("library", "本地图库", ("python-pillow", "sqlite"), "png", "按用户指定的目录建立索引"),
    Module("video", "视频缩略图", ("python-pillow", "ffmpegthumbnailer"), "avi", "按需生成，点击才交给播放器"),
)}


def fmt(key, name, level, module, suffix="", tools=""):
    return Format(key, name, level, module, tuple((suffix or key).split()), tuple(tools.split()))


FORMATS = {f.key: f for f in (
    fmt("jpeg", "JPEG", 1, "raster", "jpg jpeg jpe"),
    fmt("png", "PNG", 1, "raster"),
    fmt("bmp", "BMP", 1, "raster", "bmp dib"),
    fmt("gif", "GIF · 含动画", 1, "raster"),
    fmt("webp", "WebP", 1, "raster"),
    fmt("ico", "ICO", 1, "raster"),
    fmt("tiff", "TIFF", 1, "raster", "tif tiff"),
    fmt("avif", "AVIF", 2, "modern"),
    fmt("heic", "HEIC", 2, "modern", tools="heif-dec"),
    fmt("heif", "HEIF", 2, "modern", "heif hif", "heif-dec"),
    fmt("jxl", "JPEG XL", 2, "modern", tools="djxl"),
    fmt("apng", "APNG", 2, "modern", "apng png"),
    fmt("webp-motion", "动态 WebP", 2, "modern", "webp"),
    fmt("avif-motion", "动态 AVIF", 2, "modern", "avif"),
    *(fmt(k, k.upper(), 3, "raw", tools="dcraw_emu") for k in ("cr2", "cr3", "nef", "arw", "raf", "dng")),
    *(fmt(k, k.upper(), 3, "design", tools=t) for k, t in (
        ("psd", "magick"), ("psb", "magick"), ("xcf", "magick"), ("kra", ""),
        ("svg", "rsvg-convert"), ("svgz", "rsvg-convert"), ("eps", "gs"))),
    fmt("exr", "EXR", 3, "hdr", tools="magick"),
    fmt("hdr", "HDR", 3, "hdr", "hdr rgbe", "magick"),
    *(fmt(k, k.upper(), 4, "extra") for k in ("dds", "tga", "qoi", "pcx")),
    fmt("jp2", "JPEG 2000", 4, "extra", "jp2 j2k jpf jpx"),
    fmt("pdf", "PDF · 多页", 4, "pages", tools="pdftoppm pdfinfo"),
    fmt("tiff-pages", "多页 TIFF", 4, "pages", "tif tiff"),
    *(fmt(k, k.upper(), 5, "archives") for k in ("zip", "rar", "7z", "cbz", "cbr")),
)}
VIDEO = frozenset("mp4 mov mkv avi webm m4v mpg mpeg".split())


def choices(level):
    if not 0 <= level <= 5:
        raise ValueError("无效格式级别")
    return {key for key, f in FORMATS.items() if f.level <= level}


def preset(selection):
    return next((n for n in range(6) if choices(n) == set(selection)), None)


def matches(path):
    suffix = Path(path).suffix.lower().lstrip(".")
    return [f for f in FORMATS.values() if suffix in f.extensions]


def identify(path, info=None):
    candidates = matches(path)
    if not candidates:
        return None
    if info and candidates[0].key in BROWSE and info.get("format") in FAMILIES:
        return FORMATS[variant(info["format"], info.get("parts", 1))]
    if info and info.get("parts", 1) > 1:
        return candidates[-1]
    return candidates[0]


def extensions(selection):
    return set(s for key in selection if key in FORMATS for s in FORMATS[key].extensions)


def plan_modules(selected, features=()):
    """Return packages and shared dependencies once, independently of activation."""
    modules = {FORMATS[k].module for k in selected if k in FORMATS}
    modules.update(k for k in features if k in MODULES and not MODULES[k].formats)
    deps = {dep for module in modules for dep in MODULES[module].packages}
    return sorted(modules), sorted(deps)


def file_stamp(path):
    try:
        entry = path.stat()
        return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns
    except OSError:
        return None


class Inventory:
    def __init__(self, directory=None):
        self.directory = directory or Path(__file__).resolve().parent.parent / "modules"
        self.source = (self.directory.parent / "Cargo.toml").is_file() and directory is None
        self.managed = self.directory == Path("/usr/lib/sky-gallery/modules")
        self.installed = {}
        self.broken = {}
        self.stamps = {}
        self.probe()

    def probe(self):
        installed = {}
        broken = {}
        stamps = {}
        for module in MODULES.values():
            manifest = self.directory / (module.key + ".json")
            example = self.directory / (module.key + "." + module.probe)
            stamps[module.key] = file_stamp(manifest), file_stamp(example)
            if stamps[module.key][0]:
                try:
                    if not manifest.is_file() or manifest.is_symlink() or stamps[module.key][0][2] > 4096:
                        raise ValueError
                    data = json.loads(manifest.read_text())
                    if (data["module"] != module.key or data["abi"] != 1
                            or not re.fullmatch(r"[a-zA-Z0-9._+:-]{1,100}", data["version"])):
                        raise ValueError
                    installed[module.key] = data["version"]
                    missing = [t for f in module.formats for t in f.tools if not shutil.which(t)]
                    if missing:
                        broken[module.key] = "缺少 " + "、".join(sorted(set(missing)))
                    if self.managed and (not example.is_file() or example.is_symlink()):
                        broken[module.key] = "验证样本缺失"
                except (ValueError, KeyError, TypeError, OSError, RecursionError):
                    broken[module.key] = "组件信息不完整"
            elif self.source:
                # Source builds run the implementations directly. System installs
                # only trust manifests in the package-owned module directory.
                installed[module.key] = "源码"
        self.installed = installed
        self.broken = broken
        self.stamps = stamps

    def system_probe(self):
        """Use the package database even when a manifest was accidentally removed."""
        if not self.managed:
            return
        from .transactions import Failure, invoke
        if Path("/var/lib/pacman/db.lck").exists():
            raise Failure("M-LOCK")
        rows = invoke(["/usr/bin/pacman", "-Q"]).splitlines()
        db = dict(line.split(" ", 1) for line in rows if " " in line)
        if Path("/var/lib/pacman/db.lck").exists():
            raise Failure("M-LOCK")
        for key, module in MODULES.items():
            actual = db.get(module.package)
            if actual != self.installed.get(key):
                self.broken[key] = "包数据库与组件文件不一致"
                if actual:
                    self.installed[key] = actual
                else:
                    self.installed.pop(key, None)
            elif actual and actual != db.get("sky-gallery"):
                self.broken[key] = "组件与核心版本不一致"
        return db.get("sky-gallery")

    def available(self, key):
        return key in self.installed and key not in self.broken

    def identity(self, key):
        return self.installed.get(key), self.broken.get(key), self.stamps.get(key)
