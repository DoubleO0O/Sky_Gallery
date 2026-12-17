"""Re-read images, protected records, SQLite journals and recovered catalogues."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import stat
import tarfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_save_races import regular
from record_ui import session

MODULES = ("atomic", "catalog", "catalog_db", "module_watch", "modules", "recovery", "settings", "transactions",
           "user_files")
NAMES = ("01 冬日.png", "02 山谷.png")
COLORS = ((25, 103, 187), (211, 118, 43))
FALLBACK = [".config/sky-gallery/settings.json", ".local/state/sky-gallery/transaction.json",
            ".local/state/sky-gallery/resume/browsing.json", ".local/share/sky-gallery/library.sqlite3",
            ".cache/sky-gallery/downloads"]
BARRIERS = ("progress", "finish", "lock")
AUXILIARIES = tuple(prefix+suffix for suffix in ("-journal", "-wal", "-shm") for prefix in ("hardlink", "symlink"))


def positive(value):
    return type(value) is int and value > 0


def entry(info, mode=stat.S_IFREG | 0o600, links=1):
    require(positive(info["dev"]) and positive(info["inode"]) and info["mode"] == mode and info["links"] == links,
            "unexpected type, permissions or file identity")


def retained(folder, filename, info, expected, links=1):
    entry(info, links=links)
    content = regular(folder/filename).read_bytes()
    require(content == expected and sha256(content).hexdigest() == info["hash"], "external file content changed")


def database(path, selected, inputs, rating):
    require(regular(path).stat().st_size <= 2**20, "oversized fixture")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchall(), "database integrity")
        require(db.execute("PRAGMA user_version").fetchall() == [(1,)]
                and not db.execute("SELECT 1 FROM sqlite_master WHERE name='unfinished'").fetchall(), "partial commit")
        require(db.execute("SELECT id FROM pictures WHERE favorite=1").fetchall() == [(selected,)]
                and re.fullmatch("[a-f0-9]{32}", selected), "wrong favourite")
        rows = db.execute("""SELECT rel, rating, favorite, width, height, kind, present, digest
                             FROM pictures ORDER BY rel""").fetchall()
        require(rows == [(NAMES[0], rating, 1, 720, 480, "png", 1, inputs[0]),
                         (NAMES[1], 0, 0, 720, 480, "png", 1, inputs[1])], "catalogue pixels or marks")


def verify_catalog(folder, data, recovery, inputs):
    entry(data["database"])
    require(data["root"] == "LIB-PRIVATE" and data["outside"] == 0
            and [r["case"] for r in data["cases"]] == list(AUXILIARIES), "sidecar matrix")
    for row in data["cases"]:
        label, before = row["case"], row["before"]
        hard = label.startswith("hard")
        require(before == row["after"] and row["result"] == "LIB-PRIVATE", "unsafe auxiliary file")
        retained(folder, label+".bin", before, ("private-"+label).encode(), 2 if hard else 1)
        if hard:
            require(row["entry"] == before, "hardlink identity")
        else:
            entry(row["entry"], stat.S_IFLNK | 0o777)
            require(row["entry"]["inode"] != before["inode"], "symlink identity")
    copy = regular(folder/"preserved.sqlite3")
    require(digest(copy) == data["database"]["hash"], "wrong database digest")
    database(copy, data["selected"], inputs, 4)
    require([r["mode"] for r in recovery] == ["DELETE", "WAL"], "interruption modes")
    for row, rating in zip(recovery, (4, 5), strict=True):
        mode = row["mode"]
        entry(row["log"])
        binary = regular(folder/(mode+".bin"))
        header = binary.read_bytes()[:8].hex()
        magic = header == "d9d505f920a163d7" if rating == 4 else header[:8] in ("377f0682", "377f0683")
        require(magic and binary.stat().st_size == row["size"] > 512 and digest(binary) == row["log"]["hash"]
                and row["exit"] == 77 and row["integrity"] == "ok" and row["pending"] == 0
                and row["favorite"] is True and row["rating"] == rating and row["selected"] == data["selected"],
                "missing recovery or altered log")
        path = regular(folder/(mode+".sqlite3"))
        require(digest(path) == row["copy"], "recovered file identity")
        database(path, data["selected"], inputs, rating)


def verify_images(folder, inputs, windows, installed):
    images = folder/"images"
    require(not images.is_symlink() and set(images.iterdir()) == {images/name for name in NAMES}, "originals")
    for name, expected, color in zip(NAMES, inputs, COLORS, strict=True):
        path = regular(images/name)
        require(digest(path) == expected, "changed original")
        with Image.open(path) as picture:
            require(picture.format == "PNG" and picture.size == (720, 480)
                    and picture.convert("RGB").getcolors() == [(720*480, color)], "unexpected input")
    require([item["case"] for item in windows] == ["fifo", "links"], "missing launch")
    for row in windows:
        case = row["case"]
        log = folder/(case+".log")
        require(not log.is_symlink() and log.stat().st_size < 262144
                and not any(word in log.read_text(errors="replace") for word in ("Traceback", "CRITICAL", "panic")),
                "application error")
        require(row["exit"] == 0 and row["before"] == row["after"] and len(row["before"]) == 2
                and row["before"][0]["inode"] != row["before"][1]["inode"], "profile modified")
        for value, filename in zip(row["before"], ("settings.json", "transaction.json"), strict=True):
            if case == "fifo":
                entry(value, stat.S_IFIFO | 0o600)
            else:
                retained(folder, "kept-"+filename, value, b'{"mode":"tab","preserve":"synthetic"}')
        for index, (checksum, rgb) in enumerate(zip(row["screenshots"], COLORS, strict=True)):
            shot = regular(folder/(case+"-"+str(index)+".png"))
            require(digest(shot) == checksum, "screenshot hash")
            with Image.open(shot) as screen:
                require(screen.format == "PNG" and screen.size == ((1920, 1080) if installed else (1140, 760)),
                        "unexpected private seat")
                x, y = screen.width//2, screen.height//2
                sample = screen.crop((x-70, y-70, x+70, y+70)).convert("RGB")
                require(sample.getcolors() == [(140*140, rgb)], "wrong displayed image")


def check_profiles(folder, stamp, modules):
    require(not folder.is_symlink() and folder.is_dir(), "missing profile journey")
    data = read(regular(folder/"events.json"))
    require(data["build"] == stamp and data["modules"] == modules and modules.keys() == set(MODULES)
            and all(re.fullmatch("[0-9a-f]{64}", sha) for sha in modules.values())
            and positive(data["uid"]) and (stamp is None or data["uid"] == 1000), "application identity")
    require(data["fallback"] == [FALLBACK, FALLBACK], "non-absolute settings selected")
    processes = [data["pid"], *(w["pid"] for w in data["windows"]), *(j["writer"] for j in data["journal"])]
    require(all(positive(pid) for pid in processes) and len(set(processes)) == 6, "missing independent processes")
    require([r["case"] for r in data["journal"]] == list(BARRIERS), "missing journal race")
    for row in data["journal"]:
        name = row["case"]
        blocked = ["second", "progress", "finish"] if name == "lock" else [name]
        require(row["blocked"] == blocked and row["before"] == row["after"], "journal changed after replacement")
        retained(folder, name+".bin", row["before"], ("preserve-"+name).encode())
    verify_images(folder, data["inputs"], data["windows"], stamp is not None)
    verify_catalog(folder, data["catalog"], data["recovery"], data["inputs"])


def review(root, build, tag):
    require(re.fullmatch("[a-z0-9-]+", tag), "test group")
    ref, source, version, _, packages, _ = verified_build(root, build)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as package:
        require(package.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == source, "source mismatch")
        modules = {name: sha256(package.extractfile(project+"/gallery/"+name+".py").read()).hexdigest()
                   for name in MODULES}
    base = "profiles-real-"+tag
    folder = root/"evidence"/base
    session(folder)
    check_profiles(folder/"journey", dict(source=source, version=version), modules)
    observations = (
        ("链接指向处两份记录的字节和文件编号未变，空值与相对路径回退到个人目录", "核对五个配置位置和实装启动"),
        ("两个命名管道均保留，实际出图、切换和退出成功", "两种异常配置共四幅画面，独立核对中心像素"),
        ("三个独立写入进程调换记录或锁，外部记录完整，锁被调换后未准入第二个任务", "检查实际替换与清除，定序仅控制时机"),
        ("拒绝经数据目录链接建库，目标目录为空", "另用正常个人目录建立两个样本的图库"),
        ("三类辅助文件的六种链接均被拒绝，记录和原件保留", "独立读回数据库及两次中断的日志，核查收藏、评分与完整性"),
    )
    rows = {f"SAFE-{index}": [ref, observation+" · "+base+"/journey/events.json", "通过", detail]
            for index, (observation, detail) in enumerate(observations, 37)}
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("tag")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.tag), ensure_ascii=False, indent=2))
