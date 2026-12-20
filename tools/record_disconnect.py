"""Validate USB disappearance, saved pixels and the isolated SSHFS interruption."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3

from PIL import Image, ImageChops

from acceptance import render
from record_modules import digest, require, verified_build
from record_open import ordered
from record_view import inputs


def _usb_database(database, group, marked, photo):
    require(database.is_file() and not database.is_symlink(), "database")
    expected = f"/run/sg-test-stick/{group}/相册"
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "database integrity")
        roots = db.execute("SELECT id,path,state,generation FROM roots").fetchall()
        require(len(roots) == 1 and roots[0][1:] == (expected, "ready", 2), "rescanned USB root")
        require(db.execute("SELECT id,folder,rel,digest,rating,favorite,present FROM pictures").fetchall() ==
                [(marked, roots[0][0], "外接照片.png", photo, 4, 1, 1)], "rescanned database")


def usb(folder, stamp):
    journey, ui = ordered(folder, stamp,
        "start before selected drop detached offline-save offline attach checked remounted-save reselect "
        "preserved saved end finished", "selected offline reselect saved")
    paths = inputs(journey, ui)
    attachment = ui["start"]
    require(re.fullmatch("[a-f0-9]{64}", attachment["volume"]), "volume identity")
    for name in ("start", "attach"):
        require(ui[name] == dict(event=name, action=name, capacity=64*1024**2, media="usb", filesystem="ext4",
                volume=attachment["volume"]), "test volume")
    require(ui["drop"] == dict(event="drop", action="drop", block_absent=True, link_absent=True,
            authorized=False, underlying_empty=True) and ui["end"]["unmounted"], "device disconnect")
    before, detached, checked, end = (ui[key] for key in ("before", "detached", "checked", "preserved"))
    photo = digest(paths[1])
    marked = before["marked"]
    require(re.fullmatch("[a-f0-9]{32}", marked) and before["preview"] == 2 and before["draft"] == [640, 960]
            and before["source"] == checked["source"] == end["source"] == photo
            and detached == dict(event="detached", marked=marked, state="offline", rating=4, favorite=True)
            and checked == dict(event="checked", marked=marked, state="ready", rating=4, favorite=True,
                             source=photo, recheck=True), "offline identity")
    _usb_database(journey/"photos.sqlite3", folder.name, marked, photo)
    for key, reason, cue in (("offline-save", "WRITE-OFFLINE", "重新连接"),
                             ("remounted-save", "WRITE-CHANGED", "选择目标目录")):
        row = ui[key]
        require(row["draft"] and row["single"] == reason and row["batch"] == [reason]*2
                and cue in row["notice"], "stale export target")
    outputs = [journey/name for name in ("已确认.png", "照片-001.png", "照片-002.png")]
    require([digest(p) for p in outputs] == [end["restored"], *end["exports"]] and end["premature_writes"] == 0,
            "export identities")
    for i, path in enumerate(outputs):
        with Image.open(path) as saved, Image.open(paths[max(0, i-1)]) as image:
            expected = image.transpose(Image.Transpose.ROTATE_270) if not i else image
            require(saved.format == "PNG" and saved.size == expected.size and
                    ImageChops.difference(saved.convert("RGB"), expected.convert("RGB")).getbbox() is None
                    and saved.convert("RGBA").getchannel("A").getextrema() == (255, 255), "saved pixels")


def network(folder, stamp):
    journey, ui = ordered(folder, stamp,
        "setup remote remote-visible interrupted disconnected local local-visible reconnected reconnected-visible "
        "preserved finished", "remote-visible disconnected local-visible reconnected-visible")
    paths = inputs(journey, ui)
    setup, broken, end = ui["setup"], ui["interrupted"], ui["preserved"]
    require([v.split()[0] for v in setup["versions"]] == ["sshfs", "fuse3", "openssh"]
            and setup["interfaces"] == ["lo"] and setup["readonly"] and end["unmounted"]
            and not list((journey/"network").iterdir()), "private read-only service")
    remote = [journey/"shared"/name for name in ("外部青色.png", "中断后续读.png")]
    require(set(remote[0].parent.iterdir()) == set(remote) and all(not p.is_symlink() for p in remote)
            and setup["hashes"] == end["shared"] == [digest(p) for p in remote] == end["hashes"][::-1],
            "network sources")
    for key, path, n, color in (("remote", remote[0], 2, (232, 249, 221)), ("local", paths[1], 4, (232, 249, 221)),
                                ("reconnected", remote[1], 5, (255, 226, 159))):
        require(ui[key] == dict(event=key, current=path.name, request=n, rgba=[*color, 255]), "selection "+key)
        with Image.open(journey/(key+"-visible.png")) as screen, Image.open(path) as image:
            # The pinned theme has a 51-pixel toolbar and a 23-pixel status bar.
            area = screen.crop((480, 234, 1440, 874)).convert("RGB")
            require(ImageChops.difference(area, image.convert("RGB")).getbbox() is None, "viewport "+key)
    times = [0, *broken["pulses"], 1.3]
    gaps = [b-a for a, b in zip(times, times[1:])]
    require(len(times) >= 17 and min(gaps) > 0 and max(gaps) < .35 and math.isclose(max(gaps), broken["max_gap"])
            and 0 <= broken["returned"] < .35 and 1.35 <= broken["elapsed"] < 5
            and broken["code"] == "SG-IO" and broken["server_exited"] and not broken["stale"], "blocked read")
    with Image.open(journey/"disconnected.png") as screen:
        require(screen.getpixel((960, 540))[:3] not in ((232, 249, 221), (255, 226, 159)), "stale image")
    return broken["returned"]*1000, max(gaps)*1000


def review(root, build, media, share):
    require(all(re.fullmatch("[a-z0-9-]+", value) for value in (media, share)), "run")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    stick, mount = "usb-real-"+media, "network-real-"+share
    usb(root/"evidence"/stick, stamp)
    elapsed, gap = network(root/"evidence"/mount, stamp)
    rows = {}
    for key, result in {
        "SAFE-06": "断开后单张和两项批量保存均失败，重连后旧目标仍拒绝，重选后旋转草稿和两份副本逐像素正确",
        "PERF-12": "块设备消失后收藏、四星及身份保留，重连等待重扫，第二次扫描同卷恢复，原件摘要不变",
        "PERF-13": f"SSHFS 读图中断，调用 {elapsed:.1f} ms 返回，界面回调最大间隔 {gap:.1f} ms，提示离线，本地图及重连成功",
    }.items():
        name = mount if key == "PERF-13" else stick
        note = ("私有回环 TCP、只读 OpenSSH SFTP 与 SSHFS" if name == mount else
                "来宾内核停用及重新授权专用虚拟 USB 存储，未接触物理外设")
        rows[key] = [ref, result+" · "+name+"/journey/events.json", "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    for name in ("build", "media", "share"):
        parser.add_argument(name)
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.media, args.share), ensure_ascii=False, indent=2))
