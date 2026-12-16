# 实装验证记录

## 0.1.0-10 开发构建

**尚未放行。** [验收表](ACCEPTANCE.md)的候选栏按顺序列出源码、Arch 版本、核心和其他位图组件的短摘要。各次构建单独核算。只有完整执行的项目才列为通过。已执行部分步骤的条目也保留观察记录，状态为未测。表内相对路径以独立证据目录为根，带 `logs/` 或 `artifacts/` 的路径从该目录的上一级查找。

| 对象 | 标识 |
|---|---|
| 源码 | `959a29d75a4d15aba20e24fd9283c34d4bbc05ba` |
| 核心 SHA-256 | `6fb43abc7a1bca6cabb5f586d36b202db908e58c97cdd3c6b7c0b793e058a56d` |
| extra SHA-256 | `a7c990b350d524d074f19e54caf96eaca5285195a298bec6c7ff6451bd6637ee` |
| raster SHA-256 | `6f0583a380a535928753a088c7e450d6fd348ec6736746879d305b7bc0c599de` |
| 全部 13 包 | `artifacts/build-10/packages.sha256`，`logs/pkg-audit-10.log` |
| 环境 | Arch Linux x86_64，QEMU 4 核、8 GiB，Sway 1.12，Wayland 1920 × 1080，Pixman、Cairo，GTK 4.24.2，Pillow 13，bubblewrap 0.13.1 |

按[复验步骤](HANDOFF.md)在隔离系统执行。实装包经本地信任的临时签名仓升级。核心 58 个文件完整。基础位图和其他位图的实际样本来自包内探测文件。临时仓、签名材料、日志、截图和第三方安装包均不随源码提交。

- Arch 与第二个 Linux 环境分别执行格式、Clippy、三种 Rust 特性组合、构建和 77 项 Python 检查。额外的独立 X11 检查依次核对首图、下一张、损坏图、恢复画面。记录在 `logs/streams01-check.log` 和 `logs/native-check-streams-01.log`。未配置远程 CI。
- `tx-10a` 的 18 个故障和 2 个续传场景，每项在受控条件下只记录到一次目标安装，最后两种样本均可读。包事务使用专用测试用户的授权辅助命令。另在 `auth-real-10a` 中运行了本地 Polkit 拒绝、手动重试、移除与重装。两者分开统计。
- 对版本冲突与缺失依赖，早期构建分别混淆错误类别和丢失具体约束。复验得到预期的不同错误码及约束。HTTP 响应前的网络错误在后端记录为检查阶段，需统一阶段并实测复制错误信息。中断测试结束的是请求客户端。未终止 pacman，整机重启需单独复验。
- `modules-real-10a` 核对格式组合、停用后释放资源、恢复选择以及不同窗口的草稿保护。`system-real-10a` 核对外部包变更、重复请求和核心替换提示。未把外部 pacman 操作记为 yay 实测。

## 核算与复验

在证据宿主上运行 `python3 -B tools/record_modules.py "$PRIVATE_ROOT" 10 10a`。脚本核对软件包、故障回执、实际安装次数、界面事件和截图哈希，输出待审查的条目。它不改验收表。新构建需重跑并核验，原始资料保留在独立目录。

审核后更新 `docs/results.json`，执行 `python3 -B tools/acceptance.py` 生成表格。普通的 `--check` 只检查表格同步。执行 `python3 -B tools/acceptance.py --candidate "$BUILD_ID"` 会拒绝缺项、未通过项或任意分属其他构建的条目。还需人工核查原始证据、未解决缺陷和分发条件。

## 0.1.0-11 和 0.1.0-12 实装复验

Gallery 0.1.0-11 与 0.1.0-12 都在同一专用 Wayland 来宾中使用 [联动表](INTEGRATION.md) 列出的真实对端。每轮核收 30 次独立方向键和原件哈希，另有同名替换、跨窗操作和保留原列表的复验。实装记录在 `trip-real-11a`、`list-real-11a`、`trip-real-12a` 和 `list-real-12a`。两轮结果一致。不能由此推断 Harbor 原生日期倒序或独立 Mirror 登录恢复已经可用。

| 0.1.0-12 对象 | 标识 |
|---|---|
| 源码 | `8796af99fd3eee416d1caf65b40f8a542d9ddf68` |
| 核心 SHA-256 | `7c67c637d5c1b044e27f05642740ca8277104f3eda97875b63764e0f0cba42f4` |
| extra SHA-256 | `097445f82b15de3550bf4082e1852d1724e1ebc2560f531274264707b6511f32` |
| raster SHA-256 | `f618e59a5f2a251e9add89ed03a85a218402501cf7e9477b802964083dac29ce` |
| 全部 13 包 | `artifacts/build-12/packages.sha256`，`logs/pkg-audit-12.log` |

Arch 构建运行了 95 项 Python 测试，包括八种方向与 JPEG、PNG、TIFF 的 24 个组合。曾发现 TIFF 在读取时会先交换宽高。改为读取原始目录尺寸后逐像素与参考图一致。另一 Linux 环境缺少 pyvips，跳过一项，94 项通过。两端的 Rust 三组检查和独立 X11 四画面检查通过。

`large-real-12a` 在 300 MiB 内存软限、1200 MiB 硬限的独立作用域运行。四个 9600 万像素样本的原大视区各核对 120 个黑白像素，平移后颜色及旋转方向正确。内核 high 计数增加 218，未触发内存不足终止，进程树 RSS 采样峰值 421638144 字节，包含共享页。另行注入 GIO 低内存通知验证保留概览、释放分块与按需恢复。真实空闲回收后缓存与等待任务均为零。该测试不替代八小时混合负载。

按组核验 `python3 -B tools/record_desktop.py "$PRIVATE_ROOT" 12 12a trip` 和 `python3 -B tools/record_desktop.py "$PRIVATE_ROOT" 12 12a large`。脚本会重算所有包及对应截图的摘要，核对实际安装的源码标识、选中行、图像顺序、内核限流与采样记录。各组证据仅对其实际执行的步骤有效。

## 0.1.0-13 实装复验

源码 `4e45bbbc0125437cb8a0b771433abc77c87b6a01`，核心 SHA-256 为 `2c776f2a0f49c251477c9de7841b9f96c6c5f3ad163d63e55fc49626f8ec12ca`，其他位图组件为 `c395ba22ae93e48d581e2bb2f80bda1e2da1c1eceac451ee75c74d3e414c531d`。13 个包见 `artifacts/build-13/packages.sha256` 和 `logs/pkg-audit-13.log`。签名仓升级后核心 64 个文件完整。Arch 的 100 个 Python 测试通过，第二个 Linux 环境通过 99 个、缺少 pyvips 跳过一项。三组 Rust 检查和独立 X11 的四幅画面通过。

- `lifetime-real-13a` 连续八轮打开、编辑、取消或保存和关闭。主动回收后，标签、编辑帧、另存窗口、批量窗口、偏好、组件和主窗口七类对象均为零。此检查不代表连续运行时内存趋势。
- `transfer-real-13a` 直接发送 GTK 点击信号，独立客户端无法读取剪贴板。改为聚焦按钮并从专属 Wayland 席位按空格，`transfer-real-13b` 读回 HTTP 503 与暂停取消两份脱敏诊断。失败期间旧包未变。续传后实际安装一次，两种样本均可读。复核命令为 `python3 -B tools/record_desktop.py "$PRIVATE_ROOT" 13 13b transfer`，核对每张截图、阶段、提交保护、原件和包摘要。
- `auth-real-13b` 使用独立本地登录，拒绝 Polkit 后实际读回 M-AUTH，重试后卸载并重新安装，验证两张图片。授权与回环传输分开执行。未接入外部 CI。

同一批安装包还完成了以下检查。

- `soak-pilot-02` 和 `soak-pilot-03` 采用相同的 12 MP JPEG、四张大图和编辑样本。两次均为十分钟试跑，各完成 240 次有效翻图、21 轮混合操作。只取一个进程、一个标签、无待处理任务的样本。0.1.0-12 在首尾八分之一时段的 RSS 中位数为 435920896 和 545587200 字节。0.1.0-13 分别为 434264064 和 438044672 字节，缓存中位数同为 156000000 字节。两次空闲后缓存均归零。两次均未达到八小时。
- `tx-13c` 的 18 个故障与两个续传场景分别只产生一次目标安装，最终两个格式验证通过。15 项在原故障进程退出前将实际异常交给已安装的 GTK 组件页，核验可见说明及独立客户端读回的诊断。下载控制通过另一次完整界面操作验证。三个客户端中断项已核对实际包状态，仍需单独验证跨重启恢复。
- `auth-real-13c` 在本地会话测试实际授权拒绝、重新批准和恢复。拒绝后没有更换旧包，诊断为等待授权阶段的 M-AUTH。两用户选择、共享依赖和外部变更记录在同目录的 `system.txt`、`modules-real-13c` 与 `system-real-13c`。

## 0.1.0-14 格式与透明度复验

| 对象 | 标识 |
|---|---|
| 源码 | `a0b5ea39fef8a5f3fa453c1d7c8c595f68465550` |
| 核心 SHA-256 | `e4b2c3368824eabd210cf7fdc89ea02c3d14da49cb5bf8fd999f3e97f79410dc` |
| extra SHA-256 | `fc9d8ba446153ee291eb80d6ce4d1fa848fc09bcce4385bec61da0c7919adc95` |
| raster SHA-256 | `977fd268102cf9cb1d56152d2e88bf1ba94f41f289341898b412d862500c9b5b` |
| 13 个包与校验 | `artifacts/build-14/packages.sha256` 和 `logs/pkg-audit-14.log` |

Arch 开发检查与构建包时各执行 102 个 Python 测试。第二个 Linux 环境缺少 pyvips，跳过该专项，其余 101 项通过。安装核心 64 个文件完整。修复前完全不透明的 RGBA 也会触发 JPEG 透明区域丢失提示。实装修复后将画面通道和透明像素分列。所测 ICO、PSD、PSB、XCF、EPS、EXR、HDR 画面的透明度范围为 255 至 255，PNG 样本为 0 至 255。此结果只描述所用样本。

`matrix-real-14a` 验证 47 个合法样本及相应的损坏与恢复流程，逐项见验收表。相机样本为 raw.pixls.us 的六份 CC0 输入，其他样本由脚本生成。原文件、来源和期望值的清单摘要为 `31cfa15521046b02dd9307a305d9d0d21e06c7c8d0908c2b37d8c04772b788cb`。验证结果摘要为 `6979e6accd33aea73e3400718b9ecf680d2c1c45efc3a9abf9e99763235740f8`。

`edges-real-14a` 另测没有合成像素数据的 PSD 与 PSB、无图层的 XCF、无 mergedimage.png 的 KRA。前三种返回 SG-DECODE，KRA 返回 SG-PREVIEW，随后正常 PNG 全部恢复。此测试不承诺支持所有工程文件或保留图层。五种归档每个按 0、1、2、1、0 浏览并拒绝第 4 项。inotify 监测输入及当前目录，未发现创建、修改、重命名或删除。没有把这些格式列为可写回目标。
