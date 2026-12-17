# Sky Gallery · 天空画廊

面向 Arch Linux 桌面的本地图片查看器。当前开发分支尚未通过稳定版验收。功能范围和实际验证状态分别见 [验收表](docs/ACCEPTANCE.md)、[联动记录](docs/INTEGRATION.md) 和 [验证说明](docs/HANDOFF.md)。

**请勿用 0.1.0-25 或更早的开发包覆盖原图、批量改名或删除原件。** 并发保存可能丢失其他程序刚写入的修改。最后一次检查后换入的同名文件也可能被改名或移入回收站。请保留原件，使用独立副本测试。修复后的安装包仍需单独验收。

旧版切换标签时也有丢失编辑的风险。请等到预览完成，另存为新文件并重新打开核对，再关闭原标签。不要同时在另一窗口移动或回收正在编辑的图片。

旧版覆盖还可能丢失指定账号的访问限制，或继承所在目录授予其他账号的读权限。请只在个人目录用副本试用。新版覆盖前另核对 Linux 权限和 POSIX 访问控制表。

旧版还可能沿着链接写到其他位置，或在下载、授权时使用被调换的缓存。**请勿用旧版创建或更新真实图库，也不要让它读写日常账号的设置、事务记录或组件缓存。** 测试请使用隔离账号、全新的本地用户目录和生成的样图。遇到异常目录、链接或中断记录时，先保留现场，不要清空原目录重试。

旧版的浏览会话确认框无法识别等待期间换入的新记录。请勿使用旧版保存、清除或恢复含私人信息的浏览记录。

旧版可能将 16 位灰度 PNG 和 TIFF 的中间灰阶显示成白色，并允许用该画面覆盖高精度原件。需要核对原始样本或保留精度时，请使用支持该位深的工具。当前开发版只允许将这类图片另存为 8 位副本。

## 构建和检查

需 Linux x86_64、稳定版 Rust、Python 3、GTK 4、PyGObject、Pycairo、Pillow、bubblewrap、util-linux 和用户命名空间。详见 [依赖表](docs/DEPENDENCIES.md)。Rust 入口和解码隔离参数使用标准库，Cargo.lock 随源码提供。GTK 通过系统 GObject Introspection 调用。运行版本从当前打包的文件加载 Python 模块。开发时从项目根目录执行以下命令。

```sh
bash tools/check.sh
python3 tools/samples.py "$PWD/target/天空 图集"
cargo run --locked -- "$PWD/target/天空 图集/01 云海 #1.png"
```

默认构建桌面入口。关闭默认特性只保留工作进程入口。无互斥 Cargo 特性。自动检查使用临时合成数据。图形烟测只在独占的 X11 测试显示器设置 GALLERY_ISOLATED_DISPLAY 和 GALLERY_EVIDENCE 后执行，需 xdotool 及 Pillow 的 XCB 支持。Arch Wayland 另做实测，二者不能互代。

用普通用户运行完整检查。高位深图片和归档测试还需要 libvips、pyvips 与 libarchive。覆盖权限测试需要 acl 包的 getfacl 和 setfacl，在支持 POSIX ACL 的 Linux 本地文件系统上使用私有临时目录。

## 从指定提交制作 Arch 源包

```sh
bash packaging/arch/source.sh /tmp/gallery-build-01 HEAD 1
cd /tmp/gallery-build-01
sha256sum -c SHA256SUMS
export SOURCE_DATE_EPOCH=$(cat SOURCE_DATE_EPOCH)
makepkg -s
```

输出目录必须是新目录。生成源码归档需支持 `git archive --add-virtual-file` 的 Git。使用普通用户运行 makepkg。Arch 依赖需来自同一批系统仓库。安装与恢复步骤见 [中文指南](docs/GUIDE.md)。项目尚未指定分发许可证。

第 25 批的安装包来自固定提交 `252edb5de419774c2f6143f6808c6fd0170ad785`。源码输入和各包摘要见 [依赖锁定表](docs/DEPENDENCY_LOCK.md)。复建历史归档请按 [复建说明](docs/HANDOFF.md#按源码号复建与核对依赖) 选择原发行号和权限模式。开发分支还包含后续的核验工具与实测报告。
