"""Native settings page and explicit confirmation for each system transaction."""
from concurrent.futures import CancelledError
from .gtk import Gdk, GLib, Gtk, box, button, label
from .formats import FORMATS, LEVELS, MODULES, choices, plan_modules, preset
from .transactions import Control, Failure, MESSAGES, classify, resolve, transact


def size(n):
    if n < 1024:
        return f"{n} B"
    return f"{n / 2**20:.2f} MiB" if n >= 2**20 else f"{n/1024:.1f} KiB"


def note(text):
    return Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=64)


def confirm(parent, title, text, yes, callback, *, destructive=False, cancel=None):
    dialog = Gtk.Window(title=title, modal=True, transient_for=parent, default_width=420)
    area = box(True, 12, 20)
    dialog.set_child(area)
    heading = note(title)
    heading.add_css_class("title-3")
    area.append(heading)
    details = note(text)
    scroll = Gtk.ScrolledWindow(child=details, propagate_natural_height=True, max_content_height=350)
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    area.append(scroll)
    row = box()
    row.set_halign(Gtk.Align.END)
    area.append(row)
    stop = Gtk.Button(label="返回")
    stop.connect("clicked", lambda _: dialog.close())
    row.append(stop)
    accept = Gtk.Button(label=yes)
    accept.add_css_class("destructive-action" if destructive else "suggested-action")

    def proceed(*_):
        dialog.destroy()
        callback()

    accept.connect("clicked", proceed)
    if cancel:
        dialog.connect("close-request", lambda *_: (cancel(), False)[1])
    row.append(accept)
    dialog.present()
    stop.grab_focus()
    return dialog


class Modules(Gtk.Window):
    def __init__(self, parent):
        super().__init__(title="格式与组件", transient_for=parent, modal=True,
                         default_width=660, default_height=660)
        self.host = parent
        self.registry = parent.app.registry
        self.registry.probe()
        self.io = parent.app.io
        self.selection = self.registry.formats.copy()
        self.features = self.registry.features.copy()
        self.pending = []
        self.applying = False
        self.control = None
        self.current = None
        self.stage = "检查"
        self.busy = False
        self.updating = False
        self.disposed = False
        self.last_error = None
        self.checkboxes = {}
        self.rows = {}
        self.statuses = {}
        self.controls = {}
        self.job = None
        self.connect("close-request", self.closing)

        root = box(True, 10, 16)
        self.set_child(root)
        title = note("最小核心提供窗口、浏览和安全隔离。图片格式和其他功能可分别安装、启用。")
        root.append(title)
        self.stack = Gtk.Stack(vexpand=True)
        switcher = Gtk.StackSwitcher(stack=self.stack, halign=Gtk.Align.CENTER)
        root.append(switcher)
        root.append(self.stack)
        formats = box(True, 8)
        self.stack.add_titled(formats, "formats", "图片格式")
        row = box()
        formats.append(row)
        self.dropdown = Gtk.DropDown.new_from_strings(["逐项选择", *LEVELS, "自定义"])
        self.dropdown.connect("notify::selected", self.level_changed)
        row.append(self.dropdown)
        self.search = Gtk.SearchEntry(hexpand=True, placeholder_text="搜索名称或后缀")
        self.search.connect("search-changed", self.filter)
        row.append(self.search)
        self.summary = note("")
        formats.append(self.summary)
        entries = box(True, 3)
        formats.append(Gtk.ScrolledWindow(vexpand=True, child=entries,
                                          hscrollbar_policy=Gtk.PolicyType.NEVER))
        for key, fmt in FORMATS.items():
            row = box(False, 8, 3)
            check = Gtk.CheckButton(label=fmt.name, hexpand=True)
            check.connect("toggled", self.toggled, key)
            self.checkboxes[key] = check
            row.append(check)
            row.append(label(" ".join("." + ext for ext in fmt.extensions)))
            secondary = label(LEVELS[fmt.level-1], width_chars=6)
            secondary.add_css_class("dim-label")
            row.append(secondary)
            entries.append(row)
            self.rows[key] = row

        management = box(True, 5)
        self.stack.add_titled(Gtk.ScrolledWindow(child=management, hscrollbar_policy=Gtk.PolicyType.NEVER),
                              "management", "功能与安装")
        for key, module in MODULES.items():
            row = box(False, 8, 4)
            details = box(True, 3)
            details.set_hexpand(True)
            caption = label(module.title, xalign=0)
            caption.add_css_class("heading")
            details.append(caption)
            status = label("", xalign=0)
            status.add_css_class("dim-label")
            self.statuses[key] = status
            details.append(status)
            row.append(details)
            if not module.formats:
                switch = Gtk.Switch(valign=Gtk.Align.CENTER)
                switch.set_tooltip_text("启用" + module.title)
                switch.update_property([Gtk.AccessibleProperty.LABEL], ["启用" + module.title])
                switch.connect("notify::active", lambda s, _p, k=key: self.feature(s, k))
            else:
                switch = Gtk.Switch(valign=Gtk.Align.CENTER)
                switch.set_tooltip_text("启用所选" + module.title)
                switch.update_property([Gtk.AccessibleProperty.LABEL], ["启用所选" + module.title])
                switch.connect("notify::active", lambda s, _p, k=key: self.toggle_group(s, k))
            row.append(switch)
            verify = Gtk.Button(label="验证")
            verify.connect("clicked", lambda _, k=key: self.recheck(k))
            row.append(verify)
            remove = button("user-trash-symbolic", "卸载" + module.title,
                            lambda k=key: self.begin(k, "remove"))
            row.append(remove)
            self.controls[key] = switch, verify, remove
            management.append(row)
            management.append(Gtk.Separator())
        self.message = note("")
        self.message.add_css_class("dim-label")
        root.append(self.message)
        self.progress = Gtk.ProgressBar(visible=False)
        root.append(self.progress)
        actions = box()
        root.append(actions)
        self.copy = button("edit-copy-symbolic", "复制脱敏日志", self.copy_error)
        self.copy.set_visible(False)
        actions.append(self.copy)
        self.retry = Gtk.Button(label="重试", visible=False)
        self.retry.connect("clicked", lambda _: self.begin(*self.current))
        actions.append(self.retry)
        self.pause = Gtk.Button(label="暂停", visible=False)
        self.pause.connect("clicked", self.pause_or_resume)
        actions.append(self.pause)
        self.cancel = Gtk.Button(label="取消下载", visible=False)
        self.cancel.connect("clicked", lambda _: self.control.stop())
        actions.append(self.cancel)
        actions.append(box())
        actions.get_last_child().set_hexpand(True)
        self.refresh = Gtk.Button(label="重新检测")
        self.refresh.connect("clicked", lambda _: self.redetect())
        actions.append(self.refresh)
        self.save = Gtk.Button(label="应用选择")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", lambda _: self.apply())
        actions.append(self.save)
        self.sync()
        if self.registry.recovery:
            self.message.set_text(MESSAGES["M-RESTART"])
        elif not self.selection:
            self.message.set_text("还没有选择图片格式。可选常规开始，也可保留空选择。")
        else:
            self.message.set_text("降低格式等级只改变个人选择。系统包只能用单独的卸载按钮移除。")

    def closing(self, *_):
        if self.busy:
            self.message.set_text("请先取消下载，或等待包管理器完成安全提交。")
            return True
        self.disposed = True
        return False

    def filter(self, entry):
        for key, fmt in FORMATS.items():
            self.rows[key].set_visible(fmt.matches(entry.get_text()))

    def level_changed(self, selector, _param):
        if not self.updating and selector.get_selected() <= 5:
            self.selection = choices(selector.get_selected())
            self.sync()

    def toggled(self, check, key):
        if not self.updating:
            (self.selection.add if check.get_active() else self.selection.discard)(key)
            self.sync()

    def feature(self, switch, key):
        if self.updating:
            return
        (self.features.add if switch.get_active() else self.features.discard)(key)
        self.sync()
        if switch.get_active() and not self.registry.available(key):
            self.begin(key, "install")

    def toggle_group(self, switch, key):
        if self.updating:
            return
        kinds = {fmt.key for fmt in MODULES[key].formats}
        if switch.get_active():
            saved = self.host.settings.get("previous_formats", {}).get(key, [])
            self.selection.update((set(saved) & kinds) or kinds)
        else:
            self.host.settings.setdefault("previous_formats", {})[key] = sorted(kinds & self.selection)
            self.selection.difference_update(kinds)
        self.sync()
        if switch.get_active() and not self.registry.available(key):
            self.begin(key, "install")

    def sync(self):
        self.updating = True
        level = preset(self.selection)
        self.dropdown.set_selected(6 if level is None else level)
        for key, check in self.checkboxes.items():
            check.set_active(key in self.selection)
        modules, dependencies = plan_modules(self.selection, self.features)
        missing = [key for key in modules if not self.registry.available(key)]
        self.summary.set_text(f"已选 {len(self.selection)} 种格式 · {len(modules)} 个组件 · "
                              f"{len(dependencies)} 项直接依赖（已去重） · {len(missing)} 个待安装或修复")
        for key, module in MODULES.items():
            version = self.registry.inventory.installed.get(key, "")
            state = self.registry.state(key)
            switch, verify, remove = self.controls[key]
            switch.set_active(key in modules)
            remove.set_sensitive(bool(version))
            verify.set_label("验证" if version else "安装")
            self.statuses[key].set_text(f"{state} {version}    {module.note}")
        self.updating = False

    def redetect(self):
        self.registry.probe()
        self.sync()
        self.message.set_text("已重新查询系统组件。外部卸载不会清除个人选择。")
        self.host.modules_changed()

    def apply(self):
        if not self.selection:
            confirm(self, "不启用任何图片格式？", "当前配置无法显示图片。可返回重新选择，或稍后从更多菜单启用。",
                    "保留空选择", self.apply_checked)
        else:
            self.apply_checked()

    def apply_checked(self):
        if any(tab.edits for window in self.host.app.get_windows() for tab in getattr(window, "tabs", [])):
            self.message.set_text("有未保存的草稿，请先另存或放弃编辑，再更改组件。")
            return
        self.applying = True
        self.registry.probe()
        self.pending = [k for k in plan_modules(self.selection, self.features)[0]
                        if not self.registry.available(k)]
        self.next_or_save()

    def next_or_save(self):
        if self.pending:
            self.begin(self.pending.pop(0), "install")
            return
        chosen = plan_modules(self.selection, self.features)[0]
        for key in chosen:
            if self.registry.verified.get(key) != self.registry.inventory.installed.get(key):
                self.verify(key, self.next_or_save)
                return
        new = dict(self.host.settings, formats=sorted(self.selection), features=sorted(self.features))
        try:
            self.host.app.preference_writer.snapshot(new)()
        except OSError:
            self.message.set_text("无法保存个人设置。请检查目录权限与剩余空间。")
            return
        self.host.settings.update(new)
        self.registry.finish()
        self.host.modules_changed()
        self.close()

    def begin(self, key, action):
        if self.busy or self.registry.running:
            return
        self.current = (key, action)
        self.control = Control()
        self.stage = "检查"
        self.message.set_text("正在核对系统包、依赖与空间…")
        self.set_busy(True)
        self.run(lambda: resolve(key, action), self.review)

    def review(self, plan):
        module = MODULES[plan.key]
        if plan.action == "remove":
            detail = ("将停止使用" + module.title + "。此操作影响本机所有用户。不会删除图片、个人配置或自动移除共享依赖。\n"
                      "保留的直接依赖包括 " + "、".join(module.packages))
            action = "确认卸载"
        else:
            detail = (f"需要管理员授权。增量下载 {size(plan.download)}，安装文件共 {size(plan.installed)}。\n"
                      "系统签名校验通过后方可安装。\n\n"
                      + "\n".join(f"{p.name}  {p.version}  ·  {size(p.size)}" for p in plan.packages))
            action = "下载并安装"
        confirm(self, module.title, detail, action, lambda: self.execute(plan),
                destructive=plan.action == "remove", cancel=self.abandon)

    def abandon(self):
        self.pending.clear()
        self.applying = False
        self.set_busy(False)
        self.message.set_text("已返回，系统包没有变化。")

    def execute(self, plan):
        self.registry.record(*self.current)
        self.progress.set_visible(True)
        self.progress.set_fraction(0)
        self.stage = "下载中"
        self.total = plan.download
        self.set_controls()

        def report(stage, amount, rate):
            GLib.idle_add(self.progress_changed, stage, amount, rate)

        self.run(lambda: transact(plan, self.control, report), lambda _: self.installed(plan))

    def set_busy(self, active):
        self.busy = active
        self.registry.running = self.current if active else None
        self.save.set_sensitive(not active)
        self.stack.set_sensitive(not active)
        self.refresh.set_sensitive(not active)
        self.retry.set_visible(False)
        self.copy.set_visible(False)
        self.progress.set_visible(False)
        self.set_controls()

    def set_controls(self):
        can_pause = self.busy and self.control and not self.control.committed and self.stage in ("下载中", "已暂停")
        self.pause.set_visible(bool(can_pause))
        self.cancel.set_visible(bool(can_pause))
        self.pause.set_label("继续" if self.stage == "已暂停" else "暂停")

    def pause_or_resume(self, _):
        if self.control.paused.is_set():
            self.control.paused.clear()
        else:
            self.control.paused.set()

    def progress_changed(self, stage, amount, rate):
        if self.disposed or not self.busy:
            return
        self.stage = stage
        self.set_controls()
        self.progress.set_fraction(min(1, amount/max(1, self.total)))
        details = f"  {size(amount)} / {size(self.total)}"
        if rate > 0:
            details += f" · {size(rate)}/秒 · 剩余 {size(max(0, self.total-amount))}"
        if self.control.committed:
            details = "  已进入系统事务，请等待安全停止点。"
        self.message.set_text(MODULES[self.current[0]].title + " · " + stage + details)

    def installed(self, plan):
        self.registry.probe()
        if plan.action == "remove":
            if self.registry.inventory.available(plan.key):
                self.fail(Failure("M-CHANGED"))
                return
            self.registry.finish()
            self.set_busy(False)
            self.sync()
            self.host.modules_changed()
            self.message.set_text("系统包已移除，个人偏好和共享依赖仍保留。")
        else:
            self.verify(plan.key, self.verified_install)

    def verified_install(self):
        self.registry.finish()
        self.sync()
        self.message.set_text("已安装并通过实图验证。应用选择后启用。")
        if self.pending or self.applying:
            self.next_or_save()

    def recheck(self, key):
        if key not in self.registry.inventory.installed:
            self.begin(key, "install")
        else:
            self.verify(key, lambda: self.message.set_text("组件和实际样本检查通过。"))

    def verify(self, key, success):
        self.current = (key, "install")
        self.stage = "验证中"
        self.set_busy(True)
        self.message.set_text("正在加载组件并解码验证图…")

        def ready(_):
            self.registry.problems.pop(key, None)
            self.registry.accepted(key)
            self.set_busy(False)
            self.sync()
            success()
        self.run(lambda: self.registry.verify(key), ready)

    def run(self, operation, success):
        self.job = self.io.submit(operation)

        def finished(future):
            if self.disposed:
                return
            try:
                value = future.result()
            except Failure as exc:
                self.fail(exc)
            except CancelledError:
                self.fail(Failure("M-CANCEL"))
            except Exception as exc:
                self.fail(classify(exc))
            else:
                success(value)
        self.job.add_done_callback(lambda future: GLib.idle_add(finished, future))

    def fail(self, error):
        key, action = self.current
        self.last_error = error.public(key, self.stage)
        self.set_busy(False)
        self.registry.probe()
        self.registry.finish()
        self.pending.clear()
        self.applying = False
        if error.code == "M-LOADER":
            self.registry.problems[key] = error.code
        self.sync()
        self.copy.set_visible(True)
        self.retry.set_visible(True)
        text = f"{MODULES[key].title} · {self.stage} · {error.code}  {MESSAGES[error.code]}"
        if "short" in error.details:
            d = error.details
            text += f"  需要 {size(d['required'])}，可用 {size(d['free'])}，差 {size(d['short'])}。"
        if "http" in error.details:
            text += f" HTTP {error.details['http']}"
        if error.code in ("M-DEPEND", "M-URL", "M-UNKNOWN"):
            text += f"  可手动安装同版本 {MODULES[key].package}，再点重新检测。"
        self.message.set_text(text)

    def copy_error(self):
        if self.last_error:
            Gdk.Display.get_default().get_clipboard().set(self.last_error)
