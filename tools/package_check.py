"""Check installed payloads against a clean source tree before testing an Arch update."""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gallery.formats import CORE_DEPENDENCIES, MODULES
from tools.payloads import approved_bytes, decompress, regular_bytes

APP = "io.github.DoubleO0O.SkyGallery"
LIB = "usr/lib/sky-gallery/"
DOC = "usr/share/doc/sky-gallery/"
CONTROL = {".BUILDINFO", ".MTREE", ".PKGINFO"}


def expected(key, commit, version):
    if key:
        return {LIB+"modules/"+key+".json": {"module": key, "version": version, "abi": 1},
                LIB+"modules/"+key+"."+MODULES[key].probe: None}
    arch = ROOT/"packaging/arch"
    files = {"usr/bin/sky-gallery": None, LIB+"launcher.py": ROOT/"launcher.py",
             LIB+"package-helper": arch/"package-helper", DOC+"GUIDE.md": ROOT/"docs/GUIDE.md",
             DOC+"DEPENDENCIES.md": ROOT/"docs/DEPENDENCIES.md", DOC+"SOURCE_COMMIT": (commit+"\n").encode(),
             f"usr/share/applications/{APP}.desktop": arch/(APP+".desktop"),
             f"usr/share/icons/hicolor/scalable/apps/{APP}.svg": arch/(APP+".svg"),
             f"usr/share/polkit-1/actions/{APP}.policy": arch/(APP+".policy")}
    for path in (ROOT/"gallery").iterdir():
        if path.suffix in (".py", ".css") and path.is_file():
            files[LIB+"gallery/"+path.name] = path
    return files


def verify_metadata(lines, key, version):
    """Check package identity and all direct dependencies, including repeated fields."""
    package = MODULES[key].package if key else "sky-gallery"
    fields = {}
    for line in lines:
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition(" = ")
        if not sep or not value or name.strip() != name:
            raise ValueError("Invalid package metadata: "+package)
        fields.setdefault(name, []).append(value)
    if any(fields.get(name) != [value] for name, value in
           (("pkgname", package), ("pkgver", version), ("arch", "x86_64"))):
        raise ValueError("Package identity mismatch: "+package)
    deps = ("sky-gallery="+version, *MODULES[key].packages) if key else CORE_DEPENDENCIES
    optional = [] if key else ["polkit", MODULES["raster"].package]
    if (sorted(fields.get("depend", [])) != sorted(deps)
            or sorted(v.split(": ", 1)[0] for v in fields.get("optdepend", [])) != sorted(optional)):
        raise ValueError("Package dependencies do not match the catalogue: "+package)


def audit(stream, key, version, commit):
    files = expected(key, commit, version)
    controls = set(CONTROL)
    dirs = {str(folder) for path in files for folder in PurePosixPath(path).parents}
    seen = set()
    with tarfile.open(fileobj=stream, mode="r|", ignore_zeros=True) as archive:
        for item in archive:
            name = item.name
            if name in seen or len(seen) >= 256 or item.uid or item.gid:
                raise ValueError("Unexpected owner or duplicate archive member: "+name)
            seen.add(name)
            if item.isdir() and name in dirs:
                if item.size or item.mode != 0o755:
                    raise ValueError("Unexpected directory metadata: "+name)
                continue
            if (item.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or item.sparse
                    or not 0 < item.size <= 16*1024*1024 or item.mode & 0o6002):
                raise ValueError("Unexpected file type, size or mode: "+name)
            if name in controls:
                controls.remove(name)
                if name == ".PKGINFO":
                    lines = archive.extractfile(item).read().decode().splitlines()
                    verify_metadata(lines, key, version)
                continue
            if name not in files:
                raise ValueError("Unexpected or duplicate payload: "+name)
            source = files.pop(name)
            data = archive.extractfile(item).read()
            if isinstance(source, Path):
                source = source.read_bytes()
            if isinstance(source, bytes) and data != source:
                raise ValueError("Source mismatch: "+name)
            if isinstance(source, dict) and json.loads(data) != source:
                raise ValueError("Manifest mismatch: "+name)
            if name == LIB+"package-helper" and not data.startswith(b"#!/usr/bin/python3 -IB\n"):
                raise ValueError("The privileged helper must disable bytecode writes")
            if name == "usr/bin/sky-gallery" and not data.startswith(b"\x7fELF"):
                raise ValueError("Invalid launcher")
            if name in ("usr/bin/sky-gallery", LIB+"package-helper") and not item.mode & 0o111:
                raise ValueError("Missing execute permission: "+name)
    if files or controls:
        raise ValueError("Missing payload: "+str(sorted(set(files) | controls)))


def verify(build):
    commit = regular_bytes(build/"SOURCE_COMMIT", 128).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Missing source identity")
    inputs = {}
    for line in regular_bytes(build/"packages.sha256", 65536).decode().splitlines():
        digest, name = line.split("  ", 1)
        if name in inputs or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid checksum manifest")
        inputs[name] = digest
    pattern = r"sky-gallery-([0-9]+\.[0-9]+\.[0-9]+-[1-9][0-9]*)-x86_64\.pkg\.tar\.zst"
    versions = [m[1] for name in inputs if (m := re.fullmatch(pattern, name))]
    if len(versions) != 1:
        raise ValueError("One core package required")
    version = versions[0]
    outputs = {}
    for key in ("", *MODULES.keys()):
        stem = MODULES[key].package if key else "sky-gallery"
        name = f"{stem}-{version}-x86_64.pkg.tar.zst"
        path = build/name
        digest = inputs.pop(name, None)
        if not digest:
            raise ValueError("Missing package checksum: "+name)
        with decompress(approved_bytes(path, digest)) as stream:
            audit(stream, key, version, commit)
        outputs[name] = digest
    if inputs or set(outputs) != {f.name for f in build.glob("*.pkg.tar.zst")}:
        raise ValueError("Unexpected package in build")
    return {"commit": commit, "version": version, "packages": outputs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("build", type=Path)
    print(json.dumps(verify(parser.parse_args().build), indent=2))
