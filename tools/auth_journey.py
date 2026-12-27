"""Exercise real Polkit rejection and optional approval on a disposable local login."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from gtk_journey import Journey, check, digest
from clipboard_check import copy_diagnostic

AGENT = "/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1"
MODULE = "extra"


def focused():
    def walk(node):
        if node.get("focused"):
            return node
        for part in node.get("nodes", []) + node.get("floating_nodes", []):
            if match := walk(part):
                return match
    return walk(json.loads(subprocess.check_output(["swaymsg", "-r", "-t", "get_tree"], timeout=4))) or {}


def installed():
    result = subprocess.run(["pacman", "-Q", "sky-gallery-"+MODULE], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


class Authorization(Journey):
    def __init__(self, directory, approval_fd):
        super().__init__(directory, True)
        check(self.wayland, "use the test Arch seat")
        self.approval_fd = approval_fd
        self.agent = None

    def challenge(self, approve):
        def agent_focused():
            check(self.agent.poll() is None, "agent exited")
            return focused().get("pid") == self.agent.pid
        yield from self.wait(agent_focused, "authentication dialog", 20)
        yield from self.delay(.45)
        check(agent_focused(), "unexpected focus")
        self.record("authorization-visible", approve=approve, stage=self.dialog.stage)
        check(self.dialog.stage == "等待授权", "premature package commit")
        if not approve:
            yield from self.capture("01-refuse")
            node = focused()
            check(node.get("pid") == self.agent.pid and node["app_id"] == Path(AGENT).name, "agent identity")
            # GTK 3's authentication sheet does not bind Esc on every desktop.
            # Click Cancel in the pinned English test theme, then close the
            # same sheet through the compositor if no pointer is advertised.
            rect = node["rect"]
            check(rect["width"] >= 500 and rect["height"] > 145, "dialog geometry")
            x, y = rect["x"]+rect["width"]-221, rect["y"]+rect["height"]-31
            subprocess.run(["swaymsg", "-q", f"seat seat0 cursor set {x} {y};"
                            "seat seat0 cursor press button1;seat seat0 cursor release button1"],
                           check=True, timeout=4)
            yield from self.delay(.65)
            if focused().get("pid") == self.agent.pid:
                subprocess.run(["swaymsg", "-q", f'[con_id={node["id"]}] kill'], check=True, timeout=4)
        else:
            # The lab runner owns the disposable login. Do not read a system
            # credential, prompt in chat, expose text in argv or save keystrokes.
            check(self.approval_fd is not None, "approval requires a disposable test login")
            entry = os.read(self.approval_fd, 36)
            check(len(entry) == 36 and entry.isalnum() and agent_focused(), "invalid test input")
            child = subprocess.Popen(["wtype", "-s", "160", "-", "-s", "100", "-k", "Return"],
                                     stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            child.stdin.write(entry)
            child.stdin.close()
            del entry
            yield from self.wait(lambda: child.poll() is not None, "input complete", 6)
            check(child.returncode == 0, "authentication input")
        yield from self.wait(lambda: not self.dialog.busy, "package transaction settled", 90)
        yield from self.wait(self.dialog.is_active, "return to management")
        yield from self.delay(.3)

    def review(self, action):
        from gallery.formats import MODULES
        title = MODULES[MODULE].title
        yield from self.wait(lambda: self.top(title) or not self.dialog.busy, "transaction review")
        check(self.top(title), "missing review: "+self.dialog.message.get_text())
        review = self.top(title)
        yield from self.wait(review.is_active, "confirm dialog active")
        if action.startswith("remove"):
            area = review.get_child()
            scroll = area.get_first_child().get_next_sibling()
            detail = scroll.get_child()
            if isinstance(detail, self.Gtk.Viewport):
                detail = detail.get_child()
            text = detail.get_text()
            check(all(word in text for word in ("影响本机所有用户", "不会删除图片", "个人配置", "共享依赖",
                                               "python-pillow", "openjpeg2", "sky-gallery-extra")),
                  "removal consequences")
            self.record("removal-scope", action=action, other_users=True, retained=["python-pillow", "openjpeg2"])
        yield from self.capture("review-"+action)
        proceed = review.get_child().get_last_child().get_last_child()
        check(proceed.get_label() == ("确认卸载" if action.startswith("remove") else "下载并安装"),
              "wrong confirmation")
        proceed.emit("clicked")

    def exercise(self):
        from gallery.app import Window
        from gallery.formats import FORMATS
        from gallery.modules import Registry
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "desktop window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending, "first picture")
        if not win.canvas.frame:
            yield from self.capture("unexpected-open-error")
            raise AssertionError(win.explanation.get_text())
        original = digest(self.paths[0])
        initial = installed()
        check(initial, "extra must be installed at the beginning")
        self.record("setup", source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                    installed=True, version=initial.split()[1])
        win.manage_modules()
        self.dialog = dialog = win.modules_window
        yield from self.wait(dialog.is_active, "management")
        dialog.stack.set_visible_child_name("management")
        yield from self.delay(.25)
        dialog.controls[MODULE][2].emit("clicked")
        yield from self.review("remove-denied")
        yield from self.challenge(False)
        check(installed() == initial, "package changed on denial")
        check(dialog.last_error and json.loads(dialog.last_error)["code"] == "M-AUTH", "missing denial code")
        check(json.loads(dialog.last_error)["stage"] == "等待授权", "wrong denial stage")
        check(dialog.retry.get_visible() and dialog.copy.get_visible(), "recovery actions")
        yield from self.capture("02-declined")
        copied = yield from copy_diagnostic(self, dialog, json.loads(dialog.last_error))
        self.record("refused", error=copied, copied=True, package_unchanged=True)
        Registry({}).verify("raster")
        if self.approval_fd is not None:
            dialog.retry.emit("clicked")
            check(not dialog.last_error and not dialog.copy.get_visible(), "retained stale diagnostic")
            yield from self.review("remove-retry")
            yield from self.challenge(True)
            check(not installed() and not dialog.registry.available(MODULE), "remove: "+dialog.message.get_text())
            check("python-pillow" in subprocess.check_output(["pacman", "-Q", "python-pillow"], text=True),
                  "shared dependency lost")
            Registry({}).verify("raster")
            check(MODULE in {FORMATS[k].module for k in dialog.registry.formats}, "preferences lost")
            self.record("removed", preserved="raster", preferences=True)
            yield from self.capture("03-removed")
            dialog.controls[MODULE][1].emit("clicked")
            yield from self.review("install")
            yield from self.challenge(True)
            check(installed() == initial and dialog.registry.available(MODULE),
                  "install: "+dialog.message.get_text())
            check(dialog.registry.verified.get(MODULE) == dialog.registry.inventory.installed[MODULE],
                  "reported before probe")
            for key in (MODULE, "raster"):
                Registry({}).verify(key)
            self.record("reinstalled", verified=True, sibling=True)
            yield from self.capture("04-verified")
        dialog.close()
        yield from self.wait(win.is_active, "viewer focus")
        win.navigate(1)
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "next image")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]), "incorrect sibling image")
        check(digest(self.paths[0]) == original, "asset changed")
        win.close()
        self.finished = True

    def authenticated_run(self):
        session = subprocess.check_output(["loginctl", "show-session", "self", "-p", "Active", "-p", "Seat",
                                           "-p", "Remote", "-p", "Name"], text=True).splitlines()
        check({"Active=yes", "Seat=seat0", "Name=gallery", "Remote=no"}.issubset(session), "active local test login")
        if self.approval_fd is not None:
            os.set_inheritable(self.approval_fd, False)
        with subprocess.Popen([AGENT], stdin=subprocess.DEVNULL) as self.agent:
            try:
                time.sleep(.6)
                check(self.agent.poll() is None, "agent failed to register")
                self.run()
            finally:
                if self.agent.poll() is None:
                    self.agent.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--approval-fd", type=int)
    args = parser.parse_args()
    Authorization(args.evidence, args.approval_fd).authenticated_run()
