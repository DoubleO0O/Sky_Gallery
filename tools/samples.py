"""Small, original test landscapes. The centre is a known solid colour."""
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    samples = []
    for name, top, low, sun, land in (
        ("01 云海 #1.png", (36, 54, 116), (248, 159, 108), (255, 226, 159), (27, 45, 75)),
        ("02 山谷 (青).png", (22, 74, 85), (137, 230, 191), (232, 249, 221), (14, 51, 58)),
    ):
        path = folder / name
        image = Image.new("RGB", (960, 640))
        draw = ImageDraw.Draw(image)
        for y in range(640):
            draw.line((0, y, 959, y), tuple(a + (b - a) * y // 535 for a, b in zip(top, low)))
        draw.ellipse((401, 241, 559, 399), fill=sun)
        draw.polygon([(0, 380), (155, 304), (460, 468), (650, 348), (780, 442),
                      (960, 367), (960, 640), (0, 640)], fill=tuple(c + 36 for c in land))
        draw.polygon([(0, 451), (94, 387), (337, 507), (524, 458), (658, 502),
                      (823, 380), (960, 478), (960, 640), (0, 640)], fill=land)
        image.save(path)
        samples.append({"name": name, "width": 960, "height": 640, "rgba": [*sun, 255],
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    (folder / "03 损坏.png").write_bytes(b"\x89PNG\r\n\x1a\nBad header")
    (folder / "样本.json").write_text(json.dumps(samples, ensure_ascii=False, indent=2))
    return samples


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
