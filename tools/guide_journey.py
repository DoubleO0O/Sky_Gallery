"""Verify the installed first-run instructions with a private Wayland keyboard and display."""
from contextlib import suppress
import os
import subprocess as sp
import time

from arch_guide import COLORS, PROMPT, SAMPLES
from arch_rebuild import sha
from bench_support import private_seat
from open_journey import surfaces
from peer_support import Atspi, application, nodes, require, run, screenshot_pixel, wait
from seat_input import Seat

VERIFIED = "组件和实际样本检查通过。"
TITLES = "常规图像 高级图像 相机原片 设计与矢量 高动态范围 其他位图 多页文档 压缩包直览 专业信息 轻编辑 本地图库 视频缩略图".split()


def control(app, label, *, button=False):
    for node in nodes(app):
        if node.get_name() == label and node.get_state_set().contains(Atspi.StateType.VISIBLE):
            if not button or node.get_role() == Atspi.Role.PUSH_BUTTON:
                return node
    return None


def activate(app, label, *, button=False):
    item = wait(lambda: control(app, label, button=button), label)
    action = item.get_action_iface()
    if not action or not action.get_n_actions() or not action.do_action(0):
        require(item.get_component_iface().grab_focus(), "unavailable control "+label)
        run("wtype", "-k", "space")
    time.sleep(.3)


def verify_controls(app):
    activate(app, "重新检测", button=True)

    def finished():
        return next((n.get_name() for n in nodes(app) if n.get_role() == Atspi.Role.LABEL
                     and n.get_state_set().contains(Atspi.StateType.VISIBLE)
                     and n.get_name().startswith("重新检测完成。")), None)

    summary = wait(finished, "component inventory did not finish", 55)
    activate(app, "功能与安装")
    names = [n.get_name() for n in nodes(app) if n.get_role() == Atspi.Role.PUSH_BUTTON
             and n.get_state_set().contains(Atspi.StateType.VISIBLE)
             and n.get_name().startswith(("验证", "安装", "修复"))]
    require(len(names) == len(set(names)) == len(TITLES)
            and {n[2:] for n in names} == set(TITLES), "ambiguous component actions")
    activate(app, "验证常规图像", button=True)
    wait(lambda: control(app, VERIFIED), "real sample verification", 30)
    return dict(summary=summary, actions=names)


def view(out, phase, directory, launch):
    require(private_seat()/"journey" == out and not surfaces(), "private window already occupied")
    Atspi.set_timeout(650, 1800)
    Atspi.init()
    env = dict(os.environ, GTK_A11Y="atspi", LANG="C.UTF-8", LC_ALL="C.UTF-8", LANGUAGE="zh_CN")
    screens = []
    photos = []
    controls = None

    def capture(name):
        time.sleep(.25)
        file = out/(phase+"-"+name+".png")
        run("grim", "-l", "1", str(file))
        screens.append(dict(name=file.name, sha256=sha(file)))

    with Seat() as seat, (out/(phase+"-app.log")).open("xb") as log:
        with sp.Popen(launch, cwd=directory, env=env, stdout=log, stderr=sp.STDOUT) as proc:
            try:
                def focused(index):
                    require(proc.poll() is None, "closed during first launch")
                    return next((s for s in surfaces() if s.get("pid") == proc.pid and s.get("focused") and
                                 s.get("name") == SAMPLES[index]+" — Sky Gallery"), None)

                wait(lambda: focused(0), "first title", 24)
                app = wait(lambda: application(proc.pid), "public accessible window", 12)
                message = ""
                if phase == "missing":
                    wait(lambda: control(app, PROMPT) and control(app, "选择格式与组件", button=True),
                         "missing regular format and manual entry")
                    message = PROMPT
                    capture("missing")
                else:
                    for index, key, name in ((0, "", "first"), (1, "Right", "second"), (0, "Left", "back")):
                        if key:
                            seat.key(key, pause=.35)
                        wait(lambda: focused(index) and tuple(screenshot_pixel(960, 540)) == COLORS[index],
                             "wrong landscape "+name, 16)
                        capture(name)
                        photos.append(dict(title=SAMPLES[index]+" — Sky Gallery", key=key,
                                           rgb=list(screenshot_pixel(960, 540)), input=sha(directory/"samples"/SAMPLES[index])))
                    if phase == "repair":
                        run("wtype", "-M", "ctrl", "-k", "comma", "-m", "ctrl")
                        controls = verify_controls(app)
                        capture("verified")
                        message = VERIFIED
                        dialog = wait(lambda: next((s for s in surfaces() if s.get("pid") == proc.pid
                                      and s.get("focused") and s.get("name") == "格式与组件"), None), "active settings")
                        run("swaymsg", f"[con_id={int(dialog['id'])}]", "kill")
                        wait(lambda: focused(0), "return to photograph")
                seat.key("ctrl", "w")
                require(proc.wait(timeout=12) == 0 and not surfaces(), "viewer did not exit normally")
            except BaseException:
                with suppress(Exception):
                    capture("interrupted")
                if proc.poll() is None:
                    proc.terminate()
                raise
    return dict(pid=proc.pid, status=proc.returncode, samples=photos, captures=screens, message=message,
                controls=controls, command=launch, log=sha(out/(phase+"-app.log")))
