"""Reconcile an offline Arch system transaction with every Gallery build input.

Read existing receipts only. This does not run pacman or verify signatures anew.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import UUID

from delivery_inputs import repository_records
from payloads import approved_bytes, inventory, regular_bytes, require
from record_modules import approved_input


SYNC = ":: Synchronizing package databases...\n core downloading...\n extra downloading...\n"
POLICY = "PackageRequired\nPackageTrustedOnly\nDatabaseOptional\nDatabaseTrustedOnly\n"
STEPS = (":: Starting full system upgrade...", ":: Retrieving packages...", "checking keyring...",
         "checking package integrity...", "loading package files...", "checking for file conflicts...",
         "checking available disk space...", ":: Processing package changes...", ":: Running post-transaction hooks...")
RECEIPTS = ("baseline.txt", "preflight-real.txt", "plan.txt", "boot.txt", "completed.txt",
            "policy.txt", "sync-preview.txt", "install-03.log")


def receipt_digest(raw):
    lines = "".join(f"{sha256(raw[n]).hexdigest()}  {n}\n" for n in sorted(RECEIPTS))
    return sha256(lines.encode()).hexdigest()


def check_pair(root, number, pins, installed, rebuilt):
    """Reopen both independently reviewed transactions and bind the later sessions to them."""
    boots = [installed["boot"], rebuilt["boot"]]
    for suffix in ("a", "b"):
        seat = number+suffix
        folder = root/"evidence"/("clean-system-"+seat)
        raw = {n: regular_bytes(folder/n, 1024**2) for n in RECEIPTS}
        require(receipt_digest(raw) == pins[seat], "different provisioning receipts for "+seat)
        boot = UUID(raw["boot.txt"].decode().strip())
        require(boot.version == 4 and raw["boot.txt"] == f"{boot}\n".encode(), "invalid provisioning boot")
        boots.append(str(boot))
        require(raw["completed.txt"].decode().splitlines() == rebuilt["inventory"],
                "rebuild differs from provisioned environment")
    require(len(set(boots)) == 4, "expected distinct boots for provisioning and later use")
    require(rebuilt["identity"] == "sg-clean-"+number+"b", "rebuild did not use the second clean seat")


def packages(text):
    rows = {}
    for line in text.splitlines():
        name, _, version = line.partition(" ")
        require(re.fullmatch("[a-z0-9@+_.-]+", name) and not re.match(r"sky-(gallery|harbor|mirror)(-|$)", name)
                and re.fullmatch("[A-Za-z0-9@+_.:~-]+", version) and name not in rows,
                "invalid or non-clean system inventory")
        rows[name] = version
    require(rows and text == "".join(f"{n} {rows[n]}\n" for n in sorted(rows)), "incomplete inventory")
    return rows


def transaction(text, before, plan):
    """Check the English, non-interactive pacman transcript used by the offline lab."""
    lines = text.splitlines()
    require(text.startswith(SYNC) and text.endswith("\n") and all(lines.count(s) == 1 for s in STEPS),
            "missing or repeated transaction stage")
    positions = [lines.index(s) for s in STEPS]
    require(positions == sorted(positions), "transaction stages out of order")
    warnings = {f"warning: {n}-{v} is up to date -- skipping" for n, v in before.items()}
    for line in lines:
        if line.lstrip().lower().startswith(("error:", "warning:", "==> error:", "failed to ")):
            require(line in warnings, "unexpected installation diagnostic")
    summaries = [i for i, line in enumerate(lines) if line.startswith("Packages (")]
    require(len(summaries) == 1 and positions[0] < summaries[0] < positions[1], "transaction summary missing")
    words = lines[summaries[0]].split()
    require(words[:2] == ["Packages", f"({len(plan)})"]
            and sorted(words[2:]) == sorted(n+"-"+v for _, n, v, _, _ in plan), "transaction set differs")
    downloads = [f" {f.removesuffix('.pkg.tar.zst')} downloading..." for _, _, _, f, _ in plan]
    require(sorted(lines[positions[1]+1:positions[2]]) == sorted(downloads), "different downloads")
    operations = []
    for i, line in enumerate(lines):
        if line.startswith(("installing ", "upgrading ", "reinstalling ", "downgrading ", "removing ")):
            require(positions[-2] < i < positions[-1], "operation outside transaction")
            operations.append(line)
    expected = [("upgrading " if n in before else "installing ")+n+"..." for _, n, _, _, _ in plan]
    require(operations == expected, "different package operations")
    hooks = [re.match(r"^\( *([1-9][0-9]*)/([1-9][0-9]*)\) \S", line) for line in lines[positions[-1]+1:]]
    numbers = [(int(m[1]), int(m[2])) for m in hooks if m]
    require(numbers and numbers == [(i+1, len(numbers)) for i in range(len(numbers))]
            and hooks[-1] and lines[-1].endswith("..."),
            "post-transaction hooks incomplete")


def reconcile(files, records, environment):
    before = packages(files["baseline.txt"])
    after = packages(files["completed.txt"])
    require(files["preflight-real.txt"] == files["baseline.txt"] and files["policy.txt"] == POLICY,
            "baseline or required signature policy changed")
    plan_text = files["plan.txt"]
    require(plan_text.endswith("\n") and files["sync-preview.txt"] == SYNC+plan_text, "preview differs")
    plan = [line.split("|") for line in plan_text.splitlines()]
    require(plan and all(len(row) == 5 for row in plan), "invalid system transaction")
    changes = {}
    for repo, name, version, filename, digest in plan:
        row = records.get(name)
        require(row and name not in changes and before.get(name) != version and repo in ("core", "extra")
                and re.fullmatch("[a-f0-9]{64}", digest)
                and (repo, version, filename, digest) ==
                (row["repo"], row["version"], row["filename"], row["sha256"]), "unmatched planned package")
        changes[name] = version
    require(before | changes == after and records.keys() == after.keys(), "unexplained system changes")
    installed = []
    for name, version in after.items():
        row = records[name]
        arch = row["arch"]
        key = f"{name}-{version}-{arch}"
        require(arch in ("any", "x86_64") and row["name"] == name and row["version"] == version
                and row["filename"] == key+".pkg.tar.zst", "wrong repository version or architecture")
        installed.append(key)
    require(sorted(environment) == sorted(installed), "build environment differs from clean system")
    transaction(files["install-03.log"], before, plan)
    return dict(baseline=len(before), installed=len(changes.keys()-before.keys()),
                upgraded=len(changes.keys() & before.keys()), completed=len(after))


def review(root, seat, cache, proof, baseline, plan, boot):
    require(re.fullmatch("[1-9][0-9]{0,6}[ab]", seat), "invalid lab seat")
    number = seat[:-1]
    folder = root/"evidence"/("clean-system-"+seat)
    build = approved_input(root/"evidence"/("delivery-inputs-"+number+"a")/"BUILD.json", proof)
    require(build["version"].endswith("-"+number) and build["prior_gallery"] is False, "wrong build")
    expected = {"baseline.txt": baseline, "preflight-real.txt": baseline, "plan.txt": plan}
    raw = {n: approved_bytes(folder/n, pin, 1024**2) for n, pin in expected.items()}
    for name in RECEIPTS:
        if name not in expected:
            raw[name] = regular_bytes(folder/name, 1024**2)
    identity = UUID(boot)
    require(identity.version == 4 and str(identity) == boot and raw["boot.txt"] == (boot+"\n").encode(),
            "different provisioning boot")
    files = {n: data.decode() for n, data in raw.items()}
    records, pins = repository_records(cache, packages(files["completed.txt"]), archives=True)
    require(pins == build["repositories"], "different repository snapshot")
    _, _, sums, environment = inventory(build, root/"artifacts"/("build-"+number))
    counts = reconcile(files, records, environment)
    return dict(candidate=build["candidate"], packages=len(sums), **counts, receipts_sha256=receipt_digest(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("seat")
    parser.add_argument("repositories", type=Path)
    for name in ("proof", "baseline", "plan", "boot"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    result = review(args.root.resolve(), args.seat, args.repositories.resolve(),
                    args.proof, args.baseline, args.plan, args.boot)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
