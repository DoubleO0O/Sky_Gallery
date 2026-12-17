"""Cross-check a single installed build's dialogs, filesystem faults and mount transitions."""
import argparse
import json
from pathlib import Path
import re
from datetime import datetime
from urllib.parse import unquote

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_ui import events_for, session


def image_pixels(path, rotate=False):
    require(not path.is_symlink(), "unexpected link in receipts")
    with Image.open(path) as img:
        require(img.format == "PNG" and img.width * img.height <= 2_000_000, "unexpected evidence image")
        buf = img.convert("RGBA")
        if rotate:
            buf = buf.transpose(Image.Transpose.ROTATE_270)
        return buf.size, buf.tobytes()


def desktop(folder, stamp):
    session(folder)
    root = folder/"journey"
    screens = ("rejected-single read-only rejected-batch batch-preview batch-result cancelled renamed "
               "overwrite-review locked external-change").split()
    events, ui = events_for(root, stamp, screens)
    require([e["event"] for e in events] == (
        "rejected-single read-only single rejected-batch batch-replaced batch-preview batch-result collisions "
        "cancelled cancel renamed rename overwrite-review locked external-change overwrite finished").split(),
        "desktop sequence")
    files, output = root/"桌面试图", root/"外接设备"
    inputs = [files/n for n in ("01 云海 #1.png", "02 山谷 (青).png")]
    hashes = list(map(digest, inputs))
    require(len(set(hashes)) == 2 and hashes == [r["sha256"] for r in read(files/"样本.json")],
            "original images")
    recovered = root/"脱机二/单张.png"
    require(ui["single"] == dict(event="single", target_changed=True, wrong_writes=0, read_only=True,
                                  draft=True, recovered=digest(recovered))
            and image_pixels(recovered) == image_pixels(inputs[0], rotate=True), "save-as recovery")
    require(ui["batch-replaced"] == dict(event="batch-replaced", wrong_writes=0, outcomes=["WRITE-CHANGED"]*2)
            and not list((root/"脱机").iterdir()) and list(recovered.parent.iterdir()) == [recovered],
            "wrong write on replacement")
    require(ui["collisions"] == dict(event="collisions", statuses=["跳过", "失败", "成功"],
                                      existing=True, competing=True, reopened=True)
            and (output/"冲突-001.png").read_bytes() == b"existing"
            and (output/"冲突-002.png").read_bytes() == b"winner"
            and image_pixels(output/"冲突-003.png") == image_pixels(inputs[0]), "collision")
    states = ui["cancel"]["statuses"]
    count = states.count("成功")
    require(0 < count < 10 and states == ["成功"]*count+["取消"]*(10-count) and ui["cancel"]["intact"] == 10,
            "not cancelled during the batch")
    expected = {f"冲突-{n:03}.png" for n in range(1, 4)} | {f"取消-{n:03}.png" for n in range(1, count+1)}
    require({p.name for p in output.iterdir()} == expected and not list(root.rglob(".sky-gallery-*.part")),
            "wrong number of outputs")
    require(ui["rename"]["hashes"] == hashes*5, "rename receipt")
    for i in range(10):
        path = files/f"改名-{i+1:03}.png"
        require(not (files/f"照片-{i}.png").exists() and digest(path) == hashes[i % 2]
                and image_pixels(path) == image_pixels(inputs[i % 2]), "rename content")
        if i < count:
            require(image_pixels(output/f"取消-{i+1:03}.png") == image_pixels(path), "cancelled batch content")
    require(ui["overwrite"] == dict(event="overwrite", confirmation=True, cancelled=True, locked=True,
                                     draft=True, external=hashes[1], originals=hashes, leftovers=0)
            and digest(files/"覆盖副本.png") == hashes[1], "external change was lost")
    return count


def filesystem(root, stamp):
    record = read(root/"events.json")
    require(record["build"] == stamp, "filesystem build")
    items = record["events"]
    require([e["case"] for e in items] == ("initial WRITE-READONLY WRITE-SPACE readback link-target link-source "
            "interrupted trash-unavailable trash finished").split() and items[-1]["status"] == 0, "fault sequence")
    events = {e["case"]: e for e in items}
    original = root/"旁观文件.png"
    require({e["sha256"] for e in items} == {digest(original)}, "changed protected copy")
    first = items[0]
    require(first["uid"] == 1000 and first["readonly"] and first["bytes"] == original.stat().st_size
            and first["bytes"] > first["capacity"] == 256*1024, "private mounts")
    for case, code in {"WRITE-READONLY": "READONLY", "WRITE-SPACE": "SPACE", "readback": "VERIFY",
                       "link-target": "EXISTS", "link-source": "UNSAFE", "trash-unavailable": "TRASH"}.items():
        require(events[case]["code"] == "WRITE-"+code and events[case]["unchanged"] is True, "failure "+case)
    residue, = root.glob(".sky-gallery-*.part")
    crash = events["interrupted"]
    require(crash["exit"] == 17 and crash["unchanged"] and crash["rotated"] == [1000, 1200]
            and crash["residual"] == digest(residue) and image_pixels(residue) == image_pixels(original, rotate=True),
            "interrupted overwrite evidence")
    trash = root/"profile/Trash"
    info = trash/"info/不可丢失.png.trashinfo"
    header, path, date = info.read_text().splitlines()
    original_path = Path(unquote(path.removeprefix("Path="), errors="strict"))
    require(header == "[Trash Info]" and path.startswith("Path=") and original_path.is_absolute()
            and original_path.parts[-3:] == ("runs", root.name, "不可丢失.png")
            and ".." not in original_path.parts, "trash original path")
    datetime.strptime(date, "DeletionDate=%Y-%m-%dT%H:%M:%S")
    if int(stamp["version"].rsplit("-", 1)[-1]) >= 26:
        require(events["trash"]["original"] == original_path.name
                and events["trash"]["inode_preserved"] is True, "trash file identity")
    require(events["trash"]["recoverable"] and digest(info) == events["trash"]["metadata"]
            and "[Trash Info]" in info.read_text() and digest(trash/"files/不可丢失.png") == digest(original)
            and (root/"profile/saved-barrier").read_bytes() == b"occupied", "trash evidence")


def review(root, build, run, service):
    require(all(re.fullmatch("[a-z0-9-]+", s) for s in (run, service)), "evidence group")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    ui, private = "destination-real-"+run, "store-real-"+service
    count = desktop(root/"evidence"/ui, stamp)
    filesystem(root/"evidence"/private, stamp)
    path = f"logs/mount-guard-real-{run}.log"
    mount = read(root/path)
    require(mount["build"] == stamp and mount["separate_devices"] == 2 and mount["case"] == "mount-disconnect"
            and re.fullmatch("[0-9a-f]{64}", mount["source_sha256"]) and mount["export"] in
            ("WRITE-CHANGED", "WRITE-OFFLINE") and mount["remount_rejected"] ==
            mount["replacement_rejected"] == ["single", "batch"] and all(mount[k] is True for k in
            ("private_mount", "offline", "newly_selected", "marks_restored", "original_unchanged",
             "rejected_replacement")), "volume identity checks")
    rows = {}

    def add(evidence, facts, note="开发实装，最终候选重跑"):
        for case, result in facts.items():
            rows[case] = [ref, result+" · "+evidence, "通过", note]

    add(ui+"/journey/events.json", {
        "U8-12": "十张改名，复开像素与原始 SHA-256 均匹配",
        "U8-22": "覆盖前显示二次确认，返回时未写入且草稿仍在",
        "U8-23": "确认期间外部替换原件，阻止覆盖并保留外部内容与草稿",
        "SAFE-02": "预览识别重名，执行时新冲突失败，另一项成功并复开，逐项核对",
        "SAFE-03": f"十项中完成 {count} 项后取消剩余项，复核原件及实际输出",
        "SAFE-04": "目标无写权限时明确提示，旋转草稿保留，恢复权限后正确另存",
        "SAFE-08": "预览后另一个写入者抢占目标，原有文件字节不变",
        "SAFE-09": "独立文件描述符占用原件，拒绝覆盖，草稿保留",
    })
    add(private+"/events.json", {
        "SAFE-01": "截断同目录临时文件后由实际解码器拒绝，未发布，原件完整",
        "SAFE-05": "实际 256 KiB 临时卷写满，报告 WRITE-SPACE，原图未变",
        "SAFE-07": "复开后交换前写入进程退出，原件完整，残留临时文件逐像素为旋转副本",
        "SAFE-10": "核对独立桌面回收站中的原路径、删除日期、恢复信息和文件摘要",
        "SAFE-11": "回收站路径被占用，停止操作，原件及占位文件均未变",
        "SAFE-12": "输入和输出链接均被拒绝，无关图片未变",
    })
    add(path, {"U6-12": "卸载后四星和收藏保留，离线项默认隐藏",
               "U6-13": "同路径另一卷被拒绝，重挂原卷并重扫后恢复四星和收藏"},
        "两个独立临时卷，USB 和网络目录另验")
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("service")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run, args.service), ensure_ascii=False, indent=2))
