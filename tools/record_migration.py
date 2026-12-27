"""Replay installed 32-to-target Btrfs catalogue migrations from private snapshots."""
import argparse
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import sqlite3

from PIL import Image

from acceptance import render
from journey_steps import exact
from migration_check import CORE, FILES, GROUPS, LEGACY, MOVED, NESTED, ORDER, TAG, canonical, digest
from payloads import DOC, LIB, MODULES, NAMES, approved_bytes, decompress, package_files, regular_bytes
from record_modules import decode, require, verified_archives
from record_volume import LIMIT, fields, identity, matches, object_key, tables


def audit(root, build):
    (ref, source, version, _, folder, suffix), packages = verified_archives(root, build)
    require(set(packages) == {n+suffix for n in NAMES}, "wrong package set")
    if build == "32":
        require((source, version) == (LEGACY, "0.1.0-32"), "wrong legacy source")
    payload = {}
    for name in CORE:
        archive = name+suffix
        with decompress(approved_bytes(folder/archive, packages[archive])) as tar:
            files = package_files(tar)
        if name == "sky-gallery":
            require(files[DOC+"SOURCE_COMMIT"]["sha256"] == digest((source+"\n").encode())
                    and {"usr/bin/sky-gallery", *(LIB+"gallery/"+n+".py" for n in
                         ("catalog", "catalog_db", "catalog_scan", "engine", "atomic"))} <= files.keys(),
                    "wrong source or missing application modules")
        else:
            require(set(files) == MODULES[name], "wrong raster module")
        payload[name] = digest(canonical({key: record["sha256"] for key, record in files.items()}))
    return ref, dict(source=source, packages=dict.fromkeys(NAMES, version), payload=payload)


def directory(path, expected):
    require(path.is_dir() and path.resolve() == path and {p.name for p in path.iterdir()} == set(expected),
            "missing, extra or redirected evidence")


def contents(step):
    if step == "seed":
        return [*FILES, *(group+".sqlite3" for group in GROUPS)]
    if step == "nested":
        return [*(Path(n).name for n in NESTED), *(order+str(i)+".sqlite3" for order in ("forward", "reverse")
                                                for i in range(3))]
    phase, group = step.split("-")
    extra = ["rescan.sqlite3"] if phase == "finish" and group != "unproven" else []
    return ["probe.sqlite3", phase+".sqlite3", *extra]


def receipts(root, tag, old, target):
    directory(root, ORDER)
    result, previous = {}, ""
    for index, step in enumerate(ORDER):
        folder = root/step
        directory(folder, ["receipt.json", *contents(step)])
        raw = regular_bytes(folder/"receipt.json", 128*1024)
        row = decode(raw)
        fields(row, "tag step token previous installed start end result guest uid boot")
        fields(row["installed"], "source packages payload")
        require(canonical(row) == raw and (row["tag"], row["step"], row["previous"]) == (tag, step, previous)
                and row["uid"] == 1000 and type(row["uid"]) is int, "changed receipt, run, account or order")
        require(all(type(row[k]) is int and 0 < row[k] < 2**63 for k in ("start", "end"))
                and row["start"] < row["end"], "invalid capture timing")
        require(matches(row["boot"], "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
                and int(row["boot"].replace("-", ""), 16), "invalid boot ID")
        if index == 0:
            token, guest, first = row["token"], row["guest"], row["boot"]
            require(matches(token, "[0-9a-f]{32}") and int(token, 16) and matches(guest, "[0-9a-f]{64}")
                    and int(guest, 16), "missing run identity")
            installed = row["installed"]["packages"]
            require(type(installed) is dict and set(CORE) <= installed.keys() <= old["packages"].keys(),
                    "missing or unexpected legacy packages")
            expected = old | {"packages": {k: old["packages"][k] for k in installed}}
        else:
            require((row["guest"], row["token"]) == (guest, token), "mixed guest or run")
            if index == 5:
                require(row["boot"] != first, "missing reboot")
            else:
                require(row["boot"] == last_boot and row["start"] > last_end, "wrong boot or overlapping run")
            expected = target
        exact(row["installed"], expected, "wrong installed release, modules or worker")
        result[step] = row["result"]
        last_boot, last_end, previous = row["boot"], row["end"], digest(raw)
    return first, result


def sources(folder, names, offset):
    result = {}
    for number, name in enumerate(names, offset):
        data = regular_bytes(folder/Path(name).name, 32*1024)
        kind = "JPEG" if name.endswith(".jpg") else "PNG"
        color = bytes([36+22*number])*3
        with Image.open(BytesIO(data), formats=(kind,)) as image:
            require(image.size == (64+number, 49) and getattr(image, "n_frames", 1) == 1 and image.mode == "RGB"
                    and image.tobytes() == color*((64+number)*49), "wrong synthetic original")
        result[name] = (digest(data), len(data), "0"*16+color.hex()+"ff", kind.lower(), 64+number)
    return result


def volume(info):
    fields(info, "fsid tree uuid dev ino birth")
    require(all(type(info[k]) is int and 0 < info[k] < 2**64 for k in ("dev", "tree"))
            and all(matches(info[k], "[a-f0-9]{32}") and int(info[k], 16) for k in ("fsid", "uuid")),
            "invalid device or tree")
    raw = bytes.fromhex(info["fsid"])+info["tree"].to_bytes(8, "little")+bytes.fromhex(info["uuid"])
    key = "btrfs-"+digest(raw)
    return key, object_key(key, info["ino"], info["birth"])


def file_key(info, root, key, sample):
    fields(info, "version birth sha256")
    require(info["sha256"] == sample[0], "sample content changed")
    dev, ino, signature = identity(key, {k: info[k] for k in ("birth", "version")}, sample[1])
    require(dev == root["dev"] and ino != root["ino"], "foreign file or root inode")
    return signature


def check_database(folder, event, name, action):
    fields(event, "name action database visible")
    require(event["name"] == name, "wrong snapshot order")
    exact(event["action"], action, "unexpected scan, probe or refusal")
    data = approved_bytes(folder/(name+".sqlite3"), event["database"], LIMIT)
    # Reuse the bounded schema, integrity and foreign-key checks. Its short
    # desktop projection is insufficient here, so read ALL rows from those
    # same immutable bytes, including offline entries and orphan tags.
    tables(data)
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(data)
        db.executescript("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY;")
        roots = db.execute("SELECT * FROM roots ORDER BY id LIMIT 3").fetchall()
        pictures = db.execute("SELECT * FROM pictures ORDER BY id LIMIT 6").fetchall()
        tags = db.execute("SELECT * FROM collections ORDER BY id LIMIT 5").fetchall()
        links = db.execute("SELECT * FROM memberships ORDER BY collection,picture LIMIT 5").fetchall()
    ready = {root[0] for root in roots if root[3] == "ready"}
    visible = [[p[0], bool(p[-3]), p[-2], p[-1]] for p in sorted(pictures, key=lambda p: p[4])
               if p[1] in ready and p[2]]
    exact(event["visible"], visible, "visible query disagrees with database")
    return roots, pictures, tags, links


def scan(indexed, reused=0, folder=1):
    return dict(folder=folder, indexed=indexed, reused=reused, errors=0)


def live_id(rows, name, allocated):
    ids = [p[0] for p in rows if p[2] == 1 and p[3] == name]
    require(len(ids) == 1 and matches(ids[0], "[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")
            and ids[0] not in allocated, "missing or reused picture ID")
    allocated.add(ids[0])
    return ids[0]


def picture(ident, folder, present, name, key, stamp, sample, marks=(0, 0, 0)):
    pin, size, visual, kind, width = sample
    return (ident, folder, int(present), name, PurePosixPath(name).name.casefold(), key, stamp,
            pin, visual, "", kind, size, width, 49, *marks)


def catalogue(actual, path, token, state, generation, rows, ids):
    roots = [(1, str(path), token, state, 0, 0, generation)]
    tags = [(i+1, "tag", "Group"+str(i), "group"+str(i), "#397acc") for i in range(4)]
    links = list(enumerate(ids, 1))
    exact(actual, (roots, sorted(rows), tags, links), "incorrect root, metadata, marks or picture identities")


def unchanged(now, old, *, reboot=False, moved=False):
    fields(now, "version birth sha256")
    require(matches(now["version"], r"[1-9][0-9]{0,19}(?:,[1-9][0-9]{0,19}){4}"), "bad changed version")
    parts = now["version"].split(",")
    prior = old["version"].split(",")
    require(now["birth"] == old["birth"] and now["sha256"] == old["sha256"]
            and parts[int(reboot):4 if moved else 5] == prior[int(reboot):4 if moved else 5],
            "original object changed")


def migration(base, group, profile, first, records, samples, allocated):
    initial = records["seed"][group]
    fields(initial, "root files initial")
    root, files = initial["root"], initial["files"]
    stable, token = volume(root)
    legacy = f"local-{root['dev']}-{first}"
    old_token = object_key(legacy, root["ino"], root["birth"])
    path = profile/group/"photos"
    require(type(files) is dict and set(files) == set(FILES), "incomplete seed files")
    data = check_database(base/"seed", initial["initial"], group, scan(4))
    ids = [live_id(data[1], n, allocated) for n in FILES]

    def entries(current, info, key, partial=False):
        return [picture(ids[i], 1, not partial or i < 2, n, file_key(current[n], info, key, samples[n]),
                        current[n]["version"], samples[n], (1, i+1, 2)) for i, n in enumerate(FILES)]

    old = entries(files, root, legacy)
    catalogue(data, path, old_token, "ready", 1, old, ids)
    prior = initial["initial"]["database"]
    unproven = group == "unproven"
    if not unproven:
        step = "partial-"+group
        partial = records[step]
        fields(partial, "root files previous probe scan")
        exact([partial["root"], partial["files"], partial["previous"]], [root, files, prior],
              "different seed before partial migration")
        probe = check_database(base/step, partial["probe"], "probe", dict(state="recheck"))
        catalogue(probe, path, old_token, "recheck", 1, old, ids)
        converted = entries(files, root, stable, partial=True)
        scanned = check_database(base/step, partial["scan"], "partial", scan(2))
        catalogue(scanned, path, token, "ready", 2, converted, ids)
        prior = partial["scan"]["database"]
    step = "finish-"+group
    end = records[step]
    fields(end, "root files previous probe scan"+("" if unproven else " changed retained rescan"))
    current, info = end["files"], end["root"]
    require(type(current) is dict and set(current) == set(FILES) and end["previous"] == prior
            and volume(info) == (stable, token), "mixed capture or changed tree")
    reboot = group != "same"
    renumbered = info["dev"] != root["dev"]
    require(reboot or not renumbered, "device changed during same boot")
    for n in FILES:
        unchanged(current[n], files[n], reboot=reboot)
        file_key(current[n], info, stable, samples[n])
    state = "changed" if unproven else "recheck" if renumbered else "ready"
    probe = check_database(base/step, end["probe"], "probe", dict(state=state))
    if unproven:
        catalogue(probe, path, old_token, state, 1, old, ids)
        refused = check_database(base/step, end["scan"], "finish", dict(error="LIB-VOLUME"))
        catalogue(refused, path, old_token, state, 1, old, ids)
        return
    catalogue(probe, path, token, state, 2, converted, ids)
    full = check_database(base/step, end["scan"], "finish", scan(4, 0 if renumbered else 2))
    live = entries(current, info, stable)
    catalogue(full, path, token, "ready", 3, live, ids)
    changed = end["changed"]
    require(type(changed) is dict and set(changed) == {*FILES[:3], MOVED}, "wrong rename operation")
    unchanged(end["retained"], current[FILES[1]], moved=True)
    for n in (FILES[0], FILES[2]):
        unchanged(changed[n], current[n])
    unchanged(changed[MOVED], current[FILES[3]], moved=True)
    new = changed[FILES[1]]
    replacement = file_key(new, info, stable, samples[FILES[1]])
    require(new["version"].split(",")[1] not in {v["version"].split(",")[1] for v in current.values()},
            "replacement used an existing inode")
    final = check_database(base/step, end["rescan"], "rescan", scan(4, 2))
    new_id = live_id(final[1], FILES[1], allocated)
    live[1] = (*live[1][:2], 0, *live[1][3:])
    live[3] = picture(ids[3], 1, True, MOVED, live[3][5], changed[MOVED]["version"], samples[FILES[3]], (1, 4, 2))
    live.append(picture(new_id, 1, True, FILES[1], replacement, new["version"], samples[FILES[1]]))
    catalogue(final, path, token, "ready", 4, live, ids)


def nested(base, profile, records, allocated):
    result = records["nested"]
    fields(result, "dirs files forward reverse")
    dirs, files = result["dirs"], result["files"]
    fields(dirs, ". same-device volume")
    require(type(files) is dict and set(files) == set(NESTED), "incomplete nested samples")
    main, same, other = (dirs[k] for k in (".", "same-device", "volume"))
    root = records["seed"]["same"]["root"]
    keys = {n: volume(node) for n, node in dirs.items()}
    require(keys["."][0] == keys["same-device"][0] == volume(root)[0] and main["fsid"] == other["fsid"]
            and main["dev"] == same["dev"] == root["dev"] != other["dev"] and main["ino"] != same["ino"]
            and main["tree"] != other["tree"] and main["uuid"] != other["uuid"] and other["ino"] == 256,
            "missing same-volume control or independent Btrfs subvolume")
    folder = base/"nested"
    samples = sources(folder, NESTED, 4)
    for order, steps in (("forward", (".", "same-device", "volume")), ("reverse", ("volume", ".", "same-device"))):
        require(type(result[order]) is list and len(result[order]) == 3, "missing nested operation")
        roots, rows = [], []
        for i, name in enumerate(steps):
            index = len(roots)+1
            action = (dict(error="LIB-OVERLAP") if name == "same-device"
                      else scan(2 if name == "." else 1, folder=index))
            data = check_database(folder, result[order][i], order+str(i), action)
            if name != "same-device":
                key, token = keys[name]
                roots.append((index, str(profile/"nested"/"photos"/name), token, "ready", int(name == "."), 0, 1))
                for n in (NESTED[:2] if name == "." else NESTED[2:]):
                    rel = str(PurePosixPath(n).relative_to(name))
                    ident = live_id(data[1], rel, allocated)
                    sign = file_key(files[n], dirs[name], key, samples[n])
                    rows.append(picture(ident, index, True, rel, sign, files[n]["version"], samples[n]))
            exact(data, [roots, sorted(rows), [], []], "nested root, duplicate image or overlap changed catalogue")


def check_migration(base, tag, old, target):
    require(matches(tag, TAG), "invalid migration run")
    root = base/("migration-real-"+tag)
    first, records = receipts(root, tag, old, target)
    fields(records["seed"], " ".join(GROUPS))
    head = records["seed"]["same"]["initial"]
    data = check_database(root/"seed", head, "same", scan(4))
    require(len(data[0]) == 1 and type(data[0][0][1]) is str, "missing fixture root")
    path = PurePosixPath(data[0][0][1])
    require(len(path.parts) == 7 and path.parts[:2] == ("/", "home") and matches(path.parts[2], "[A-Za-z0-9_-]+")
            and str(path) == data[0][0][1] and path.parts[3:] == ("runs", "migration-profile-"+tag, "same", "photos"),
            "wrong fixture profile")
    profile = path.parent.parent
    samples = sources(root/"seed", FILES, 0)
    allocated, inodes = set(), set()
    for group in GROUPS:
        migration(root, group, profile, first, records, samples, allocated)
        main = records["seed"]["same"]["root"]
        item = records["seed"][group]
        require(volume(item["root"])[0] == volume(main)[0] and item["root"]["dev"] == main["dev"],
                "mixed legacy volumes")
        inodes.add(item["root"]["ino"])
        inodes.update(int(f["version"].split(",")[1]) for f in item["files"].values())
    require(len(inodes) == 15, "reused seed inode")
    require(records["finish-reboot"]["root"]["dev"] == records["finish-unproven"]["root"]["dev"],
            "inconsistent post-restart volume")
    nested(root, profile, records, allocated)


def review(root, build, run):
    require(matches(run, TAG) and matches(build, "[1-9][0-9]{1,8}") and int(build) >= 34, "invalid migration run")
    _, old = audit(root, "32")
    ref, target = audit(root, build)
    check_migration(root/"evidence", run, old, target)
    where = " · migration-real-"+run+"/"
    results = {
        "U6-20": [ref, "32 实装库升级后只扫描 PNG，再分别在本次启动和重启后启用 JPEG，四张原图的编号和标记均保留"
                  +where+"finish-same、finish-reboot", "通过", "同内容同名替换未继承标记，改名原图保留标记"],
        "U6-21": [ref, "父目录和独立子卷按两种顺序添加，三张图片各出现一次，同卷子目录均拒绝重复收录"
                  +where+"nested", "通过", "核对子卷身份、两套独立图库和六次操作快照"],
        "U6-22": [ref, "另一套 32 实装库从未迁移，重启后拒绝扫描，原标记和旧键保留，未显示原记录"
                  +where+"finish-unproven", "通过", "记录 LIB-VOLUME，未按路径或相同内容认领旧身份"],
    }
    render(results)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.run), ensure_ascii=False, indent=2))
