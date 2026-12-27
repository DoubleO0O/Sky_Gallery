# 依赖、分发条件与选型

核对依据为 2026-12-16 UTC 的 [Arch 官方包数据库](https://archlinux.org/packages/)、同步仓 core.db 和 extra.db。数据库列出的可用版本仅说明可取得，安装结果和实解能力须分别记录。发行许可由项目权利人决定。PKGBUILD 中 LicenseRef-Undeclared 表明项目未声明许可，不授予对外分发权。系统库由 Arch 管理，交付包不内嵌其二进制文件和密钥。

| 依赖 | 仓库版本 | 上游许可证或包声明 | 选择依据 |
|---|---|---|---|
| rust | 1:1.100.1-1 | Apache-2.0 OR MIT | 启动器、命令边界，标准库，无 Cargo 外部下载 |
| glibc、libgcc | 系统 ABI | LGPL 系列、GPL-3.0-or-later WITH GCC-exception-3.1 等 | 原生二进制运行时 |
| gtk4 | 1:4.24.2-1 | LGPL-2.1-or-later | Wayland、原生窗口、辅助功能和 GIO |
| at-spi2-core | 2.62.2-1 | LGPL-2.1-or-later | GTK 依赖。只在用户主动开启跟随时读取同一登录会话中 Harbor 选中行的名称和原目录 |
| python、python-gobject、python-cairo | 3.14.10、3.58.2、1.29.2 | PSF-2.0、LGPL-2.1-or-later、LGPL/MPL | 系统 GTK 绑定与绘制。受限来宾中避免重复构建 GTK 绑定，已在 4.14 进行窗口实测 |
| python-pillow | 13.0.0-1 | MIT-CMU | 独立进程按内容解码，实际编译特性另验 |
| python-pyvips、libvips | 3.1.1-1、8.19.0-1 | MIT、LGPL-2.1-or-later | 常规图像和多页文档共享。用文件描述符指定 JPEG、PNG、TIFF 读取器，处理大图分块和静态无符号 16 位 PNG、TIFF 的 8 位显示转换 |
| libwebp、libjpeg-turbo、lcms2 | 1.6.0、3.2.1、2.20 | BSD-3-Clause、BSD-3-Clause/IJG、MIT | 编解码和配置转换，按系统库使用 |
| bubblewrap、util-linux | 0.13.1、2.42.4 | LGPL-2.1-or-later、按组件分列 GPL/BSD/LGPL 等 | 文件系统和网络命名空间、资源限制。隔离失败时拒绝解码 |
| adwaita-icon-theme | 51.0-1 | CC-BY-SA-3.0 OR LGPL-3.0-only | 通过系统主题名称获取符号图标，应用图标单独绘制 |
| sqlite | 3.55.0-1 | LicenseRef-Sqlite | 本机目录与偏好记录 |
| acl | 2.4.0-1 | LGPL-2.1-or-later AND GPL-2.0-or-later | 仅用于测试，getfacl 和 setfacl 独立核对普通权限及访问控制表。应用通过 Python 的文件描述符接口读取、设置和核实 POSIX ACL |

干净构建的检查阶段单列 acl、fontconfig、libarchive 和 sqlite。测试会运行访问控制工具、匹配字体、读取压缩包中的样图、执行图库查询及中断恢复。它们不会因此成为核心包的直接运行依赖。文字编辑、只读归档和图库仍由对应的选装包声明运行依赖。

## 后端候选

| 组件 | 版本 | 许可证摘要 | 限制 |
|---|---|---|---|
| glycin | 2.2.6 | MPL-2.0 OR LGPL-2.1-or-later | 未引入核心包，按实际读取器核对支持范围 |
| libraw | 0.22.3 | CDDL-1.0 / LGPL-2.1-only | 相机型号和实解路径需逐个样本证明 |
| exiv2、perl-image-exiftool | 0.28.9、13.68 | GPL-2.0-or-later、Artistic-1.0-Perl OR GPL-3.0-or-later | 仅隔离读取，定位不进日志 |
| poppler、ghostscript | 26.12.0、10.08.1 | 包含 GPL-2.0-only 等多项、AGPL-3.0-or-later | 暂不捆绑，须单列文档隔离与分发审查 |
| libarchive、7zip | 3.8.11、26.06 | BSD 等多项、LGPL-2.1-or-later AND LicenseRef-UnRAR AND BSD-3-Clause | 仅读取，不内嵌 unrar，分卷与加密需分项验证 |
| libheif、libjxl、libavif | 1.23.7、0.13.0、1.4.2 | LGPL-3.0-or-later、BSD-3-Clause、LicenseRef-libavif | HEVC 等另有地区性专利和编解码器条件 |
| imagemagick、librsvg、openexr | 7.1.2.38、2.63.5、3.5.5 | ImageMagick、LGPL-2.1-or-later、BSD-3-Clause | 限制代理、外部资源与内存，逐一做实读验证 |

不得根据上表推断可重新分发任意样本、库、字体或测试密钥。发行前以实际包的 pacman -Qi、上游许可文本和使用方式复核。
