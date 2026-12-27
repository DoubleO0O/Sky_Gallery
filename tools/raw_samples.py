"""Fetch only hash-pinned CC0 samples from the public raw.pixls.us archive."""
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

INDEX = "https://raw.pixls.us/json/getrepository.php"
CHOICES = {
    "cr2": ("Canon", "EOS 350D"),
    "cr3": ("Canon", "EOS R6"),
    "nef": ("Nikon", "D2Hs"),
    "arw": ("Sony", "ILCE-7S"),
    "raf": ("Fujifilm", "X-Pro1"),
    "dng": ("Canon", "Canon PowerShot A410"),
}

# These exact files have known active areas, thumbnails and independent
# camera renditions. A different shot from the same model is not interchangeable.
ORIGINALS = {
    "cr2": (758, "8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38"),
    "cr3": (4659, "74abb0a113d075ad9887a058082f40dd2a938c4813a08474d82356f11a027778"),
    "nef": (2852, "9ea1c3d5d6c8a11f33239079559f1f0c86bbdb9440a2c7d2578368647abf7ea4"),
    "arw": (1582, "a35ebb2fbec929daa5beb20d1ce5c15a8aac7b1a7a231455387f3df8a7442e07"),
    "raf": (1191, "0b1046c299d9eb222a8f003bd047f2a34f507da0d1704ac32cefbc82f799d121"),
    "dng": (1327, "f0d2fe47507fadf50008bddbc6bd2c5e39fddbe90cca6bca72dd360fa0e0eb38"),
}


def matches_source(suffix, url, sha):
    identifier, expected = ORIGINALS[suffix]
    prefix = f"https://raw.pixls.us/getfile.php/{identifier}/nice/"
    return (sha == expected and url.startswith(prefix)
            and bool(re.fullmatch(r"[A-Za-z0-9._%():+-]+\."+suffix, url[len(prefix):], re.I)))


def download(url, path):
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--max-time", "150", "--max-filesize", "80000000",
                    "--retry", "2", url, "-o", str(path)], check=True)


def obtain(path, url, checksum=None):
    if not path.exists() and not path.is_symlink():
        with TemporaryDirectory(dir=path.parent) as tmp:
            incoming = Path(tmp)/"download"
            download(url, incoming)
            if checksum and hashlib.sha256(incoming.read_bytes()).hexdigest() != checksum:
                raise ValueError("unexpected camera download")
            path.hardlink_to(incoming)
    if not path.is_file() or path.is_symlink():
        raise ValueError("unexpected camera sample path")
    if checksum and hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
        raise ValueError("unexpected camera sample")


def main():
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    index = root / "raw-index.json"
    obtain(index, INDEX)
    rows = json.loads(index.read_text())["data"]
    selected = {}
    for suffix, model in CHOICES.items():
        valid = [r for r in rows if "/publicdomain/zero/1.0/" in r[5] and
                 "." + suffix + "'" in r[7].lower() and 3 <= float(r[3] or 0) <= 24 and
                 r[0] == model[0] and "sraw" not in r[2].lower() and "mraw" not in r[2].lower()]
        for row in valid:
            if ORIGINALS[suffix][1] not in row[7] or row[1] != model[1]:
                continue
            link = html.unescape(re.search("href='(https://raw.pixls.us/getfile.php/[^']+)'", row[7])[1])
            digest = re.search(r">([0-9a-f]{64})<", row[7])[1]
            url = quote(link, safe=":/")
            if not matches_source(suffix, url, digest):
                continue
            target = root / ("reference." + suffix)
            obtain(target, url, digest)
            selected[suffix] = {"source": url, "sha256": digest, "camera": row[:4],
                                "rights": "CC0-1.0", "attribution": "raw.pixls.us"}
            print(suffix, row[:2], digest, flush=True)
            break
    if len(selected) != len(CHOICES):
        sys.exit("Some camera samples remain unavailable")
    manifest = root/"raw-sources.json"
    if not manifest.exists():
        with manifest.open("x") as stream:
            json.dump(selected, stream, indent=2)
    elif manifest.is_symlink() or json.loads(manifest.read_bytes()) != selected:
        sys.exit("Existing camera manifest differs. Use a fresh fixture directory.")


if __name__ == "__main__":
    main()
