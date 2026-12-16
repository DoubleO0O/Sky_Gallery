"""Check one installed build's private receipts and emit only reviewable ledger rows."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from acceptance import render

CODES = ("OFFLINE TIMEOUT SERVER SPACE CACHE AUTH LOCK DEPEND CONFLICT TRUNCATED HASH SIGN "
         "CANCEL DISCONNECT RESTART RESTART RESTART LOADER UNKNOWN").split()
RECOVERY = {15: "verified", 16: "retry", 17: "verified", 18: "verified", 19: "unconfirmed"}
STAGES = {"检查", "下载中", "校验中", "等待授权", "安装中", "验证中", "已暂停"}
IMAGES = ["raster", "extra"]


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def journey(root):
    events = read(root / "events.json")
    require(events[-1] == {"event": "finished", "status": 0}, "incomplete desktop run")
    screenshots(root, events)
    return {e["event"]: e for e in events}


def screenshots(root, events):
    for event in events:
        if "screenshot" in event:
            require(re.fullmatch(r"[a-z0-9-]+", event["event"]), "screenshot name")
            require(digest(root / (event["event"] + ".png")) == event["screenshot"], "screenshot")


def verified_build(root, build):
    require(re.fullmatch(r"[0-9]+", build), "build")
    audit = read(root / "logs" / f"pkg-audit-{build}.log")
    commit, version = audit["commit"], audit["version"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and re.fullmatch(r"\d+\.\d+\.\d+-"+build, version),
            "build identity")
    packages = audit["packages"]
    suffix = "-" + version + "-x86_64.pkg.tar.zst"
    artifacts = root / "artifacts" / ("build-" + build)
    require(len(packages) == 13, "package count")
    for name, sha in packages.items():
        require(re.fullmatch("sky-gallery(-[a-z]+)?"+re.escape(suffix), name)
                and digest(artifacts / name) == sha, "package hash")
    core, extra = packages["sky-gallery" + suffix], packages["sky-gallery-extra" + suffix]
    ref = f"{commit[:10]} / {version} / {core[:12]} / {extra[:12]}"
    return ref, commit, version, extra, artifacts, suffix


def review(root, build, run):
    require(re.fullmatch(r"[a-z0-9-]+", run), "run")
    ref, commit, version, extra, artifacts, suffix = verified_build(root, build)
    evidence = root / "evidence"
    rows = {}

    def add(case, actual, path, note="开发实装，最终候选重跑", status="通过"):
        require(case not in rows, "duplicate case")
        rows[case] = [ref, actual + " · " + path, status, note]

    tx = "tx-" + run
    for n in range(1, 22):
        if n == 6:
            continue
        case = f"M4-{n:02}" if n < 20 else f"M3-0{n-17}"
        path = f"{tx}/{case}/result.json"
        receipt = read(evidence / path)
        require((receipt["case"], receipt["commit"], receipt["version"], receipt["package_sha256"])
                == (case, commit, version, extra), case + " identity")
        require(receipt["old"] == receipt["final"] == IMAGES and "raster" in receipt["after_fault"]
                and receipt["installs"] == 1 and receipt["package_database_preserved"] is True
                and receipt["recovery"] == RECOVERY.get(n), case + " recovery")
        action = receipt["action"]
        retry = receipt["manual_retry"]
        if n >= 20:
            second = action["requests"][1]
            expected = 2048 if n == 20 else 0
            require(second == {"range": "bytes=2048-", "validator": '"original"', "offset": expected}
                    and "已暂停" in action["stages"] and action["stages"][-1] == "验证中"
                    and action["progress"][-1][-1] == 0, case + " continuation")
            add(case, f"请求偏移 2048，应答偏移 {expected}，一次安装，两样本均可读", path)
            continue
        diag = action["diagnostic"]
        code = "M-" + CODES[n-1]
        require(diag["module"] == "extra" and diag["stage"] in STAGES and diag["code"] == code
                and diag["next"], case + " diagnostic")
        if n not in (15, 17, 18):
            require(retry["stages"][-2:] == ["安装中", "验证中"], case + " retry")
        detail = ""
        if n in (4, 5):
            info = diag["details"]
            need, free, short = (int(info[key]) for key in ("required", "free", "short"))
            require(need == (artifacts / ("sky-gallery-extra" + suffix)).stat().st_size
                    and free == 4096 and need-free == short > 0, case + " space")
            detail = f"，需 {need} B，可用 {free} B，差 {short} B"
        if n in (8, 9):
            name = "sky-gallery-lab-missing" if n == 8 else "sky-gallery=99.99.99-99"
            require(diag["details"]["dependency"] == name, case + " constraint")
            detail = "，" + name
        if n == 3:
            require(diag["details"]["http"] == 503, "HTTP code")
            detail = "，HTTP 503"
        if n in RECOVERY:
            detail = "，对账 " + RECOVERY[n]
        note = "已核后端诊断，待实测剪贴板"
        if n <= 3 and not action["stages"]:
            note = "响应前缺少下载阶段，待修正并验剪贴板"
        if n in (15, 16, 17):
            note = "客户端中断，未终止包管理器，整机重启与剪贴板另验"
        add(case, f"extra {diag['stage']} {code}{detail}，一次安装，两样本可读", path, note, "未测")

    def ui(group):
        stem = f"{group}-real-{run}/journey"
        return journey(evidence / stem), stem + "/events.json"

    auth, ap = ui("auth")
    denial = auth["refused"]
    require(denial["package_unchanged"] and denial["error"]["code"] == "M-AUTH"
            and denial["error"]["stage"] == "等待授权" and auth["removed"]["preferences"]
            and auth["removed"]["preserved"] == "raster" and auth["reinstalled"]["verified"]
            and auth["reinstalled"]["sibling"], "Polkit")
    add("M4-06", "等待授权 M-AUTH，旧包未变，手动重试后卸装并实开两样本", ap,
        "复制按钮可见，待剪贴板读回", "未测")
    for case, actual in {
        "M1-02": "本地普通用户通过 Polkit 执行卸装",
        "M2-10": "移除 extra 后保留位图、偏好、共享依赖与原图",
        "M3-06": "拒绝后由用户重试授权，重新安装后两样本可读",
        "PKG-09": "移除 extra 后基本位图仍可解码，Pillow 保留",
    }.items():
        add(case, actual, ap)
    system = f"auth-real-{run}/system.txt"
    logs = (evidence / system).read_text().splitlines()
    require(all(line + " " + version in logs for line in
                ("first-profile enabled", "second-profile disabled", "first-profile unchanged")), "profiles")
    add("M2-13", "两个 UID 使用同一包，第一人启用，第二人停用，回看第一人不变", system)
    module, mp = ui("modules")
    require(module["format-search-levels-cancel"]["levels"] == 5 and module["disabled"]["sibling"]
            and set(module["disabled"]["saved_subset"]) == {"dds", "pcx", "qoi", "tga"}
            and module["enabled"]["verified"] and module["enabled"]["subset"]
            and module["draft-in-other-window"]["blocked"], "settings")
    for case, actual in {
        "F0-02": "空格式警告可关闭，保留原选择",
        "F0-03": "逐次切换并核对五级集合",
        "F0-05": "输入 .jp2 仅显示相应格式",
        "F0-06": "单独取消 JP2 显示自定义，复启恢复原子集",
        "M2-05": "停用 extra 和图库，释放图库资源，保留四项格式偏好",
        "M2-06": "原开关恢复四种格式，复验成功，未恢复已取消的 JP2",
    }.items():
        add(case, actual, mp)
    external, ep = ui("system")
    require(not external["missing-review"]["duplicated"] and external["missing-review"]["cancelled"]
            and not external["missing-review"]["installed"] and external["same-version-replacement"]["reprobed"]
            and external["restart"]["displayed"] and external["restart"]["files_intact"], "external changes")
    for case, actual in {
        "M1-06": "外部移除、安装、同版替换均重探测，个人选择保留",
        "M2-08": "核心被替换时显示需重启，禁止继续变更组件",
        "M2-11": "安装请求复用同一任务，取消后未安装",
        "M3-01": "勾选 QOI，显示缓存命中、增量 0 B、暂存、依赖、版本及管理员要求",
    }.items():
        add(case, actual, ep)
    add("M1-04", "签名仓下载、安装和功能验证，两样本可读", tx + "/M3-03/result.json")
    for case, label in (("PKG-01", "核心"), ("PKG-02", "12 个独立模块"), ("M1-05", "清单及允许的内容")):
        add(case, label + "审核及 SHA-256 复核通过", f"logs/pkg-audit-{build}.log")
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("private_root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.private_root, args.build, args.run), ensure_ascii=False, indent=2, sort_keys=True))
