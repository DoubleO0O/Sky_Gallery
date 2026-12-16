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
