"""Create the same thirty synthetic JPEGs with or without an active desktop."""
from datetime import datetime, timedelta
import hashlib

from PIL import Image

from record_modules import require


def input_fixture(root):
    """Filenames, directory order and capture dates are intentionally independent."""
    root.mkdir(mode=0o700)
    paths, rows = [], []
    for i in range(30):
        folder = root/("东 堤" if i % 2 else "西 院")
        if i < 2:
            folder.mkdir(mode=0o700)
        path = folder/(("picked" if i < 20 else "unused")+f"-{i+1:02}#.jpg")
        color = (35+53*i % 185, 30+107*i % 200, 40+71*i % 179)
        image = Image.new("RGB", (720, 480), color)
        exif = Image.Exif()
        date = (datetime(2026, 1, 1)+timedelta(days=i*7 % 31)).strftime("%Y:%m:%d %H:%M:%S")
        exif[34665] = {36867: date}
        with path.open("xb") as stream:
            image.save(stream, format="JPEG", quality=97, exif=exif)
        with Image.open(path) as decoded:
            pixel = decoded.getpixel((360, 240))
            require(decoded.getexif().get_ifd(34665)[36867] == date, "fixture date")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(dict(index=i, sha256=digest, rgb=list(pixel), date=date, directory=i % 2))
        paths.append(path)
    require(all(max(abs(a-b) for a, b in zip(x["rgb"], y["rgb"])) > 10
                for x in rows for y in rows if x is not y), "ambiguous colors")
    return paths, rows
