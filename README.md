# Sky Gallery · 天空画廊

面向 Arch Linux x86_64 桌面的本地图片查看器。支持按需安装图像格式、并排浏览、轻编辑和本地图库。可独立运行。与 Sky Harbor 和 Sky Mirror 的联动仍在验证中。

**第 26 批存在错图风险，第 27 批正在开发。** 在 Linux 目录中遇到非 UTF-8 文件名时，旧版可能已切换选中项，屏幕却仍显示上一张。请在隔离桌面用新账号和样图试用。完整进度见[测试报告](docs/TEST_REPORT.md)、[逐项验收表](docs/ACCEPTANCE.md)和[联动记录](docs/INTEGRATION.md)。验收表同时列有历史批次，须按每行标明的版本判断。

## 第一次看图

拿到完整交付目录后，先用另行提供的 SHA-256 核对压缩包或顶层清单，再打开目录中的 `index.html` 或 `README.txt`。安装包和示例图片在交付目录中。请先读[中文上手指南](docs/GUIDE.md)，确认系统和软件仓匹配，签名校验失败时停止安装。

1. 首次安装选择“天空画廊核心”和“常规图像”。已有安装请先对照指南核对所有组件的版本。
2. 以普通用户从应用菜单打开“天空画廊”，选择 `samples/01 云海 #1.png`。按右方向键切到山谷，再按左方向键返回云海。
3. 按 `Ctrl+K` 搜索“裁剪”或“直方图”。需要其他格式时从“更多 → 格式与组件”管理。用户可逐项选择，手册也提供按包安装和修复的方法。

## 旧版数据风险

**0.1.0-26 及更早的开发包仅供隔离机用样图演练读取。请勿回退到这些版本处理个人文件。** 以下问题在第 25 批或更早版本中发现。

- 并发覆盖、批量改名或移入回收站可能影响外部程序刚修改或换入的文件。覆盖还可能改变访问权限。旧版切换标签可能丢失草稿。
- 旧版可能跟随链接、使用被调换的组件缓存，或误用确认期间换入的会话。请勿让旧版读写真实图库、设置、事务记录、浏览记录和组件缓存。发现异常先保留现场。
- 旧版可能把 16 位灰度 PNG、TIFF 的中间灰阶显示成白色。当前开发版对这类图片只允许另存为 8 位副本。需要保留精度时请使用支持原位深的工具。

## 构建和检查

需 Linux x86_64、稳定版 Rust、Python 3、GTK 4、PyGObject、Pycairo、Pillow、bubblewrap、util-linux 和用户命名空间。详见 [依赖表](docs/DEPENDENCIES.md)。Rust 入口和解码隔离参数使用标准库，Cargo.lock 随源码提供。GTK 通过系统 GObject Introspection 调用。运行版本从当前打包的文件加载 Python 模块。开发时从项目根目录执行以下命令。

```sh
bash tools/check.sh
python3 tools/samples.py "$PWD/target/天空 图集"
cargo run --locked -- "$PWD/target/天空 图集/01 云海 #1.png"
```

默认构建桌面入口。关闭默认特性只保留工作进程入口。无互斥 Cargo 特性。自动检查使用临时合成数据。图形烟测只在独占的 X11 测试显示器设置 GALLERY_ISOLATED_DISPLAY 和 GALLERY_EVIDENCE 后执行，需 xdotool 及 Pillow 的 XCB 支持。Arch Wayland 另做实测，二者不能互代。

用普通用户运行完整检查。高位深图片和归档测试还需要 libvips、pyvips 与 libarchive。覆盖权限测试需要 acl 包的 getfacl 和 setfacl，在支持 POSIX ACL 的 Linux 本地文件系统上使用私有临时目录。

## 从源码复建第 26 批以对照缺陷

请从包含下列提交的 Git 检出目录执行。需要支持 `git archive --add-virtual-file` 的 Git、gzip、tar 和独立的 Arch 构建环境。输出目录必须尚不存在。每一步成功后再继续。

```sh
source_id=1645ff97d285bb7708308683bb047a3e6cf1894f
bash packaging/arch/source.sh "$HOME/gallery-rebuild-26" "$source_id" 26
cd "$HOME/gallery-rebuild-26"
sha256sum -c SHA256SUMS
```

核对 [PKGBUILD 与源码摘要](docs/DEPENDENCY_LOCK.md)，确认依赖来源和构建脚本后，在同一个终端以普通用户执行。

```sh
export SOURCE_DATE_EPOCH=$(cat SOURCE_DATE_EPOCH)
makepkg -s
```

若已拿到完整交付目录，可直接在其 `source` 子目录从校验步骤开始。原批 13 个包的摘要见[依赖锁定表](docs/DEPENDENCY_LOCK.md)。新构建的包还需核对安装内容、权限和构建环境。历史版本的发行号和归档权限见[复建说明](docs/HANDOFF.md#按源码号复建与核对依赖)。开发分支还包含后续的核验工具与报告。项目尚未指定分发许可证。
