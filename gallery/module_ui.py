"""Native settings page and explicit confirmation for each system transaction."""
from concurrent.futures import CancelledError
from .gtk import Gdk, GLib, Gtk, box, button, label, confirm, note, Dialog, on
from .formats import CORE_DEPENDENCIES, FORMATS, LEVELS, MODULES, choices, plan_modules, preset
from .transactions import Control, Failure, classify, resolve


def size(n):
    if n < 1024:
        return f"{n} B"
    return f"{n / 2**20:.2f} MiB" if n >= 2**20 else f"{n/1024:.1f} KiB"


class Modules(Dialog):
    def __init__(self, parent):
        super().__init__(title="格式与组件", transient_for=parent, modal=True,
                         default_width=660, default_height=660)
        self.host = parent
        self.registry = parent.app.registry
        self.watch = parent.app.module_watch
        self.io = parent.app.io
        self.selection = self.registry.formats.copy()
        self.features = self.registry.features.copy()
        self.previous = dict(parent.settings.get("previous_formats", {}))
        self.removed = set()
        self.before_choice = None
        self.pending = []
        self.applying = False
        self.control = None
        self.current = None
        self.stage = "检查"
        self.busy = False
        self.waiting_for = 0
        self.updating = False
        self.disposed = False
        self.last_error = None
        self.checkboxes = {}
        self.rows = {}
        self.statuses = {}
        self.controls = {}
        self.job = None
        on(self, "close-request", self.closing)

        root = box(True, 10, 16)
        self.set_child(root)
        title = note("核心提供窗口和安全隔离。首次看图请选常规图像。依赖与包名见“安装说明”。")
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
        self.dropdown.update_property([Gtk.AccessibleProperty.LABEL], ["格式快捷选择"])
        on(self.dropdown, "notify::selected", self.level_changed)
        row.append(self.dropdown)
        self.search = Gtk.SearchEntry(hexpand=True, placeholder_text="搜索名称或后缀")
        self.search.update_property([Gtk.AccessibleProperty.LABEL], ["搜索格式名称或后缀"])
        on(self.search, "search-changed", self.filter)
        row.append(self.search)
        self.summary = note("")
        formats.append(self.summary)
        entries = box(True, 3)
        formats.append(Gtk.ScrolledWindow(vexpand=True, child=entries,
                                          hscrollbar_policy=Gtk.PolicyType.NEVER))
        for key, fmt in FORMATS.items():
            row = box(False, 8, 3)
            check = Gtk.CheckButton(label=fmt.name, hexpand=True)
            on(check, "toggled", self.toggled, key)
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
                on(switch, "notify::active", lambda s, _p, k=key: self.feature(s, k))
            else:
                switch = Gtk.Switch(valign=Gtk.Align.CENTER)
                switch.set_tooltip_text("启用所选" + module.title)
                switch.update_property([Gtk.AccessibleProperty.LABEL], ["启用所选" + module.title])
                on(switch, "notify::active", lambda s, _p, k=key: self.toggle_group(s, k))
            row.append(switch)
            verify = Gtk.Button(label="验证")
            on(verify, "clicked", lambda _, k=key: self.recheck(k))
            row.append(verify)
            remove = button("user-trash-symbolic", "卸载" + module.title,
                            lambda k=key: self.begin(k, "remove"))
            row.append(remove)
            self.controls[key] = switch, verify, remove
            management.append(row)
            management.append(Gtk.Separator())
        self.stack.add_titled(self.installation(), "installation", "安装说明")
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
        on(self.retry, "clicked", lambda _: self.begin(*self.current))
        actions.append(self.retry)
        self.pause = Gtk.Button(label="暂停", visible=False)
        on(self.pause, "clicked", self.pause_or_resume)
        actions.append(self.pause)
        self.cancel = Gtk.Button(label="取消下载", visible=False)
        on(self.cancel, "clicked", lambda _: self.control.stop())
        actions.append(self.cancel)
        actions.append(box())
        actions.get_last_child().set_hexpand(True)
        self.refresh = Gtk.Button(label="重新检测")
        on(self.refresh, "clicked", lambda _: self.redetect())
        actions.append(self.refresh)
        self.save = Gtk.Button(label="应用选择")
        self.save.add_css_class("suggested-action")
        on(self.save, "clicked", lambda _: self.apply())
        actions.append(self.save)
        self.sync()
        self.watch.request(150)
        if self.registry.recovery:
            self.show_recovery(self.registry.recovery)
        elif self.registry.restart:
            self.message.set_text("核心已更新。请先保存草稿，退出所有窗口后重启。")
        elif not self.selection:
            self.message.set_text("还没有选择图片格式。可选常规开始，也可保留空选择。")
        else:
            self.message.set_text("降低格式等级只改变个人选择。系统包只能用单独的卸载按钮移除。")

    def installation(self):
        content = box(True, 8, 6)
        self.install_details = {}

        def section(key, title, text):
            heading = note(title)
            heading.add_css_class("heading")
            content.append(heading)
            detail = note(text)
            detail.set_selectable(True)
            self.install_details[key] = detail
            content.append(detail)

        section("core", "最小核心 · sky-gallery",
                "仅安装核心时可以打开窗口和管理组件，尚不能显示照片。\n"
                "必要依赖  " + "、".join(CORE_DEPENDENCIES))
        section("steps", "首次看图",
                "安装 sky-gallery 和同版本的 sky-gallery-raster，在“图片格式”选择“常规”并应用。"
                "图库、编辑等功能在“功能与安装”中单独开启。")
        section("manual", "安装与更新",
                "图形安装需要 polkit、授权代理和提供本批次软件包的可信签名仓。"
                "也可请管理员用 pacman -U 一次安装已核验的核心和选用组件，再点“重新检测”。"
                "升级或回退时，请同时更换已装组件，不要混用不同批次。")
        content.append(Gtk.Separator())
        for key, module in MODULES.items():
            section(key, module.title, module.package + "\n依赖  " + "、".join(module.packages))
        return Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def show_recovery(self, outcome):
        self.last_error = outcome.diagnostic()
        self.message.set_text(outcome.message + "  ·  " + outcome.code)
        self.copy.set_visible(True)
        retryable = outcome.status in ("retry", "broken") and outcome.key in MODULES
        self.current = (outcome.key, "install") if retryable else None
        self.retry.set_visible(retryable)

    def closing(self, *_):
        if self.busy:
            self.message.set_text("请先取消下载，或等待包管理器完成安全提交。")
            return True
        self.disposed = True
        if self.host.modules_window is self:
            self.host.modules_window = None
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
            before = self.snapshot_choice()
            (self.selection.add if check.get_active() else self.selection.discard)(key)
            self.sync()
            self.request_missing(FORMATS[key].module, check.get_active(), before)

    def snapshot_choice(self):
        return self.selection.copy(), self.features.copy(), self.previous.copy()

    def request_missing(self, key, enabled, before):
        if enabled and not self.registry.available(key):
            self.begin(key, "install", before_choice=before)

    def feature(self, switch, key):
        if self.updating:
            return
        before = self.snapshot_choice()
        (self.features.add if switch.get_active() else self.features.discard)(key)
        self.sync()
        self.request_missing(key, switch.get_active(), before)

    def toggle_group(self, switch, key):
        if self.updating:
            return
        before = self.snapshot_choice()
        kinds = {fmt.key for fmt in MODULES[key].formats}
        if switch.get_active():
            saved = self.previous.get(key, [])
            self.selection.update((set(saved) & kinds) or kinds)
        else:
            self.previous[key] = sorted(kinds & self.selection)
            self.selection.difference_update(kinds)
        self.sync()
        self.request_missing(key, switch.get_active(), before)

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
            action = "修复" if state == "故障" else "验证" if version else "安装"
            verify.set_label(action)
            # GtkButton binds its accessible name to the short visible label.
            # Drop the implicit relation so AT-SPI gets the component name too.
            verify.reset_relation(Gtk.AccessibleRelation.LABELLED_BY)
            verify.update_property([Gtk.AccessibleProperty.LABEL], [action + module.title])
            if self.busy and self.current and self.current[0] == key:
                state = self.stage
            self.statuses[key].set_text(f"{state} {version}    {module.note}")
        self.stack.set_sensitive(not self.busy and not self.registry.restart)
        self.save.set_sensitive(not self.busy and not self.registry.restart)
        self.refresh.set_sensitive(not self.busy and not self.registry.restart and not self.waiting_for)
        self.updating = False

    def status_message(self, text):
        if self.last_error and self.copy.get_visible():
            text = self.message.get_text().split("\n", 1)[0]+"\n"+text
        self.message.set_text(text)

    def redetect(self):
        if self.waiting_for or self.busy or self.registry.restart:
            return
        self.waiting_for = self.watch.cycle + 1
        self.refresh.set_sensitive(False)
        self.status_message("正在核对系统包与验证样本。外部卸载不会清除个人选择。")
        self.watch.request(1, verify=True)

    def redetected(self, cycle, report):
        if not self.waiting_for or cycle < self.waiting_for:
            return
        self.waiting_for = 0
        if report:
            self.status_message(self.registry.check_summary())
        self.sync()

    def protected(self):
        for win in self.host.app.get_windows():
            if not getattr(win, "alive", False):
                continue
            if any(tab.edits for tab in win.tabs):
                self.message.set_text("有未保存的草稿，请先另存或放弃编辑，再更改组件。")
                return True
            if win.saving or win.editor.busy or (win.library and {"modify", "organize"} & win.library.jobs.keys()):
                self.message.set_text("正在处理图片或保存图库数据，请等待任务完成。")
                return True
        return False

    def apply(self):
        if not self.selection:
            confirm(self, "不启用任何图片格式？", "当前配置无法显示图片。可返回重新选择，或稍后从更多菜单启用。",
                    "保留空选择", self.apply_checked)
        else:
            self.apply_checked()

    def apply_checked(self):
        if self.protected() or self.busy or self.registry.running or self.registry.restart:
            return
        self.applying = True
        original = set(plan_modules(self.registry.formats, self.registry.features)[0])
        self.pending = [k for k in plan_modules(self.selection, self.features)[0]
                        if not self.registry.available(k) and k not in original and k not in self.removed]
        self.next_or_save()

    def next_or_save(self):
        if self.pending:
            self.begin(self.pending.pop(0), "install")
            return
        chosen = plan_modules(self.selection, self.features)[0]
        for key in chosen:
            if (self.registry.available(key)
                    and self.registry.verified.get(key) != self.registry.inventory.installed.get(key)):
                self.verify(key, self.next_or_save)
                return
        if self.protected():
            self.applying = False
            return
        changes = dict(formats=sorted(self.selection), features=sorted(self.features),
                       previous_formats=self.previous)
        app = self.host.app
        app.saving_modules = True
        self.current = ("preferences", "save")
        self.stage = "保存中"
        self.set_busy(True)
        self.message.set_text("正在保存个人设置…")
        write = app.preference_writer.snapshot(dict(self.host.settings, **changes))

        def saved(future):
            app.saving_modules = self.applying = False
            self.set_busy(False)
            if future.cancelled() or future.exception():
                self.message.set_text("无法保存个人设置。请检查目录权限与剩余空间。")
                return
            self.host.settings.update(changes)
            self.host.modules_changed()
            self.close()

        self.job = self.io.submit(write)
        self.job.add_done_callback(lambda f: GLib.idle_add(saved, f))

    def begin(self, key, action, *, before_choice=None):
        if self.busy or self.registry.running or self.registry.restart:
            return
        if action == "remove" and self.protected():
            return
        self.before_choice = before_choice
        self.current = (key, action)
        self.control = Control()
        self.stage = "检查"
        self.message.set_text("正在核对系统包、依赖与空间…")
        self.set_busy(True)
        self.run(lambda: resolve(key, action), self.review)

    def review(self, plan):
        module = MODULES[plan.key]
        if plan.action == "remove":
            detail = (f"将移除 {module.package} {plan.previous}。此操作影响本机所有用户。"
                      "不会删除图片、个人配置或自动移除共享依赖。\n"
                      "保留的直接依赖包括 " + "、".join(module.packages))
            action = "确认卸载"
        else:
            detail = (f"需要管理员授权。增量下载 {size(plan.download)}，安装文件共 {size(plan.installed)}。\n"
                      f"系统核验时另需暂存 {size(plan.staging)}。分段续传可能减少下载。\n"
                      "直接依赖包括 " + "、".join(module.packages) + "。\n"
                      "系统签名校验通过后方可安装。\n\n"
                      + "\n".join(f"{p.name}  {p.version}  ·  {size(p.size)}"
                                  + ("" if plan.network(p) else "  · 已缓存") for p in plan.packages))
            action = "下载并安装"
        confirm(self, module.title, detail, action, lambda: self.execute(plan),
                destructive=plan.action == "remove", cancel=self.abandon)

    def abandon(self):
        self.pending.clear()
        self.applying = False
        if self.before_choice:
            self.selection, self.features, self.previous = self.before_choice
            self.before_choice = None
        self.set_busy(False)
        self.sync()
        self.message.set_text("已返回，系统包没有变化。")

    def execute(self, plan):
        if plan.action == "remove" and self.protected():
            self.set_busy(False)
            return
        self.before_choice = None
        self.progress.set_visible(True)
        self.progress.set_fraction(0)
        self.stage = "下载中" if plan.download else "校验中"
        self.total = plan.download
        self.set_controls()

        def report(stage, amount, rate):
            GLib.idle_add(self.progress_changed, control, stage, amount, rate)

        control = self.control
        self.run(lambda: self.registry.perform(plan, control, report),
                 lambda fresh: self.installed(plan, fresh))

    def set_busy(self, active):
        if active:
            self.waiting_for = 0
            self.watch.invalidate()
            self.last_error = None
        self.busy = active
        self.registry.running = self.current if active else None
        self.save.set_sensitive(not active)
        self.stack.set_sensitive(not active)
        self.refresh.set_sensitive(not active)
        self.retry.set_visible(False)
        self.copy.set_visible(False)
        self.progress.set_visible(False)
        self.set_controls()
        self.sync()

    def set_controls(self):
        can_pause = self.busy and self.control and not self.control.committed and self.stage in ("下载中", "已暂停")
        self.pause.set_visible(bool(can_pause))
        self.cancel.set_visible(bool(can_pause))
        self.pause.set_label("继续" if self.stage == "已暂停" else "暂停")

    def pause_or_resume(self, _):
        if self.busy and self.control and self.stage in ("下载中", "已暂停"):
            # Repeated clicks before the worker's acknowledgement express
            # the same intent until the visible button changes.
            self.control.set_paused(self.stage == "下载中")

    def progress_changed(self, control, stage, amount, rate):
        if self.disposed or not self.busy or control is not self.control:
            return
        if stage != self.stage:
            self.stage = stage
            self.sync()
        self.set_controls()
        self.progress.set_fraction(min(1, amount/self.total) if self.total else float(stage == "验证中"))
        details = f"  {size(amount)} / {size(self.total)}"
        if rate > 0:
            details += f" · {size(rate)}/秒 · 剩余 {size(max(0, self.total-amount))}"
        if stage == "等待授权":
            details = "  请在系统授权窗口中确认或返回。"
        elif stage in ("安装中", "卸载中"):
            details = "  已进入系统事务，请等待安全停止点。"
        elif stage == "校验中" and self.control.committed:
            details = "  正在核对软件包的签名与完整性。"
        elif stage == "校验中" and not self.total:
            details = "  正在检查缓存文件与软件源摘要。"
        self.message.set_text(MODULES[self.current[0]].title + " · " + stage + details)

    def installed(self, plan, fresh):
        self.registry.probe(fresh)
        self.registry.recovery = None
        self.set_busy(False)
        if plan.action == "remove":
            self.removed.add(plan.key)
            self.host.modules_changed()
            self.message.set_text("系统包已移除，个人偏好和共享依赖仍保留。")
        else:
            self.removed.discard(plan.key)
            self.registry.problems.pop(plan.key, None)
            self.registry.accepted(plan.key)
            self.verified_install()

    def verified_install(self):
        self.sync()
        enabled = self.current[0] in plan_modules(self.registry.formats, self.registry.features)[0]
        self.message.set_text("已安装并通过实图验证。" + ("已按原选择启用。" if enabled else "应用选择后启用。"))
        if enabled:
            self.host.modules_changed()
        if self.pending or self.applying:
            self.next_or_save()

    def recheck(self, key):
        if not self.registry.available(key):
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
        # Only cancelling the original confirmation may restore its checkbox snapshot.
        self.before_choice = None
        self.last_error = error.public(key, self.stage)
        self.set_busy(False)
        self.pending.clear()
        self.applying = False
        if error.code == "M-LOADER":
            self.registry.problems[key] = error.code
        self.watch.request(200)
        self.sync()
        self.copy.set_visible(True)
        self.retry.set_visible(True)
        text = f"{MODULES[key].title} · {self.stage} · {error.code}  {error.advice}"
        if "short" in error.details:
            d = error.details
            text += f"  需要 {size(d['required'])}，可用 {size(d['free'])}，差 {size(d['short'])}。"
        if "http" in error.details:
            text += f" HTTP {error.details['http']}"
        if "dependency" in error.details:
            text += f"  需要 {error.details['dependency']}。"
        if error.code in ("M-DEPEND", "M-URL", "M-UNKNOWN"):
            text += f"  可手动安装同版本 {MODULES[key].package}，再点重新检测。"
        self.message.set_text(text)

    def copy_error(self):
        if self.last_error:
            Gdk.Display.get_default().get_clipboard().set(self.last_error)
