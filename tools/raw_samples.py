"""Fetch only hash-pinned CC0 samples from the public raw.pixls.us archive."""
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import sys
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


def download(url, path):
    subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--max-time", "150", "--max-filesize", "80000000",
                    "--retry", "2", url, "-o", str(path)], check=True)


def main():
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    index = root / "raw-index.json"
    if not index.exists():
        download(INDEX, index)
    rows = json.loads(index.read_text())["data"]
    selected = {}
    for suffix, model in CHOICES.items():
        valid = [r for r in rows if "/publicdomain/zero/1.0/" in r[5] and
                 "." + suffix + "'" in r[7].lower() and 3 <= float(r[3] or 0) <= 24 and
                 r[0] == model[0] and "sraw" not in r[2].lower() and "mraw" not in r[2].lower()]
        valid.sort(key=lambda row: (row[1] != model[1], float(row[3])))
        for row in valid[:4]:
            link = html.unescape(re.search("href='(https://raw.pixls.us/getfile.php/[^']+)'", row[7])[1])
            digest = re.search(r">([0-9a-f]{64})<", row[7])[1]
            url = quote(link, safe=":/")
            target = root / ("reference." + suffix)
            if not target.exists():
                tmp = root / (digest + ".part")
                try:
                    download(url, tmp)
                except subprocess.CalledProcessError:
                    continue
                if hashlib.sha256(tmp.read_bytes()).hexdigest() != digest:
                    continue
                tmp.replace(target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                continue
            selected[suffix] = {"source": url, "sha256": digest, "camera": row[:4],
                                "rights": "CC0-1.0", "attribution": "raw.pixls.us"}
            print(suffix, row[:2], digest, flush=True)
            break
        (root / "raw-sources.json").write_text(json.dumps(selected, indent=2))
    if len(selected) != len(CHOICES):
        sys.exit("Some camera samples remain unavailable")


if __name__ == "__main__":
    main()
