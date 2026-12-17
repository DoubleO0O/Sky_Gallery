"""Interactive consent for local session data. Never invoked during app startup."""
from . import metrics, resume
from .gtk import GLib, confirm


def request(win, action):
    app = win.app
    if app.session_busy:
        win.notify_user("正在处理浏览记录，请稍候")
        return
    if action == "save":
        windows = [w for w in app.get_windows() if getattr(w, "alive", False) and w.tabs]
        count = sum(len(t.files) for w in windows for t in w.tabs)
        if not count:
            win.notify_user("请先打开图片")
            return
        try:
            snapshot = resume.freeze(windows)
        except resume.Error as error:
            win.notify_user(str(error))
            return
        title, yes = "保存本次浏览会话？", "保存到本机"
        text = (f"将保存 {len(windows)} 个窗口、{sum(len(w.tabs) for w in windows)} 个标签的 "
                f"{count} 个图片路径及浏览位置，替换上一次的记录。路径可能包含私人信息。"
                "不会保存图片内容或草稿，也不会在启动时自动打开。")
    elif action == "restore":
        title, yes = "继续上次浏览？", "继续浏览"
        text = ("将打开上次主动保存的所有窗口与标签，屏幕上可能显示私人图片和文件名。"
                "现有窗口和草稿会保留。设备离线或文件已变化时不显示图片。不会执行命令或恢复跟随。")
    elif action == "forget":
        title, yes = "清除已保存的浏览记录？", "清除记录"
        text = "只删除本机保存的会话。图片、当前窗口、图库、标记和草稿保持不变。"
    else:
        raise ValueError("invalid session action")

    def run(record):
        if not win.alive or app.session_busy:
            return
        if action == "save":
            current = [w for w in app.get_windows() if getattr(w, "alive", False) and w.tabs]
            if (set(current) != set(windows) or count != sum(len(t.files) for w in current for t in w.tabs)):
                win.notify_user("窗口或列表已变化，请重新确认")
                return
            try:
                groups = resume.freeze(windows)
                if groups != snapshot:
                    win.notify_user("列表或浏览位置已变化，请重新确认")
                    return
            except resume.Error as error:
                win.notify_user(str(error))
                return
            job = app.io.submit(resume.save, groups, record)
        else:
            job = app.io.submit(resume.restore if action == "restore" else resume.forget, record)
        app.session_busy = True
        win.notify_user("正在核对本机浏览记录…")
        job.add_done_callback(lambda f: GLib.idle_add(finish, f))

    def finish(future):
        app.session_busy = False
        if not win.alive:
            return
        try:
            result = future.result()
        except resume.Error as error:
            win.notify_user(str(error))
            return
        except Exception:
            win.notify_user("无法处理浏览记录，请检查文件权限和空间")
            return
        if action == "save":
            metrics.emit("session_saved", windows=len(windows), items=count)
            win.notify_user("浏览会话已保存。可从更多菜单继续或清除")
        elif action == "forget":
            metrics.emit("session_forgotten", cleared=True)
            win.notify_user("已清除本机保存的浏览记录")
        else:
            present(win, result)

    def ready(future):
        app.session_busy = False
        if not win.alive:
            return
        try:
            record = future.result()
        except resume.Error as error:
            win.notify_user(str(error))
            return
        except Exception:
            win.notify_user(resume.UNSAFE)
            return
        confirm(win, title, text, yes, lambda: run(record), destructive=action == "forget")

    # Bind the question to the record that exists when it is asked. File
    # metadata can be on a slow volume, so even this lookup stays off GTK.
    app.session_busy = True
    job = app.io.submit(resume.prepare, action == "save")
    job.add_done_callback(lambda f: GLib.idle_add(ready, f))


def present(win, restored):
    from .app import Window
    # The active window is first in the snapshot. Reuse an empty caller
    # only. All other occupied windows (including drafts) stay untouched.
    windows = []
    unavailable = tabs_count = 0
    for tabs, active in restored:
        other = win if not windows and not win.tabs and not win.saving else Window(win.app)
        other.tabs = tabs
        other.activate_tab(tabs[active])
        other.present()
        windows.append(other)
        tabs_count += len(tabs)
        unavailable += sum(len(t.blocked) for t in tabs)
    windows[0].present()
    summary = f"已恢复 {len(windows)} 个窗口、{tabs_count} 个标签"
    if unavailable:
        summary += f" · {unavailable} 项离线或已变化"
    windows[0].notify_user(summary)
    metrics.emit("session_restored", windows=len(windows), tabs=tabs_count, unavailable=unavailable)
