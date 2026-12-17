"""Check one installed build's private receipts and emit only reviewable ledger rows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from acceptance import render
from payloads import manifest

CODES = ("OFFLINE TIMEOUT SERVER SPACE CACHE AUTH LOCK DEPEND CONFLICT TRUNCATED HASH SIGN "
         "CANCEL DISCONNECT RESTART RESTART RESTART LOADER UNKNOWN").split()
RECOVERY = {15: "verified", 16: "retry", 17: "verified", 18: "verified", 19: "unconfirmed"}
STAGES = {"检查", "下载中", "校验中", "等待授权", "安装中", "验证中", "已暂停"}
IMAGES = ["raster", "extra"]


def require(condition, label):
    if not condition:
        raise ValueError(label)


def decode(raw):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "duplicate JSON key")
        return data
    return json.loads(raw, object_pairs_hook=unique)


def read(path):
    return decode(path.read_text(encoding="utf-8"))


def approved_bytes(path, approved, limit):
    """Return only the bytes covered by the supplied digest."""
    require(re.fullmatch("[0-9a-f]{64}", approved) and path.absolute() == path.resolve()
            and path.is_file(), "expected approved input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "invalid approved input")
        raw = stream.read(limit+1)
    require(len(raw) == info.st_size and hashlib.sha256(raw).hexdigest() == approved, "untrusted input")
    return raw


def approved_input(path, approved):
    data = decode(approved_bytes(path, approved, 256*1024))
    manifest(data)
    return data


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def journey(root, group=None):
    events = read(root / "events.json")
    require(events and events[-1] == {"event": "finished", "status": 0}, "incomplete desktop run")
    screenshots(root, events)
    if group:
        repeated = {"auth": {"removal-scope", "authorization-visible"}, "system": {"package"}, "modules": set()}
        unique = [row["event"] for row in events if row["event"] not in repeated[group]]
        require(len(unique) == len(set(unique)), "duplicate desktop event")
        if group == "auth":
            # Validate all three decisions and both scope reviews before indexing by name.
            steps = [r for r in events if r["event"] in repeated[group] | {"refused", "removed", "reinstalled"}]
            require([r["event"] for r in steps] == [
                "removal-scope", "authorization-visible", "refused", "removal-scope",
                "authorization-visible", "removed", "authorization-visible", "reinstalled"], "authorization order")
            for row, action in ((steps[0], "remove-denied"), (steps[3], "remove-retry")):
                require(row["action"] == action and row["other_users"] is True
                        and row["retained"] == ["python-pillow", "openjpeg2"], "incomplete removal review")
            for row, choice in ((steps[1], False), (steps[4], True), (steps[6], True)):
                require(row["stage"] == "等待授权" and row["approve"] is choice, "authorization decision")
        if group == "system":
            require([(r["action"], r["key"]) for r in events if r["event"] == "package"] == [
                ("-R", "sky-gallery-extra"), ("-S", "sky-gallery-extra"),
                ("-S", "sky-gallery-extra"), ("-S", "sky-gallery")], "external transaction order")
    return {e["event"]: e for e in events}


def screenshots(root, events):
    for event in events:
        if "screenshot" in event:
            name = event["event"]
            require(re.fullmatch(r"[A-Za-z0-9一-龥-]+(?:\.[0-9]+)?", name), "screenshot name")
            path = root / (name + ".png")
            require(not path.is_symlink() and path.is_file() and digest(path) == event["screenshot"],
                    "screenshot")


def check_variant_choices(folder, records, *, installed=True):
    from PIL import Image

    pairs = [("png", "apng", "APNG", "高级图像"), ("webp", "webp-motion", "动态 WebP", "高级图像"),
             ("tif", "tiff-pages", "多页 TIFF", "多页文档")]
    selected = {"bmp", "gif", "ico", "jpeg", "png", "tiff", "webp"}
    if installed or "choice-avif-motion" in records:
        pairs.append(("avif", "avif-motion", "动态 AVIF", "高级图像"))
        selected.add("avif")
    screens = set()
    for suffix, key, name, component in pairs:
        row = records["choice-"+key]
        require(row["row"] == [key] and row["visited"] == [0, 1] and row["before"] == sorted(selected)
                and row["after"] == sorted(selected | {key}) and row["refusal"] == "SG-DISABLED-"+key.upper()
                and row["prompt"] == f"请在“格式与组件”中启用 {name}，所需组件为“{component}”",
                "incorrect choice or explanation")
        selected.add(key)
        source = folder/("pair."+suffix)
        target = folder/("saved-"+key+"-001.png")
        require(not source.is_symlink() and not target.is_symlink() and row["filename"] == target.name
                and digest(source) == row["source"] and digest(target) == row["exported"], "variant files")
        with Image.open(source) as picture, Image.open(target) as copy:
            require(picture.size == copy.size == (96, 64) and picture.n_frames == 2 and copy.format == "PNG"
                    and picture.format == ("TIFF" if suffix == "tif" else suffix.upper()), "variant file format")
            for index, rgb in enumerate(((172, 76, 4), (4, 82, 172))):
                picture.seek(index)
                expected = bytes((*rgb, 255))*96*64
                require(picture.convert("RGBA").tobytes() == expected, "wrong source part")
                if index == 0:
                    require(copy.convert("RGBA").tobytes() == expected, "wrong exported part")
        for prefix in ("disabled-", "select-"):
            shot = folder/(prefix+key+".png")
            require(not shot.is_symlink() and digest(shot) == records[prefix+key]["screenshot"]
                    and digest(shot) not in screens, "changed or duplicate choice screenshot")
            screens.add(digest(shot))
            with Image.open(shot) as image:
                require(image.format == "PNG" and image.size == ((1920, 1080) if installed else (1440, 900))
                        and image.convert("RGB").getcolors(32) is None, "missing format chooser")


def variant_results(build, folder, records, path, add):
    observed = [name for name in records if name.startswith(("choice-", "disabled-", "select-"))]
    if build < 26:
        require(not observed, "unexpected variant receipts in earlier build")
        for key in ("U1-12", "F0-12"):
            add(key, "本次桌面记录没有同后缀变体检查", path, "第 26 批起单独实测", "未测")
        return
    expected = [prefix+key for key in ("apng", "webp-motion", "tiff-pages", "avif-motion")
                for prefix in ("disabled-", "select-", "choice-")]
    require(observed == expected, "missing or out-of-order variant events")
    check_variant_choices(folder, records)
    add("U1-12", "四种动画或多页变体均提示对应组件，进入设置只显示该项，勾选后可浏览两帧或两页", path)
    add("F0-12", "四种变体停用时都拒绝导出，仅允许该变体时均导出正确首帧或首页，原件完整", path)


def verified_archives(root, build, *, expected_packages=None):
    """Keep the complete package hashes with the identity derived from that same audit."""
    require(re.fullmatch(r"[0-9]+", build), "build")
    audit = read(root / "logs" / f"pkg-audit-{build}.log")
    commit, version = audit["commit"], audit["version"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and re.fullmatch(r"\d+\.\d+\.\d+-"+build, version),
            "build identity")
    packages = audit["packages"]
    if expected_packages is not None:
        require(packages == expected_packages, "unapproved package set")
    suffix = "-" + version + "-x86_64.pkg.tar.zst"
    artifacts = root / "artifacts" / ("build-" + build)
    require(len(packages) == 13, "package count")
    for name, sha in packages.items():
        require(re.fullmatch("sky-gallery(-[a-z]+)?"+re.escape(suffix), name)
                and digest(artifacts / name) == sha, "package hash")
    core, extra = packages["sky-gallery" + suffix], packages["sky-gallery-extra" + suffix]
    ref = f"{commit[:10]} / {version} / {core[:12]} / {extra[:12]}"
    return (ref, commit, version, extra, artifacts, suffix), packages


def verified_build(root, build, *, expected_packages=None):
    identity, _ = verified_archives(root, build, expected_packages=expected_packages)
    return identity


def original_packages(root, number, proof, approved):
    build = approved_input(proof, approved)
    ref, source, version, _, original, suffix = verified_build(root, number, expected_packages=build["packages"])
    require((source, version, ref) == (build["source"], build["version"], build["candidate"]), "wrong original build")
    return build, original, suffix


def desktop_fault(folder, receipt):
    case = receipt["case"]
    action = receipt["action"]
    events = read(folder/"events.json")
    require([e["event"] for e in events] == ["setup", "diagnostic", "checked", "finished"]
            and events[-1]["status"] == 0, case+" incomplete diagnostic")
    setup, screen, checked, _ = events
    require(setup["source"] == receipt["commit"] and setup["installed"] is True
            and setup["version"] == receipt["version"] and setup["package_sha256"] == receipt["package_sha256"],
            case+" diagnostic build")
    require(screen["screenshot"], case+" missing screenshot")
    screenshots(folder, events)
    observed = action["desktop"]
    require(checked == {"event": "checked", **observed} and observed["copied"] == action["diagnostic"]
            and observed["sibling"] and observed["originals"], case+" clipboard or sample")
    error = observed["copied"]
    require(set(error) == {"module", "stage", "code", "next", "details"}
            and all(s in observed["message"] for s in (error["code"], error["stage"], error["next"]))
            and not any(s in str(error) for s in ("Authorization:", "://", "/tmp/", "/run/", "127.0.0.1")),
            case+" public diagnostic")


def review(root, build, run, *, desktop=False):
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
        actual = f"extra {diag['stage']} {code}{detail}，一次安装，两样本可读"
        if desktop and n not in (15, 16, 17):
            desktop_fault((evidence/path).parent/"desktop", receipt)
            if n <= 3:
                require(diag["stage"] == "下载中" and action["stages"][0] == "下载中", case+" network phase")
            add(case, actual+"，剪贴板读回一致", path)
            if n == 18:
                add("M2-07", "实际加载失败，组件显示故障且提供修复入口，恢复后实图验证成功", path)
                add("M3-09", "验证失败后保留安装与设置，说明未自动回退和修复方法", path,
                    "已测不自动回退，未注入实际回退失败", "未测")
        else:
            add(case, actual, path, note, "未测")

    def ui(group):
        stem = f"{group}-real-{run}/journey"
        if desktop:
            require(read(evidence/stem/"installed.json") == {"source": commit, "version": version},
                    group+" wrong installed build")
        return journey(evidence / stem, group if desktop else None), stem + "/events.json"

    auth, ap = ui("auth")
    denial = auth["refused"]
    require(denial["package_unchanged"] and denial["error"]["code"] == "M-AUTH"
            and denial["error"]["stage"] == "等待授权" and auth["removed"]["preferences"]
            and auth["removed"]["preserved"] == "raster" and auth["reinstalled"]["verified"]
            and auth["reinstalled"]["sibling"], "Polkit")
    if desktop:
        require(denial["copied"] is True and auth["setup"]["source"] == commit
                and auth["setup"]["version"] == version and auth["setup"]["installed"] is True
                and denial["error"]["module"] == "extra" and denial["error"]["next"]
                and auth["removal-scope"]["other_users"] is True
                and auth["removal-scope"]["retained"] == ["python-pillow", "openjpeg2"], "authorization UI")
        add("M4-06", "等待授权 M-AUTH，独立读回一致，旧包未变，手动重试卸装并实开两样本", ap)
        add("M2-09", "确认前列出所有用户影响、保留照片和配置、Pillow 与 OpenJPEG 依赖", ap)
    else:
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
    if desktop:
        variant_results(int(build), evidence/mp.rsplit("/", 1)[0], module, mp, add)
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
    if desktop and "catalogue" in module:
        catalogue = module["catalogue"]
        require(catalogue["core"] == ["glibc", "libgcc", "gtk4", "python", "python-gobject", "python-cairo",
                                      "bubblewrap", "util-linux", "adwaita-icon-theme", "pacman", "gnupg"]
                and catalogue["features"] == ["editor", "library", "metadata", "video"]
                and catalogue["all_features"] == [] and catalogue["name_match"] == "tiff-pages"
                and catalogue["components"] == 12, "installation instructions")
        shared = module["shared-raster"]
        require(shared["digest"] == digest(artifacts/("sky-gallery-raster"+suffix))
                and shared["retained"] == 12 and shared["size"] > 0 and shared["package"] == "sky-gallery-raster"
                and shared["disabled"] == "jpeg" and shared["selected"] == ["png"]
                and shared["pixel"] == [255, 226, 159, 255] and all(module[k]["screenshot"] for k in
                ("installation", "name-search", "jpeg-off", "png-on")), "shared format verification")
        for case, actual in {
            "F0-01": "安装说明列出核心 11 项依赖、首次看图步骤、授权要求和 12 个可复制的组件包名",
            "F0-04": "按名称搜索多页 TIFF，仅显示多页项",
            "F0-07": "保存常规等级后再次探测，12 个已装组件和版本不变",
            "F0-08": f"仅 PNG 与 PNG 加 JPEG 共用同一常规组件，系统计划仅计一次 {shared['size']} 字节",
            "F0-09": "停用 JPEG 出现提示，重新打开 PNG 并核对中心色",
            "F0-10": "关闭四个功能再选全部，四项均保持关闭",
            "F0-11": "逐一切换专业信息、图库、编辑及视频，核对其他功能与格式未变",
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
    if desktop:
        require(external["01-removed"]["screenshot"], "missing uninstalled UI")
        # An external removal is not a first launch. record_lifecycle checks
        # M2-01 from a new user profile with only the core package present.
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
    parser.add_argument("--desktop", action="store_true", help="Require live clipboard and installed UI receipts")
    args = parser.parse_args()
    print(json.dumps(review(args.private_root, args.build, args.run, desktop=args.desktop),
                     ensure_ascii=False, indent=2, sort_keys=True))
