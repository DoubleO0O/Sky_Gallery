"""Reproducible local 12 MP stills with distinguishable central reference patches."""
import hashlib
import json
from pathlib import Path
import random
import sys

from PIL import Image, ImageDraw

SIZE = (4000, 3000)


def generate(folder, count=12):
    folder.mkdir(exist_ok=False, parents=True)
    manifest = []
    for index in range(count):
        rng = random.Random(378650+index)
        color = tuple(48 + (index*k+j) % 183 for k, j in ((67, 28), (97, 112), (143, 51)))
        sky = Image.new("RGB", (1000, 750))
        draw = ImageDraw.Draw(sky)
        for y in range(750):
            draw.line((0, y, 999, y), (34+int(.22*y), 77+int(y*.2), 105+int(y*.13)))
        for level in range(3):
            top = 335+level*105
            points = [(x, top+rng.randint(-115, 105)) for x in range(0, 1025, 40)]
            draw.polygon([(0, 750), *points, (1000, 750)], fill=tuple(max(20, c-30*level) for c in color))
        photo = sky.resize(SIZE, Image.Resampling.BICUBIC)
        draw = ImageDraw.Draw(photo)
        for _ in range(1400):
            x, y = rng.randrange(3900), rng.randrange(2900)
            draw.line((x, y, x+60, y+18), fill=tuple(rng.randrange(32,240) for _ in range(3)), width=3)
        draw.ellipse((1350, 850, 2650, 2150), fill=color)
        for x in range(800, 1200, 4):
            draw.line((x, 950, x, 2050), (245, 244, 231), width=2)
        target = folder/f"{index:03} 山景.jpg"
        photo.save(target, format="JPEG", quality=94, subsampling=0, optimize=False)
        with Image.open(target) as reference:
            pixel = reference.getpixel((2000,1500))
        manifest.append(dict(name=target.name, width=4000, height=3000, rgb=pixel,
                             sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                             source="tools/photos.py", rights="original test data"))
    (folder/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


if __name__ == "__main__":
    generate(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 12)
