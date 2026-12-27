"""Recheck the two independent local edits. An observation cannot grant an integration pass."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from acceptance import render
from record_modules import digest, require, verified_build
from record_peers import clients, pixel

SEQUENCE = (
    "setup 01-list import interface located 02-harbor-create harbor-selected 03-harbor 04-confirm "
    "before-gallery-tag 05-gallery-before gallery-selected 06-gallery local unstarred 07-unstarred "
    "restored 07-restored harbor-check 08-harbor-check harbor-cleared 09-cleared gallery-check "
    "10-gallery-check settled finished"
)


def observations(ui):
    interface = ui["interface"]
    require(interface["methods"] == ["ShowFolders", "ShowItemProperties", "ShowItems"]
            and interface["same_login"] is True, "review peer capabilities")
    for stage in ("harbor-selected", "harbor-check", "harbor-cleared"):
        row = ui[stage]
        require(row["own"] is (stage != "harbor-cleared") and row["gallery"] is False
                and row["favorite_control"] is False, "review Harbor state")
    for stage in ("before-gallery-tag", "gallery-selected", "gallery-check"):
        row = ui[stage]
        require(row["own"] is (stage != "before-gallery-tag") and row["harbor"] is False,
                "review Gallery state")
    for stage, rev in (("local", 2), ("unstarred", 3), ("restored", 4), ("settled", 4)):
        row = ui[stage]
        require(row["revision"] == rev and row["selected"] is (stage != "unstarred") and row["count"] == 15
                and row["tag"] == "GalleryBlue" and row["color"] == "#397acc", "unstable local marks")
    return {"I2-10": "阻塞", "I2-11": "阻塞"}


def snapshot(path, expected, fixtures):
    require(path.is_file() and not path.is_symlink() and digest(path) == expected, "Gallery snapshot")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "database integrity")
        items = db.execute("SELECT digest, favorite, revision FROM pictures WHERE present=1").fetchall()
        tags = db.execute("""SELECT p.digest, c.name, c.color FROM collections c
                             JOIN memberships m ON m.collection=c.id JOIN pictures p ON p.id=m.picture
                             WHERE c.kind='tag'""").fetchall()
    require(len(items) == 15 and {row[0] for row in items} == {f["sha256"] for f in fixtures[::2]},
            "index scope")
    require([(d, f, r) for d, f, r in items if f or r] == [(fixtures[0]["sha256"], 1, 4)]
            and tags == [(fixtures[0]["sha256"], "GalleryBlue", "#397acc")], "persisted marks")


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    ref, commit, version, *_ = verified_build(root, build)
    name = "marks-real-"+run
    p, _, ui, trace, fixtures = clients(root, root/"evidence"/name, dict(source=commit, version=version), SEQUENCE)
    require(ui["import"]["count"] == 20 and ui["import"]["index"] == 0 and ui["import"]["intact"] is True
            and ui["located"]["name"] == "picked-01#.jpg" and ui["located"]["tabs"] == 2,
            "selected picture")
    require([(e["count"], e["index"]) for e in trace if e["event"] == "selection"] == [(20, 0)]
            and [e["accepted"] for e in trace if e["event"] == "reveal"] == [True]
            and not any(e["event"] in ("changed", "relocated") for e in trace), "input handoff")
    require(ui["settled"]["ns"] - ui["10-gallery-check"]["ns"] >= 3*10**9, "settling interval")
    pixel(p, "01-list", 1440, fixtures[0]["rgb"])
    snapshot(p/"gallery.sqlite3", ui["finished"]["snapshot"], fixtures)
    status = observations(ui)
    evidence = " · "+name+"/journey/events.json"
    rows = {
        "I2-10": [ref, "Harbor 新建和撤下紫色标签，Gallery 新建蓝色标签，两边只保留本地标记"+evidence,
                  status["I2-10"], "P1 · 缺少带文件身份、版本和冲突回执的双向标签接口"],
        "I2-11": [ref, "Gallery 收藏、取消和恢复，复查本机修改计数，Harbor 定位接口无收藏操作"+evidence,
                  status["I2-11"], "P1 · 未发现当前对端的收藏同步入口，无法核对双向一致与循环抑制"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
