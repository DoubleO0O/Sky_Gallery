"""Unprivileged module planning and resumable retrieval. Pacman owns installation."""
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
import errno
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .formats import MODULES
from . import download_cache, user_files

MESSAGES = {
    "M-OFFLINE": "网络不可达。检查本机连接后手动重试。",
    "M-DNS": "无法解析仓库地址。请检查网络与域名服务。",
    "M-TIMEOUT": "连接超时。检查网络或稍后重试。",
    "M-SERVER": "仓库返回错误。检查镜像与仓库状态。",
    "M-SPACE": "安装分区空间不足。释放空间后重新检测。",
    "M-CACHE": "下载缓存空间不足。释放空间后重新检测。",
    "M-CACHE-ENTRY": "下载缓存目录或文件不安全。请检查所有者、权限和链接后重试，未清理任何文件。",
    "M-STATE-ENTRY": "个人事务记录或所在目录已变化。请检查所有者、权限和链接，核对系统包状态。",
    "M-AUTH": "授权未完成。保留现状，可重新授权。",
    "M-LOCK": "另一项软件包事务正在进行。请等待，不要删除锁文件。",
    "M-DEPEND": "缺少依赖或未配置对应签名仓库。请先核对软件源。",
    "M-CONFLICT": "版本或依赖冲突。请先按系统要求完成整体升级。",
    "M-TRUNCATED": "下载不完整。请重新获取可信文件。",
    "M-HASH": "摘要校验失败。已拒绝该文件，请检查软件源。",
    "M-SIGN": "软件包签名不可信或缺失。请检查仓库和系统密钥环。",
    "M-CANCEL": "下载已取消，已有功能保持可用。",
    "M-DISCONNECT": "下载连接中断。保留可校验的分段，点击重试。",
    "M-LOADER": "组件验证失败，未自动卸载或回退。请核对已安装版本和依赖，重新验证或修复。",
    "M-RESTART": "检测到上次操作中断。已重新探测安装状态，请手动核实后重试。",
    "M-URL": "仓库地址不受支持。请选用 HTTPS 镜像或由系统包管理器安装。",
    "M-INPUT": "无效的模块或操作。",
    "M-CHANGED": "软件源或系统状态已改变。请重新检查安装计划。",
    "M-UNKNOWN": "操作未完成，原因尚未确认。请核对系统包状态与当前网络。",
}
STATES = ("未安装", "下载中", "已暂停", "校验中", "等待授权", "安装中", "卸载中", "验证中",
          "已安装停用", "启用", "故障", "需重启")
DEPENDENCY = re.compile(r"([a-zA-Z0-9_+][a-zA-Z0-9_+.-]{0,79})([<>=]{1,2}[a-zA-Z0-9+_.:-]{1,80})?")


class Failure(Exception):
    def __init__(self, code, **details):
        super().__init__(code)
        self.code = code if code in MESSAGES else "M-UNKNOWN"
        self.details = {k: v for k, v in details.items()
                        if k in {"required", "free", "short", "http", "exit"} and type(v) is int}
        constraint = details.get("dependency")
        if self.code in ("M-DEPEND", "M-CONFLICT") and isinstance(constraint, str) and DEPENDENCY.fullmatch(constraint):
            self.details["dependency"] = constraint

    def rollback_blocked(self, confirmed):
        self.details["recovery"] = "rollback-blocked" if confirmed else "rollback-unknown"

    @property
    def advice(self):
        message = MESSAGES[self.code]
        if self.details.get("recovery") == "rollback-blocked":
            message += "回退未完成，组件仍已安装且验图失败。请重新检测，选择修复或重试卸载。"
        elif self.details.get("recovery") == "rollback-unknown":
            message += "无法确认回退结果。请重新检测组件和依赖，再决定是否修复或重试。"
        return message

    def public(self, key, stage):
        return json.dumps({"module": key if key in MODULES else "unknown",
                           "stage": stage if stage in STATES else "检查",
                           "code": self.code, "details": self.details,
                           "next": self.advice}, ensure_ascii=False)


def classify(error):
    if isinstance(error, urllib.error.HTTPError):
        return Failure("M-SERVER", http=error.code)
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, (socket.timeout, TimeoutError)):
        return Failure("M-TIMEOUT")
    if isinstance(error, socket.gaierror):
        return Failure("M-DNS")
    if isinstance(error, (ConnectionError, http.client.IncompleteRead)):
        return Failure("M-DISCONNECT")
    if isinstance(error, OSError):
        if error.errno in (errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH):
            return Failure("M-OFFLINE")
        if error.errno in (errno.ENOSPC, errno.EDQUOT):
            return Failure("M-CACHE")
    return Failure("M-UNKNOWN")


def pacman_error(output, status):
    text = output.lower()
    missing = re.search(r"(?:unable to satisfy dependency|cannot resolve) ['\"]([^'\"\n]+)['\"]", text)
    if missing and (constraint := DEPENDENCY.fullmatch(missing[1])):
        return Failure("M-CONFLICT" if constraint[2] else "M-DEPEND", exit=status, dependency=constraint[0])
    for code, indicators in (
        ("M-LOCK", ("unable to lock", "could not lock", "database is locked")),
        ("M-SIGN", ("pgp signature", "signature from", "unknown trust", "unknown public key",
                    "invalid signature", "required key missing")),
        ("M-HASH", ("checksum", "corrupted package")),
        ("M-CONFLICT", ("conflicting", "breaks dependency", "version mismatch", "exists in filesystem")),
        ("M-DEPEND", ("target not found", "could not satisfy", "unable to satisfy", "could not find")),
        ("M-SPACE", ("not enough free disk space", "no space left")),
    ):
        if any(term in text for term in indicators):
            return Failure(code, exit=status)
    return Failure("M-UNKNOWN", exit=status)


def command_error(proc):
    # pacman puts the explanatory "::" lines on stdout even on failure.
    # Never publish raw output, which may also contain URLs or filenames.
    details = [line for line in proc.stdout.splitlines() if line.startswith(":: ")]
    return pacman_error("\n".join([proc.stderr, *details]), proc.returncode)


def invoke(args, timeout=45):
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          errors="replace", timeout=timeout, env={"LC_ALL": "C", "PATH": "/usr/bin"})
    if proc.returncode:
        raise command_error(proc)
    return proc.stdout


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    filename: str
    url: str
    sha256: str
    signature: str
    size: int
    installed_size: int

    @property
    def system_cache(self):
        return "/" not in self.filename and self.url == "file:///var/cache/pacman/pkg/" + self.filename


@dataclass(frozen=True)
class Plan:
    key: str
    action: str
    packages: tuple[Package, ...]
    reusable: frozenset[str] = frozenset()
    previous: str = ""

    def with_cache(self, directory):
        hits = frozenset(p.sha256 for p in self.packages if not p.system_cache and cached_copy(p, directory))
        return replace(self, reusable=hits)

    def network(self, package):
        return not package.system_cache and package.sha256 not in self.reusable

    @property
    def download(self):
        return sum(p.size for p in self.packages if self.network(p))

    @property
    def staging(self):
        return sum(p.size for p in self.packages)

    @property
    def installed(self):
        return sum(p.installed_size for p in self.packages)

    @property
    def fingerprint(self):
        values = [(p.name, p.version, p.sha256) for p in self.packages]
        return hashlib.sha256(json.dumps([self.key, self.action, self.previous, values]).encode()).hexdigest()

    @property
    def request(self):
        # An SG2 sender streams every package. SG3 omits only entries that
        # both processes independently resolved to the system cache.
        cached = bytes(p.system_cache for p in self.packages)
        if any(cached):
            digest = hashlib.sha256(self.fingerprint.encode("ascii")+cached).hexdigest()
            return f"SG3 {digest}\n".encode("ascii")
        return f"SG2 {self.fingerprint}\n".encode("ascii")

    def use_system_cache(self, request):
        if request == f"SG2 {self.fingerprint}\n".encode("ascii"):
            return False
        if request != self.request:
            raise Failure("M-CHANGED")
        return True


def require_module(key, action):
    if key not in MODULES or action not in ("install", "remove"):
        raise Failure("M-INPUT")
    return MODULES[key]


def validate_url(url):
    u = urllib.parse.urlsplit(url)
    if (not u.hostname or u.username or u.password or u.fragment or
            not (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "::1")))):
        raise Failure("M-URL")


def resolve(key, action):
    module = require_module(key, action)
    if Path("/var/lib/pacman/db.lck").exists():
        raise Failure("M-LOCK")
    if action == "remove":
        targets = invoke(["/usr/bin/pacman", "-Rp", "--print-format", "%n|%v", "--", module.package])
        lines = targets.splitlines()
        if len(lines) != 1:
            raise Failure("M-CONFLICT")
        name, _, previous = lines[0].partition("|")
        if name != module.package or not re.fullmatch(r"[a-zA-Z0-9._+:-]{1,100}", previous):
            raise Failure("M-CONFLICT")
        return Plan(key, action, (), previous=previous)
    output = invoke(["/usr/bin/pacman", "-Sp", "--noconfirm", "--print-format",
                     "%n|%v|%r|%f|%l|%h|%g", "--", module.package])
    rows = [line.split("|") for line in output.splitlines() if line.count("|") == 6]
    if not rows or module.package not in {row[0] for row in rows}:
        raise Failure("M-DEPEND")
    existing = dict(s.split(" ", 1) for s in invoke(["/usr/bin/pacman", "-Q"]).splitlines() if " " in s)
    if len({row[0] for row in rows}) != len(rows):
        raise Failure("M-CHANGED")
    wanted = {}
    for name, version, repo, filename, location, digest, signature in rows:
        if name == module.package and version != existing.get("sky-gallery"):
            raise Failure("M-CONFLICT")
        if (not re.fullmatch(r"[a-zA-Z0-9@+._-]+", name) or not re.fullmatch(r"[a-zA-Z0-9_-]+", repo)
                or not re.fullmatch(r"[a-zA-Z0-9@+:._-]+\.pkg\.tar\.(?:zst|xz|gz)", filename)
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise Failure("M-CHANGED")
        if not re.fullmatch(r"[A-Za-z0-9+/]{60,}={0,2}", signature):
            raise Failure("M-SIGN")
        if name != module.package and name in existing and existing[name] != version:
            raise Failure("M-CONFLICT")
        if location != "file:///var/cache/pacman/pkg/" + filename:
            validate_url(location)
        wanted.setdefault(repo, {})[f"{name}-{version}/desc"] = (name, version, filename, location, digest, signature)
    packages = {}
    for repo, names in wanted.items():
        with tarfile.open(f"/var/lib/pacman/sync/{repo}.db", mode="r|*") as db:
            for entry in db:
                if entry.name not in names or not entry.isfile() or entry.size > 2**20:
                    continue
                item = names.pop(entry.name)
                data = db.extractfile(entry).read().decode()
                fields = dict(row.split("\n", 1) for row in data.strip().split("\n\n") if "\n" in row)
                if fields.get("%SHA256SUM%") != item[4] or fields.get("%FILENAME%") != item[2]:
                    raise Failure("M-CHANGED")
                pkg = Package(*item, int(fields["%CSIZE%"]), int(fields["%ISIZE%"]))
                if not 0 < pkg.size <= 2**31 or not 0 < pkg.installed_size <= 2**34:
                    raise Failure("M-CHANGED")
                packages[pkg.name] = pkg
                if not names:
                    break
        if names:
            raise Failure("M-CHANGED")
    plan = Plan(key, action, tuple(packages[row[0]] for row in rows),
                previous=existing.get(module.package, ""))
    # The system helper must never inspect or trust a caller's download directory.
    return plan if os.geteuid() == 0 else plan.with_cache(cache_dir())


def check_space(path, required, code):
    free = shutil.disk_usage(path).free
    if free < required:
        raise Failure(code, required=required, free=free, short=required-free)


def require_space(needs):
    """Account for files that coexist on the same filesystem during staging."""
    volumes = {}
    for path, amount, code in needs:
        if not amount:
            continue
        volume = os.stat(path).st_dev
        volumes[volume] = volumes.get(volume, 0) + amount
        check_space(path, volumes[volume], code)


def cache_dir():
    base = user_files.home("CACHE")/"sky-gallery/downloads"
    try:
        with user_files.directory(base, create=True, private=True):
            return base
    except user_files.UnsafeEntry:
        raise Failure("M-CACHE-ENTRY") from None


class Control:
    def __init__(self):
        self.paused = threading.Event()
        self.cancelled = threading.Event()
        self.committed = False
        self._lock = threading.Lock()

    def check(self):
        if self.cancelled.is_set() and not self.committed:
            raise Failure("M-CANCEL")

    def stop(self):
        with self._lock:
            if not self.committed:
                self.cancelled.set()
                self.paused.clear()

    def set_paused(self, paused):
        # The GTK thread may still be displaying the last network event.
        with self._lock:
            if not self.committed and not self.cancelled.is_set():
                if paused:
                    self.paused.set()
                else:
                    self.paused.clear()

    def wait_if_paused(self, report, amount):
        self.check()
        while self.paused.is_set():
            report("已暂停", amount, 0)
            if self.paused.is_set():
                self.cancelled.wait(.2)
            self.check()
        self.check()

    def authorize(self):
        with self._lock:
            self.check()
            if self.paused.is_set():
                return False
            self.committed = True
            return True


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def cache_file(path, *, create=False, system=False, dir_fd=None):
    """Check the opened inode before truncation or reads, even after a rename."""
    flags = os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    flags |= (os.O_CREAT | os.O_RDWR) if create else os.O_RDONLY
    try:
        fd = os.open(path, flags, 0o600, dir_fd=dir_fd)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EISDIR, errno.ENXIO, errno.ENOTDIR):
            raise Failure("M-CACHE-ENTRY") from None
        raise
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != (0 if system else os.getuid())):
            raise Failure("M-CACHE-ENTRY")
        return os.fdopen(fd, "r+b" if create else "rb")
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def system_input(package):
    """Only the authorized helper reads the path derived from its own pacman plan."""
    if not package.system_cache:
        raise Failure("M-CHANGED")
    try:
        source = cache_file(Path("/var/cache/pacman/pkg")/package.filename, system=True)
    except FileNotFoundError:
        raise Failure("M-CHANGED") from None
    except PermissionError:
        raise Failure("M-CACHE-ENTRY") from None
    with source:
        if os.fstat(source.fileno()).st_size != package.size:
            raise Failure("M-HASH")
        yield source


def cached_copy(package, directory):
    try:
        with user_files.directory(directory, private=True) as fd:
            area = download_cache.Area(directory, fd)
            return download_cache.Transfer(area, package.sha256).cached(package.size)
    except user_files.UnsafeEntry:
        raise Failure("M-CACHE-ENTRY") from None


def retrieve(package, directory, control, report, *, timeout=15, allow_network=True, area=None):
    """Only resume using a strong validator. A changed object starts at zero."""
    control.check()
    validate_url(package.url)
    try:
        if area is None:
            with user_files.directory(directory, private=True) as fd:
                _transfer(package, download_cache.Area(directory, fd), control, report, timeout, allow_network)
            return directory/package.sha256
        area.check()
        _transfer(package, area, control, report, timeout, allow_network)
        return area.path/package.sha256
    except user_files.UnsafeEntry:
        raise Failure("M-CACHE-ENTRY") from None


def _transfer(package, area, control, progress, timeout, allow_network):
    files = download_cache.Transfer(area, package.sha256)

    def report(*args):
        progress(*args)
        control.check()
        files.check()

    if files.cached(package.size):
        report("校验中", package.size, 0)
        return
    if not allow_network:
        raise Failure("M-CHANGED")
    opener = urllib.request.build_opener(SafeRedirect())
    while True:
        control.wait_if_paused(report, files.received)
        offset, tag = files.resume(package.size)
        headers = {"Accept-Encoding": "identity", "User-Agent": "SkyGallery/1"}
        if offset:
            headers.update({"Range": f"bytes={offset}-", "If-Range": tag})
        request = urllib.request.Request(package.url, headers=headers)
        # Connection failures and timeouts are download failures too. Persist
        # the phase before waiting for a response, including for a resume.
        report("下载中", offset, 0)
        control.check()
        if control.paused.is_set():
            continue
        try:
            with opener.open(request, timeout=timeout) as response:
                new_tag = response.headers.get("ETag", "")
                if response.status == 206:
                    expected = f"bytes {offset}-{package.size-1}/{package.size}"
                    if not offset or new_tag != tag or response.headers.get("Content-Range") != expected:
                        files.forget_tag()
                        if not offset:
                            raise Failure("M-CHANGED")
                        continue
                elif response.status == 200:
                    offset = 0
                else:
                    raise Failure("M-SERVER", http=response.status)
                check_space(area.path, package.size-offset, "M-CACHE")
                received = offset
                start = last = time.monotonic()
                interrupted = False
                with files.writer(offset, new_tag) as dest:
                    report("下载中", received, 0)
                    while True:
                        control.check()
                        if control.paused.is_set():
                            interrupted = True
                            break
                        block = response.read1(131072)
                        # The last read can finish after the user pressed pause.
                        # Keep the previous prefix for the next validated Range.
                        control.check()
                        if control.paused.is_set():
                            interrupted = True
                            break
                        if not block:
                            break
                        received += len(block)
                        if received > package.size:
                            raise Failure("M-HASH")
                        files.append(dest, block)
                        now = time.monotonic()
                        if now - last >= .1 or received == package.size:
                            # The prefix is already visible via unbuffered I/O.
                            report("下载中", received, (received-offset)/max(.001, now-start))
                            last = now
                if interrupted and received < package.size:
                    continue
                if received != package.size:
                    if response.length:
                        raise Failure("M-DISCONNECT")
                    raise Failure("M-TRUNCATED")
                break
        except urllib.error.HTTPError as err:
            err.close()
            if err.code == 416 and offset:
                files.forget_tag()
                continue
            raise classify(err) from None
        except user_files.UnsafeEntry:
            raise
        except (OSError, http.client.HTTPException) as err:
            raise classify(err) from None
    # A complete pending file needs no second network request on resume.
    control.wait_if_paused(report, received)
    report("校验中", received, 0)
    if not files.publish(package.size, control):
        raise Failure("M-HASH")


def transact(plan, control, report, helper=None):
    """Pass bytes after a fresh privileged resolution, never a caller-supplied path."""
    if helper is None:
        helper = ["/usr/bin/pkexec", "/usr/lib/sky-gallery/package-helper"]
    require_module(plan.key, plan.action)
    directory = cache_dir()
    try:
        with user_files.directory(directory, private=True) as folder:
            _transaction(plan, control, report, helper, directory, folder)
    except user_files.UnsafeEntry:
        raise Failure("M-CACHE-ENTRY") from None


class PackageInput:
    """Keep verified bytes open across the authorization prompt."""
    def __init__(self, package, path, handles):
        self.path = path
        self.stream = handles.enter_context(cache_file(path))
        self.info = os.fstat(self.stream.fileno())
        if (self.info.st_size != package.size
                or hashlib.file_digest(self.stream, "sha256").hexdigest() != package.sha256):
            raise Failure("M-HASH")
        self.stream.seek(0)
        self.check()

    def check(self):
        try:
            current = os.stat(self.path, follow_symlinks=False)
        except OSError:
            raise Failure("M-CACHE-ENTRY") from None
        if (not os.path.samestat(self.info, current) or self.info.st_size != current.st_size
                or self.info.st_ctime_ns != current.st_ctime_ns or current.st_nlink != 1):
            raise Failure("M-CACHE-ENTRY")

    def send(self, target):
        self.check()
        remaining = self.info.st_size
        while remaining:
            data = self.stream.read(min(remaining, 2**17))
            if not data:
                raise Failure("M-HASH")
            target.write(data)
            remaining -= len(data)


def _transaction(plan, control, report, helper, directory, folder):
    try:
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Failure("M-LOCK") from None
    with cache_file(".lock", create=True, dir_fd=folder) as lock, ExitStack() as handles:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Failure("M-LOCK") from None
        area = download_cache.Area(directory, folder, lock)
        control.check()
        require_space(((area.path, plan.download, "M-CACHE"),
                       ("/var/cache", plan.staging, "M-SPACE"), ("/usr", plan.installed, "M-SPACE")))
        pass_files = []
        done = 0
        for package in plan.packages:
            if package.system_cache:
                continue
            network = plan.network(package)
            path = retrieve(package, directory, control,
                            lambda stage, n, rate: report(stage, done+(n if network else 0), rate),
                            allow_network=network, area=area)
            pass_files.append(PackageInput(package, path, handles))
            if network:
                done += package.size
        area.check()
        # Resolve the race between the last queued GUI click and the
        # non-interruptible authorization boundary under the same lock.
        while not control.authorize():
            control.wait_if_paused(report, done)
            area.check()
        report("等待授权", done, 0)
        area.check()
        for source in pass_files:
            source.check()
        try:
            process = subprocess.Popen([*helper, plan.action, plan.key], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (PermissionError, FileNotFoundError):
            raise Failure("M-AUTH") from None
        with process as proc:
            exchange(proc, plan, pass_files, lambda stage: report(stage, done, 0), area)
        report("验证中", done, 0)


def exchange(proc, plan, files, report, area):
    """Only the helper can acknowledge authorization, verification and commit."""
    def read():
        return proc.stdout.readline(128).decode("ascii", "replace").strip()

    def finish(reply):
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
        status = proc.wait()
        if status in (126, 127):
            raise Failure("M-AUTH")
        if reply in MESSAGES:
            raise Failure(reply, exit=status)
        if status:
            raise Failure("M-UNKNOWN", exit=status)
        raise Failure("M-CHANGED")

    try:
        # An older helper rejects the versioned request before touching pacman.
        proc.stdin.write(plan.request)
        proc.stdin.flush()
        if plan.action == "install":
            verified = read()
            if verified != "SG-VERIFY":
                finish(verified)
            report("校验中")
            area.check()
            for source in files:
                source.send(proc.stdin)
        proc.stdin.close()
    except BrokenPipeError:
        finish(read())
    receipt = read()
    if receipt != "SG-COMMIT":
        finish(receipt)
    report("安装中" if plan.action == "install" else "卸载中")
    answer = read()
    if answer != "OK" or proc.wait():
        finish(answer)
