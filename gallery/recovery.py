"""An interrupted operation is a reason to inspect the system, never to replay it."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import fcntl
import json
import os
import re

from . import user_files
from .formats import MODULES
from .transactions import Failure, STATES, cache_file


@dataclass(frozen=True)
class Record:
    key: str
    action: str
    stage: str
    previous: str
    target: str
    schema: int = 2


@dataclass(frozen=True)
class Outcome:
    status: str
    key: str = ""
    action: str = ""
    stage: str = "检查"
    version: str = ""

    @property
    def code(self):
        if self.status == "unsafe":
            return "M-STATE-ENTRY"
        return "M-LOADER" if self.status == "broken" else "M-RESTART"

    def diagnostic(self):
        # Construct the text solely from known module and stage names. The
        # journal may predate the current schema or have invalid fields.
        payload = json.loads(Failure(self.code).public(self.key, self.stage))
        safe = Outcome(self.status, payload["module"], stage=payload["stage"])
        payload.update(details={"recovery": self.status}, next=safe.message)
        return json.dumps(payload, ensure_ascii=False)

    @property
    def message(self):
        messages = {
            "retry": "未安装目标版本。请手动重试。若服务器支持且文件未变，将从已保存的部分继续下载。",
            "verified": "已核对目标版本，实际样本验证通过，没有重复安装。",
            "unconfirmed": "当前与原版本相同，样本可用。无法确定上次提交结果，请核对系统记录。",
            "broken": "已安装但无法验证。请检查依赖并点击修复。未自动卸载或回退。",
            "removed": "包已移除，个人配置保留。",
            "unchanged": "仍为原版本。请核对当前选择，必要时手动重试。",
            "changed": "系统版本与上次计划不同。请核对软件包，未自动更改。",
            "legacy": "发现旧版中断记录，缺少目标版本。请核对当前安装状态。",
            "invalid": "上次操作记录不完整。请重新检测包状态，未执行任何安装命令。",
            "busy": "系统或本用户仍有包事务，完成后将再次核对。",
            "unsafe": Failure("M-STATE-ENTRY").advice,
            "unknown": "无法核实上次系统事务。请检查系统包状态及个人状态目录。",
        }
        module = MODULES[self.key].title+" · " if self.key in MODULES else ""
        return module + self.stage + " · " + messages[self.status]


def parse(data):
    try:
        raw = json.loads(data)
        if not isinstance(raw, dict):
            raise ValueError
        if set(raw) == {"module", "action"} and raw["module"] in MODULES and raw["action"] in ("install", "remove"):
            return Outcome("legacy", raw["module"], raw["action"])
        rec = Record(**raw)
        if (raw.get("schema") != 2 or rec.key not in MODULES or rec.action not in ("install", "remove", "rollback")
                or (rec.action == "rollback" and not rec.previous)
                or rec.stage not in (*STATES, "检查") or bool(rec.target) != (rec.action == "install")
                or not all(re.fullmatch(r"[a-zA-Z0-9._+:-]{0,100}", value)
                           for value in (rec.previous, rec.target))):
            raise ValueError
        return rec
    except (TypeError, ValueError, RecursionError):
        return Outcome("invalid")


class Journal:
    def __init__(self, path=None):
        self.path = path or user_files.home("STATE")/"sky-gallery/transaction.json"
        self.record = None
        self.expected = None
        self.anchor = None

    @contextmanager
    def exclusive(self):
        def claim(fd):
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure("M-LOCK") from None

        name = ".operation.lock"
        try:
            with user_files.directory(self.path.parent, create=True) as folder:
                # Keep the directory lock even if the legacy lock name is
                # changed. Retain the file lock for older Gallery processes.
                claim(folder)
                try:
                    handle = cache_file(name, create=True, dir_fd=folder)
                except Failure:
                    raise Failure("M-STATE-ENTRY") from None
                with handle as lock:
                    claim(lock)
                    bound = user_files.stamp(os.fstat(lock.fileno()))

                    def check(current):
                        user_files.require(os.path.samestat(os.fstat(folder), os.fstat(current)))
                        user_files.require(user_files.entry(current, name) == bound)

                    check(folder)
                    if self.anchor is not None:
                        raise Failure("M-LOCK")
                    self.anchor = check
                    try:
                        yield
                    finally:
                        self.anchor = None
        except user_files.UnsafeEntry:
            raise Failure("M-STATE-ENTRY") from None

    def present(self):
        """Probe without following links or creating state on a first launch."""
        try:
            with user_files.directory(self.path.parent) as folder:
                return user_files.entry(folder, self.path.name) is not None
        except FileNotFoundError:
            return False
        except user_files.UnsafeEntry:
            raise Failure("M-STATE-ENTRY") from None

    def read(self):
        try:
            data, self.expected = user_files.read(self.path, 4096, anchor=self.anchor)
        except FileNotFoundError:
            self.expected = None
            return None
        return parse(data) if len(data) <= 4096 else Outcome("invalid")

    def begin(self, plan, previous, *, rollback=False):
        target = ""
        if plan.action == "install":
            target = next((p.version for p in plan.packages if p.name == MODULES[plan.key].package), "")
            if not target:
                raise Failure("M-CHANGED")
        # A rollback is still an explicit, confirmed removal. This label is
        # only for crash recovery and is never a command sent to the helper.
        action = "rollback" if rollback and plan.action == "remove" else plan.action
        self.write(Record(plan.key, action, "检查", previous, target))

    def write(self, record):
        encoded = json.dumps(asdict(record), ensure_ascii=True).encode()
        if parse(encoded) != record:
            raise Failure("M-CHANGED")
        self.expected = user_files.write(self.path, encoded, expected=self.expected, anchor=self.anchor)
        self.record = record

    def progress(self, stage):
        if self.record and self.record.stage != stage:
            self.write(replace(self.record, stage=stage))

    def finish(self):
        user_files.clear(self.path, self.expected, anchor=self.anchor)
        self.expected = None
        self.record = None

    def decide(self, record, version, verify):
        if isinstance(record, Outcome):
            return record
        if record.action in ("remove", "rollback"):
            status = ("removed" if not version else
                      "unchanged" if version == record.previous else "changed")
            if record.action == "rollback" and status == "unchanged":
                try:
                    verify(record.key)
                except Failure as exc:
                    if exc.code != "M-LOADER":
                        raise
                    status = "broken"
        elif version == record.target:
            try:
                verify(record.key)
                status = ("unconfirmed" if version == record.previous and record.stage != "验证中"
                          else "verified")
            except Failure as exc:
                if exc.code != "M-LOADER":
                    raise
                status = "broken"
        elif not version:
            status = "retry"
        else:
            status = "unchanged" if version == record.previous else "changed"
        return Outcome(status, record.key, record.action, record.stage, version)
