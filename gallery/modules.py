"""Module state joins system inventory with per-user selection and operation logs."""
from pathlib import Path
from functools import cached_property
import re
import tempfile

from .engine import DecodeError, decode
from .user_files import UnsafeEntry, home
from .formats import FORMATS, MODULES, Inventory, choices, file_stamp, identify, matches, plan_modules


class Registry:
    def __init__(self, prefs, inventory=None, *, journal=None):
        self.prefs = prefs
        self.inventory = inventory or Inventory()
        self.problems = {}
        self.verified = {}
        self.running = None
        self.journal_path = journal or home("STATE")/"sky-gallery/transaction.json"
        self.recovery = None
        self.restart = False
        self.checking = set()

    @cached_property
    def journal(self):
        from .recovery import Journal
        return Journal(self.journal_path)

    @property
    def formats(self):
        fallback = choices(1) if self.inventory.available("raster") else set()
        values = self.prefs.get("formats", fallback)
        return {key for key in values if key in FORMATS}

    @property
    def features(self):
        return {key for key in self.prefs.get("features", ()) if key in MODULES and not MODULES[key].formats}

    @property
    def active_formats(self):
        return {k for k in self.formats if self.available(FORMATS[k].module)}

    def available(self, key):
        return self.inventory.available(key) and key not in self.problems

    def enabled(self, key):
        return self.available(key) and key in self.features

    def gate(self, path, info=None):
        candidates = matches(path)
        if not candidates:
            # These suffixes are individual archive volumes. Enabling a
            # decoder cannot turn one numbered fragment into a complete file.
            if re.search(r"\.(?:(?:zip|7z|rar|cbz|cbr)\.[0-9]{3,6}|[rz][0-9]{2})\Z", Path(path).name, re.I):
                return "SG-VOLUME"
            return "SG-MODULE"
        kinds = self.active_formats
        if info:
            fmt = identify(path, info)
            if fmt and fmt.key in kinds:
                return None
        elif any(f.key in kinds for f in candidates):
            return None
        return "SG-MODULE"

    def state(self, key):
        if self.restart:
            return "需重启"
        if key in self.checking:
            return "验证中"
        if key in self.problems or key in self.inventory.broken:
            return "故障"
        if not self.inventory.available(key):
            return "未安装"
        if key in plan_modules(self.formats, self.features)[0]:
            if not self.inventory.source and self.verified.get(key) != self.inventory.installed.get(key):
                return "待验证"
            return "启用"
        return "已安装停用"

    def accepted(self, key):
        if self.available(key):
            self.verified[key] = self.inventory.installed[key]
            self.problems.pop(key, None)

    def check_summary(self):
        if self.inventory.source:
            return "重新检测完成。已更新组件清单，可点“验证”单独检查样本。"
        selected = plan_modules(self.formats, self.features)[0]
        states = [self.state(key) for key in selected]
        if states:
            text = (f"重新检测完成。已应用的选择中，{states.count('启用')} 个通过样本验证，"
                    f"{states.count('未安装')} 个未安装，{states.count('故障')} 个故障。")
        else:
            text = "重新检测完成。当前没有启用组件，请选择需要的格式或功能。"
        if any(self.state(key) == "故障" for key in MODULES):
            text += "请在“功能与安装”查看故障组件。"
        return text

    def snapshot(self):
        fresh = Inventory(None if self.inventory.source else self.inventory.directory)
        fresh.system_probe()
        return fresh

    def probe(self, fresh=None):
        old = self.inventory
        self.inventory = fresh or Inventory(None if old.source else old.directory)
        changed = set()
        for key in MODULES:
            if old.identity(key) != self.inventory.identity(key):
                changed.add(key)
                self.problems.pop(key, None)
                self.verified.pop(key, None)
        return changed

    def verify(self, key):
        from .transactions import Failure
        if not self.inventory.available(key):
            raise Failure("M-LOADER")
        module = MODULES[key]
        if self.inventory.source:
            # Development images are generated from the same probe definitions.
            from tools.probes import payload
            with tempfile.TemporaryDirectory() as tmp:
                sample = Path(tmp) / ("probe." + module.probe)
                sample.write_bytes(payload(key))
                self.check_sample(key, sample)
        else:
            inventory = self.inventory
            manifest = inventory.directory / (key + ".json")
            sample = inventory.directory / (key + "." + module.probe)

            def check_files():
                if inventory.stamps.get(key) != (file_stamp(manifest), file_stamp(sample)):
                    raise Failure("M-CHANGED")

            check_files()
            try:
                self.check_sample(key, sample)
            finally:
                check_files()

    @staticmethod
    def check_sample(key, path):
        from .transactions import Failure
        try:
            name = MODULES[key].probe
            frame = decode(path, kind="jpeg" if name == "jpg" else name, metadata=key == "metadata")
            if key == "raster":
                block = decode(path, kind="png", region=(40, 24, 16, 16, 1))
                if block.pixel(8, 8) != frame.pixel(48, 32):
                    raise Failure("M-LOADER")
        except (DecodeError, OSError):
            raise Failure("M-LOADER") from None
        if (frame.width, frame.height) != (96, 64):
            raise Failure("M-LOADER")
        if key in ("raw", "hdr", "video"):
            if not any(frame.pixel(48, 32)[:3]):
                raise Failure("M-LOADER")
        elif any(abs(a - b) > 5 for a, b in zip(frame.pixel(48, 32)[:3], (41, 134, 211))):
            raise Failure("M-LOADER")
        if key == "modern" and frame.info["parts"] != 2:
            raise Failure("M-LOADER")
        if key == "metadata" and (not frame.info.get("extended")
                                  or frame.info.get("meta", {}).get("Make") != "Sky Lab"):
            raise Failure("M-LOADER")

    def reconcile(self):
        return self.reconcile_snapshot()[1]

    def reconcile_snapshot(self):
        """Retire a journal only with the inventory that its result describes."""
        if not self.journal.present():
            return None, None
        with self.journal.exclusive():
            record = self.journal.read()
            if record is None:
                return None, None
            fresh, result = self.checked_operation(record)
            if result.status != "broken":
                self.journal.finish()
            return fresh, result

    def checked_operation(self, record):
        from .transactions import Failure
        before = self.snapshot()
        result = self.inspect(record, before)
        fresh = self.snapshot()
        if before.identity(result.key) != fresh.identity(result.key):
            raise Failure("M-CHANGED")
        return fresh, result

    def inspect(self, record, inventory):
        from .recovery import Outcome, Record
        version = inventory.installed.get(record.key, "")
        if isinstance(record, Record) and not version and record.key in inventory.broken:
            return Outcome("changed", record.key, record.action, record.stage)
        return self.journal.decide(record, version, Registry({}, inventory).verify)

    def perform(self, plan, control, report, helper=None):
        """Run on an I/O worker, including the first durable record and final image probe."""
        from .transactions import Failure, transact
        with self.journal.exclusive():
            pending = self.journal.read()
            before = self.snapshot()
            if before.installed.get(plan.key, "") != plan.previous:
                raise Failure("M-CHANGED")
            rollback = False
            if pending:
                previous = self.inspect(pending, before)
                if previous.status != "broken" or previous != self.recovery or pending.key != plan.key:
                    raise Failure("M-RESTART")
                rollback = plan.action == "remove" and (
                    pending.action == "rollback" or (pending.action == "install" and not pending.previous))
            self.journal.begin(plan, plan.previous, rollback=rollback)
            log_failed = False

            def advance(stage, amount, rate):
                nonlocal log_failed
                try:
                    self.journal.progress(stage)
                except OSError as error:
                    # The authorization prompt is reported before spawning
                    # the helper. We can still stop safely at this point.
                    if not control.committed or stage == "等待授权":
                        if isinstance(error, UnsafeEntry):
                            raise Failure("M-STATE-ENTRY") from None
                        raise
                    # Never close the pipe on a privileged transaction in progress.
                    log_failed = True
                report(stage, amount, rate)

            try:
                transact(plan, control, advance, helper)
            except Failure as exc:
                refused = not control.committed or exc.code in (
                    "M-AUTH", "M-INPUT", "M-SIGN", "M-HASH", "M-LOCK", "M-CACHE-ENTRY")
                if refused and pending:
                    # A rejected retry must not erase the original failed probe.
                    self.journal.write(pending)
                elif refused:
                    self.journal.finish()
                if rollback:
                    confirmed = False
                    if refused:
                        try:
                            confirmed = self.inspect(pending, self.snapshot()) == previous
                        except (Failure, OSError):
                            # A live package lock can block verification too.
                            pass
                    exc.rollback_blocked(confirmed)
                raise
            fresh, result = self.checked_operation(self.journal.record)
            if result.status == "broken":
                raise Failure("M-LOADER")
            if result.status not in ("verified", "removed"):
                raise Failure("M-CHANGED")
            if log_failed:
                raise Failure("M-RESTART")
            self.journal.finish()
            return fresh
