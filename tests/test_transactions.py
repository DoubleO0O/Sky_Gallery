from contextlib import contextmanager
import errno
import hashlib
import http.client
import http.server
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from gallery.transactions import (Control, Failure, Package, check_space, classify, invoke, pacman_error,
                                  require_module, retrieve, validate_url)


@contextmanager
def server(body, mode="ok"):
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            requests.append(dict(self.headers))
            if mode == "error":
                self.send_error(503)
                return
            if mode == "stalled":
                threading.Event().wait(.3)
                return
            tag = '"v1"' if mode != "changed" else '"v2"'
            full = body if mode not in ("truncated", "disconnected") else body[:-5]
            start = 0
            if "Range" in self.headers and self.headers.get("If-Range") == tag:
                start = int(self.headers["Range"][6:-1])
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{len(full)-1}/{len(full)}")
            else:
                self.send_response(200)
            self.send_header("ETag", tag)
            announced = len(body) if mode == "disconnected" else len(full)
            self.send_header("Content-Length", str(announced-start))
            self.end_headers()
            try:
                if mode == "segments" and not start:
                    for position in range(0, len(full), 1024):
                        self.wfile.write(full[position:position+1024])
                        self.wfile.flush()
                        threading.Event().wait(.15)
                else:
                    self.wfile.write(full[start:])
            except (BrokenPipeError, ConnectionResetError):
                pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}/sample", requests
        finally:
            httpd.shutdown()
            thread.join()


class Transactions(unittest.TestCase):
    body = bytes(range(256))*2048

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dig = hashlib.sha256(self.body).hexdigest()
        self.ctrl = Control()
        self.events = []

    def get(self, url, report=None, timeout=2):
        package = Package("sky-gallery-raster", "1", "test", url, self.dig, "", len(self.body), 5)
        return retrieve(package, self.root, self.ctrl,
                        report or (lambda *args: self.events.append(args)), timeout=timeout)

    def test_no_arbitrary_id_or_command(self):
        for key, action in [("--help", "install"), ("raster", "-Rsc"), ("raster;ls", "remove")]:
            with self.assertRaisesRegex(Failure, "M-INPUT"):
                require_module(key, action)
        for url in ["file:///etc/passwd", "http://example.com", "https://u:p@host/a", "data:text/html,test"]:
            with self.assertRaisesRegex(Failure, "M-URL"):
                validate_url(url)

    def test_range_resume_and_remote_change(self):
        for mode in ("ok", "changed"):
            with self.subTest(mode=mode), server(self.body, mode) as (url, requests):
                (self.root / (self.dig+".part")).write_bytes(self.body[:512] if mode == "ok" else b"x"*512)
                (self.root / (self.dig+".etag")).write_text('"v1"')
                result = self.get(url)
                self.assertEqual(requests[0]["Range"], "bytes=512-")
                self.assertEqual(result.read_bytes(), self.body)
                self.assertIn(("下载中", 512 if mode == "ok" else 0, 0), self.events)
                result.unlink()

    def test_reported_segment_survives_client_exit_and_resumes(self):
        body = self.body[:6656]
        sha = hashlib.sha256(body).hexdigest()
        # Exit without running any Python cleanup. Use a new interpreter,
        # since the HTTP server is active in a thread in this process.
        script = """
import os, sys
from pathlib import Path
from gallery.transactions import Control, Package, retrieve
def progress(stage, size, _rate):
    if stage == "下载中" and 0 < size < 6656:
        print(size, flush=True)
        os._exit(73)
url, digest, root = sys.argv[1:]
retrieve(Package("sky-gallery-extra", "1", "test", url, digest, "", 6656, 5),
         Path(root), Control(), progress)
"""
        with server(body, "segments") as (url, requests):
            result = subprocess.run([sys.executable, "-B", "-c", script, url, sha, self.root],
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=12)
            self.assertEqual(result.returncode, 73, result.stderr)
            offset = int(result.stdout)
            self.assertEqual((self.root/(sha+".part")).read_bytes(), body[:offset])
            package = Package("sky-gallery-extra", "1", "test", url, sha, "", len(body), 5)
            path = retrieve(package, self.root, self.ctrl, lambda *_: None)
            self.assertEqual(path.read_bytes(), body)
            self.assertEqual(len(requests), 2)
            self.assertEqual(requests[1]["Range"], f"bytes={offset}-")
            self.assertEqual(requests[1]["If-Range"], '"v1"')

    def test_actual_pause_and_continue(self):
        paused = threading.Event()

        def report(stage, n, _rate):
            if stage == "下载中" and n == 0 and requests and not paused.is_set():
                self.ctrl.paused.set()
                paused.set()
            elif stage == "已暂停":
                self.ctrl.paused.clear()

        with server(self.body) as (url, requests):
            self.assertEqual(self.get(url, report).read_bytes(), self.body)
            self.assertTrue(paused.is_set())
            self.assertEqual(len(requests), 2)

    def test_pause_before_connect_can_cancel_without_network_io(self):
        def report(stage, _n, _rate):
            self.events.append(stage)
            if stage == "下载中":
                self.ctrl.paused.set()
            elif stage == "已暂停":
                self.ctrl.stop()

        with server(self.body) as (url, requests):
            with self.assertRaisesRegex(Failure, "M-CANCEL"):
                self.get(url, report)
            self.assertEqual(requests, [])
            self.assertEqual(self.events, ["下载中", "已暂停"])

    def test_pause_during_last_read_resumes_from_the_saved_prefix(self):
        original = http.client.HTTPResponse.read1
        consumed = 0
        prefix = None

        def last_read(response, limit):
            nonlocal consumed, prefix
            block = original(response, limit)
            if block and consumed + len(block) == len(self.body) and prefix is None:
                prefix = consumed
                self.ctrl.paused.set()
            consumed += len(block)
            return block

        def report(stage, n, _rate):
            if stage == "已暂停":
                self.events.append(n)
                self.assertEqual((self.root/(self.dig+".part")).read_bytes(), self.body[:n])
                self.ctrl.paused.clear()

        with server(self.body) as (url, requests), patch.object(http.client.HTTPResponse, "read1", last_read):
            self.assertEqual(self.get(url, report).read_bytes(), self.body)
            self.assertGreater(prefix, 0)
            self.assertEqual(self.events, [prefix])
            self.assertEqual(len(requests), 2)
            self.assertEqual(requests[1]["Range"], f"bytes={prefix}-")
            self.assertEqual(requests[1]["If-Range"], '"v1"')

    def test_pause_on_last_progress_allows_cancel_before_publish(self):
        def report(stage, n, _rate):
            if stage == "下载中" and n == len(self.body):
                self.ctrl.paused.set()
            elif stage == "已暂停":
                self.events.append(n)
                self.ctrl.stop()

        with server(self.body) as (url, requests), self.assertRaisesRegex(Failure, "M-CANCEL"):
            self.get(url, report)
        self.assertEqual(self.events, [len(self.body)])
        self.assertEqual(len(requests), 1)
        self.assertFalse((self.root/self.dig).exists())
        self.assertFalse(self.ctrl.committed)

    def test_resume_after_last_progress_verifies_without_downloading_again(self):
        def report(stage, n, _rate):
            if stage == "下载中" and n == len(self.body):
                self.ctrl.paused.set()
            elif stage == "已暂停":
                self.events.append(n)
                self.ctrl.paused.clear()

        with server(self.body) as (url, requests):
            self.assertEqual(self.get(url, report).read_bytes(), self.body)
        self.assertEqual(self.events, [len(self.body)])
        self.assertEqual(len(requests), 1)

    def test_cancel_no_completed_entry(self):
        with server(self.body) as (url, _):
            with self.assertRaisesRegex(Failure, "M-CANCEL"):
                self.get(url, lambda *_: self.ctrl.stop())
        self.assertFalse((self.root / self.dig).exists())

    def test_error_matrix_and_manual_retry(self):
        for mode, code in [("error", "M-SERVER"), ("truncated", "M-TRUNCATED"),
                           ("disconnected", "M-DISCONNECT"),
                           ("corrupt", "M-HASH"), ("stalled", "M-TIMEOUT")]:
            payload = b"x"*len(self.body) if mode == "corrupt" else self.body
            with self.subTest(mode=mode), server(payload, mode) as (url, _):
                self.events.clear()
                with self.assertRaisesRegex(Failure, code):
                    self.get(url, timeout=.08 if mode == "stalled" else 2)
                self.assertEqual(self.events[:1], [("下载中", 0, 0)])
            self.assertFalse((self.root/self.dig).exists())
            with server(self.body) as (url, _):
                self.assertEqual(self.get(url).read_bytes(), self.body)
                (self.root / self.dig).unlink()

    def test_wrong_digest_is_not_reused(self):
        (self.root/self.dig).write_bytes(b"b"*len(self.body))
        with server(self.body) as (url, requests):
            self.assertEqual(self.get(url).read_bytes(), self.body)
            self.assertEqual(len(requests), 1)

    def test_space_accounting_and_privacy(self):
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 100
            with self.assertRaises(Failure) as ctx:
                check_space(self.root, 150, "M-CACHE")
        self.assertEqual(ctx.exception.details["short"], 50)
        error = pacman_error("unable to lock database at /private/photo.jpg", 1)
        self.assertEqual(error.code, "M-LOCK")
        self.assertNotIn("private", error.public("raster", "校验中"))
        for reason, code in [(OSError(errno.ENETUNREACH, ""), "M-OFFLINE"),
                             (socket.gaierror(), "M-DNS"), (ConnectionResetError(), "M-DISCONNECT"),
                             (OSError(errno.ENOSPC, ""), "M-CACHE"), (RuntimeError(), "M-UNKNOWN")]:
            self.assertEqual(classify(reason).code, code)

    def test_arch_reports_unsatisfied_version_constraints_separately(self):
        for item, code in [("openjpeg2", "M-DEPEND"), ("sky-gallery=1.0-5", "M-CONFLICT"),
                           ("libwebp>=2:2.1-4", "M-CONFLICT"), ("libraw<5", "M-CONFLICT")]:
            message = ("error: failed to prepare transaction (could not satisfy dependencies)\n"
                       f":: unable to satisfy dependency '{item}' required by sky-gallery-extra")
            failure = pacman_error(message, 1)
            self.assertEqual(failure.code, code)
            self.assertEqual(failure.details["dependency"], item)
            self.assertIn(item, failure.public("extra", "检查"))
        failure = pacman_error("unable to satisfy dependency '/private/name' required by test", 1)
        self.assertNotIn("private", failure.public("extra", "检查"))

    def test_pacman_places_the_constraint_on_stdout_and_generic_failure_on_stderr(self):
        detail = ":: unable to satisfy dependency 'sky-gallery=99.99.99-99' required by sky-gallery-extra\n"
        generic = "error: failed to prepare transaction (could not satisfy dependencies)\n"
        result = subprocess.CompletedProcess(["pacman"], 1, detail, generic)
        with patch("subprocess.run", return_value=result), self.assertRaises(Failure) as ctx:
            invoke(["/usr/bin/pacman", "-Sp", "sky-gallery-extra"])
        self.assertEqual(ctx.exception.code, "M-CONFLICT")
        self.assertEqual(ctx.exception.details, {"exit": 1, "dependency": "sky-gallery=99.99.99-99"})
