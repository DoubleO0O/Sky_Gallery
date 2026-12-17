"""Compare concurrent transfer evidence with original package bytes and source."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_save_races import regular


CASES = ("directory", "incoming-part", "incoming-tag", "output", "verified-part", "verified-tag",
         "exchange", "lock", "prompt", "pipe")
MODULES = ("atomic", "download_cache", "transactions", "user_files")


def check_cache(folder, stamp, modules, payload):
    require(folder.is_dir() and not folder.is_symlink()
            and set(p.name for p in folder.iterdir()) == {"events.json", *(name+".bin" for name in CASES)},
            "unexpected cache fixture contents")
    data = read(regular(folder/"events.json"))
    checksum = sha256(payload).hexdigest()
    require(data["build"] == stamp and data["modules"] == modules and modules.keys() == set(MODULES)
            and all(re.fullmatch("[0-9a-f]{64}", value) for value in modules.values())
            and data["package"] == checksum and data["uid"] > 0 and (stamp is None or data["uid"] == 1000),
            "wrong application or package")
    require([row["case"] for row in data["cases"]] == list(CASES)
            and data["control"] == dict(hits=["/package"], sha256=checksum, size=len(payload)),
            "incomplete races or missing ordinary transfer")
    processes = [data["pid"]]
    for index, row in enumerate(data["cases"]):
        name = row["case"]
        processes.append(row["writer"])
        stages = ["下载中"] if index < 3 else ["下载中", "校验中"] if index < 7 else ["校验中", "等待授权"]
        if name == "pipe":
            stages.append("校验中")
            observer = row["receiver"]
            require(observer and observer["size"] == 0 and observer["sha256"] == sha256(b"").hexdigest(),
                    "unexpected bytes at receiver")
            processes.append(observer["pid"])
        else:
            require(row["receiver"] is None, "receiver started for an untrusted path")
        require(row["stages"] == stages and row["requests"] == (["/package"] if index < 7 else [])
                and row["code"] == "M-CACHE-ENTRY", "wrong network, stage or failure")
        info = row["before"]
        kept = regular(folder/(name+".bin"))
        expected = payload if name == "verified-part" else ("unrelated-"+name).encode()
        require(row["after"] == info and all(type(info[k]) is int and info[k] > 0 for k in ("device", "inode"))
                and info["size"] == len(expected) and info["sha256"] == digest(kept)
                and kept.read_bytes() == expected, "changed independent file")
    require(all(type(p) is int and p > 0 for p in processes) and len(set(processes)) == 12,
            "missing independent process")


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9-]+", tag), "run identifier")
    ref, source, version, extra, packages, suffix = verified_build(root, number)
    payload = regular(packages/("sky-gallery-extra"+suffix)).read_bytes()
    require(sha256(payload).hexdigest() == extra, "extra package mismatch")
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as bundle:
        require(bundle.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == source, "source mismatch")
        modules = {name: sha256(bundle.extractfile(project+"/gallery/"+name+".py").read()).hexdigest()
                   for name in MODULES}
    name = "cache-real-"+tag
    check_cache(root/"evidence"/name, dict(source=source, version=version), modules, payload)
    rows = {
        "SAFE-42": [ref, "本机收到请求后调换缓存目录、分段和续传标记，三次拒绝且文件身份未变 · "
                    +name+"/events.json", "通过", "传输同批真实组件包，正常下载对照逐字节相符"],
        "SAFE-43": [ref, "校验时调换三类缓存文件，另在交换前调换占位文件，四次冲突均保留外部文件 · "
                    +name+"/events.json", "通过", "同内容的换入分段也按文件身份识别"],
        "SAFE-44": [ref, "送入授权管道前调换包与锁，前两次未启动接收端，最后一次收到零字节 · "
                    +name+"/events.json", "通过", "无特权管道接收端只验传递边界。真实安装及授权另验"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.group), ensure_ascii=False, indent=2))
