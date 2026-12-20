"""Generate 96 MP local fixtures with deterministic quadrants and a fine centre target."""
import argparse
import hashlib
import json
import os
from pathlib import Path


WIDTH, HEIGHT = 12000, 8000
COLORS = [(204, 53, 38), (32, 180, 69), (63, 84, 220), (232, 200, 45)]


def generate(folder):
    os.environ["VIPS_CONCURRENCY"] = "1"
    import pyvips as v
    folder.mkdir(mode=0o700, exist_ok=False)
    v.cache_set_max(0)
    base = v.Image.black(WIDTH//2, HEIGHT//2)
    quadrants = [base.new_from_image(rgb).copy(interpretation="srgb") for rgb in COLORS]
    top = quadrants[0].join(quadrants[1], "horizontal")
    bottom = quadrants[2].join(quadrants[3], "horizontal")
    image = top.join(bottom, "vertical")
    stripe = (v.Image.xyz(512, 512)[0] % 4 < 2).cast("uchar")
    image = image.insert(stripe.bandjoin([stripe, stripe]), WIDTH//2-256, HEIGHT//2-256)
    image = image.copy(interpretation="srgb")
    image.jpegsave(str(folder/"large.jpg"), Q=99, subsample_mode="off")
    image.pngsave(str(folder/"large.png"), compression=3)
    image.tiffsave(str(folder/"large.tif"), tile=True, tile_width=256, tile_height=256,
                   compression="deflate")
    turned = image.copy()
    turned.set_type(v.GValue.gint_type, "orientation", 6)
    turned.jpegsave(str(folder/"rotated.jpg"), Q=98, subsample_mode="off")
    manifest = {}
    for p in sorted(folder.iterdir()):
        with p.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        manifest[p.name] = dict(size=p.stat().st_size, sha256=digest, source=[WIDTH, HEIGHT],
                                orientation=6 if p.name == "rotated.jpg" else 1,
                                colors=COLORS, centre="two white, two black columns")
    (folder/"manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(generate(parser.parse_args().folder)))
