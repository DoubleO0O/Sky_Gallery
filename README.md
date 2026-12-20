# Sky Gallery · 天空画廊

面向 Arch Linux x86_64 桌面的本地图片查看器。支持按需安装图像格式、并排浏览、轻编辑和本地图库。可独立运行。与 Sky Harbor 和 Sky Mirror 的联动仍在验证中。

**第 35 批正在实装验证，尚未放行。** 本轮适配 Harbor 新的单列网格。第 34 批只验证过旧版 Harbor 列表，遇到跟随选图停留在原图时，请先停止跟随，在画廊内翻图。请只在隔离桌面用新账号和样图试用。用过旧包的用户请先看[升级说明](docs/GUIDE.md#升级回退与卸载)。完整进度见[测试报告](docs/TEST_REPORT.md)、[逐项验收表](docs/ACCEPTANCE.md)和[联动记录](docs/INTEGRATION.md)。历史批次的结果只适用于每行所列版本。

## 第一次看图

拿到完整交付目录后，先用另行提供的 SHA-256 核对压缩包或顶层清单，再打开目录中的 `index.html` 或 `README.txt`。安装包和示例图片在交付目录中。请先读[中文上手指南](docs/GUIDE.md)，确认系统和软件仓匹配，签名校验失败时停止安装。

1. 首次安装选择“天空画廊核心”和“常规图像”。已有安装请先对照指南核对所有组件的版本。
2. 以普通用户从应用菜单打开“天空画廊”，选择 `samples/01 云海 #1.png`。按右方向键切到山谷，再按左方向键返回云海。
3. 按 `Ctrl+K` 搜索“裁剪”或“直方图”。需要其他格式时从“更多 → 格式与组件”管理。用户可逐项选择，手册也提供按包安装和修复的方法。

## 旧版数据风险

**0.1.0-33 及更早的开发包仅供隔离机用样图演练读取。请勿回退到这些版本处理个人文件。**

- 第 33 批在升级时可能把暂未启用的图像格式与旧标记分开，递归扫描后也无法单独添加其下的独立子卷。
- 第 32 批及更早版本不能识别新版 Btrfs 图库身份，系统重启后还可能把原目录判为其他设备，无法重新扫描或继续浏览。请保留图库和浏览记录。
- 第 31 批的整理窗口在写入失败后可能显示错误勾选，关联失败时可能留下空集合。
- 第 30 批在确认期间换入同名文件夹时可能把它加入图库，覆盖 TIFF 时也可能丢失子图或隐藏图层。
- 旧版可能把带视频附件的 JPEG 识别成普通单张照片，覆盖后会丢失附属视频。请保留原件。第 28 批手动重试曾抛出回调异常，第 29 批下载最后一段时按暂停仍可能继续安装。
- 第 27 批可能把混合多选中的文档和视频列入批量改名，跟随 Harbor 时还可能混淆含有换行的文件名和字面转义。第 26 批在遇到非 UTF-8 文件名时可能已切换选中项，屏幕却仍显示上一张。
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

[Linux 自动检查](.github/workflows/linux.yml) 在提交到主分支的拉取请求上核对开发分支的实际提交。标准 Ubuntu 运行器执行上述脚本，包含隔离解码、台账与四幅 GTK 画面检查，不发布软件包。若遇到 Bubblewrap 创建隔离网络失败，请先核对发行版提供的用户命名空间支持和安全配置。不要关闭系统保护。

用普通用户运行完整检查。高位深图片和归档测试还需要 libvips、pyvips 与 libarchive。覆盖权限测试需要 acl 包的 getfacl 和 setfacl，在支持 POSIX ACL 的 Linux 本地文件系统上使用私有临时目录。

## 从源码复建第 35 批

请从包含下列提交的 Git 检出目录执行。需要支持 `git archive --add-virtual-file` 的 Git、gzip、tar 和独立的 Arch 构建环境。输出目录必须尚不存在。每一步成功后再继续。

```sh
source_id=3a7958f7d6492cefc5c1b309f8bc549c5b3a5324
bash packaging/arch/source.sh "$HOME/gallery-rebuild-35" "$source_id" 35
cd "$HOME/gallery-rebuild-35"
sha256sum -c SHA256SUMS
```

核对 [PKGBUILD 与源码摘要](docs/DEPENDENCY_LOCK.md)，确认依赖来源和构建脚本后，在同一个终端以普通用户执行。

```sh
export SOURCE_DATE_EPOCH=$(cat SOURCE_DATE_EPOCH)
makepkg -s
```

若已拿到完整交付目录，可直接在其 `source` 子目录从校验步骤开始。原批 13 个包的摘要见[依赖锁定表](docs/DEPENDENCY_LOCK.md)。新构建的包还需核对安装内容、权限和构建环境。历史版本的发行号和归档权限见[复建说明](docs/HANDOFF.md#按源码号复建与核对依赖)。开发分支还包含后续的核验工具与报告。项目尚未指定分发许可证。
