# 开发验证说明

## 第 35 批跟随选图

第 35 批源码为 `3a7958f7d6492cefc5c1b309f8bc549c5b3a5324`，安装包版本为 `0.1.0-35`。完整复建命令见[按源码号复建与核对依赖](#按源码号复建与核对依赖)。13 个包的构建清单位于 `delivery-inputs-35a/BUILD.json`，SHA-256 为 `bc44c246bf910a3834c2d24f84423249a6968c7c143bd7c8ebc197506ac56094`。首台专机的系统清单、签名事务和实装文件均已核对，详见[本批报告](TEST_REPORT.md#第-35-批实装验证中)。

本批在另一台干净 Arch 机器独立复建。升级与回退使用第 34 批原包。第 32 批只用于创建隔离的旧图库，不能用它操作本批数据。第 34 批的原始证据索引请在其原审核提交中复查。

跟随选图同时检查旧列表和新版单列网格。参见[联动说明](INTEGRATION.md#harbor-列表兼容性)。复核两次 KMS 登录时，逐条对照按键、画面和解码事件。对于方向键和标签切换，首次请求必须晚于对应按键的发送时间，并在下一幅截图前完成绘制或明确报告离线。按键助手松键后才确认，应用允许在确认之前响应。启动程序和另开标签由独立命令触发，单独核对。第 34 批及更早的原始记录没有逐键发送时间，保留原先的画面区间，不能据此补填时间。

性能和长稳均需在计时前后[采集来宾记录](#来宾前后核对)，同时保存宿主采样。以下旧批次说明只供核查对应原件。

### 复核第 35 批更换 SSD 后的同机性能

44 组计划 `arch-35jr2` 从 `arch-35j` 派生。唯一改动是将性能组换为 `35a-r2`。两台机器的独立初装与两份手册演练目录仍按原摘要复核。计划 SHA-256 为 `abb84ce73872d1d1ebbe4063f40fa360c2efeea50e9812d268330208f4d8d516`，结果为 `9bde208f0cc1573e62694f946cd2e00ae422f83effb0d003847d95586932b960`。本组尚无正式八小时结论。保留旧测量，复核旧索引时须使用对应审核提交。

```sh
python3 -B tools/record_performance.py "$LAB" 35 35a-r2
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35jr2/plan.json" arch-35jr2 --verify
```

查 `bench-real-35a-r2` 的两份来宾记录、宿主配置与样本。对照同名前缀下 `-gallery`、`-imv`、`-large` 的测量和事件，再核对 `scan-real-35a-r2/journey` 中暂停与完成枚举时的画面。取最早显示正确内容的屏幕样本，完整清晰另计。[本次性能与宿主负载](TEST_REPORT.md#第-35-批更换-ssd-后的同机性能)

### 核查第 35 批中断记录

分别保留两次的宿主样本、桌面操作、资源记录及驱动日志。先核对最后五个宿主样本和驱动退出状态，再看活动记录的最后一次操作。[首次中断](TEST_REPORT.md#第-35-批首次长稳中断)与[换盘后中断](TEST_REPORT.md#第-35-批第二次长稳中断)均不参与正式计时。

```sh
for run in 35a 35a-r2; do
    tail -5 "$LAB/evidence/soak-host-$run/host.csv"
    tail -5 "$LAB/logs/soak-full-$run.log"
    tail -1 "$LAB/evidence/soak-full-$run/journey/activity.jsonl"
    wc -l "$LAB/evidence/soak-full-$run/journey/resources.jsonl"
done
```

在这两组上单独执行 `python3 -B tools/record_endurance.py "$LAB" 35 35a 35a` 和 `python3 -B tools/record_endurance.py "$LAB" 35 35a-r2 35a-r2`，预期均以非零状态退出。对照 `journey error` 和 `host disk reserve below 15 GiB`。按数据行从 1 计数，表头不计，分别为第 1122 与第 267 条。门槛看每次采样，不能用平均值或事后恢复的余量代替。

恢复时只使用正常关机后的独立工作副本，先核对整盘、基础盘与只读种子盘的摘要和依赖关系。更换承载虚拟机的物理 SSD 后，须在新盘重新测两款程序和万图目录，再在同一次开机中单独开始完整八小时测试。宿主仍每五秒采样，监测开发盘的 15 GiB 余量。新组名同时用于驱动、画面、宿主采样与来宾前后检查。保留旧组，不跨组拼接。

### 复核第 35 批同机性能

本节只复核换盘前的首次测量。先核对原批实装、内核、四核与 8 GiB 配置、两套样本和屏幕尺寸。`bench-real-35a` 存放宿主采样与来宾前后检查。依次复查同名前缀下的 `-gallery`、`-imv`、`-large` 三组和单列的 `scan-real-35a`。两款程序各有 30 次启动、240 次翻图。对照延迟枚举前后两张原图，查验状态栏数量、文件名、主体颜色和细线。

复核组 `arch-35j` 保留两台机器的初装记录和离线手册演练。44 组计划的 SHA-256 为 `c0f878a8566b4855779d60c496ebacf6737248df57e44c2a00316051cf40ed21`，结果为 `eb3b85a96073f7dbf528b2fd0b0dd0de5dfd1a214f94064b95502d59412a380b`。以下命令只读复核已有资料。

```sh
python3 -B tools/record_performance.py "$LAB" 35 35a
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35j/plan.json" arch-35j --verify
```

复查这一阶段的私有索引时，使用审核提交 `48640b93b949ba8b6a52754875a528d4a57e454c`。在含原件的实验区运行下列命令，再按[浏览器检查步骤](#浏览器复查本地证据索引)打开 `index-arch-35j.html`。页面列出 424 项，其中 420 项有同批记录，445 处引用指向 98 份主要原件。该索引尚无长稳趋势图。

```sh
pin=c0f878a8566b4855779d60c496ebacf6737248df57e44c2a00316051cf40ed21
python3 -B tools/evidence_index.py "$LAB" arch-35j "$pin" --verify
printf '%s  %s\n' 1a6fbed631bf4da9afc1a344b4e96980c91570da88887966eeef8c810bd96fd0 "$LAB/index-arch-35j.html" | sha256sum -c -
```

若重测，按[宿主采样](#windows-宿主采样)与[来宾前后核对](#来宾前后核对)另建完整组。不要把本批的测量、历史短测或中断记录接到长稳计时中。[本批结果和计时口径](TEST_REPORT.md#第-35-批同机性能)

### 复核第 35 批独立复建和离线手册

第二台专机的 `clean-system-35b` 使用[干净系统核对](#复核干净-arch-的安装记录)步骤。八份记录合并摘要为 `fcdb5917ad0cfd2ea55662a44d3c06a840ea019ff66b331c976e1d1af5b67555`。重启后复建和手册实装共用该专机，同一启动，先复建后安装。下列实测组名的后缀指演练轮次。

演练材料由审核提交 `a6a04348256ebbc206fd3c4a921b2d85e5a1112e` 导出，ZIP 摘要为 `88dc94ff1666a258f06dbb1675e08b179a8c4feeb50c792998dafa41b8a27712`。保留两批原件及独立复建的成品。复查时先核对演练目录和原批输入，再执行以下只读检查。

```sh
set -eu
current="$LAB/evidence/candidate-review-35a"
prior="$LAB/evidence/candidate-review-34c"
now=1fb7422a6fe5ce3a953c79696bc62ea36b46721b2721a427a5f8f403d155107a
old=c564184c154dd6c2647e767d5c810d47e9f043be42553cd397c3fab5f9511a70
python3 -B tools/record_rebuild.py "$LAB" 35 35a "$current" "$now"
python3 -B tools/record_guide.py "$LAB" 35 35a "$current" "$now" "$prior" "$old"
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35i/plan.json" arch-35i --verify
pin=1a500a9336f75ecdb0b5a2825f33ed594ec67e36f5ad4964e1fb4d0483ea8368
python3 -B tools/evidence_index.py "$LAB" arch-35i "$pin" --verify
```

`arch-35i` 的 43 组复核计划摘要为 `1a500a9336f75ecdb0b5a2825f33ed594ec67e36f5ad4964e1fb4d0483ea8368`，结果摘要为 `6baf1ad92e8221f167f9749eafff6edfdf80834b55ff778aee2c842644b82b74`。后续计时使用首台专机的原批实装。复建包不能代替这套原件。

联合复核时，工具从复建前的 `before.json` 与手册演练的 `journey/events.json` 首条记录取得交付清单摘要、来宾名称、启动标识和系统包清单。四项必须一致，清单摘要还要匹配计划核准的导出。计划包含首台实装记录时，两台机器的启动标识必须不同。另行核对两台机器的初始安装记录和独立写盘。单独复读一组不能证明两组在同一次启动完成。

最后一条命令在私有目录复验已有的 `index-arch-35i.html`，SHA-256 为 `2efde2ea4a1cefbe9a90a43f8e66b5b0cd13f6b680085354620834d52b2c96f3`。该索引随当时的验收台账保存。请用审核提交 `5452876663e665a1506f494a8dac374c757f83d0` 的干净副本复查，避免混入后来补测的性能记录。

### 复核第 35 批断连与四次登录

`arch-35h` 共 41 组。计划摘要为 `5f131ac336339c558a1059a5428b0080cb5ebf734f995e5018d530417dbbd5ec`，结果摘要为 `01c22e8ead33d05e09adcc49e9c4b8a79588d0d7f24239c0d0b9680fc9047645`。下列 KMS 命令的 `35a` 和 `35b` 分别代表普通与外盘离线两组登录，均在首台专机上采集。复建用的第二台干净系统另有独立的安装记录。

```sh
python3 -B tools/record_disconnect.py "$LAB" 35 35a 35a
python3 -B tools/record_kms.py "$LAB" 35 35a 35b
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35h/plan.json" arch-35h --verify
```

另对照设备消失和重新挂载的记录、四次登录的原始画面、退出键前的进程状态和退出后的日志。自动叠卡仍有缺口。复测时分开截取恢复后与手动叠卡后的画面，保留第一次恢复时的布局。

### 复核第 35 批组件中断

`arch-35g` 的 39 组记录包括三次不同阶段的正常关机与离线重启。计划摘要为 `3224539b9cce404c186d8aa2c4d3269dfe2bf2083f5266a1777a2476f614c974`，结果摘要为 `187f85295a807bff283050b1e029ecb60bfb6a840ce4018406588c8a21caf224`。先核对第三次开机的宿主网络参数、来宾原始网络与仓不可达记录，再核对三次应用恢复画面和安装计数。

```sh
python3 -B tools/record_restarts.py "$LAB" 35 restart-35a-15-desktop restart-35a-16-desktop restart-35a-17-desktop
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35g/plan.json" arch-35g --verify
```

### 复核第 35 批迁移与会话恢复

`arch-35f` 增加 `migration` 和 `volume`，共 38 组。计划摘要为 `770a6a59f6f2896ddb32e52d38d3667fe2ed286d5ec15e70efcf8e655fce49dc`，结果摘要为 `a46375fca9f479a312ca3153696a9861847663a9e2d58edfb8baa8e112f5db09`。旧库的前五步和末两步已在两次启动中接续完成。保留七份回执、保存与恢复两个桌面会话及原始截图。复核过程只读，不要在原资料上重复采集。

```sh
python3 -B tools/record_migration.py "$LAB" 35 35a
python3 -B tools/record_volume.py "$LAB" 35 35a
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35f/plan.json" arch-35f --verify
```

### 复核第 35 批三方联动和低内存

`arch-35e` 在独立桌面基础上增加三方浏览、特殊文件名、登录与文件变更、标记及大图，共 36 组。计划摘要为 `4c03d37e748fe1ea37affcc3e9a4d05364a26f60d890bd9ee0fb86445376e3a5`，结果摘要为 `a649b95f4229d0d67291f14e8f45293a3983adc1fb60887ae85785a1aa8d4acf`。本批专用的 Harbor 输入组为 `07`，封存的旧版输入保留在 `06`。两组不能互换。Mirror 仍用 `01`。对应版本见[实装联动](INTEGRATION.md#第-35-批实装联动)。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35e/plan.json" arch-35e --verify
```

### 复核第 35 批独立桌面操作

`arch-35d` 包含安装、独立桌面、格式、写入和组件的 31 组证据。计划的 SHA-256 为 `c22a9e39160474383528837c244c338b9cd734f44c3d9b488f56299450d8036a`，结果摘要为 `418bf3bf781d4ded55bcdb9ce43f06e5f5e0ca71e54eaf783514a9da3442a061`。在与计划相符的审核提交，使用支持 AVIF 的 Pillow、FFmpeg 和原始实验资料执行以下命令。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35d/plan.json" arch-35d --verify
```

旧库迁移按下文的七步复查。测试组用 `35a`，第 32 批只执行第一步，后续六步使用完整的第 35 批。前五步应来自同一次系统启动，最后两步来自同一台专机的下一次启动。保留原始数据库和回执链。

### 复核干净 Arch 的安装记录

在专用测试机首次启动时单独记录启动标识和 `pacman -Q` 清单。安装前先审阅软件源、签名策略和完整的系统升级计划，分别保存清单与计划的 SHA-256。安装日志采用英文、无进度条的完整输出。完成后再取一次系统清单。保留原始文件和失败尝试，禁止用其他机器的记录补齐。

在私有实验目录中准备好这批的 `BUILD.json`、13 个原包和配套的 `core.db`、`extra.db` 后，从审核工作树运行下列命令。将 `seat` 设为实际采集代号，例如 `35a`，将 `snapshot` 设为两份数据库所在的子目录名。`boot_id` 取自来宾安装前另存的启动记录，`build_sha` 取自经审核的构建清单。其余两个摘要来自安装前的审阅记录。启动标识及原始记录仅留在私有实验目录。

```sh
python3 -B tools/record_base.py "$LAB" "$seat" "$LAB/cache/$snapshot" \
  --proof "$build_sha" --baseline "$baseline_sha" --plan "$plan_sha" --boot "$boot_id"
```

工具读取 `evidence/clean-system-<代号>` 中的 `boot.txt`、`preflight-real.txt`、`baseline.txt`、`policy.txt`、`sync-preview.txt`、`plan.txt`、`install-03.log` 和 `completed.txt`。它核对实际下载清单、安装与升级顺序、事务完成情况，以及全部系统包的版本与架构是否匹配各成品包的 `.BUILDINFO`。摘要只覆盖上述八份记录。复核不运行安装命令，不能替代 pacman 当场验签、独立复建或实装测试。

对两台独立安装、分别重启的专机，先用上述命令逐台复核，保留各自输出的 `receipts_sha256`。在已有 `installed`、`rebuild` 和 `guide` 三组的私有计划中加入 `provisioning`，以本批两个专机代号为键，以两份独立审阅的摘要为值。不要在复读时用当前文件重新生成期望值。

`qualification.py` 按计划重新读取两组各八份文件，比较两台机器完成安装后的清单与复建时的清单，并确认复建记录来自第二台机器。两次初装、首台实装取证、第二台复建共四个启动标识应各不相同。复建与手册操作仍须同一次启动。旧计划没有这一字段，只保留原检查范围。摘要用于核对记录是否变动，专机是否使用独立写盘仍需检查虚拟机启动记录。

第 35 批两台机器的基础清单 SHA-256 均为 `8abb0ddb46ef731890b05c6431b2ea7471a7a6d04e981d968ac3968301878b6b`，安装计划均为 `30361ff9fa0ed53c4b2746166ada5ea308217195b274ca121e7e810e68ef8ee6`。含两台机器初装回执的 43 组计划 `arch-35ix` 的 SHA-256 为 `0d2f93df84ab0054354dd74c50a5480ac640c3b9afd9772d34b2925cb07ee8b1`。在私有实验目录确认计划摘要后执行以下命令。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-35ix/plan.json" arch-35ix --verify
```

## 第 34 批升级与子卷验证

本批源码 `bcc9e2ae043ed958f610c7dcccb5fd8df130bb38`。同批安装包完成 44 组复核。用支持 AVIF 的 Pillow 和对应的 FFmpeg 重新读取现有证据时，执行下列命令。新采集的证据单独建立计划，保留早期记录。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-34i3/plan.json" arch-34i3 --verify
```

要在本机按验收编号查原始记录，可在与计划对应的审核提交中执行下列命令。先从已核对的记录取得计划摘要。工具复读原始记录、比对分组结果与本批台账，再在实验目录生成 `index-arch-34i3.html`。同名文件已有时只执行第二条复验命令。台账或核验工具更新后，旧索引请用原审核提交复验。

```sh
pin=6ba31c576a52fbdc02f7182d1fd20a13f8c601a9fb35a05571a7140c115264b0
python3 -B tools/evidence_index.py "$LAB" arch-34i3 "$pin"
python3 -B tools/evidence_index.py "$LAB" arch-34i3 "$pin" --verify
```

索引保留跨组检查的两份记录，列出各次重启和迁移的回执，并核对格式矩阵的 JSON 键。点击链接只打开主要记录，相关画面和其他输入仍按原层次留在实验目录。索引与原始材料仅供本机复核，不要加入交付包或公开仓库。[第 34 批交付复核](TEST_REPORT.md#第-34-批交付复核)单列两项人工审阅。DEL-05 已确认材料可追溯，DEL-06 阻塞。本批 412 项通过、7 项阻塞、5 项未测，禁止稳定版放行。长稳重跑后须用新计划同时复核两项，保留本次的 44 组原件与索引。

计划含已复核的正式长稳组时，索引另绘制进程树内存。曲线按单调时钟显示混合阶段的每个采样点，排除开始前及结束后的空闲阶段。各段圆点只比较相同缓存量下的样本，点开明细可查看样本数、内存范围及线程和句柄中位数。总报告还包含启动和空闲回收期间的读数，两处采样数和峰值可能不同。不要用曲线替代原始日志和退出检查。

第 34 批与第 33 批间的合成资料回退和重装、第 32 批升级七步、图形会话跨启动、三次安装中断重启、设备、低内存、大图和网络中断都已核过。KMS 采用复核工具 `329ef10` 的采集脚本，按顺序传入常规组 `34a2` 和独立外接介质组 `34b2`。首轮不含注销前进程记录的原件只作排查。重登后自动叠卡、拍摄时间顺序、跨应用标签与收藏、Sky Linux 的缺口见[联动矩阵](INTEGRATION.md)。

用 `python3 -B tools/record_kms.py "$LAB" 34 34a2 34b2` 核对四次独立登录。第 34 批键盘助手在松键后才回执，应用可能先处理按键。原件按对话框截图、Tab 回执、驱动固定等待的 350 毫秒和下一次确认结果确定范围，无法反推出按键按下的精确时刻。新版驱动额外记录写入按键指令前的单调时钟，下一批起每个按键都需要这个时间。复核两扇窗口时按各自请求号和照片位置核对加载、绘制和截图，离线失败不得有对应绘制。仍需复看对话框和合成器日志。

独立复建和指南演练已完成。44 组计划摘要为 `6ba31c576a52fbdc02f7182d1fd20a13f8c601a9fb35a05571a7140c115264b0`，其中 `exports` 固定了两份演练材料。两台机器共用的是经过独立校验的源码和交付输入。复建包、原包和浏览器的原始记录分开保留。回退仅用隔离样本。以下命令不执行安装。

```sh
set -eu
current="$LAB/evidence/candidate-review-34c"
prior="$LAB/evidence/candidate-review-33a"
now=c564184c154dd6c2647e767d5c810d47e9f043be42553cd397c3fab5f9511a70
old=87ede8cb0bc61bd74d4918551b10f03b626ed28be9782e68efeadc899ff93311
python3 -B tools/record_rebuild.py "$LAB" 34 34c "$current" "$now"
python3 -B tools/record_guide.py "$LAB" 34 34c "$current" "$now" "$prior" "$old"
```

四项性能测量按 Gallery、imv、万图目录、暂停枚举顺序完成。复核用 `python3 -B tools/record_performance.py "$LAB" 34 34a`。上次宿主采样因开发盘余量不足而中断，`soak-full-34a-r2` 已排除。确认资源充足后，在同一台实装专机以新组名从头运行八小时。恢复时先核对原进程、启动标识、宿主采样、来宾日志及记录时间。不并行测量，不将中断前后的结果拼接。以下为复现流程，已有组名不得重用。

宿主的 `host.json` 记录专机代号 `seat`、本次启动标签 `tag`、进程号及 `probe: false`。把进程创建时间分别记为十进制字符串 `startedFileTime`（Windows FILETIME，100 纳秒单位）和 `startedUtc`（UTC，截断到微秒）。两者换算后须一致。监控开始时间 `utc` 必须在进程启动与首个样本之间。试采数据单列。每组的 `host.csv` 是独立普通文件，不能链接到其他组。

基准和长稳在同次开机时，核对上述启动信息和来宾内存完全一致。核对来宾根分区和非旋转系统盘，设备列表须与基准环境一致，允许磁盘用量变化。宿主样本要覆盖实际任务起止，等驱动正常结束并取得之后的样本再停止采集。

新采样器在 `host.json` 中另存 `storage`，用专机代号和实际承载来宾的物理盘标识计算 SHA-256。该摘要只留在本机复核目录，不写入原始硬件标识。请确保采样根目录中的 `vm` 正是本次启动的工作目录。如果中途正常重启，基准与长稳须有相同的专机代号和存储摘要。仅有一边提供摘要或两边摘要不同时均拒绝配对。历史记录两边均无摘要时，只能复核同一次启动。不要事后补写摘要。[换盘后的核对结果](TEST_REPORT.md#第-35-批更换-ssd-后的同机性能)

### Windows 宿主采样

从复核源码根目录运行以下命令。离线包中的脚本在 `verification/review.tar.gz` 里。在 Windows 的独立 PowerShell 7.2 或更新版本窗口使用 `tools/sample_host.ps1`，它只观察已启动的 WHPX 专机。运行 `pwsh -NoProfile -File tests/test_sample_host.ps1` 可以先检查参数和本机计数器。Linux CI 只检查参数和时限。

实验目录应位于本地 NVMe SSD。指定已复核的实验目录、QEMU 可执行文件、专机代号和启动标签，均取自当前运行的启动记录。启动标签格式为 `whpx-` 加批号和两位序号。工作目录为实验目录下的 `vm`。命令行须能对应以下记录。

- `vm` 下有本次启动写入的 `<启动标签>.pid`、`gallery-clean-<专机代号>.qcow2` 和同名只读 ISO。另有三个 `logs/<启动标签>-{serial,error,out}.log`。
- 4 核、8192 MiB、q35、WHPX、无用户配置，使用带专机代号的 SCSI 系统盘。采样器会核对进程路径、创建时间、专机名、QMP 管道、串口和磁盘参数。具体拼写见 `Assert-GalleryLaunch`。不得用其他机器的进程或记录顶替。
- `bench-real-<专机代号>` 和 `soak-host-<专机代号>` 可附加未用过的轮次后缀，写入 `evidence`。短探测用 `probe-<专机代号>`，写入 `tmp`，须在 90 秒内正常结束。以上目录事先建好，组目录由采样器独占新建。

下面的环境变量仅用于传入本次参数。`GALLERY_RUN` 是完整组名。提前在同一私有实验窗口记录本轮停止标识，便于在第二个窗口使用。用完后勿把实验路径和原始日志加入仓库。

```powershell
. ./tools/sample_host.ps1
$lab = $env:GALLERY_LAB
$tag = $env:GALLERY_LAUNCH
$vmId = [int](Get-Content -LiteralPath (Join-Path $lab "vm/$tag.pid") -Raw)
$launch = (Get-Process -Id $vmId).StartTime.ToFileTimeUtc()
$marker = [guid]::NewGuid().ToString('N')
Write-Output $marker
$sample = @{
    Lab = $lab
    Qemu = $env:GALLERY_QEMU
    Seat = $env:GALLERY_SEAT
    Tag = $tag
    VmPid = $vmId
    StartedFileTime = $launch
    Run = $env:GALLERY_RUN
    StopToken = $marker
}
Start-GalleryHostSampling @sample
```

收到 `READY` 前不启动计时。此时已有两个有效样本。每隔约五秒读取系统累计处理器时间、可用物理内存和剩余可提交内存、专机进程工作集与累计 CPU 秒数、E 盘剩余字节数。不会回填漏采的时刻。E 盘低于 15 GiB、进程身份变动或采样间隔超限时采集会中止，原组不得续跑。

在第二个窗口核对组名、进程号及 `host.json`，把 `$folder` 指向该组的绝对目录，`$marker` 设为首个窗口显示的标识。待驱动退出、采集完 `guest-after.txt` 且最新宿主样本覆盖退出时刻后，执行下列命令。等到首个窗口报告 `STOPPED`，再用对应复核器读取原件。正常停止采样不会关闭来宾。

```powershell
[IO.File]::Open((Join-Path $folder ".stop-$marker"), 'CreateNew', 'Write', 'Read').Dispose()
```

### 来宾前后核对

每次计时前后各采集一次，分别存为 `guest.txt`、`guest-after.txt`。从宿主把下列命令的标准输出与错误输出一起保存到新的私有文件。由同一台专机的普通账号在测试样本所在的主目录执行。检查退出状态，保留原始行序，不补填字段。

```bash
set -euo pipefail
export LC_ALL=C
date -u
uname -r
id -u
cat /proc/sys/kernel/random/boot_id
nproc
head -1 /proc/meminfo
df -h /
lsblk -d -o NAME,ROTA,SIZE
cat /usr/share/doc/sky-gallery/SOURCE_COMMIT
mapfile -t names < <(pacman -Qq | grep -E '^sky-gallery(-[a-z]+)?$')
[[ ${#names[@]} == 13 ]]
pacman -Qkk "${names[@]}"
pacman -Q sway gtk4 imv grim wtype python-pillow
sha256sum fixtures/photos01/manifest.json fixtures/large01/manifest.json
date -u
```

复核时，两次检查必须覆盖实测时段，内核、开机标识、源码、13 包检查、工具版本与两份样本摘要要一致。允许磁盘占用变化。长稳另从本次操作的输入记录重算大图清单摘要。早期没有专机编号和大图摘要的单次检查只用于复读历史材料。

第 33 批因 U6-20、U6-21 和 PKG-07 停止放行。第 33 批可识别新版目录身份，只能在隔离机上用新建的合成图库做整批升级、退回和重装对照。第 32 批单独用于验证旧图库升级。不要让它访问用新版建立的资料。请保留各轮的构建、签名、数据库和原图。不要用开发副本或手工修改数据库来补齐实装检查。

在独立的 Arch Btrfs 专机核对第 32 批原包、签名和版本。至少实装核心与常规图像。用同一份新源码中的采集器和一个未用过的组名。以下示例由专机上的普通测试账号执行，`runs` 为已有的私有测试目录。每步检查退出码，任一步失败即保留原组。

```sh
set -eu
umask 077
export GALLERY_TEST_GUEST=dedicated
capture() { /usr/bin/python3 -IB tools/migration_check.py 34a "$1"; }
capture seed
```

同次开机按已核准的包清单安装完整目标批次。独立核对全部 13 个包、源码标识和落盘文件后，用同一账号和工作目录继续。

```sh
capture partial-same
capture finish-same
capture partial-reboot
child="$HOME/runs/migration-profile-34a/nested/photos/volume"
btrfs subvolume create "$child"
chmod 700 "$child"
capture nested
```

正常关闭专机，从原虚拟盘启动，回到原源码目录。不要重建图库。

```sh
set -eu
umask 077
export GALLERY_TEST_GUEST=dedicated
/usr/bin/python3 -IB tools/migration_check.py 34a finish-reboot
/usr/bin/python3 -IB tools/migration_check.py 34a finish-unproven
```

把整个 `migration-real-34a` 目录按原层次传到私有证据目录。复核端保留两批经审查的原包及包审核记录，执行 `python3 -B tools/record_migration.py "$LAB" 34 34a`。在验收计划中写入 `"migration": ["34a"]`。七个步骤须来自同一来宾、一次升级和两次开机。逐项比对标记、库内离线行、子卷身份、原件与替换件，再单独复查图形会话的 `volume` 组。

## 第 33 批实装验证记录

第 32 批在正常关机后误判 Btrfs 原目录和会话，停止放行。历史汇总未包含这次失败，见[独立复现](TEST_REPORT.md)。先用 `PYTHONPATH=tests python3 -B -m unittest test_volume_identity test_resume test_catalog` 检查稳定身份、旧键升级、快照隔离与中止回滚。用两个不同启动标识的普通账号图形会话复查新包，保留原图、目录及文件身份、会话、数据库、按键和画面。旧键不匹配时保留原记录，禁止用相同文件名或内容推断所有权。

第 33 批已在干净的 Arch 来宾构建并安装 13 个包，全部使用新目录和同批摘要。旧批记录只复读，重放原计划时使用该次记录对应的工具版本。正式性能和八小时长稳必须留给同一套新包。两个阶段的宿主采样分别完整覆盖来宾任务。

最后一次同批汇总 `qualification-arch-33e` 包含 30 组。使用登记时的工具和原始 421 项定义复读，三处单独复现的故障另见测试报告。需要支持 AVIF 的 Pillow、FFmpeg 和对应的 Arch 快照。新记录以新的计划名存放，先核对原包、手动复看画面，再重放新计划。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-33e/plan.json" arch-33e --verify
```

已完成本地授权、回退取消和两名用户的偏好检查。保留 `auth-real-33a/system.txt`、`rollback-real-33a` 以及 `tx-33a`。M3-09 仍须设备实测，M4-15 至 M4-17 仍须系统重启，PKG-01 和 PKG-02 仍须独立复建。对端安装前先完成独立打开流程。

### Btrfs 系统重启专项

在装好同批包的专用 Arch 来宾，以普通账号打开分辨率为 1920×1080 的独立 Wayland 测试会话。下面的两段命令使用同一个新标识，分别保留会话和原始资料。仅使用自动生成的两张样图。先运行保存阶段，确认退出状态和截图，核对数据库、会话和原图。不要复用已有测试目录。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/volume-save-real-33a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/volume_journey.py save 33a
```

保留同盘的 `volume-profile-33a` 及第一轮记录。正常关机后重新启动同一来宾，核对安装包清单未变、启动标识不同，再运行恢复阶段。该操作只在专属样图目录中调换合成文件，另存旧首图。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/volume-restore-real-33a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/volume_journey.py restore 33a
```

取回两轮的会话日志、版本、输出和整个 `journey` 目录。使用支持对应 PNG 解码和 SQLite 内存反序列化的环境，运行 `python3 -B tools/record_volume.py "$LAB" 33 33a`。复看两次确认、标签、原大画面和拒绝替换图的提示。计划参数为 `"volume": ["33a"]`。重试须更换两轮标识，不能跨资料组拼接。第 32 批的失败来自直接调用实装模块，尚无该组图形记录。

## 第 32 批整理图片专项（历史）

第 31 批不再放行。读写失败及双窗冲突的复现与修复见[实装验证记录](TEST_REPORT.md)。第 32 批原包已从 `e4bca66c6e1a6e159303ad2c7eb56bf4ff9ae727` 构建，包含 `e2bdb00` 的修复和整理专项脚本。首装和独立复建用了两套干净的 Arch 系统。新批所有流程需实装重跑，不得把旧批通过项累加。

下面是本批已完成的取证命令。复查原件时直接使用下文的读取器。重新取证须换用新组名和空白用户资料，原路径不可复用。安装同批完整包后，在独立来宾以普通账号执行。脚本在两张合成图的临时图库中模拟只读和关联写入中止。核对错误提示、勾选、保留的名称和重试结果。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/organizer-real-32a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/organizer_journey.py "$run/journey" --installed
```

保留会话日志、桌面信息与整个 journey 目录。可用 `python3 -B tools/record_organizer.py "$LAB" 32 32a` 复查两张原图、四次截图、已安装模块摘要、事件次序和最终图库。向新计划添加 `"organizer": ["32a"]`。若只做开发目录演练，请单列为开发验证。

历史计划为 `qualification-arch-32i/plan.json`。41 组中 transfer 使用 `32b`，生命周期使用 `["31", "32a"]`，KMS 使用 `["32a", "32b"]`。写入、设备、联动文件及断连组的各项参数均使用 `32a`，保留布局与中文打开的人工复查标识。在原证据环境运行下列命令可复核当时的 398 项通过、6 项阻塞、14 项未测。测试时需要支持 AVIF 的 Pillow 和 FFmpeg。

```sh
python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-32i/plan.json" arch-32i --verify
```

复查不要遗漏 properties 的独立配置和 store 的中断文件。中文打开流程保留 Linux 文件名语义，分别检查文件管理器及画廊的截图。只在外部程序尚未安装的环境核对独立运行。两套开发包的生命周期、[实装联动](INTEGRATION.md)及设备断连流程已复读。第二套系统已完成独立复建和离线指南演练，两组记录均使用 `["32a"]`。保留计划中两份导出目录和各自的[清单摘要](TEST_REPORT.md)，避免用后续版本替换演练材料。

重启验证已完成。按顺序复读 `restart-32a-15-desktop`、`restart-32a-16-desktop` 和 `restart-32a-17-desktop`。保留第 15 组的客户端退出记录、第 16 组的偏移和请求、第 17 组的整机离线回执。原始请求、包事务及重启后的图形会话要能相互核对。

该批只在两核来宾完成取证演练，未进行正式基准和长稳。正式验证须使用 4 vCPU、8 GiB、SSD 和 1920×1080 Wayland 会话。先验证宿主余量和采样完整性，再完成 Gallery 与 imv 对照、万图目录和延迟枚举。基准和八小时长稳共用同一套 12 MP 样本，分别采样。先检查短时混合演练的画面和回收情况。正式测试期间不得在同一来宾运行其他任务。

## 第 31 批历史验证入口

已用 `dd5230be2d186c8b9adbcae2f9f3dccf4991fb14` 构建，历史包摘要见该批的依赖锁定表。在新装 Polkit 的隔离桌面，若授权失败，可先核对 `polkit-agent-helper.socket` 和系统包完整性。第 31 批在构建前正常重启后，原服务自行就绪。

从 `qualification-arch-31j/plan.json` 新建后续计划，保留原目录及 40 组来源。该次复读为 396 项通过、6 项阻塞、14 项未测，仍不可放行。保留真实客户端输入，并先核对[联动记录](INTEGRATION.md)中的版本和限制。布局及打开两组已人工核对，标识均为 `31a`。生命周期使用 `["30", "31a"]`，写入使用 `["31a", "31a"]`。先核对旧包和新包的每个摘要与签名，保持活动测试仓指向新批。仅在专用来宾和合成用户资料中执行 `arch_lifecycle.py "$run/journey" 31 30`，不得把旧版作为日常回退建议。

设备断连使用 `["31a", "31c"]`，四次 KMS 登录用 `["31a", "31b"]`。重启按顺序指定 `restart-31b-15-desktop`、`restart-31b-16-desktop` 和 `restart-31b-17-desktop`。独立复建与离线指南均使用 `["31b"]`，导出清单摘要见[实装验证记录](TEST_REPORT.md)。首轮 `guide-real-31a` 在安装前中止，勿把它与后续完整记录拼接。

下一组为正式基准和长稳。使用安装了 13 个原包的专用系统、同一套 12 MP 样本及独立宿主采样。核对 4 核、8 GiB、NVMe SSD 和显示模式后，依次测试 Gallery、imv、万图及延迟枚举。先看短时演练的图片和完整日志，再开单次八小时测试。跨批表中 PERF-01 至 PERF-08 和 M2-14 的历史行不得计入本批。每组证据用新目录。暂时缺少对端或发行版时保留阻塞状态。

宿主 `host.csv` 使用 UTF-8，列名为 `UTC,Load,FreeMB,FreeCommitMB,VMBytes,CPUSeconds,SpaceE`，每列恰好一次。时间写为 ISO 8601 的 UTC 时刻，保留 `Z` 或 `+00:00`。负载是整数百分比，物理与提交余量按 MiB 记录，虚拟机工作集和开发盘余量按字节记录，虚拟机进程累计 CPU 秒数不得倒退。无效行和空行会中止复核。保留失败原件，排查采样源后另开一组，不补写或删行。

新增 SAFE-50 至 SAFE-52 后共 416 项。第 30 批确认期间换入同名目录的两次复现均误建索引，禁止用该批处理私人图库。新包复测使用四个独立的 Wayland 会话和四份新资料。以普通账号在专用来宾的对应源码目录执行以下命令，标识须与本轮取证目录一致。

```sh
export GALLERY_TEST_GUEST=dedicated
for group in scope-manual scope-favorite compound tiff; do
    run="$HOME/runs/$group-real-31a"
    case "$group" in
        scope-manual) set -- tools/scope_journey.py "$run/journey" --installed ;;
        scope-favorite) set -- tools/scope_journey.py "$run/journey" --installed --favorite ;;
        *) set -- "tools/${group}_journey.py" "$run/journey" --installed ;;
    esac
    dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B "$@" || exit 1
done
```

逐组保留两个会话日志、版本、显示信息及整个 journey 目录。用 `python3 -B tools/record_scope.py "$LAB" 31 31a` 和 `python3 -B tools/record_compounds.py "$LAB" 31 31a` 核对安装、事件、图像及附件，复核环境需支持 SQLite 内存反序列化和 FFmpeg 软件解码。汇总计划使用 `"scope": ["31a"], "compounds": ["31a"]`。本机检查需要另看提示内容与截图。历史汇总须用当时的审核源码及锁表复读，不能覆盖原始记录。

第 30 批在首次绘制时触发延迟加载断言，原始记录见 [实装验证记录](TEST_REPORT.md)。在新的专用 Arch 来宾中构建并安装包含 `147f148` 的完整批次。先用 `tools/photos.py` 生成 12 幅 4000×3000 的合成图，再在独立 Wayland 会话执行 `tools/load_journey.py "$run/journey" --installed --photos "$HOME/fixtures/photos01"`，确认首次绘制前未导入组件管理、早期格式提示可恢复、慢枚举不挡首图、连续切图不覆盖当前结果。仍须覆盖已有中断记录的正常恢复。

## 第 30 批历史验证入口

第 29 批已停用，保留失败记录。新批须包含 `f0c5f86` 的暂停修复、`cf3b0e0` 的宿主磁盘检查、`b0ecd5a` 的系统缓存读取与 `830a260` 的复合 JPEG 保护。先对照 [实装验证记录](TEST_REPORT.md) 检查计划、构建与实装摘要。保持 pacman 缓存原有权限，在独立的 Arch 账号中优先执行 `transfer_journey.py`、`arch_faults.py --desktop`、`system_journey.py`、`module_journey.py` 和 `compound_journey.py --installed`。末段暂停后在继续前不得发生安装，错误签名须显示 M-SIGN。核对单张 JPEG、复合 JPEG、静态副本三幅画面及原附件所有视频帧。

构建和交付目录使用全新批次标识，复建使用独立的干净来宾。性能与长稳期间每个宿主样本的开发盘余量应至少为 15 GiB。其余性能目标和连续计时要求不变。旧版联动、性能与长稳记录不能替代本批结果。

若 Polkit 登录失败，先保留该次输出，核对系统包完整性、登录席位和认证服务。第 30 批首次登录时，系统包提供的 `polkit-agent-helper.socket` 尚未激活。只在隔离来宾中启动原套接字，再以相同安装、相同版本进行全新本地登录。不要给辅助程序添加 setuid 位。全新安装及重启后的默认行为另验。

重登必须完整保留拒绝、授权、重试、卸装、重装以及两个用户偏好的记录。复读命令为 `python3 -B tools/record_modules.py "$LAB" 30 30a --desktop --auth-run 30c`，汇总用 `"modules": ["30a", "30c"]`。第二个标识只选择整组授权会话，不能拆分事件或单独替换用户设置。未重登时只传原标识。组件的动画 AVIF 复核需要支持该解码器的 Pillow。

## 第 29 批历史入口

从包含组件回调、样本核验、偏好恢复及对话框定位修复的同一提交制作全部包，使用新证据目录。先在干净 Arch 完整升级、构建、审核、实装，再复测 `transfer_journey.py` 和 `system_journey.py`。核对日志无回调异常，故障撤销后原包及用户选择完好。安装对端前后记录默认关联，检查三方程序的包归属、源码和二进制摘要。运行 `session_journey.py` 时须读到两次字节文件名的申请与绘制。运行 `peer_marks.py` 时用真实键盘焦点确认复选框，不直接更改对端数据库。

## 第 28 批失败现场

`be01137c1e4245b3f7fa539978d1108bbd1294f1` 的 0.1.0-28 在组件重试时出现后台回调异常。先查 [实装验证记录](TEST_REPORT.md)、[依赖摘要](DEPENDENCY_LOCK.md) 与 `transfer-real-28a/test.log`。异常前的记录可用 `python3 -B tools/qualification.py "$LAB" "$LAB/evidence/qualification-arch-28d/plan.json" arch-28d --verify` 复读。修复后用新批次独立构建并优先运行 `tools/transfer_journey.py` 验证 HTTP 503、手动重试、暂停、取消及续传。切勿向已完成的证据目录写入或跨批继承结论。

第 27 批及以前的运行代码不用于真实用户资料。第 28 批需同时复验混合多选、切图后迟到的图库请求、收藏确认、原始文件名字节和 Harbor 跟随。构建前请核对源码号与打包输入，安装后再运行各项实测。历史记录不能代替当前版本的证据。

执行 U1-14 与 SAFE-49 时使用独立 Arch 来宾和普通桌面账号，装好同批核心、常规图像及编辑组件。每次选择新的证据目录。程序会新建独立临时相册，仅在其中给两张合成图改名。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/selection-real-28a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/selection_journey.py "$run/journey" --installed
```

把该次会话的输出、版本、日志及整个 journey 目录保存到证据区。复核时执行 `python3 -B tools/record_selection.py "$LAB" 28 28a`，汇总配置使用 `"selection": ["28a"]`。查看预览、确认和完成的截图，核对两个方向的内容、改名范围及未选文件。开发态可去掉 --installed 并在隔离显示上运行，不计入实装。

I3-11 需要同批 Gallery、Harbor r14 和 Mirror 安装包。使用独立登录中的普通用户，保持默认键位。不要把带特殊字节的原始目录展开到不支持这些字节的文件系统。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/peer-names-real-28a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/peer_names_journey.py "$run/journey" --installed
```

保留来宾原始目录。复制会话输出、版本、日志和完整的 journey 目录，后者已按安全名称保存 30 份输入和原始名称的十六进制值。运行 `python3 -B tools/record_peer_names.py "$LAB" 28 28a`，汇总用 `"peer_names": ["28a"]`。核对截图中的搜索列表、确认对话框、逐次选中行与图片、越界提示和退出跟随状态。

当前版本用于开发测试。验收表与一次性开发检查分开记录，表中未测项不代表通过。

- 在 Linux 运行 `bash tools/check.sh`。图形检查需独立显示和临时证据目录。
- 按 README 从具体提交制作包，在独立 Arch 系统运行 `makepkg`。记录源码提交、各包摘要、桌面与渲染后端。
- 用普通用户从应用菜单启动，核对正确画面、错误提示与恢复。对已安装的每个组件执行样本验证。单独检查真实授权流程与包管理器故障恢复。
- 运行 `python3 tools/acceptance.py --check` 核对验收表。原始日志、图片、设备信息、临时签名仓及其密钥均留在隔离环境。

## 特殊文件名复测

第 26 批已复现选中项和显示图片不一致。仅用隔离目录中的生成样图演练。第 27 批起增加 U1-13、U6-15 和 SAFE-48。请让临时目录位于支持原始字节名称及可靠文件身份的 Linux 本地文件系统。应用本身接收真实文件名。证据目录只留按序号命名的测试副本和各文件名的十六进制字节。

在专用 Arch 测试机全新会话中，使用同一批的核心、常规图像、编辑、图库和信息组件。以下组名仅为示例，请选尚未用过的目录。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/filenames-real-27a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/filenames_journey.py "$run/journey" --installed
```

保留原始会话输出、版本及整个 journey 目录。将该次运行的目录存入证据区，执行 `python3 -B tools/record_filenames.py "$LAB" 27 27a`。核对屏幕照片和面板、复开的副本与所有原件。汇总时在 runs 使用 `"filenames": ["27a"]`。另在 session_journey 中实测双登录拒绝及同登录复用。独立 X11 的开发验证去掉 --installed，不能代替这两项 Arch 实测。

开发验证曾在 0.1.0-3 的实装包上运行 12 个组件探测、47 组格式测试和四个 Wayland 画面检查。此结果仅适用于该构建。0.1.0-4 与旧版运行时生成的三份未受管字节码冲突，pacman 拒绝升级，旧包完整。跳过该构建。后续版本禁止助手写入字节码，不分发解释器缓存，不清除现场或强制覆盖。

构建后在干净检出的同一提交执行 `sha256sum *.pkg.tar.zst > packages.sha256`（在构建输出目录中），再从源码运行 `python3 -IB tools/package_check.py 构建输出目录`。需 zstd。逐包复核校验和、版本绑定、文件类型、路径、核心源码、模块清单和入口。此检查不能代替仓库签名校验与实际解码。

编辑流程在独立桌面执行 `python3 tools/gtk_journey.py 新证据目录`。用 `--installed` 验证已安装模块。检查输出原图摘要、撤销重做、草稿保护和批处理。存储故障脚本 `tools/arch_write_faults.sh` 仅限一次性 Arch 测试来宾。Windows 共享目录可能不支持 Linux 原子交换，应在 Linux 原生文件系统上同时验证允许覆盖和安全拒绝。

不同构建的桌面、性能、长稳及包生命周期证据不能混用。请勿在日常系统启用临时测试仓。

## 窗口和偏好

在专用 Arch 会话使用 `tools/layout_journey.py`，参数为新证据目录，验证安装态时加 `--installed`。同一临时配置依次运行五个独立 GTK 进程，覆盖三种窗口行为、各标签的选图及缩放、切换草稿、工具顺序、外观、命令检索、全屏、窄窗、面板尺寸与恢复默认。用 Sway 实际切换到 125%、150% 和 200%，核对输出尺寸、像素及截图。软件合成的高倍率输出不能代表物理高分屏硬件或触摸板实测。

## 图片加载与计时

测试来宾先运行 `python3 tools/photos.py "$HOME/fixtures/perf-01"`。使用专用的无头 Wayland 会话，不在日常桌面发键或取图。示例中的会话和证据目录每次应使用新名称。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/gallery-perf-01"
systemd-run --user --quiet --scope -p Delegate=yes --collect --unit=sky-gallery-bench-gallery-01 \
    dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/benchmark.py \
    "$run/journey" --photos "$HOME/fixtures/perf-01" --viewer installed --starts 30 --flips 240
```

用 `--viewer imv` 在相同配置对照，另取空目录和新的 `sky-gallery-bench-` 开头的单元名。两个查看器依次运行。开发态使用 `--viewer dev`，不登记正式成绩。精确区分进程冷启动与文件页驻留，后者依据 mincore 的实际结果。计时从创建进程或发出按键开始，直到合成器画面中的颜色匹配。全尺寸另查解码尺寸及线条对比度。imv 无内部事件，只记录首次正确画面，不能单独推断其解码时序。分位数用最近秩。匿名管道仅输出数字事件，正常启动不开启。预取命中要求上一请求确已完成该方向的预取，回看缓存单列。

第 33 批起，实装基准需要用户态 systemd 委派的 cgroup v2。每次启动仅将查看器与子进程放进新组，采集器和桌面留在外面。CPU 取 `cpu.stat` 中 `usage_usec` 的差值，包含已退出解码器。RSS 每约 50 毫秒采样并在各次操作边界补采，按进程相加可能重复计算共享页，也可能漏掉采样间的峰值。按纳秒时间核对画面，逐项重算组内 CPU 与 RSS 采样峰值。保留每次启动的 `usage-*.json`，核对计数从零开始、单调不减、最后无人运行且新组已移除。无委派权限时停止该项。旧版进程树计数曾倒退，须用当时的工具复查历史记录，不得套用为本批成绩。

同一会话脚本还可改用 `tools/large_directory.py` 或 `tools/load_journey.py`，保留证据和样本参数，实装验证用 `--installed`。前者创建一万个真实文件核对加载顺序。后者单独阻塞枚举，验证首图、快速预览保护、缩放连续性和连续切换后的最终像素。均需在独立测试用户下执行。

PERF-06 需要两次独立观察。先用 `large_directory.py` 记录正常枚举，核对唯一请求、扫描起止、首帧和 4000×3000 清晰帧。扫描完成时列表从 1 项变为 10000 项，前后绘制的图号不变。正常枚举可能先于首帧结束，不能仅凭这一次推断看图是否在等扫描。再用 `tools/slow_scan.py`，传入新会话的证据目录、同一 `--photos` 及上次会话的 `--large "$run/large"`。它直接使用已安装的程序。分别检查解除阻塞前和枚举完成后的屏幕中心颜色及细线对比度，避免把同色预览算作清晰画面。

## 专业信息与图库

在专用 Arch 来宾中用 `python3 -B tools/large_photos.py "$HOME/fixtures/large-01"` 生成四张 9600 万像素样本。用新的证据目录执行下列命令。开发态移除 `--installed`。此流程只限制一次性用户进程组，依赖可用的用户 systemd 与 cgroup v2。不要在日常桌面执行。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/large-pressure-01"
systemd-run --user --scope -p MemoryHigh=300M -p MemoryMax=1200M \
    dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/large_journey.py \
    "$run/journey" --photos "$HOME/fixtures/large-01" --installed --pressure --idle
```

检查 1∶1 屏幕条纹、方向、平移后颜色、原件摘要、同名替换、并排视区和迟到任务。内核实际限流以 memory.events 中 high 计数增长为准。另行注入 GIO 通知检查缓存回收，不能将后者当成桌面服务主动发出警告。空闲检查要等正常回收周期，画面必须保留。

在独立 Arch 会话中运行 `tools/inspect_journey.py`，加 `--matrix` 指向 `tools/fixture_matrix.py` 的已核验样本。需要 ExifTool、ImageMagick、Ghostscript 的系统 ICC 配置、RAW、HDR 和专业信息组件。检查方向、定位符号、直方图、颜色与透明度、RAW 两条解码路径及 SDR 标识。生成的定位值为合成数据，日志只记断言结果。

`tools/library_journey.py` 使用相同隔离入口，验证拒绝与批准索引、相册、标签、收藏、评分、组合筛选、重复与相似、缩略图和播放器启动。只在隔离证据目录配置临时 FFplay 关联。测试在专属 Wayland 席位拖动两个分隔条，随后用同一配置启动第二个进程，核对面板尺寸、影片缩略图选项、收藏、星级、相册和标签成员。两个进程的证据分别保存在输出目录及其 `reopened` 子目录。两条图形流程验证成品时均加 `--installed`。仅在专用来宾中用 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_media.py` 检查私有挂载空间中的实际卸载、同名替换和重新挂载。内存卷测试与可移动设备测试分别记录。

## 组件与授权

第 26 批起，组件流程还会打开与常规格式共用后缀的 APNG、动态 WebP、多页 TIFF 和动态 AVIF。先保持静态格式开启，核对提示和筛选到的唯一选项，手动勾选后复看两帧或两页。分别对照只允许静态格式和只允许相应变体时的批量导出。保留四份 pair 原件、四份 saved 副本、八幅截图和完整事件。证据宿主需能用 Pillow 读取动画 AVIF，例如带 AVIF 支持的 Pillow 13。安装态必须实测全部四种。

在相同的专用会话入口运行 `tools/module_journey.py`，安装态加 `--installed`。检查格式搜索和降级、空选择返回、取消、开关前后的格式子集、图库资源释放、其他窗口草稿保护。用 `tools/auth_journey.py` 在有本地登录和 Polkit 代理的隔离 Arch 桌面检查拒绝、手动重试、移除和重装。临时测试登录仅由测试环境提供，不能提交、打包或写入日志。需要实际执行的系统命令包括 `pacman -Qkk`，还需对照系统事务记录和实际样本。

开发构建 0.1.0-7 的真实授权流程中，拒绝后版本未变。重试批准后系统仅移除和重装指定组件各一次。安装确认显示命中缓存，核验前未跳过摘要和签名检查。检查普通位图组件、共享依赖、原图、个人选择和实图验证均正常。此记录不能替代后续候选重测。

## 隔离签名仓故障复验

只在本项目的一次性 QEMU 来宾运行。先从同一提交构建、审核、签名并安装核心和 12 个组件，确认临时测试仓在线。以下测试会操作真实的其他位图包，不能与其他系统包任务并发。测试账号必须仅用于此来宾。

```sh
export GALLERY_TEST_GUEST=dedicated
LC_ALL=C python3 -IB tools/arch_faults.py "$HOME/runs/faults-01"
bash tools/arch_profiles.sh
```

`arch_faults.py` 用受控回环 HTTP 传输已签名包，保留系统助手对计划、摘要、签名与包管理器策略的核验。管理员操作由来宾专用的非交互 sudo 执行，实际 Polkit 拒绝和重试单列于 `auth_journey.py`。故障复验包含私有网络、4 KiB 临时分区、包管理器持锁、仅在独立挂载空间可见的测试签名索引、分段续传及模拟助手异常返回。M4-15 至 17 的进程级测试终止发起事务的客户端，再启动新进程核验真实包记录和图像。没有杀死 pacman。这些结果与完整来宾重启分列。每项的 result.json 记录版本、包摘要、阶段、错误码、分段偏移、重试和提交次数。失败时先只读核对包锁、版本、事务日志和上次记录。不得强删锁或盲目重装。

用同一 Wayland 入口运行 `tools/system_journey.py`，在窗口打开时执行外部 pacman 卸载、安装、同版本替换与重装核心。核对安装计划、取消、偏好、重复请求和需重启提示。两个 UID 的偏好检查使用独立目录且不创建持久登录。测试不覆盖 yay 或真实发行版。

## 文件管理器与四格

在专用来宾安装核验过的 Harbor、Mirror 与 Gallery，保留原默认程序。用上文的 `arch_session.sh` 入口在私有 Sway 桌面运行 `python3 -B tools/peer_journey.py "$run/journey" --installed`。依赖实际安装的两个对端、可用的登录会话、AT-SPI、Wayland 工具及 XKB。运行前确认没有其他桌面客户端连接本次专属总线。该流程使用物理键位的虚拟键盘，只连接本轮隔离桌面，禁止在日常桌面运行。

第 26 批起，将三十份合成原件保存在 journey/inputs，另存 navigation.json。逐键记录主格实际聚焦的行和时间、次格方向键与两端按键、绘制序号及画面像素。连同 receipts.json、viewer.json、六张截图、显示协议以及会话开始和结束时的三份程序核对结果一起复制。不要仅导出顶层文件。用 `python3 -B tools/record_desktop.py "$LAB" 26 组名 trip` 复读。旧批没有逐键像素记录，不能沿用为本批结果。

同一入口另跑 `tools/list_journey.py`，验证列表替换、跨窗口编辑保护和另存副本。每轮使用独立新目录。在 Linux 运行 `python3 -B tools/acceptance.py --check` 核对已登记证据，放行条件参见 [TEST_REPORT.md](TEST_REPORT.md)。

## 混合长稳

仅在专用来宾执行。先按上文生成本地 12 MP JPEG 和大图样本，安装并核验同一批包。使用 `--pilot 90` 短测，正式测试去掉该参数。每轮使用新的证据目录，保留进程号和开始时间。不要与同一来宾的安装、重启或其他基准并行。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/mixed-01"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/endurance.py \
    "$run/journey" --photos "$HOME/fixtures/perf-01" --large "$HOME/fixtures/large-01"
python3 -B tools/endurance_report.py "$run/journey"
```

测试驱动导入已安装的 GTK 应用并使用成品解码器，在同一进程中持续运行。方向键经私有合成器发送。每次 12 MP 翻图同时核对画面尺寸、中心色、合成器实际像素与细线对比度。每轮混合动作包含开关标签、跨标签保留草稿、旋转、另存复开和像素核对、停用与恢复组件、查看 9600 万像素图片、损坏图与恢复。单独记录这些动作，不计入有效翻图次数。

`activity.jsonl` 和 `resources.jsonl` 边运行边写入。独立线程每五秒采样进程树，附最近一次界面计数的时间。正式运行至少八小时，目标 11520 次，不能用多个短测拼接。结束后还要检查空闲回收。复核脚本会拒绝中途退出、每分钟缺少采样、缓存超限、步骤错序、导出不符及试跑。试跑只可用 `--inspect-pilot` 查阅。最终须另看八段空闲样本的内存、线程和句柄趋势，人工复核异常和宿主负载，不自动判定无泄漏。

正式长稳可用 `bash tools/arch_endurance.sh soak-full-组名 源码完整提交号 核心版本`。把“组名”换为新的小写字母与数字组合。先在专用测试机上按上述方法分别创建名为 photos01 和 large01 的样本目录，退出已有测试桌面。驱动检查机器、前台终端、UID、进程、包和剩余空间。使用临时服务时，保存服务状态和独立宿主负载，从运行目录的 journey/activity.jsonl 读取进度。中途不要向同一台来宾追加测试、安装、重启或手动回收。

结束后同时核对日志中的 `qualification-exit=0`、两组包完整性结果和工具摘要。用同版脚本离线重新生成报告，核对起止清单和 pacman 记录、每个资源样本中的视频组件版本与未选状态。检查最后一轮编辑像素、触发空闲回收和程序正常退出，再按前述八段样本审查持续增长。任何一次重启、缺段或异常退出都要保留该组，修复后另开完整的一次。

隔离图形会话还可运行 `tools/lifetime_journey.py`，指定新证据目录和 `--rounds 8`。验证安装版时加 `--installed`。每轮检查标签、编辑像素、取消和成功导出、批处理、偏好、组件页，以及空窗口和已打开图片的窗口。最终用弱引用复核关闭后是否仍有存活对象。调用垃圾回收仅用于这一专项检查，混合长稳不会主动回收。

`tools/transfer_journey.py` 仅限临时签名仓和专用 Wayland 来宾。运行前核验核心与全部模块的版本，确保只有本次测试使用系统包事务。它从签名索引取得计划，将下载地址换成来宾回环 HTTP，核验阶段、进度、速度、剩余量、暂停、继续、取消、外部剪贴板读回和真实签名包提交。系统助手仍会独立解析版本并核验签名。该脚本在隔离测试用户下使用 sudo，授权交互用独立的 Polkit 流程验证。

## 逐项读取故障诊断

在上述临时签名仓与私有会话中使用新的输出目录。以下命令会多次重装测试用其他位图组件，请勿在个人桌面执行。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/tx-13c"
LC_ALL=C dbus-run-session -- bash tools/arch_session.sh "$run" \
    python3 -IB tools/arch_faults.py "$run/journey" --desktop
```

在故障子进程内把实际捕获的异常交给已安装的组件页，使用专用 Wayland 键盘激活复制按钮，独立读回并逐字段核对。故障条件解除后由外层驱动发起恢复并复验。该组不模拟管理员批准，使用专有账号的 sudo。实际授权拒绝、重试和安装通过独立 Polkit 会话验证。中断时不会继续创建测试窗口。需另查新进程读到的恢复记录。

将本轮 `journey` 下面的逐项结果、实装标识和画面复制到独立证据目录的 `tx-13c`，另保存 `auth-real-13c`、`system-real-13c`、`modules-real-13c` 和两个用户的 `system.txt`。在证据宿主上执行 `python3 -B tools/record_modules.py "$PRIVATE_ROOT" 13 13c --desktop`。后续构建同时换用新的包号和目录名。不能把两轮回执合并算作一次安装。

## 成品解码检查

在专用来宾运行 `python3 -B tools/raw_samples.py "$HOME/fixtures/raw"` 保存六份指定的 CC0 样本与来源。需要 curl、Pillow、NumPy、dcraw、ExifTool，以及生成图片所用的 ImageMagick、heif-enc、cjxl、avifenc 和 7z。完整输出另占约 330 MiB，来宾与证据宿主均要预留空间。每轮使用新目录。下列命令从已安装路径加载程序。

```sh
matrix="$HOME/fixtures/formats-26a"
out="$HOME/runs/matrix-real-26a"
mkdir -m 700 "$out"
python3 -B tools/fixture_matrix.py "$matrix" --raw "$HOME/fixtures/raw" --generate-only
cp "$matrix/manifest.json" "$out/manifest.json"
python3 -B tools/fixture_matrix.py "$matrix" --installed --output "$out/results.json"
python3 -B tools/format_edges.py "$matrix" "$HOME/runs/edges-real-26a"
```

把 matrix-real-26a 和 edges-real-26a 两个完整目录复制到证据宿主的 evidence 下，包括 pixels 子目录、没有合成图的工程及五种只读归档。第 26 批起，核对 47 对原件和损坏样本、73 份帧或页、六份相机预览及 47 份复开结果。合成图使用完整色块和透明像素核对，相机图由宿主直接从核准的原片中读取机内图像，重新计算显影与预览的亮度相关系数和去均值误差。

在有 Pillow、zstd 和原包的证据宿主运行 `python3 -B tools/record_formats.py "$PRIVATE_ROOT" 26 26a`。原始样本、来源清单和原始测量均留在私有目录，不随包分发。版本、原件与输出摘要须对应同一批。对另一次构建更换全部路径与标识。

## 复核桌面操作

每一组使用新的独立目录，确认已安装包只来自同一个源码提交和构建号。用 `arch_session.sh` 和上面的流程保存原始 `outputs.json`、`versions.txt`、`test.log`、`journey` 到私有证据目录。各组测试代码及命令参数如下。

| 证据组 | 实装操作 |
|---|---|
| edit | `gtk_journey.py --installed` |
| load | `load_journey.py --installed --photos 样本目录` |
| media | `media_journey.py --installed --matrix 格式目录` |
| inspect | `inspect_journey.py --installed --matrix 格式目录` |
| layout | `layout_journey.py --installed` |
| library | `library_journey.py --installed` |

每个脚本在选项前还要传入新的 `$run/journey`。按 `组名-real-轮次` 命名父目录。证据宿主运行 `python3 -B tools/record_ui.py "$PRIVATE_ROOT" 14 14a layout`，核对该轮实际安装标识、进程结束、图像和事件。仅在人工查看浅深主题、键盘焦点与分数缩放截图后，为该组附加 `--reviewed-layout`。调整版本、轮次和组别时保留原始证据。导出的行需复核后再更新验收表。不能用分数缩放截图推定物理面板通过。

## 重启与离线对账

仅限已备份、可丢弃的专用来宾。准备好同批次 13 个包、仅回环的临时签名仓及仅测试账号可用的免交互 sudo。先核对空闲状态、包版本、锁和来宾身份。脚本不会关机，手工关机前需另查没有并发任务。不要在真实工作站执行。

1. 设 `GALLERY_TEST_GUEST=dedicated`、`LC_ALL=C.UTF-8`。每个故障使用一个新的 `dir="$HOME/runs/restart-轮次-编号"`，编号依次取 15、16、17。运行 `python3 -IB "$PWD/tools/arch_restart.py" start "$dir" "$编号"`。第 15 项中客户端异常退出并等待系统提交。另两项在真实下载进度或系统提交后的验证回调暂留，最多十五分钟。
2. 从第二条连接执行 `python3 -IB "$PWD/tools/arch_restart.py" ready "$dir" "$编号"`。仅在输出 READY、无其他任务、无包管理器锁、挂起客户端仍在指定阶段时，正常关闭专用来宾再启动。禁止中止 pacman 或删除锁。本项不模拟突然掉电。
3. 保留上次个人数据与配置。只将测试桌面放在新的网络命名空间，只有回环接口，用户为原测试 UID。用前述 `arch_session.sh` 启动 `python3 -IB "$PWD/tools/arch_restart.py" verify "$dir" "$编号"`，使用新界面证据目录。首次启动自行对账，复制提示由第二个 Wayland 客户端核验。仅在 16 操作重试，在私有回环中验证实际 Range。三个场景均复开 PNG 和 QOI 并检查安装计数。
4. 另验证从开机就无外网的场景。检查来宾外网隔离参数、外部网址及回环仓不可达，系统安装的同批次 13 个包用 `pacman -Qkk` 复核。将实际启动编号、宿主隔离核验、仓状态、外部连通性及包计数保存在该轮的 `offline-boot.json`。桌面命名空间断网本身不能计为整机离线启动。
5. 按独立桌面方式取证，每组额外复制 `before.json`、`holding.json` 到私有证据中该组的 `before` 子目录。第 15 组还需 `interrupted.json`。按 15、16、17 顺序在证据宿主运行 `python3 -B tools/record_restarts.py "$PRIVATE_ROOT" 15 reconcile-15a-15 reconcile-15a-16b reconcile-15b-17`。脚本要求三个独立的启动标识、相同构建、实际回执和图片。

## 升级、回退与重装

只在上文的独立 Arch 来宾操作。需要两批不同源码的完整受信任开发构建及签名，当前批次应与活动测试仓和实装的 13 个包一致。确认无图形或包事务，普通用户 UID 为 1000，先保留可恢复的测试盘。流程会实际卸载、重装来宾的全部 Gallery 包。禁止在个人系统运行。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/lifecycle-real-15a"
dbus-run-session -- bash tools/arch_session.sh "$run" \
    python3 -B tools/arch_lifecycle.py "$run/journey" 15 14
```

脚本用独立配置指定已有的 imv 为临时默认图像应用。两批输入先核对签名、包名、版本和摘要，再依次验证完整安装、回退、升级、移除、仅核心、补装常规图像、重装全套。仅核心阶段另用只读覆盖隐藏 Pillow，人工查看 `core-no-pillow.png` 的提示。原图、数据库及偏好均在本次的专用目录。保留每步事务日志，按上文复制该组完整证据。证据宿主执行 `python3 -B tools/record_lifecycle.py "$PRIVATE_ROOT" 15 14 15a`。复测更换两个构建号和目录标识。不得用两次安装同一个包替代跨版本检查。

## 另存与批量目标校验

在上述独立 Wayland 会话中用 `tools/destination_journey.py "$run/journey" --installed`。检查换目录、只读、已有冲突、预览后被抢占、取消、十份改名逐一复开、占用和确认覆盖后外部替换。仅使用本次新目录里的可丢弃文件。另在专用来宾运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_media.py --installed`。独立挂载空间中先断开，再挂载另一卷，最后重挂原卷并主动重选。即使目录本身未更换，重新挂载也必须拒绝旧的另存和批量请求。这里的两个临时卷不替代可移动设备与网络文件系统验收。

## 存储与恢复复核

从相同的已安装构建运行上面的保存窗口与挂载检查。再在同一专用来宾执行以下命令，每轮更换目录标识。

```sh
export GALLERY_TEST_GUEST=dedicated
bash tools/arch_write_faults.sh store-real-17b --installed
```

独立服务以普通用户写入 256 KiB 临时卷，另一个临时卷只读。命令会在该测试用户的 runs 子目录保留一份故意中断的临时图、回收站、未修改的对照图片和事件。检查完成后只复制 `events.json`、`profile`、`.sky-gallery-*.part` 和 `旁观文件.png`，不要跟随符号链接。保留原始进程输出。把对应的 3 组结果分别放入私有目录的 `evidence/destination-real-17a`、`logs/mount-guard-real-17a.log`、`evidence/store-real-17b`，执行 `python3 -B tools/record_writes.py "$PRIVATE_ROOT" 17 17a 17b`。复测应更换全部标识，不能混合构建。

## 编辑工具逐像素复验

在独立桌面执行 `python3 -B tools/edit_matrix.py "$run/journey" --installed`。使用专有键盘和指针，先用画布收到的坐标校准窗口边框，再实际点选文字和拖出箭头、折线与马赛克。其余动作通过已安装的 GTK 按钮与对话框完成。操作应用到三份自造原件，新目录中应得到 17 份副本和 6 张画面。把整轮目录按上文复制为 `edits-real-17b`，在证据宿主执行 `python3 -B tools/record_edits.py "$PRIVATE_ROOT" 17 17b`。该检查从文件头与像素重新计算几何、调色、质量差异、选区和历史，不导入成品编辑代码。需人工检查中文标注、透明与配置提示、动画提示。另一批次更换构建与证据目录。

## 同机性能复核

第 32 批起，宿主须在首次启动前开始采样，并持续到最后一次延迟枚举的桌面会话正常结束后。保留 `scan-real-组名/journey/completed.json` 中的起止时间、启动号和事件文件摘要。确认宿主已有不早于结束时间的样本，再结束采集。若中断或缺失，保留原始记录并另开一组。历史批次的复读使用原有工具，禁止给旧记录补时间。

按上文运行 30 次启动与 240 次翻图。Gallery、imv 和万图目录依次运行，每个会话使用新的独立目录 `bench-real-17a-gallery`、`bench-real-17a-imv`、`bench-real-17a-large`。保留最后一轮的 large 子目录。再用私有 Wayland 入口运行 `tools/slow_scan.py "$run/journey" --photos "$HOME/fixtures/photos01" --large "$HOME/runs/bench-real-17a-large/large"`，证据组名为 `scan-real-17a`。此处延迟只用于说明首图不依赖扫描完成。

宿主的 `bench-real-17a` 目录保留启动配置 host.json、约五秒一次的处理器、可用内存、磁盘和虚拟机采样 host.csv，及来宾开始时的启动号、内核、磁盘、13 份 pacman 完整性结果和样本清单摘要 guest.txt。不要收录宿主名称、用户名、实际命令行或序列号。四组图形会话按上文取证，在宿主运行 `python3 -B tools/record_performance.py "$PRIVATE_ROOT" 17 17a`。输入要求见该脚本中的 host、viewer 和 directory 函数。复验更换构建号及全部目录。本组自始至终不得与同一来宾的其他测试、升级或重启并行。

## 解码限额与隔离

仅在上述无日常数据的专用 Arch 来宾执行，须有 7-Zip、bubblewrap、用户命名空间、sudo、systemd 和 pidfd。新建独立会话，运行 `tools/limits_journey.py "$run/journey" --installed`。使用自造测试图、内含惰性可执行标志文本的 ZIP、非 UTF-8 名称及每轮随机的临时测试密码。不会把样本、密码或测试账号带入安装包。另在对应代码目录执行以下命令。

```sh
GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_boundary.py boundary-real-18b
```

仅本次临时服务在私有挂载空间把测试负载只读映射到 worker 入口，普通用户运行实装的 Rust 启动器和隔离策略。该负载连接专属回环监听、尝试创建专用的空白标志文件、等待超时。父进程独立核验可连接可写、命名空间、资源限额、进程退出、真实解码器恢复和实装文件完整性。没有修改已安装的工作文件。复制 `limits-real-18b` 的桌面证据和 `boundary-real-18b` 中的两个 JSON、control、reference.png。在证据宿主运行 `python3 -B tools/record_limits.py "$PRIVATE_ROOT" 18 18b`，其他构建替换全部标识。

## 安装入口与文件管理器

分别以文中专属会话入口运行 `tools/open_journey.py` 和 `tools/file_manager.py`，参数为新的 `"$run/journey"`。需要已装 Gallery、Thunar、imv、AT-SPI、中文字体和本地化源、wl-clipboard、grim。测试只更新本次临时用户总线的语言设置。勿连接日常会话。两次运行分别保存为 `open-real-组名` 和 `manager-real-组名`，保留完整测试目录中的 outputs.json、versions.txt、test.log 和 journey。对照程序原图、选择器、菜单以及拖入前后画面，核对中文是否缺字，再执行 `python3 -B tools/record_open.py 实验目录 构建号 组名 --reviewed`。未人工查看时移除最后一个参数。核对脚本要求 Linux 文件名语义，含双引号的图片应从 Linux 环境读取。

## 画布与顶部操作

在独立 Arch 的两次全新 Wayland 会话分别运行 `tools/view_journey.py`、`tools/controls_journey.py`，参数均为 `"$run/journey" --installed`，对应证据目录 `view-real-组名` 和 `controls-real-组名`。独立检查用 `python3 -B tools/record_view.py 实验目录 构建号 组名`。两次使用相同的合成图，回收站仅操作新建的副本。隐藏页实验使一次预取在调用解码器前等待取消，实际切换后再触发后台目录枚举，记录激活前后的解码请求。核对工作负载与硬件时区分合成器收到的虚拟指针和实体触摸板。

## 属性、外部管理器和图库身份

在隔离来宾内用两个全新会话分别运行 `tools/properties_journey.py "$run/journey"` 和 `tools/external_journey.py "$run/journey" --manager "$manager"`。按上文保留两份桌面证据为 `properties-real-组名` 和 `external-real-组名`，前者还要保留专属测试配置 `config/sky-gallery/settings.json`。检查错后缀的两幅画面、损坏与恢复。只在具有临时测试仓、无并发包事务及非交互测试授权的专机执行。后一流程会卸载、重装本项目的 extra，先核对计划只有这一个包。

测试工具来自 [yay v13.1.0](https://github.com/Jguer/yay/releases/tag/v13.1.0) 的 x86_64 压缩包。核验发行方提供的 SHA-256 `18acab0ff3aa3927eba21cd774bac52cfd6dd366dc68b0d1a12b10120190cd3c` 后，只把其中的 yay 放在来宾用户专属 dev 子目录，脚本再次核对可执行文件摘要。它不随 Gallery 分发。测试不查询 AUR。

在同版本安装下运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_media.py --installed`，输出保留为 `logs/mount-guard-real-组名.log`。用 `python3 -B tools/record_details.py 实验目录 构建号 组名` 结合成品包独立核验。仅在全新的临时图库中制造索引碰撞，不改用户数据。

## 回退拒绝、触摸板与高分屏

- 按前文的授权测试准备隔离来宾和临时登录。仅在该服务加入 `PrivateMounts=yes` 与 `MountFlags=private`，运行 `tools/rollback_journey.py "$run/journey" --approval-fd "$fd"`。测试加载已审核的签名包，只在私有挂载中绑定无效样本。首次卸载在授权窗口取消，手动重试和重装各需一次独立确认。保留 `rollback-real-组名`。不得复制日常凭据、放宽系统签名或授权策略。
- 在专机的本地 tty8 登录中执行同一桌面脚本，最后一段命令为 `python3 -B tools/pinch_journey.py "$run/journey" --installed`，使用虚拟输出及 libinput。需要 libevdev、uinput 和来宾内的测试授权。仅固定两次双指手势，打开设备后立即放弃特权，退出销毁设备。保留 `pinch-real-组名`。这项测试不能给出物理触摸板的手感或硬件兼容性结论。
- 另开通常的独立桌面运行 `tools/hidpi_journey.py "$run/journey" --installed`，保留 `hidpi-real-组名`。检查两侧工具图标与底栏，使用 `python3 -B tools/record_devices.py 实验目录 构建号 手势组名 高分屏组名 回退组名` 核对三组证据。输出缩放只在本次临时合成器内变更。

## 移动存储和网络断连

使用单独的虚拟机本地登录、只属于该测试的挂载命名空间和前文的无头 Wayland 输出。禁止使用实盘或日常目录。

1. 为 `tools/usb_journey.py "$run/journey" --mount "$case" --control "$fd"` 准备常驻测试控制端及匿名 Unix SEQPACKET 套接字。应用端只发出 start、drop、attach 和 end。测试控制端必须独立核对专用的 64 MiB 虚拟 USB 存储、卷标及身份。将专用 ext4 卷挂在 /run 下的空挂载点，并在卷内创建与本次组名相同的空目录。同步后让来宾内核停用该 USB 设备，确认块设备与卷标链接已消失，分离旧挂载。重新启用并核对 UUID 后再挂载同一卷。结束时同步并卸载，遇到异常时也需核对设备及挂载状态。此控制端仅存在于隔离实验区。桌面操作、套接字协议、文件与图库核对在测试脚本中。
2. 为网络试验额外指定 `PrivateNetwork=yes`。只有回环网卡启用后执行 `python3 -B tools/network_journey.py "$run/journey" --installed`。需要 sshfs、fuse3、OpenSSH、iproute2。使用只读 SFTP、SSHFS directport 和单次私有 TCP 连接，关闭目录及属性缓存。没有开启 SSH 登录、监听外网或改动系统网络配置。
3. 保留 `usb-real-组名`、`network-real-组名` 两组桌面证据，包括试验数据库和三份输出。检查离线与重选提示，执行 `python3 -B tools/record_disconnect.py 实验目录 构建号 介质组名 网络组名` 重新比对。

## 多登录与文件变更

仅在专用 Arch 图形测试机的隔离桌面运行。安装本次构建及 [联动矩阵](INTEGRATION.md) 所列的两个对端。分别在全新会话目录执行 `tools/session_journey.py`、`tools/peer_files.py`、`tools/conflict_journey.py` 和 `tools/peer_journey.py`，每个命令都传入专用的 journey 输出目录和 `--installed`。第一项需要在同一测试账号下运行第二个受时限约束的 PAM 登录。使用应用自己生成的照片，读回两次登录所属关系、窗口内容、可见行和真实磁盘文件。仅以公开源码另行重建时，应先准备自己的测试室与对端成品，不能照搬其他环境的摘要。

独立复核使用 `python3 -B tools/record_peers.py "$LAB" 24 24a 24a 24a` 和 `python3 -B tools/record_desktop.py "$LAB" 24 24a trip`。依次接受构建号和各自运行后缀。变更、登录和冲突验证使用的目录前缀分别为 `change-real-`、`session-real-` 和 `conflict-real-`。先核对错误提示与上一次失败根因，再登记结果。对端版本改变后，重新核对包成员、来源、二进制和实测行为，不能仅更换版本常量。

## 选装目录与系统接入

执行 `bash tools/check.sh`。对最小、完整和默认特性分别执行 Clippy、测试和构建，最后保留默认桌面程序供图形检查。Rust 仅有一个 desktop 开关，无互斥组合。按 [接口说明](INTEGRATION.md) 在专用来宾安装本次全部 13 份构建，保留签名仓，退出桌面测试。在来宾普通账号运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_catalogue.py "$HOME/runs/catalogue-real-组名"`。该命令只比较目录和状态，不代替实际软件包生命周期、首次登录或 Sky Linux 验收。

安装后另存普通用户运行的命令跟踪日志 `logs/features-real-组名.log`。依次记录 SOURCE_COMMIT、`pacman -Q sky-gallery`、Rust 及 Cargo 版本、离线无依赖元数据中的包名和 features，最后执行 `bash -x tools/check.sh`。在已安装该批的专用测试机上，进入对应的源码目录，用以下 Bash 命令将回执写入尚不存在的文件。

```bash
set -C
(
  set -euxo pipefail
  cat /usr/share/doc/sky-gallery/SOURCE_COMMIT
  pacman -Q sky-gallery
  rustc --version
  cargo --version
  cargo metadata --locked --offline --no-deps --format-version 1 |
    python3 -B -c 'import sys,json;print(json.dumps([(p["name"],p["features"]) for p in json.load(sys.stdin)["packages"]]))'
  bash -x tools/check.sh
) > "$HOME/features-real-26a.log" 2>&1
```

取回目录回执和构建日志后，使用同一候选经独立核准的 BUILD.json 及其 SHA-256。先按下文复建源码输入、核对全部原包与冻结的 core 和 extra 索引。以第 26 批预定组名为例，证据齐全后运行

```bash
proof="$LAB/evidence/delivery-inputs-26a/BUILD.json"
approved=ed91352c26b47c04059eeac68daeb6eeeb1534b9a0ef4c4e18cc89ef2aed05f0
python3 -B tools/record_catalogue.py "$LAB" 26 26a "$proof" "$approved"
```

该命令核对全部 13 包、核心及 extra 模块的直接依赖、实际选择、返回字段、拒绝序列及构建日志。旧的 `cache/arch/index.json` 不能作为独立依据。复查旧构建时使用当批清单和对应的独立摘要，不从待检查文件临时生成信任依据。外部服务与发行版须另行验收。

## 独立 KMS 登录及离线恢复

在专用 QEMU 来宾中使用空闲虚拟终端 tty8，确认 seat0、UID 1000、本次 PAM 登录和真实合成器命令。仅限该测试机。该账号需要测试授权才能在这个显示设备上抓取 KMS 输出并接入固定按键的 uinput 设备，请勿在日常桌面授权。脚本在打开测试键盘后立即放弃特权。使用 `GALLERY_TEST_GUEST=dedicated`，从本次源码根通过 `dbus-run-session -- bash tools/arch_mirror.sh kms-real-25a kms-real-25a` 进行首次登录。退出后切回原虚拟终端。新建下一次登录，执行 `dbus-run-session -- bash tools/arch_mirror.sh kms-again-25a kms-real-25a --again`。复验时同时更换所有组名，保留第一次登录的用户配置。

另一组使用后缀 25b、私有挂载命名空间和移动存储测试控制端。首次把 GALLERY_TEST_VOLUME 指向专用虚拟卷上以 usb-real-kms- 开头的全新目录。首次退出后同步卸载。第二次登录前确认已核对的同一测试卷离线，块设备与链接均消失，保留同一环境变量值。测试完成后接回并核对原件。控制端另存 medium.json，首次记录 start、end，再次记录 start、drop、attach、end。不要对已有卷做初始化。每次仅复制版本、席位、测试日志和 journey 子目录至本次专用证据目录，另保留离线组的介质回执。

离线复核命令为 `python3 -B tools/record_kms.py "$LAB" 25 25a 25b`。它检查四次登录、安装包、实际按键、画面像素、应用请求、两次会话快照和断开回执。仍需人工核对对话框提示和应用退出日志。手动移窗不计作自动恢复。

## 标记与收藏复核

复用前文的私有 Arch 测试桌面。在全新目录执行 `python3 -B tools/peer_marks.py "$run/journey" --installed`，保留所有证据文件在专用实验区。使用真实 Harbor 的 Ctrl+M、Gallery 的 F 与整理界面。核对只同意当前图片所在的目录、两端名称与选择、原图和进程退出。用户数据库和图片禁止随源码或交付包分发。

按组名保存为 marks-real-组名。运行 `python3 -B tools/record_marks.py "$LAB" 25 25a`，再目检界面和对端版本。该复核只识别已知接口下两端各自保存的情形，输出阻塞。若观察到新接口或不同状态，需要重新评估对接能力，实测版本冲突、断线重连和循环抑制。

## 按源码号复建与核对依赖

从本项目可信的历史提交生成输入，使用支持 `git archive --add-virtual-file` 的 Git、gzip、tar、Python 3.12 或更新版本及 zstd。新候选用默认参数，SOURCE_COMMIT 在归档中固定为普通文本文件，不继承输出盘的可执行位。不要在已有文件的目录重新生成。

第 35 批使用常规文件标识。也可直接使用随包提供的原始五份构建输入。在独立 Arch 系统先核对 PKGBUILD，保持软件源一致，以普通用户执行 makepkg。仅在复查第 25 批旧档时，按当时的源码和版本号另加 `--legacy-executable-stamp` 还原当时的 0775 文件权限。

```bash
source_id=3a7958f7d6492cefc5c1b309f8bc549c5b3a5324
bash packaging/arch/source.sh "$HOME/gallery-rebuild-35" "$source_id" 35
cd "$HOME/gallery-rebuild-35"
sha256sum -c SHA256SUMS
export SOURCE_DATE_EPOCH=$(cat SOURCE_DATE_EPOCH)
makepkg -s
```

源包 SHA-256 为 `71f8d71399241f670bab5257151d41f2cdb5073ca63a5d46ddea8d8fc500d71e`。PKGBUILD、13 份包和软件仓快照摘要均见[依赖锁定表](DEPENDENCY_LOCK.md)。先由可信渠道核对摘要再使用，不能仅信任随文件提供的校验值。构建机上已装包清单和路径可进入 .BUILDINFO，不能以新压缩包的摘要代替原候选的摘要。可复建性还须对照程序、资源、依赖和可执行权限。

回到有独立实验资料的源码树，执行 `python3 -IB tools/delivery_inputs.py "$LAB" 35 "$source_id" "$LAB/evidence/delivery-inputs-新组名" --repositories "$LAB/cache/arch-live-25a"`。第 35 批使用的仓库快照保留原目录名。工具要求已核准的完整源码号、当批 makepkg 输出、包审核记录及配套的 core.db、extra.db。它在全新临时目录复建源码输入，使用归档本身的指南和审核工具核对全部安装包，再交叉检查每个包头、实际构建版本、直接依赖及选定后端的许可声明。输出目录必须不存在，交付时只选择审核过的清单。

## 长稳最终复核

复核机需安装 zstd。保留原始的会话和驱动输出，每 24 次翻图产生一条进度记录。每 120 次翻图先完成编辑、模块切换、大图与坏图恢复，再记录进度。复核时逐条核对两份输出、单调时钟和实际操作，不要从其中一份补写另一份。视频组件的清单还要与同批原包内的文件比对。

运行中只读检查原进程和采样，不启动第二组。结束后，保存驱动的完整输出到 `logs/soak-full-25a.log`。来宾组 `soak-full-25a` 保留 outputs.json、versions.txt、test.log 和完整 journey 目录。宿主组 `soak-host-25a` 保留独立记录的 host.json、host.csv 和含本次启动标识、13 包核对、照片清单摘要的 guest.txt。完整证据留在实验区。以下参数依次为实验根目录、构建号、长稳组名、同候选性能样本组名。

```sh
python3 -B tools/record_endurance.py "$LAB" 25 25a 25a
```

复核要求同一次实装、同一套照片，每整分钟有资源采样和有效翻图，所有另存文件与原件旋转结果逐像素一致，最后一张画面清晰、空闲释放且无残留解码进程。查看 resources.settled_eighths 与 comparable.eighths，后者只比较相同缓存字节数、无草稿和后台任务、单进程单标签的样本。优先选择覆盖时段多、最少一段样本数高、总样本数多的缓存值，仍并列时取较小的缓存值，选择过程不参考 RSS 趋势。任一时段缺样本、资源指标不完整或顺序错误均不能登记。核对每一段的样本数、RSS、线程和句柄，人工查验异常增长、峰值及空闲状态。不要从单一峰值或末次读数推断趋势。

对照资源采样的时间原点与首张照片的时间。采样从混合操作开始前的一分钟内启动，首条读数不得晚于混合操作开始。结束翻图后仍需观察到空闲回收。释放前最后一分钟内至少要有一条读数，最后一条也不能晚至释放后一分钟或更久。释放恰好落在两次采样之间时，以 `released` 里的缓存和进程树核对最终状态。上一条定时采样仍可能显示缓存占用。

检查原始日志、宿主负载、最终画面、所有时段和退出回执后，只有在没有未解释的增长及错误时才给上述命令追加 `--reviewed` 产生待登记条目。试跑及中断组不能作为正式证据。

## 对照原包、干净重建与实装文件

先用可信渠道核对 BUILD.json 的完整摘要。令 `proof` 指向该清单，`original` 指向仅含原批安装包及其配套文件的目录。下列三条命令分别产生独立的 JSON 报告，保存在不同的新文件中。需要 Python 3 和 zstd。工具不安装或解压文件到系统。

```sh
python3 -IB tools/payloads.py "$proof" "$original"
python3 -IB tools/payloads.py "$proof" "$original" --rebuild "$rebuilt"
GALLERY_TEST_GUEST=dedicated python3 -IB tools/payloads.py "$proof" "$original" --installed
```

第一条重算全部原包摘要，核对内部路径、类型、权限、属主、包头和源码号。第二条中的 `rebuilt` 是无已装 Gallery 的独立 Arch 系统按原五份输入以普通账号执行 makepkg 后的输出目录。保留 makepkg 全过程、软件包清单与压缩包摘要。两组的 .BUILDINFO 可能不同，逐文件比较应用内容、大小、权限、属主以及包名、版本、依赖和其余安装元数据。两组输入若有差异应保留原件并调查，不能自行替换验收候选。

第三条仅在空闲的专用 Arch QEMU 来宾以测试账号执行。13 个原包需要全部安装。核对 pacman 所属文件、实装版本和完整性，再从系统重新读取每一个文件。拒绝多出的字节码、链接、权限变化、活动包锁及核对期间的包变化。另行验证签名、可信来源和实际打开，不用文件相同代替安装及功能实测。

## 离线阅读与浏览器检查

在有 Pillow 的开发环境运行 `python3 -B tools/offline_guide.py BUILD.json 新目录`。使用已通过独立验证的构建清单。该命令只生成指南预览、普通文本和两张自制图片。实际交付目录还要包含校验和、安装包、源码、清单及配套文档。命令预览不执行安装，也不访问本机包数据库。

在另有 Node.js、playwright-core 和浏览器的独立检查环境运行 `node tests/guide_browser.cjs 浏览器可执行文件路径 新目录/index.html 新证据目录`。使用新的临时账号数据和断网浏览上下文，检查两种样图、键盘切换、12 个复选框、空选择与无常规图像的提示、全部选择、选中整条命令、恢复默认、禁用脚本和十节展开阅读。再目检桌面、窄屏、无脚本和选装视图。浏览器截图与诊断保留在独立实验区。还要在隔离的 Arch 上逐条执行实际安装、浏览、修复和卸载流程。

## 在独立目录核对交付内容

使用可信渠道取得的构建清单 SHA-256 和完整复核提交号。在该复核提交的干净检出中，安装 Python、Pillow、Git 与 zstd，另指定私有输出目录。下列命令中的 `packages` 指向含原始构建输入、包和校验文件的 makepkg 输出目录，`proof` 为配对的 BUILD.json。`out` 与同名 .zip 均须不存在。

```sh
python3 -B tools/delivery.py "$packages" "$proof" "$proof_sha" "$review_commit" "$out"
python3 -B tools/delivery.py "$packages" "$proof" "$proof_sha" "$review_commit" "$out" --verify
```

工具重新读取原包，核对源码号、配方、载荷与版本。复核提交须是实装源码的后继，不能包含运行代码或安装内容变化。只取明确列出的文件，拒绝链接和跨平台重名。重复核对时使用同一工具环境，包括 Python 与 zlib 版本。程序按原批时间重新生成 ZIP，逐字节核对完整归档，再从同一份已核对的内容解压检查各个成员。另查目录中的独立文件。不在交付目录中放置日志、截图、签名仓、私钥、其他项目安装包或旧版本。

在保有原始证据的隔离实验区，交付核对时加上 `--evidence`。计划中包含指南演练时，工具还会与实际演练目录比对。安装包、复建输入、样图、离线主页、使用指南和依赖清单必须相同。`README.txt` 只允许更新复核源码行的提交号，且要与各自的 `docs/CANDIDATE.json` 一致。进度记录、验收清单和复核源码可以更新。若修改了操作指南，先按上面的命令单独生成演练材料，在两款浏览器和干净的 Arch 上重测，使用新组和新摘要更新计划，再做交付核对。不要把单独生成的材料当作通过实测的交付包。

准备相同的图像解码依赖及验收工具，使用审查时独立保存的计划摘要。第 32 批三次重启后的入口如下，`lab` 指向含 evidence 和 artifacts 的实验根目录。

```sh
plan_sha=d4d608e892f134086528d2845f51325e1ec9f9e943e4952a0b00bbad8cd5b1e2
python3 -B tools/delivery.py "$packages" "$proof" "$proof_sha" "$review_commit" "$out" \
  --verify --evidence "$lab" arch-32i "$plan_sha"
```

该命令按计划复读原始数据，核对全部分组、结果与摘要，再按编号比对本批验收表的实测、状态及备注。计划、原件和本机目录不写入交付包。保留历史演练包与其当时的清单，每次增补结果后另选新目录和匹配的计划。输出中的 `manual` 单列 DEL-05、DEL-06 的登记状态。程序不替代人工审阅，其他项目缺测、失败或阻塞时也不接受 DEL-06 通过。

交付目录的 `source` 保存实际用于 makepkg 的五个输入，`verification` 中另有复核源码。原始日志和实测画面留在隔离实验区。`docs/CANDIDATE.html` 只计本批结果，`docs/ACCEPTANCE.md` 另列历史记录。

若交付目录中含 `docs/CANDIDATE.json`，`tests/guide_browser.cjs` 会从指南进入清单，对照构建标识、复核提交和逐项验收表的本批部分。每项都要核对分组、默认展开状态、操作、前提、期望、实际结果与复测说明。四类状态的数量和跳转链接也须一致。脚本还会用回车键展开和折叠 `U1-01`、`I2-01`、`DEL-06`，检查内容可见性和窄屏宽度，再返回指南。复现正文错配时，只在临时副本改动清单中一项的复测文字，确认浏览器检查报告对应编号。不要用该副本生成验收记录。

导出工具只制作开发候选。另行检查 `tools/acceptance.py --candidate`、完整现场记录、P0 和 P1、对端及发行版条件。

### 浏览器复查本地证据索引

在与索引对应的复核源码根目录，先用 `tools/evidence_index.py` 的 `--verify` 模式复读计划与原件。保留单独核实的 HTML 摘要。使用已安装 Node.js、playwright-core 和 Chromium 系浏览器的隔离检查环境，指定浏览器可执行文件、索引的实际路径、64 位小写十六进制摘要以及不存在的私有输出目录。

```sh
node tests/evidence_browser.cjs "$browser" "$index" "$index_sha" "$new_folder"
```

浏览器禁用脚本并离线运行。检查器核对构建标识、状态导航、逐项文字、主记录路径及摘要，在四种宽度下用键盘展开重启、迁移和联动记录。最后目检截图及 `report.json`。发现版本不符时切回生成索引的审核提交，不要改写旧批文件。原始记录、私有索引与截图不随软件分发。

复查正式长稳时，展开 M2-14 对照资源采样和运行前后的两份包清单。再展开 PERF-08，核对同一份采样、逐次操作、输入和会话记录。对照驱动与桌面输出中的进度，确认宿主采样覆盖整段运行。带专机标识的记录还须同时提供计时前后的来宾检查。浏览器按复验计划核对两项各自的链接，缺少原件或把有效文件挂到错误的编号下都会报错。用 `idle` 和 `soak` 两组截图检查展开后的文件名与摘要。

计划含正式长稳时，检查器从原始采样重算混合时段内每个点的时间、内存和整段峰值，再按图中注明的固定缓存量筛选可比样本。核对八段的样本数、最低值、中位数、最高值、线程与句柄，以及图上圆点的位置和说明。检查 `graph` 和 `trend` 两组截图。窄屏上每段分两行显示六个指标，须能看全标题和数值。图表核对不能替代对完整日志、空闲回收和长期增长的判断。

## 第二台干净 Arch 来宾重建

仅在可丢弃的 Arch x86_64 QEMU 来宾执行。核验官方基础镜像、签名与校验和，从原始镜像建立全新写盘。不要复制旧来宾的根文件系统、HOME、编译目录或程序集。由测试环境给专机配置 `gallery-lab` 主机名和普通用户 UID 1000。为避免选错环境，独立新系统还需由环境创建者提供只读标识 `/etc/gallery-clean-identity`，内容为 `sg-clean-` 后接唯一的小写字母数字组名。保留镜像核验和部署记录。标识本身无法证明这是一台干净机器。

先从同一批受信任、已校验签名的 Arch 仓库完整更新，安装 base-devel 与 BUILD.json 中 core、build、check 列出的包。尚不安装 Gallery 或桌面对端。检查来源、系统清单、用户环境和可用空间。把经核实的交付目录放在普通用户的主目录下，预先创建私有的 runs 目录。另将已审查的复核源码解到独立目录并从该处执行。每次使用全新的工作目录。

```sh
export GALLERY_TEST_GUEST=dedicated
python3 -IB tools/arch_rebuild.py "$HOME/candidate" "$manifest_sha" "$HOME/runs/rebuild-real-26a"
```

`manifest_sha` 为从交付方另行核实的顶层 SHA256SUMS 摘要。脚本检查交付内容、拒绝旧系统包与遗留目录，仅复制五个输入文件。普通用户使用空 HOME、配置、缓存、Cargo 目录与临时目录进行离线 Cargo 构建。不会调用 sudo 或自动安装依赖。失败后保留输出与日志，核实原因后另建新组。

从新组保留 before.json、after.json、makepkg.log、rebuild-audit.json、comparison.json 和 work 中的五个输入文件、13 份成品及 packages.sha256。不要复制签名材料或个人目录。在证据宿主的对应组名下放置这些记录，运行 `python3 -B tools/record_rebuild.py "$LAB" 26 26a "$candidate" "$manifest_sha"`。此处 candidate 为参与实测的原目录。逐项复核真实命令、检查阶段和用例数、前后系统包、每份 .BUILDINFO、原件与重建结果。复读前先核对源码摘要，只在私有临时目录运行原批检查器。使用原候选进行下一步实装，另留重建包，不能用新包的校验和替换原清单。

## 独立打开图片时恢复草稿

用独立桌面入口和全新目录执行 `python3 -B tools/draft_journey.py "$run/journey" --installed`。使用未关联文件管理器会话的单张图片。确认覆盖时用另一图片替换原件，再用不同副本验证原件被移走。保留当前编辑和退出保护，在原对话框与关闭后重新打开的对话框中分别另存。要求重新选择目录，拒绝已占用的文件名，不得恢复已删除的路径或覆盖外来图片。将新文件逐像素与原图旋转结果核对。

在单独的桌面中复测 `destination_journey.py` 和 `conflict_journey.py`，分别确认目标目录改变时不会错误进入草稿恢复、文件管理器选中项被替换时不能绕过保存保护。

## 交换后并发写入

仅在专用 Arch 来宾的新目录运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/save_races.py "$HOME/runs/writer-real-26a" --installed`。四个独立进程分别先开原件，等实际交换和读取完成或副本实际发布后再写入。同步点只控制时序，保存逻辑、文件锁、摘要、系统调用和错误处理均来自被测代码。样本全部由脚本生成，勿使用真实照片替换。

将上述完整目录与配套桌面流程 `draft-real-26a` 保存在专用证据目录。复制时保留隐藏文件，不要只复制 PNG。执行 `python3 -B tools/record_save_races.py "$LAB" 26 26a`，实际测试换用该批编号和组名。检查独立进程、源提交、包摘要、原文件、占位文件、外部修改、草稿像素、复开结果及画面。未安装的开发运行不能用于该命令。

同一批次的 `draft_journey.py` 必须完成四个场景。除了原件替换、移走后的草稿恢复，还要在初次旋转未完成时切换标签，复核另一个窗口不能凭先前打开的确认框回收原件，也不能覆盖或批量改名。切回原标签时另行延迟解码返回，确认预览和导出不被原图替换。检查器复读四份实际副本并按另一路径旋转原件，比较全部像素。两组同步点只控制返回时序。请另看 hidden-edit-preview 和 late-read-preview 两幅画面。

## 覆盖时的访问权限

普通用户在专用 Arch 来宾运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/file_access.py "$HOME/runs/access-real-26a" --installed`。需要本地 POSIX ACL、getfacl 和 setfacl。只在新建的私有目录生成样图。检查普通模式、目录默认允许、原图指定账号拒绝、两项同时存在及特殊权限拒绝覆盖。脚本用独立工具在来宾读回权限，复制到其他文件系统后不能从副本推断原权限。

保存完整 access-real-组名 目录，在证据宿主运行 `python3 -B tools/record_access.py "$LAB" 26 26a`。核对实际的组名和批次号。复核原包、存储模块摘要、文件编号、权限记录与每份旋转结果。汇总清单中的组名为 access。

## 实装文件的独立复读

在专机安装同批 13 包后，确认系统没有包事务。在普通测试账号主目录内放置批准过的 BUILD.json 和 packages 目录。另行核对构建清单摘要并设置 `proof_sha`，用新的组名执行

```sh
GALLERY_TEST_GUEST=dedicated python3 -IB tools/arch_inventory.py \
    "$batch/BUILD.json" "$proof_sha" "$batch/packages" "$HOME/runs/installed-real-26a"
```

脚本核对 pacman 每个包的版本、文件清单和完整性，再打开安装后的普通文件，检查私有树和全部上级目录。第二次用 GNU tar 只读取这些明确列出的程序文件，不递归、不读取用户数据。检查后再核对一次安装内容、启动标识、包清单与事务日志。若有差异请保留现场。只在受控的私有实验区保存结果。

将五份文件放到证据宿主的 `evidence/installed-real-26a`，不用解开归档。用相同组名执行 `python3 -B tools/record_installed.py "$LAB" 26 26a "$batch/BUILD.json" "$proof_sha"`。该步骤从已审核的 13 个原包重新计算期望值，解析第二次读取的归档，核对每项权限、属主、大小、内容和包归属。不可用解包副本或仅有安装成功的输出替代实装检查。

## 按离线手册实装

使用两份独立核准的完整交付目录和两份顶层 SHA256SUMS 的可信摘要。当前目录须含修复指令。旧批次只用作隔离回退参照，仅读取生成的两张样图。先在无 Gallery、Harbor 和 Mirror 的独立 Arch 来宾做完干净重建。确认 base-devel、构建与常规图像依赖、Sway、wtype、grim、jq、imv、AT-SPI、中文字体及 xdg-utils 齐备。保留原有系统签名策略。若系统要求本地包签名而未提供受信任签名，请停止并取得配套软件包。

只在测试来宾上执行。两个目录放在临时用户主目录的下一级，目录权限 0700。脚本位于该用户的 dev 下。这项测试通过来宾 sudo 执行真实 pacman 操作，先比对预览，额外依赖、其他包变更或不匹配的版本都会中止。不会在日常系统安装，也不从手册执行任意字符串。

```sh
export GALLERY_TEST_GUEST=dedicated
run="$HOME/runs/guide-real-26a"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -IB tools/arch_guide.py \
    "$run/journey" "$batch" "$manifest_sha" "$old_batch" "$old_manifest_sha"
```

每步复验顶层清单和 13 包。事务预览前后检查所选包，安装后、启动前比对所有已安装的 Gallery 文件和权限。保持来宾与目录专用，运行时不要更新目录内容。空系统安装两包，用普通账号实际打开第一张图，翻到第二张再返回。移除常规图像，确认窗口说明缺失组件。按本批命令单独修复，点“重新检测”，通过辅助接口核对十二项动作和真实验证结果。退出后再整批回退、升级、卸载，核对桌面关联、包清单和样图。中途失败时先保存所在步骤、输出和当前系统包状态，不自动续装。

在证据宿主按同一组名保留 outputs.json、versions.txt、test.log 和完整 journey。另对同一份本批交付目录运行两次离线浏览器检查，结果目录分别为 `browser-chrome-26a` 和 `browser-edge-26a`。查看画面后，用 `python3 -B tools/record_guide.py "$LAB" 26 26a "$batch" "$manifest_sha" "$old_batch" "$old_manifest_sha"` 核验。正式记录使用实际批次和组名。浏览器和实装要与各自核验的目录逐字节对应。后续更新报告生成新目录时，另行核实实测包、样图和操作步骤未变，再重测最终网页。

## 并发改名与回收

限新建的专用测试目录。用普通用户从复核工具目录运行以下命令。测试会在隔离的 HOME 和数据目录下生成图像，并启动九次独立进程，绝不能替换成个人照片。

```sh
GALLERY_TEST_GUEST=dedicated python3 -IB tools/move_races.py "$HOME/runs/move-real-26a" --installed
```

保留整组目录，包括 profile 下的回收文件和原位置记录。证据宿主运行 `python3 -B tools/record_move_races.py "$LAB" 26 26a`，批次和组名按实替换。核对源码归档中的存储及回收模块、七组进程操作、原图和所有同名占位者、移走的目录、错误码及恢复路径。另用 `record_view.py` 和 `record_writes.py` 检查取消、正常回收、恢复信息和不可用情况。回收站冲突时不能直接开始下一次删除。

## 设置、事务记录与图库保护

在安装全部本批组件、没有其他 Gallery 或安装事务的专用 Arch 来宾中，以普通用户使用新的组名。以下命令只创建本次专用的用户资料、图片和私有桌面。测试生成一个临时图库，并让两个独立写入进程分别在提交前退出。不要传入已有图库或其他真实用户资料。

```sh
run="$HOME/runs/profiles-real-26a"
GALLERY_TEST_GUEST=dedicated dbus-run-session -- bash tools/arch_session.sh "$run" \
  python3 -B tools/profile_journey.py "$run/journey" --installed
```

只复制该组的 outputs.json、versions.txt、test.log 和完整 journey 到私有 evidence 目录。核对两次实际启动、两次向右翻图与正常退出，检查屏幕中央颜色、原件及目录外的测试文件。另在证据宿主执行 `python3 -B tools/record_profiles.py "$LAB" 26 26a`，按实际编号替换。检查器将复读程序源码、三个独立写入者的回执、六组辅助文件、回滚日志、WAL 与三份数据库内容。保留目录和所有证据，不要将失败的组名重复用于复测。

## 组件缓存和授权交接的外部写入

仅在已安装本批核心及 extra 包的 Gallery 专机执行。确认本批原包在构建目录中，使用新组名运行 `GALLERY_TEST_GUEST=dedicated python3 -IB tools/cache_races.py "$HOME/runs/cache-real-26a" --installed`。脚本从原构建目录读取同批 extra 包，用本机回环 HTTP 服务和独立写入进程核对十个时点。管道接收端是无特权的测试进程，不申请授权或执行安装。系统授权、签名和安装必须按模块故障与图形授权流程另测。

复制整个 cache-real-组名目录，在证据宿主执行 `python3 -B tools/record_cache_races.py "$LAB" 26 26a`，按实际批次与组名替换。检查独立进程、请求次数、阶段、旧文件身份及内容，另核对正常传输和接收端零字节结果。

## 浏览记录的确认与并发更新

在专用 Arch 桌面验证保存、清除和继续浏览。只使用测试脚本生成的图片和用户目录。每次选新组名。离线和同名换入两幅画面都应没有原图，确认恢复后核对两个标签各自的内容及倍率。不要在日常账号的浏览记录上制造冲突。

```sh
run="$HOME/runs/resume-real-26a"
GALLERY_TEST_GUEST=dedicated dbus-run-session -- bash tools/arch_session.sh "$run" \
  python3 -B tools/resume_journey.py "$run/journey" --installed
```

将该组的 outputs.json、versions.txt、test.log 和完整 journey 复制到私有 evidence 目录。三个 kept 文件包含合成图片路径，不要公开。在证据宿主执行 `python3 -B tools/record_browsing.py "$LAB" 26 26a`。核对三次独立的记录替换、文件身份、确认提示及内容摘要。检查器将每份换入记录还原到已确认的原始倍率，再复算摘要，防止其他变化被漏记。

## 高位深画面与另存

在安装了本批常规图像、文档、归档和编辑组件的专用 Arch 桌面上，使用新组名运行。

```sh
run="$HOME/runs/precision-real-26a"
GALLERY_TEST_GUEST=dedicated dbus-run-session -- bash tools/arch_session.sh "$run" \
  python3 -B tools/precision_journey.py "$run/journey" --installed
```

将 outputs.json、versions.txt、test.log 和完整 journey 复制到对应的私有 evidence 组。核对属性、灰阶、两次导出警告和旋转画面。高位深原件应只能另存。另在证据宿主执行 `python3 -B tools/record_precision.py "$LAB" 26 26a`，按实际编号替换。检查器从原始的 16 位样本重算预期画面，检查大小端、PNG、归档条目、直方图、两幅原大画面、原件说明及另存的逐像素结果。勿使用真实原件试验覆盖。

## 按同一批次汇总证据

在持有 Git 历史、原包、受信任的依赖库快照和独立实测目录的 Linux 证据宿主上运行。以下是部分核对的输入示例，摘要、编号及组名必须替换为实际值。核对清单保留在专用实验区。

```json
{
  "schema": 1,
  "build": "27",
  "source": "本批源码提交的完整 40 位标识",
  "proof": "独立核对的 BUILD.json 的 64 位 SHA-256",
  "inputs": "27a",
  "repositories": "arch-live-25a",
  "runs": {
    "move_races": ["27a"],
    "save_races": ["27a"],
    "access": ["27a"],
    "profiles": ["27a"],
    "cache_races": ["27a"],
    "browsing": ["27a"],
    "precision": ["27a"],
    "filenames": ["27a"],
    "catalogue": ["27a"],
    "open": ["27a"],
    "layout": ["27a"]
  },
  "inspected": {},
  "sky_linux": "unknown"
}
```

```sh
python3 -B tools/qualification.py "$LAB" "$plan" 27a
python3 -B tools/qualification.py "$LAB" "$plan" 27a --verify
```

inputs 对应 evidence 下的 delivery-inputs-组名。repositories 对应 cache 下包含本批 core.db 和 extra.db 的目录。已确认无可测试的 Sky Linux 候选时才填写 unavailable。工具拒绝用此字段报告发行版通过。runs 的名称取自 tools/qualification.py 的 COVERAGE，按下列方式给出有序参数。

| 组 | 参数 |
|---|---|
| writes | 保存对话框与挂载检查组、独立存储服务组 |
| devices | 双触点组、高分屏组、故障恢复组 |
| disconnect | USB 组、网络目录组 |
| peers | 登录隔离组、改名移动组、草稿冲突组 |
| kms | 正常重登组、设备离线重登组 |
| lifecycle | 旧批次号、生命周期组 |
| restarts | 依次对应 M4-15、16、17 的三个完整目录名 |
| endurance | 连续八小时组、对应 performance 组 |
| 其余 | 各自独立检查器使用的单个组名 |

人工审核过画面、输入和日志后，才可在 inspected 中登记 open、layout 或 endurance 和所审组名。未看画面时省略对应字段。长稳必须先单独检查整段趋势、宿主日志、导出和最后画面，之后才能把该组加入 runs。rebuild 和 guide 另需提供 exports 对象，current 为交付预演目录名和已批准顶层清单摘要组成的数组。guide 同时要求 prior 提供旧版对照。两份目录放在 evidence 下。

检查器按固定映射重新执行各组实测读取器，核对原始归档与 13 包。不会读取以前汇总的通过条目。跨组条件有一项未核实时不能计为通过，同批已有的失败和阻塞也不会因为省略组名消失。生成的新目录为 evidence/qualification-组名，包含本次清单、逐组结果、汇总与缺项。加 --verify 会重读原始记录并逐字节比较已生成的文件。运行成功表示证据可复核。还要审阅缺陷、手册和联动矩阵，单独核实 DEL-05 与 DEL-06。此命令不会安装、推送、发布或自动更新仓库文件。
