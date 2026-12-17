# Sky Gallery 逐项验收

通过仅适用于列明的提交、包摘要和环境。未测项没有实测结论。原始证据单独保存，表中只记录相对路径。外部依赖与本地契约分列。由 tools/acceptance.py 和 docs/results.json 生成。

| 编号 | 前置与输入 | 命令或操作 | 通过条件 | 候选及包摘要 | 实测及证据 | 状态 | 缺陷或复测 |
|---|---|---|---|---|---|---|---|
| U1-01 | 普通用户，有两张不同色图 | 文件管理器右键用 Gallery 打开 | 当前图像像素正确，原关联不变 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 右键第三行，通过打开方式启动天空画廊，屏幕为第三张紫图，默认仍为 imv · manager-real-20a/journey/events.json | 通过 | thunar 4.20.11-1 |
| U1-02 | 普通用户，有两张不同色图 | 命令行传入含中文路径 | 标题、像素与输入一致 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 普通用户从中文相册按相对路径打开，标题和图像一致 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-03 | 普通用户，有两张不同色图 | 按给定次序传入多选文件 | 顺序和范围保持 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 传入第一、三、二张，双向遍历不混入第四张 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-04 | 普通用户，有两张不同色图 | 从文件管理器拖入多张 | 按拖放列表打开 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 选中前两行跨窗口拖至画布，顺序、两端、中心色和原件正确 · manager-real-20a/journey/events.json | 通过 | thunar 4.20.11-1 |
| U1-05 | 普通用户，有两张不同色图 | 点打开选择本地文件 | 首项可见 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 点击顶部打开，通过系统选择器打开原多选以外的第四张 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-06 | 普通用户，有两张不同色图 | 打开含空格文件 | 路径未分词 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 空格目录和文件名在键盘与桌面入口均完整保留 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-07 | 普通用户，有两张不同色图 | 打开含引号、#、% 和前导短横线文件 | 不执行命令，命中正确文件 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 首个相对文件名含前导短横线、引号、井号和百分号，命中原图，无额外文件 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-08 | 普通用户，有两张不同色图 | 打开只读目录内文件 | 可浏览，源哈希不变 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 目录 0555，四张图 0444，选择与翻图成功，目录及原件摘要不变 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U1-09 | 普通用户，有两张不同色图 | 打开未安装格式 | 解释组件，提供手动安装入口 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 仅核心时用 PNG 核对缺失组件、安装入口和未安装状态 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| U1-10 | 普通用户，有两张不同色图 | 离线重启打开已装格式 | 无需网络可用 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 重启后应用仅有回环网络，手动重试前已显示正确 PNG · reconcile-15a-16b/journey/events.json | 通过 | 隔离 Arch 来宾正常关机重启，不模拟突然掉电 |
| U1-11 | 普通用户，有两张不同色图 | 安装前后查询 MIME 默认值 | 未抢占关联 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 七个阶段默认图像程序仍为 imv，目录默认程序未变 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| U2-01 | 新配置与两组图 | 首次连续打开 | 默认使用同一窗口 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两次交换打开顺序，首次配置下单窗单页 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-02 | 新配置与两组图 | 选择独立窗口后重启再打开 | 窗口相互独立 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 第二进程读到独立窗口选项，两个窗口保持不同图片 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-03 | 新配置与两组图 | 选择替换后重启再打开 | 复用当前窗口 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 第五进程重新读到替换选项，反向打开后单窗单页 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-04 | 新配置与两组图 | 选择新标签后重启再打开 | 新标签保留旧页 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 第三进程按标签偏好打开，两页分别保留 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-05 | 新配置与两组图 | 存在未保存编辑时外部打开 | 原草稿保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 旋转后打开外部列表自动保留草稿页，返回后像素和撤销正常 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-06 | 新配置与两组图 | 各标签切到不同项后往返 | 次序、当前项独立 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两组反序列表用 Ctrl+PageUp、Ctrl+Tab 切换，索引及像素正确 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-07 | 新配置与两组图 | 分别缩放平移再切换 | 各自恢复视区 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 各标签保持独立倍率和偏移，回切逐一相等 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U2-08 | 新配置与两组图 | 打开未激活标签 | 隐藏页无主动解码 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 切页取消已有预取，隐藏页完成目录枚举后无新增解码，切回才重启预取 · controls-real-20a/journey/events.json | 通过 | 限测试环境内观测预取的取消信号及重新加载 |
| U3-01 | 连拍、异尺寸、动图及对照图 | 前进一次 | 到下一张 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 前进后第二张中心色和文件均正确 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-02 | 连拍、异尺寸、动图及对照图 | 后退一次 | 回原图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 后退返回第一张，中心色和文件均正确 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-03 | 连拍、异尺寸、动图及对照图 | 到达边界继续按键 | 不越界 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 三项命令行列表和两项拖入列表到达两端后继续按键，未越界 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U3-04 | 连拍、异尺寸、动图及对照图 | 适应窗口并改变大小 | 全图可见且等比 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 两种浮窗大小均保持宽高比，抽检四边及中心屏幕颜色 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-05 | 连拍、异尺寸、动图及对照图 | 切原大 | 像素倍率正确 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 按 1 恢复原大，屏幕 448 × 368 区域与 PNG 原像素逐点一致 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-06 | 连拍、异尺寸、动图及对照图 | 偏离中心滚轮缩放 | 指针下像素保持 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 偏离中心超过 100 像素，向上滚动一格，缩放前后原图位置相同 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-07 | 连拍、异尺寸、动图及对照图 | 按住临时放大再松开 | 恢复原视区 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 中键按住从 120% 到 240%，锚点未变，释放后倍率和偏移完全恢复 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-08 | 连拍、异尺寸、动图及对照图 | 拖动画布 | 跟手平移 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 按住左键分五次拖动，画布跟随共 90 × 50 像素，原图锚点保持 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-09 | 连拍、异尺寸、动图及对照图 | 触摸板双指缩放 | 缩放连续且可恢复 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | 双指从原大连续放大到 221%、缩小至 93%，锚点一致，按 0 恢复适应 · pinch-real-22a/journey/events.json | 通过 | 来宾内核虚拟双触点设备，经 libinput、Wayland、GTK，未测物理触摸板 |
| U3-10 | 连拍、异尺寸、动图及对照图 | 进入全屏再退出 | 窗口状态复原 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 430×400 浮窗全屏后按 Esc 恢复宽度 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-11 | 连拍、异尺寸、动图及对照图 | 启动幻灯片后停止 | 按间隔前进并停止 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | F5 按一秒间隔到第二张，在边界自动停止 · media-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-12 | 连拍、异尺寸、动图及对照图 | 暂停动图 | 帧保持 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 四种动画播放、暂停后观察 400 毫秒，帧未前进 · media-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-13 | 连拍、异尺寸、动图及对照图 | 逐帧前后移动 | 命中相邻帧 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 逐页前后核对并恢复动画，帧序、循环与最小间隔通过 · media-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-14 | 连拍、异尺寸、动图及对照图 | 并排两张 | 两张内容正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 并排画布左右图像中心色分别与两张参考图相符 · media-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-15 | 连拍、异尺寸、动图及对照图 | 并排同步缩放 | 倍率和检查区域同步 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 从适应窗口直接拖动两边一致，左右分别滚动到 120% 和 144%，两图倍率、检查区域与像素正确 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-16 | 连拍、异尺寸、动图及对照图 | 锁倍率翻同尺寸连拍 | 检查区域保持 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 同尺寸连拍切换后倍率 2 与偏移 48、−12 保持 · media-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-17 | 连拍、异尺寸、动图及对照图 | 默认滚轮操作 | 缩放 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 初始配置滚轮使倍率从 100% 到 120%，未改变图片 · view-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U3-18 | 连拍、异尺寸、动图及对照图 | 修改滚轮为翻图再重启 | 按偏好切换 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 改翻图后第二进程在画布内外滚动切换文件 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-19 | 连拍、异尺寸、动图及对照图 | 指针跨越图边继续滚动 | 不会改变动作 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 在角落和画布中心反向滚动，均执行翻图 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U3-20 | 连拍、异尺寸、动图及对照图 | 连续快速切换 30 次 | 最后图正确，无迟到覆盖 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 枚举受阻时先显示完整首图，连续切换 31 次后核对最终 12 MP 实图中心像素 · load-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-01 | 宽窗、窄窗、重启 | 顶部前进与后退 | 与键盘一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 点击顶部前后按钮，文件及中心色往返正确 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-02 | 宽窗、窄窗、重启 | 顶部缩放 | 倍率正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 工具栏放大后适应窗口，恢复原倍率 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-03 | 宽窗、窄窗、重启 | 顶部旋转 | 预览可撤销 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 顶部旋转形成预览，保护草稿并撤销回原图 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-04 | 宽窗、窄窗、重启 | 顶部全屏 | 可退出 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 指针点击顶部全屏，Esc 返回原窗口 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-05 | 宽窗、窄窗、重启 | 顶部编辑 | 可编辑 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 点击顶部编辑，在面板中核对旋转后的 640 × 960 画面并撤销 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-06 | 宽窗、窄窗、重启 | 顶部信息 | 显示当前项 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 顶部信息显示当前文件，翻图后更新到第二张，核对文件名和 768 个直方图计数 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-07 | 宽窗、窄窗、重启 | 顶部收藏 | 状态持久 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 顶部收藏经确认后生效，独立进程重开保留 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-08 | 宽窗、窄窗、重启 | 顶部删除 | 先确认，只入回收站 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 首次返回保留文件，第二次确认后在私有回收站核实副本摘要和原路径，其他两图无变化 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-09 | 宽窗、窄窗、重启 | 顶部更多 | 命令可发现 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 顶部更多弹出搜索、39 个命令和两个设置入口 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-10 | 宽窗、窄窗、重启 | 缩到窄窗 | 所有操作仍可达 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 430 × 400 时七项收起的工具可逐项搜索，均有唯一可点击的目标 · controls-real-20a/journey/events.json | 通过 | 专用 Wayland 席位 |
| U4-11 | 宽窗、窄窗、重启 | 目录面板隐藏、调整后重启 | 尺寸和显隐保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 左栏调整为 325，重开保持，窄屏隐藏后恢复 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-12 | 宽窗、窄窗、重启 | 左侧切相册和标签 | 列表匹配 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 分别切换相册和标签，均只显示正确成员，取消后恢复六项 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-13 | 宽窗、窄窗、重启 | 右侧属性面板调整后重启 | 尺寸和显隐保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 右栏调整为 348，重启与宽窄切换后保持 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-14 | 宽窗、窄窗、重启 | 独立切换直方图 | 按状态显示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 单独收起直方图后图表隐藏，再次调用显示命令展开 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-15 | 宽窗、窄窗、重启 | 底部缩略图调整后重启 | 尺寸和显隐保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 底栏 152，重启和窗口变化后保持 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-16 | 宽窗、窄窗、重启 | 状态栏切换后重启 | 显隐恢复 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 状态栏关闭后跨进程保留，重置后显示 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-17 | 宽窗、窄窗、重启 | 拖放或设定工具顺序 | 按新顺序显示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 把上一张移到打开之前，跨进程顺序一致 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-18 | 宽窗、窄窗、重启 | 切换密度 | 间距变化，重启保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 紧凑样式与工具顺序在重开后仍生效 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-19 | 宽窗、窄窗、重启 | 恢复默认布局 | 返回默认 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 恢复默认工具栏和面板，第五进程确认 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-20 | 宽窗、窄窗、重启 | 搜索裁剪 | 可操作或说明所缺模块 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 搜索裁剪，唯一命中并打开对应工具 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-21 | 宽窗、窄窗、重启 | 搜索压缩 | 可操作或说明所缺模块 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 搜索压缩，唯一命中并打开另存与压缩对话框 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U4-22 | 宽窗、窄窗、重启 | 搜索直方图 | 可操作或说明所缺模块 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 搜索直方图，唯一命中并展开图表 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-01 | 图形桌面，键盘和混合目录 | 浅色主题 | 文字可读 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 人工检查浅色标题、图标和属性面板对比度 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-02 | 图形桌面，键盘和混合目录 | 深色主题 | 文字可读 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 人工检查深色标题、状态栏、搜索和工具栏 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-03 | 图形桌面，键盘和混合目录 | 仅键盘打开、翻图、退出 | 全程可操作 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 首个进程全程键盘，Ctrl+O 选择后翻图，Ctrl+W 正常退出 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U5-04 | 图形桌面，键盘和混合目录 | Tab 巡回控件 | 焦点可见 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Tab 从画布移动至打开按钮，实际画面有可见蓝色焦点框 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-05 | 图形桌面，键盘和混合目录 | 用辅助技术枚举按钮 | 名称明确且不重复歧义 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | AT-SPI 实际枚举 14 个可见按钮，名称唯一且均能聚焦 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U5-06 | 图形桌面，键盘和混合目录 | 切中文环境 | 中文无方框 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 检查中文标题、系统文件选择器、打开方式菜单和文件名，未见缺字方框 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| U5-07 | 图形桌面，键盘和混合目录 | 以 125% 和 150% 显示 | 无截断或错位 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 125% 和 150% 合成输出核对标题、工具和图像，未见裁切错位 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-08 | 图形桌面，键盘和混合目录 | 小窗口操作 | 菜单和对话框可达 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 430×400 进入三个搜索结果，属性区可见且画布保留至少 140 像素 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-09 | 图形桌面，键盘和混合目录 | 高分屏实测 | 图标、像素检查正确 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | 3840 × 2160 双倍缩放，12 个图标、四个原图坐标和颜色、完整图像与切图复位正确 · hidpi-real-22b/journey/events.json | 通过 | Wayland 软件渲染，逐点比较 1920 × 1280 可见图像 |
| U5-10 | 图形桌面，键盘和混合目录 | 全屏 Esc | 返回正常布局 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 实际 F11 进入后 Esc 返回原浮窗 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-11 | 图形桌面，键盘和混合目录 | 在搜索框输入快捷键字符 | 不触发全局误操作 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 检索框输入 r、i 和方向键未改变图片、编辑或侧栏 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-12 | 图形桌面，键盘和混合目录 | 关闭再启动 | 偏好恢复 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 五次进程依次验证窗口行为、面板、主题和重置 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-13 | 图形桌面，键盘和混合目录 | 普通目录中混入视频 | 翻图跳过 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 含 AVI 的目录正常枚举，图片列表和缩略图排除视频 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-14 | 图形桌面，键盘和混合目录 | 图库打开视频缩略图选项 | 仅生成缩略图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 选中视频选项后出现缩略图，未启动播放器 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U5-15 | 图形桌面，键盘和混合目录 | 用户点击视频 | 交给默认播放器，之前不自动播放 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 点击前无播放窗口，点击后出现隔离 MIME 关联的 FFplay，重开未自动播放 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-01 | 两个可移除测试目录 | 只浏览文件 | 无自动索引 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 浏览、打开侧栏、拒绝索引，均未创建图库 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-02 | 两个可移除测试目录 | 明确选择目录 | 仅索引授权范围 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 明确批准后只登记一个目录，五张图，选装视频后共六项 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-03 | 两个可移除测试目录 | 新建相册并增删成员 | 原图不变 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 建立相册、移出再加入，复开成员正确且源摘要不变 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-04 | 两个可移除测试目录 | 建带名称和彩色标签 | 保存正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 命名标签、颜色 #397acc 和成员跨进程保留 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-05 | 两个可移除测试目录 | 收藏后重启 | 收藏保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 第二进程加载原图和同一图库，收藏仍在 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-06 | 两个可移除测试目录 | 评分后重启 | 星级保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 重开时记录和评分控件均为四星 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-07 | 两个可移除测试目录 | 组合筛选 | 只返回符合项 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 组合相册、标签、最低四星与收藏，仅返回目标项 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-08 | 两个可移除测试目录 | 名称搜索 | 返回匹配项 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 中文名称搜索只返回预期原件 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-09 | 两个可移除测试目录 | 按拍摄时间查找 | 缺失时间不伪造 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 拍摄日期筛选仅返回带目标 EXIF 日期的样本 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-10 | 两个可移除测试目录 | 输入完全相同的副本 | 哈希后再逐字节核对 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 两个独立文件系统，三张等长 BMP 仅前两张内容相同，排除末字节不同的第三张 · logs/mount-guard-real-21a.log | 通过 | 只在临时索引制造摘要相同的候选，三份原件摘要不变 |
| U6-11 | 两个可移除测试目录 | 输入相近非相同图 | 单列相似候选，不自动删除 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 一组相同和一对相似分别呈现，八项输入摘要均未改变 · library-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U6-12 | 两个可移除测试目录 | 设备断开 | 记录保留并标离线 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 卸载后四星和收藏保留，离线项默认隐藏 · logs/mount-guard-real-17a.log | 通过 | 两个独立临时卷，USB 和网络目录另验 |
| U6-13 | 两个可移除测试目录 | 原设备重连 | 复核身份后恢复 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 同路径另一卷被拒绝，重挂原卷并重扫后恢复四星和收藏 · logs/mount-guard-real-17a.log | 通过 | 两个独立临时卷，USB 和网络目录另验 |
| U6-14 | 两个可移除测试目录 | 同路径换不同文件 | 不继承旧标记 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 同路径换图后分配新身份，原相册、标签、收藏及五星仅留在旧记录 · logs/mount-guard-real-21a.log | 通过 | 只在临时索引制造摘要相同的候选，三份原件摘要不变 |
| U7-01 | 有完整标记与无标记两组文件 | 核对像素尺寸 | 与基准一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 方向校正后的显示尺寸为 280×420，符合输入 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-02 | 有完整标记与无标记两组文件 | 核对实际格式 | 不依赖扩展名 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | JPEG 与 PNG 互换后缀仍显示真实格式，损坏图报错后再次打开正常 · properties-real-21a/journey/events.json | 通过 | 独立进程读取中文属性控件，原件摘要保持 |
| U7-03 | 有完整标记与无标记两组文件 | 核对文件长度 | 与 stat 一致 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | JPEG 7,672 字节，PNG 1,687 字节，五次属性显示与实物一致 · properties-real-21a/journey/events.json | 通过 | 独立进程读取中文属性控件，原件摘要保持 |
| U7-04 | 有完整标记与无标记两组文件 | 核对快门光圈感光度 | 与参考工具一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 与 ExifTool 写入的 1/200 秒、ƒ/4、ISO 200、50 mm 逐项匹配 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-05 | 有完整标记与无标记两组文件 | 核对 EXIF 方向 | 显示方向正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 方向 6 标明 90°，输出尺寸已交换 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-06 | 有完整标记与无标记两组文件 | 查看 EXIF | 字段可读 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | EXIF 至少七项，逐项核对型号、拍摄时间及曝光参数 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-07 | 有完整标记与无标记两组文件 | 查看 IPTC | 字段可读 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | IPTC 关键词与样本一致 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-08 | 有完整标记与无标记两组文件 | 查看 XMP | 字段可读 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | XMP 标题与样本一致 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-09 | 有完整标记与无标记两组文件 | 查看 ICC | 标注源和输出 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 有配置时界面标明 ICC 转为 sRGB，停用后标明未转换 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-10 | 有完整标记与无标记两组文件 | 查看 GPS | 有值才展示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 合成南纬及西经符号正确，定位区默认折叠 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-11 | 有完整标记与无标记两组文件 | 打开无元数据图 | 不伪造字段 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 无标签图未显示虚构的 EXIF、IPTC、XMP 或 GPS · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-12 | 有完整标记与无标记两组文件 | 扫描日志 | 无定位、私有路径或原图内容 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 默认日志为空，配置仅含预设选项，16 项合成内容、定位和路径标记未泄漏 · properties-real-21a/journey/events.json | 通过 | 独立进程读取中文属性控件，原件摘要保持 |
| U7-13 | 有完整标记与无标记两组文件 | 切透明背景 | 透明区显示变化 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 白底与黑底切换状态和屏幕均变化 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-14 | 有完整标记与无标记两组文件 | 点取已知像素 | 坐标和 RGBA 一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 取样 12,16，坐标与十六进制 RGBA 一致 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-15 | 有完整标记与无标记两组文件 | 显示直方图 | 与参考分布一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 独立统计 RGB 各 256 个区间，768 项全部相同 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-16 | 有完整标记与无标记两组文件 | 嵌入非 sRGB 配置 | 转换后像素在容差内 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | A98 转 sRGB 对照 288000 像素，最大通道误差 0，透明度逐字节一致 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-17 | 有完整标记与无标记两组文件 | 切 RAW 内嵌预览 | 明确标识内嵌 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 切到内嵌预览 3456×2304，明确标注来源 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-18 | 有完整标记与无标记两组文件 | 切 RAW 实解 | 与预览区分 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 切回实际显影 3474×2314，明确区分预览 · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U7-19 | 有完整标记与无标记两组文件 | 打开 HDR 或 EXR | 显示 SDR 映射提示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | EXR 和 HDR 都显示 SDR 映射，不推断硬件 HDR · inspect-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-01 | 原图与独立参考，逐项另存后复开 | 裁剪已知区域 | 尺寸和基准像素正确 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 从 (37,19) 精确裁出 198×147，复开逐像素一致 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-02 | 原图与独立参考，逐项另存后复开 | 旋转九十度 | 方向和像素正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 实装另存后重新读取，640×960 的全部 RGBA 与独立旋转结果一致 · edit-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-03 | 原图与独立参考，逐项另存后复开 | 水平和垂直翻转 | 坐标映射正确 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 水平、垂直各导出一张，逐像素核对 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-04 | 原图与独立参考，逐项另存后复开 | 调整尺寸 | 目标尺寸正确 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 锁定比例宽 243 自动得高 162，复开尺寸与像素正确 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-05 | 原图与独立参考，逐项另存后复开 | 更改压缩率 | 质量与大小有变化 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | JPEG 质量 18 和 96 分别 8835、64324 字节，平均绝对误差 6.56 和 1.07 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-06 | 原图与独立参考，逐项另存后复开 | 转码不同格式 | 文件头与目标一致 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | PNG、JPEG、WebP、TIFF 文件头、复开像素及损失范围正确 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-07 | 原图与独立参考，逐项另存后复开 | 叠加文字 | 标注可见 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 实际点选写入中英文字，复开检查墨色面积及范围 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-08 | 原图与独立参考，逐项另存后复开 | 绘制箭头 | 端点和箭头可见 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 实际拖出箭头，复查起点、线段、两侧箭翼和尖端 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-09 | 原图与独立参考，逐项另存后复开 | 画笔涂写 | 轨迹正确 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 四点折线，复开核对拐点、线段和两端 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-10 | 原图与独立参考，逐项另存后复开 | 区域马赛克 | 仅选区像素化 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 168×136 选区形成色块，外部像素未变 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-11 | 原图与独立参考，逐项另存后复开 | 调色 | 目标通道按预期变化 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 亮度 50%，逐通道核对全部源像素减半 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-12 | 原图与独立参考，逐项另存后复开 | 批量重命名 | 逐项复开且哈希不变 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 十张改名，复开像素与原始 SHA-256 均匹配 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-13 | 原图与独立参考，逐项另存后复开 | 批量导出 | 逐项复开核对 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 批量预览无冲突，两项成功并分别复开，全部 RGBA 对照通过 · edit-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-14 | 原图与独立参考，逐项另存后复开 | 撤销多次 | 回到初始像素 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 连续撤销三次，每步与独立参考一致，最后恢复初始像素 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-15 | 原图与独立参考，逐项另存后复开 | 重做多次 | 恢复结果 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 连续重做三次，各步像素摘要及最终文件一致 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-16 | 原图与独立参考，逐项另存后复开 | 编辑后关闭标签或退出 | 提示并能取消 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 带草稿关闭标签出现保护提示，取消后编辑仍在 · edit-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-17 | 原图与独立参考，逐项另存后复开 | 默认导出 | 强制另存，原图不变 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 默认另存对话框生成独立副本，原件 SHA-256 保持 · edit-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-18 | 原图与独立参考，逐项另存后复开 | 透明图转 JPEG | 确认前提示透明度损失 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | JPEG 确认前提示铺白，复开核对透明区、其余颜色及原件 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-19 | 原图与独立参考，逐项另存后复开 | 导出动图单帧 | 提示动画损失 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 两帧动画导出前提示仅当前帧，复开与所选帧相同 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-20 | 原图与独立参考，逐项另存后复开 | 导出含 ICC 图 | 提示配置转换或丢失 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 导出前提示原 ICC 不写入，核实源有配置且副本不含配置 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-21 | 原图与独立参考，逐项另存后复开 | 导出含 EXIF 图 | 提示元数据损失 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 导出前提示不复制 EXIF，核实原件保留描述、副本未携带 · edits-real-17b/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-22 | 原图与独立参考，逐项另存后复开 | 尝试覆盖源 | 明确二次确认 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 覆盖前显示二次确认，返回时未写入且草稿仍在 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| U8-23 | 原图与独立参考，逐项另存后复开 | 外部修改源后确认覆盖 | 阻止覆盖且保留新内容 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 确认期间外部替换原件，阻止覆盖并保留外部内容与草稿 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F1-01-1-V | JPEG (.jpg) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · JPEG，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-01-1 | 通过 | 开发实装，最终候选重跑 |
| F1-01-1-X | JPEG (.jpg) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-01-1 | 通过 | 开发实装，最终候选重跑 |
| F1-01-2-V | JPEG (.jpeg) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · JPEG，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-01-2 | 通过 | 开发实装，最终候选重跑 |
| F1-01-2-X | JPEG (.jpeg) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-01-2 | 通过 | 开发实装，最终候选重跑 |
| F1-02-1-V | PNG (.png) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · PNG，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-02-1 | 通过 | 开发实装，最终候选重跑 |
| F1-02-1-X | PNG (.png) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-02-1 | 通过 | 开发实装，最终候选重跑 |
| F1-03-1-V | BMP (.bmp) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · BMP，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-03-1 | 通过 | 开发实装，最终候选重跑 |
| F1-03-1-X | BMP (.bmp) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-03-1 | 通过 | 开发实装，最终候选重跑 |
| F1-04-1-V | GIF (.gif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · GIF，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-04-1 | 通过 | 开发实装，最终候选重跑 |
| F1-04-1-X | GIF (.gif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-04-1 | 通过 | 开发实装，最终候选重跑 |
| F1-05-1-V | GIF动画 (.gif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对帧序、时长和循环 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · GIF，像素、方向与透明度符合清单，100/200/300 ms，播放 3 次 · matrix-real-21a/results.json#F1-05-1 | 通过 | 开发实装，最终候选重跑 |
| F1-05-1-X | GIF动画 (.gif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-05-1 | 通过 | 开发实装，最终候选重跑 |
| F1-06-1-V | WebP (.webp) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · WEBP，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-06-1 | 通过 | 开发实装，最终候选重跑 |
| F1-06-1-X | WebP (.webp) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-06-1 | 通过 | 开发实装，最终候选重跑 |
| F1-07-1-V | ICO (.ico) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 32×32，Pillow · ICO，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-07-1 | 通过 | 开发实装，最终候选重跑 |
| F1-07-1-X | ICO (.ico) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-07-1 | 通过 | 开发实装，最终候选重跑 |
| F1-08-1-V | TIFF (.tif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · TIFF，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-08-1 | 通过 | 开发实装，最终候选重跑 |
| F1-08-1-X | TIFF (.tif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-08-1 | 通过 | 开发实装，最终候选重跑 |
| F1-08-2-V | TIFF (.tiff) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · TIFF，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F1-08-2 | 通过 | 开发实装，最终候选重跑 |
| F1-08-2-X | TIFF (.tiff) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F1-08-2 | 通过 | 开发实装，最终候选重跑 |
| F2-01-1-V | AVIF (.avif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · AVIF，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F2-01-1 | 通过 | 开发实装，最终候选重跑 |
| F2-01-1-X | AVIF (.avif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-01-1 | 通过 | 开发实装，最终候选重跑 |
| F2-02-1-V | HEIC (.heic) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，libheif，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F2-02-1 | 通过 | 开发实装，最终候选重跑 |
| F2-02-1-X | HEIC (.heic) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-02-1 | 通过 | 开发实装，最终候选重跑 |
| F2-03-1-V | HEIF (.heif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，libheif，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F2-03-1 | 通过 | 开发实装，最终候选重跑 |
| F2-03-1-X | HEIF (.heif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-03-1 | 通过 | 开发实装，最终候选重跑 |
| F2-04-1-V | JPEG-XL (.jxl) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，libjxl，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F2-04-1 | 通过 | 开发实装，最终候选重跑 |
| F2-04-1-X | JPEG-XL (.jxl) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-04-1 | 通过 | 开发实装，最终候选重跑 |
| F2-05-1-V | APNG (.apng) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对帧序、时长和循环 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · PNG，像素、方向与透明度符合清单，100/200/300 ms，播放 2 次 · matrix-real-21a/results.json#F2-05-1 | 通过 | 开发实装，最终候选重跑 |
| F2-05-1-X | APNG (.apng) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-05-1 | 通过 | 开发实装，最终候选重跑 |
| F2-05-2-V | APNG (.png) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对帧序、时长和循环 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · PNG，像素、方向与透明度符合清单，100/200/300 ms，播放 2 次 · matrix-real-21a/results.json#F2-05-2 | 通过 | 开发实装，最终候选重跑 |
| F2-05-2-X | APNG (.png) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-05-2 | 通过 | 开发实装，最终候选重跑 |
| F2-06-1-V | 动态WebP (.webp) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对帧序、时长和循环 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · WEBP，像素、方向与透明度符合清单，100/200/300 ms，播放 2 次 · matrix-real-21a/results.json#F2-06-1 | 通过 | 开发实装，最终候选重跑 |
| F2-06-1-X | 动态WebP (.webp) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-06-1 | 通过 | 开发实装，最终候选重跑 |
| F2-07-1-V | 动态AVIF (.avif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对帧序、时长和循环 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · AVIF，像素、方向与透明度符合清单，100/200/300 ms，播放 3 次 · matrix-real-21a/results.json#F2-07-1 | 通过 | 开发实装，最终候选重跑 |
| F2-07-1-X | 动态AVIF (.avif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F2-07-1 | 通过 | 开发实装，最终候选重跑 |
| F3-01-1-V | CR2 (.cr2) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 3474×2314，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.980、1.000 · matrix-real-21a/results.json#F3-01-1 | 通过 | 开发实装，最终候选重跑 |
| F3-01-1-X | CR2 (.cr2) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-01-1 | 通过 | 开发实装，最终候选重跑 |
| F3-02-1-V | CR3 (.cr3) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 3407×2271，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.994、1.000 · matrix-real-21a/results.json#F3-02-1 | 通过 | 开发实装，最终候选重跑 |
| F3-02-1-X | CR3 (.cr3) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-02-1 | 通过 | 开发实装，最终候选重跑 |
| F3-03-1-V | NEF (.nef) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 2482×1648，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.997、1.000 · matrix-real-21a/results.json#F3-03-1 | 通过 | 开发实装，最终候选重跑 |
| F3-03-1-X | NEF (.nef) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-03-1 | 通过 | 开发实装，最终候选重跑 |
| F3-04-1-V | ARW (.arw) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 2784×1872，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.992、1.000 · matrix-real-21a/results.json#F3-04-1 | 通过 | 开发实装，最终候选重跑 |
| F3-04-1-X | ARW (.arw) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-04-1 | 通过 | 开发实装，最终候选重跑 |
| F3-05-1-V | RAF (.raf) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 4952×3288，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.975、1.000 · matrix-real-21a/results.json#F3-05-1 | 通过 | 开发实装，最终候选重跑 |
| F3-05-1-X | RAF (.raf) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-05-1 | 通过 | 开发实装，最终候选重跑 |
| F3-06-1-V | DNG (.dng) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 2088×1552，LibRaw 实际显影，像素、方向与透明度符合清单，实解与内嵌预览相关系数 0.960、1.000 · matrix-real-21a/results.json#F3-06-1 | 通过 | 开发实装，最终候选重跑 |
| F3-06-1-X | DNG (.dng) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-06-1 | 通过 | 开发实装，最终候选重跑 |
| F3-07-1-V | PSD (.psd) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，记录合成或预览来源及无预览行为 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，文档合成图，像素、方向与透明度符合清单，缺少可渲染内容时 SG-DECODE，下一张可读 · matrix-real-21a/results.json#F3-07-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F3-07-1-X | PSD (.psd) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-07-1 | 通过 | 开发实装，最终候选重跑 |
| F3-08-1-V | PSB (.psb) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，记录合成或预览来源及无预览行为 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，文档合成图，像素、方向与透明度符合清单，缺少可渲染内容时 SG-DECODE，下一张可读 · matrix-real-21a/results.json#F3-08-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F3-08-1-X | PSB (.psb) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-08-1 | 通过 | 开发实装，最终候选重跑 |
| F3-09-1-V | XCF (.xcf) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，记录合成或预览来源及无预览行为 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，XCF 图层合成，像素、方向与透明度符合清单，缺少可渲染内容时 SG-DECODE，下一张可读 · matrix-real-21a/results.json#F3-09-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F3-09-1-X | XCF (.xcf) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-MISMATCH，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-09-1 | 通过 | 开发实装，最终候选重跑 |
| F3-10-1-V | KRA (.kra) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，记录合成或预览来源及无预览行为 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，KRA 合成预览，像素、方向与透明度符合清单，缺少可渲染内容时 SG-PREVIEW，下一张可读 · matrix-real-21a/results.json#F3-10-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F3-10-1-X | KRA (.kra) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-10-1 | 通过 | 开发实装，最终候选重跑 |
| F3-11-1-V | SVG (.svg) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，librsvg，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F3-11-1 | 通过 | 开发实装，最终候选重跑 |
| F3-11-1-X | SVG (.svg) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-EXTERNAL，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-11-1 | 通过 | 开发实装，最终候选重跑 |
| F3-12-1-V | SVGZ (.svgz) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，librsvg，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F3-12-1 | 通过 | 开发实装，最终候选重跑 |
| F3-12-1-X | SVGZ (.svgz) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-12-1 | 通过 | 开发实装，最终候选重跑 |
| F3-13-1-V | EPS (.eps) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Ghostscript · EPS，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F3-13-1 | 通过 | 开发实装，最终候选重跑 |
| F3-13-1-X | EPS (.eps) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-MISMATCH，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-13-1 | 通过 | 开发实装，最终候选重跑 |
| F3-14-1-V | EXR (.exr) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，SDR 映射 · arctan，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F3-14-1 | 通过 | 开发实装，最终候选重跑 |
| F3-14-1-X | EXR (.exr) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-14-1 | 通过 | 开发实装，最终候选重跑 |
| F3-15-1-V | HDR (.hdr) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，SDR 映射 · arctan，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F3-15-1 | 通过 | 开发实装，最终候选重跑 |
| F3-15-1-X | HDR (.hdr) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-MISMATCH，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F3-15-1 | 通过 | 开发实装，最终候选重跑 |
| F4-01-1-V | DDS (.dds) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · DDS，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-01-1 | 通过 | 开发实装，最终候选重跑 |
| F4-01-1-X | DDS (.dds) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-01-1 | 通过 | 开发实装，最终候选重跑 |
| F4-02-1-V | TGA (.tga) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · TGA，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-02-1 | 通过 | 开发实装，最终候选重跑 |
| F4-02-1-X | TGA (.tga) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-02-1 | 通过 | 开发实装，最终候选重跑 |
| F4-03-1-V | QOI (.qoi) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · QOI，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-03-1 | 通过 | 开发实装，最终候选重跑 |
| F4-03-1-X | QOI (.qoi) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-LIMIT，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-03-1 | 通过 | 开发实装，最终候选重跑 |
| F4-04-1-V | PCX (.pcx) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · PCX，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-04-1 | 通过 | 开发实装，最终候选重跑 |
| F4-04-1-X | PCX (.pcx) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-04-1 | 通过 | 开发实装，最终候选重跑 |
| F4-05-1-V | JP2 (.jp2) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · JPEG2000，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-05-1 | 通过 | 开发实装，最终候选重跑 |
| F4-05-1-X | JP2 (.jp2) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-05-1 | 通过 | 开发实装，最终候选重跑 |
| F4-06-1-V | PDF (.pdf) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Poppler · 72 dpi，像素、方向与透明度符合清单 · matrix-real-21a/results.json#F4-06-1 | 通过 | 开发实装，最终候选重跑 |
| F4-06-1-X | PDF (.pdf) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-06-1 | 通过 | 开发实装，最终候选重跑 |
| F4-07-1-V | 多页TIFF (.tif) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对首中末页 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · TIFF，像素、方向与透明度符合清单，首中末页顺序正确 · matrix-real-21a/results.json#F4-07-1 | 通过 | 开发实装，最终候选重跑 |
| F4-07-1-X | 多页TIFF (.tif) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-07-1 | 通过 | 开发实装，最终候选重跑 |
| F4-07-2-V | 多页TIFF (.tiff) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对首中末页 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Pillow · TIFF，像素、方向与透明度符合清单，首中末页顺序正确 · matrix-real-21a/results.json#F4-07-2 | 通过 | 开发实装，最终候选重跑 |
| F4-07-2-X | 多页TIFF (.tiff) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-07-2 | 通过 | 开发实装，最终候选重跑 |
| F4-08-1-V | 多页PDF (.pdf) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，核对首中末页 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，Poppler · 72 dpi，像素、方向与透明度符合清单，首中末页顺序正确 · matrix-real-21a/results.json#F4-08-1 | 通过 | 开发实装，最终候选重跑 |
| F4-08-1-X | 多页PDF (.pdf) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F4-08-1 | 通过 | 开发实装，最终候选重跑 |
| F5-01-1-V | ZIP (.zip) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，逐条浏览且无落地解压 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，归档只读条目，像素、方向与透明度符合清单，三项往返，目录无写入 · matrix-real-21a/results.json#F5-01-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F5-01-1-X | ZIP (.zip) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F5-01-1 | 通过 | 开发实装，最终候选重跑 |
| F5-02-1-V | RAR (.rar) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，逐条浏览且无落地解压 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，归档只读条目，像素、方向与透明度符合清单，三项往返，目录无写入 · matrix-real-21a/results.json#F5-02-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F5-02-1-X | RAR (.rar) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F5-02-1 | 通过 | 开发实装，最终候选重跑 |
| F5-03-1-V | 7Z (.7z) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，逐条浏览且无落地解压 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，归档只读条目，像素、方向与透明度符合清单，三项往返，目录无写入 · matrix-real-21a/results.json#F5-03-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F5-03-1-X | 7Z (.7z) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F5-03-1 | 通过 | 开发实装，最终候选重跑 |
| F5-04-1-V | CBZ (.cbz) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，逐条浏览且无落地解压 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，归档只读条目，像素、方向与透明度符合清单，三项往返，目录无写入 · matrix-real-21a/results.json#F5-04-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F5-04-1-X | CBZ (.cbz) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F5-04-1 | 通过 | 开发实装，最终候选重跑 |
| F5-05-1-V | CBR (.cbr) | 核对清单来源、权利、哈希，解码合法样本 | 像素、尺寸、方向、透明度与独立基准相符，逐条浏览且无落地解压 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 96×64，归档只读条目，像素、方向与透明度符合清单，三项往返，目录无写入 · matrix-real-21a/results.json#F5-05-1、edges-real-21a/edges.json | 通过 | 开发实装，最终候选重跑 |
| F5-05-1-X | CBR (.cbr) | 打开损坏样本再开正常图 | 拒绝坏样本，恢复正确像素 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | SG-DECODE，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变 · matrix-real-21a/results.json#F5-05-1 | 通过 | 开发实装，最终候选重跑 |
| F0-01 | 空配置与独立勾选 | 安装器查看最小核心 | 说明必要依赖 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 安装说明列出核心 11 项依赖、首次看图步骤、授权要求和 12 个可复制的组件包名 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-02 | 空配置与独立勾选 | 不选格式 | 提示后果且能返回 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 空格式警告可关闭，保留原选择 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-03 | 空配置与独立勾选 | 逐级快捷选择 | 五级累进，仅影响格式 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 逐次切换并核对五级集合 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-04 | 空配置与独立勾选 | 按名称查找 | 命中对应项 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 按名称搜索多页 TIFF，仅显示多页项 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-05 | 空配置与独立勾选 | 按后缀查找 | 命中对应项 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 输入 .jp2 仅显示相应格式 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-06 | 空配置与独立勾选 | 逐一增减 | 反映自定义状态 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 单独取消 JP2 显示自定义，复启恢复原子集 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-07 | 空配置与独立勾选 | 选择较低等级 | 不自动卸载 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 保存常规等级后再次探测，12 个已装组件和版本不变 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-08 | 空配置与独立勾选 | 两个格式共用库 | 只计一次空间 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 仅 PNG 与 PNG 加 JPEG 共用同一常规组件，系统计划仅计一次 266 字节 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-09 | 空配置与独立勾选 | 停用一个共享格式 | 另一个仍能解码 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 停用 JPEG 出现提示，重新打开 PNG 并核对中心色 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-10 | 空配置与独立勾选 | 选择全部 | 不擅自启用图库和编辑 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 关闭四个功能再选全部，四项均保持关闭 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| F0-11 | 空配置与独立勾选 | 逐项开关其他功能 | 互相独立 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 逐一切换专业信息、图库、编辑及视频，核对其他功能与格式未变 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-01 | 隔离测试副本，保存前后 SHA-256 | 同目录暂存及复开 | 验证失败不发布，源未变 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 截断同目录临时文件后由实际解码器拒绝，未发布，原件完整 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-02 | 隔离测试副本，保存前后 SHA-256 | 批量预览同名冲突 | 明确成功、失败和跳过 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 预览识别重名，执行时新冲突失败，另一项成功并复开，逐项核对 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-03 | 隔离测试副本，保存前后 SHA-256 | 批量中途取消 | 未处理项记录取消，原图完好 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 十项中完成 1 项后取消剩余项，复核原件及实际输出 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-04 | 隔离测试副本，保存前后 SHA-256 | 只读目标 | 无写入，保留草稿 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 目标无写权限时明确提示，旋转草稿保留，恢复权限后正确另存 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-05 | 隔离测试副本，保存前后 SHA-256 | 目标文件系统写满 | 报告不足且源未变 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 实际 256 KiB 临时卷写满，报告 WRITE-SPACE，原图未变 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-06 | 隔离测试副本，保存前后 SHA-256 | 断开外盘 | 无误写或静默丢失 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | 断开后单张和两项批量保存均失败，重连后旧目标仍拒绝，重选后旋转草稿和两份副本逐像素正确 · usb-real-22a/journey/events.json | 通过 | 来宾内核停用及重新授权专用虚拟 USB 存储，未接触物理外设 |
| SAFE-07 | 隔离测试副本，保存前后 SHA-256 | 写入中终止 | 原文件完整，残留可说明 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 复开后交换前写入进程退出，原件完整，残留临时文件逐像素为旋转副本 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-08 | 隔离测试副本，保存前后 SHA-256 | 并发重名目标 | 不覆盖既有数据 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 预览后另一个写入者抢占目标，原有文件字节不变 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-09 | 隔离测试副本，保存前后 SHA-256 | 占用或锁定目标 | 提示并保护旧内容 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 独立文件描述符占用原件，拒绝覆盖，草稿保留 · destination-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-10 | 隔离测试副本，保存前后 SHA-256 | 删除到回收站 | 可找回 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 在独立数据目录调用实际 GIO 回收站，核对恢复信息及文件摘要 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-11 | 隔离测试副本，保存前后 SHA-256 | 回收站不可用 | 停止，不永久删除 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 回收站路径被占用，GIO 失败后停止，原件及占位文件均未变 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-12 | 隔离测试副本，保存前后 SHA-256 | 源或目标为替换符号链接 | 拒绝写到无关位置 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 输入和输出链接均被拒绝，无关图片未变 · store-real-17b/events.json | 通过 | 开发实装，最终候选重跑 |
| SAFE-13 | 隔离测试副本，保存前后 SHA-256 | 恶意归档越界名 | 拒绝且无外部写入 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 含父级路径的 ZIP 被拒绝，未生成外部文件 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-14 | 隔离测试副本，保存前后 SHA-256 | 归档超量展开 | 在限额内拒绝 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 单项解压后 97 MiB，超过 96 MiB 上限，拒绝读取 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-15 | 隔离测试副本，保存前后 SHA-256 | 超像素输入 | 降采样或安全拒绝 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 16001×10000 单色 PNG 被像素上限拒绝 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-16 | 隔离测试副本，保存前后 SHA-256 | 帧数过多 | 安全拒绝 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 1025 帧 GIF 被拒绝 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-17 | 隔离测试副本，保存前后 SHA-256 | 嵌套归档 | 受深度限制 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 图片与嵌套 ZIP 并存时拒绝整个归档 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-18 | 隔离测试副本，保存前后 SHA-256 | 解码超时 | 终止进程树并能继续浏览 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 实装看门计时 22.025 秒，4 个进程全部退出，正常解码恢复 · boundary-real-20a/boundary.json | 通过 | 仅临时服务内替换工作负载，核对实装隔离和进程回收 |
| SAFE-19 | 隔离测试副本，保存前后 SHA-256 | 文档或矢量外部引用 | 不访问外部文件 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | SVG 引用了同目录测试 PNG，显示拒绝外部资源 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-20 | 隔离测试副本，保存前后 SHA-256 | 解码器尝试联网 | 被拒绝 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 父进程可连回环，独立网络命名空间的解码进程连接失败，监听端未接到请求 · boundary-real-20a/boundary.json | 通过 | 仅临时服务内替换工作负载，核对实装隔离和进程回收 |
| SAFE-21 | 隔离测试副本，保存前后 SHA-256 | 解码器尝试写任意路径 | 被拒绝 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 父进程可写，解码进程不能写入该目录，私有临时卷可用 · boundary-real-20a/boundary.json | 通过 | 仅临时服务内替换工作负载，核对实装隔离和进程回收 |
| SAFE-22 | 隔离测试副本，保存前后 SHA-256 | 加密归档 | 提示限制 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 实际加密 ZIP 明确提示加密限制 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-23 | 隔离测试副本，保存前后 SHA-256 | 分卷归档 | 提示限制 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 三卷重组后与原 PNG 一致，打开首段提示需要完整归档 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-24 | 隔离测试副本，保存前后 SHA-256 | 非 UTF-8 条目名 | 安全展示或说明编码限制 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 非 UTF-8 条目显示名称编码限制 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| SAFE-25 | 隔离测试副本，保存前后 SHA-256 | 归档含可执行内容 | 不执行 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 含可执行权限的惰性文本条目被忽略，只读到一张正确 PNG，目录无新文件 · limits-real-20a/journey/events.json | 通过 | 每次复开对照 PNG，原件摘要不变 |
| M1-01 | 干净 Arch 与隔离签名仓 | 无 Sky 服务启动 | 核心可用 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 启动前用户与系统总线、进程均无 Sky 服务，普通用户可独立打开与切换图片 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| M1-02 | 干净 Arch 与隔离签名仓 | 普通用户请求合法模块 | 经授权后端执行系统包事务 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 本地普通用户通过 Polkit 执行卸装 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M1-03 | 干净 Arch 与隔离签名仓 | 提交未知模块 ID 或动作 | 拒绝且无命令注入 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 实装助手十次拒绝无效 ID、动作或参数，均返回 M-INPUT，助手和包清单未变 · external-real-21a/journey/events.json | 通过 | 独立 Arch 来宾，yay 13.1.0，仅使用签名测试仓 |
| M1-04 | 干净 Arch 与隔离签名仓 | 下载并安装签名模块 | 签名可信，功能样本通过 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 签名仓下载、安装和功能验证，两样本可读 · tx-25a/M3-03/result.json | 通过 | 开发实装，最终候选重跑 |
| M1-05 | 干净 Arch 与隔离签名仓 | 检查交付包 | 无测试密钥或仓配置 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 清单及允许的内容审核及 SHA-256 复核通过 · logs/pkg-audit-25.log | 通过 | 开发实装，最终候选重跑 |
| M1-06 | 干净 Arch 与隔离签名仓 | 外部 pacman 变更 | 重新探测真实状态 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 外部移除、安装、同版替换均重探测，个人选择保留 · system-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M1-07 | 干净 Arch 与隔离签名仓 | 外部 yay 变更 | 重新探测真实状态 | d0e6ead01c / 0.1.0-21 / b26a001be2b3 / 0af5accc33e3 | 外部移除再装回 extra，面板从未安装恢复启用，保留格式选择，两个模块验图通过 · external-real-21a/journey/events.json | 通过 | 独立 Arch 来宾，yay 13.1.0，仅使用签名测试仓 |
| M1-08 | 干净 Arch 与隔离签名仓 | Sky Linux 选择同批次依赖 | 不混源和部分升级 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Arch 临时签名仓同批计划通过，错源、错摘要、版本与依赖冲突被拒 · catalogue-real-25a/results.json | 阻塞 | 缺少 Sky Linux 候选及发行版核准矩阵，未验发行版事务 |
| M2-01 | 安装与启用偏好分离 | 首次探测 | 显示未安装 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 仅核心且用户配置为空，实际首次探测常规图像为未安装并显示安装按钮 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| M2-02 | 安装与启用偏好分离 | 下载包时 | 显示下载中 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 下载中显示进度，HTTP 503 在连接阶段标为下载中 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-03 | 安装与启用偏好分离 | 校验时 | 显示校验中 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 已观察到下载后和系统提交前的两次校验 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-04 | 安装与启用偏好分离 | 事务中 | 显示安装中 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 安装中取消按钮隐藏，显示安全停止点 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-05 | 安装与启用偏好分离 | 安装后关闭开关 | 已安装停用，释放任务，保留配置 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 停用 extra 和图库，释放图库资源，保留四项格式偏好 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-06 | 安装与启用偏好分离 | 再次打开同一开关 | 启用并能解码 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 原开关恢复四种格式，复验成功，未恢复已取消的 JP2 · modules-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-07 | 安装与启用偏好分离 | 破坏加载条件 | 显示故障 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 实际加载失败，组件显示故障且提供修复入口，恢复后实图验证成功 · tx-25a/M4-18/result.json | 通过 | 开发实装，最终候选重跑 |
| M2-08 | 安装与启用偏好分离 | 需要重启时 | 显示需重启 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 核心被替换时显示需重启，禁止继续变更组件 · system-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-09 | 安装与启用偏好分离 | 点击单独卸载 | 展示影响和共享依赖 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 确认前列出所有用户影响、保留照片和配置、Pillow 与 OpenJPEG 依赖 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-10 | 安装与启用偏好分离 | 确认卸载 | 其他应用及用户资料保留 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 移除 extra 后保留位图、偏好、共享依赖与原图 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-11 | 安装与启用偏好分离 | 连续重复请求 | 去重和互斥 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 安装请求复用同一任务，取消后未安装 · system-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M2-12 | 安装与启用偏好分离 | 重启对账 | 与实际包一致 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 三次独立启动按实际版本对账，均无重复提交 · reconcile-15a-15、reconcile-15a-16b、reconcile-15b-17 | 通过 | 核对三个不同的启动标识和中断阶段 |
| M2-13 | 安装与启用偏好分离 | 切换测试用户 | 系统包共享，个人启停独立 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两个 UID 使用同一包，第一人启用，第二人停用，回看第一人不变 · auth-real-25a/system.txt | 通过 | 开发实装，最终候选重跑 |
| M2-14 | 安装与启用偏好分离 | 长时间闲置 | 不自动卸载 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 实装后不启用视频组件，跟踪版本、清单、系统包及操作记录 · soak-full-25a/journey/resources.jsonl | 未测 | 进行中，须核对开始和结束状态 |
| M3-01 | 受控下载源 | 勾选缺失模块 | 展示下载量、落盘、依赖、版本及权限 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 勾选 QOI，显示缓存命中、增量 0 B、暂存、依赖、版本及管理员要求 · system-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-02 | 受控下载源 | 下载过程中 | 显示进度、速度与剩余量 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 实际传输时显示当前量、总量、速度与剩余量，两次暂停后进度稳定 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-03 | 受控下载源 | 暂停后同一对象继续 | 支持时按 Range 续传 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 请求偏移 2048，应答偏移 2048，一次安装，两样本均可读 · tx-25a/M3-03/result.json | 通过 | 开发实装，最终候选重跑 |
| M3-04 | 受控下载源 | 暂停后远端对象变化 | 丢弃不匹配分段并重新验证 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 请求偏移 2048，应答偏移 0，一次安装，两样本均可读 · tx-25a/M3-04/result.json | 通过 | 开发实装，最终候选重跑 |
| M3-05 | 受控下载源 | 取消下载 | 停止且状态可恢复 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 暂停后取消，M-CANCEL 读回，旧包未变，重新下载和验证通过 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-06 | 受控下载源 | 手动重试 | 不自动无限重试 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 拒绝后由用户重试授权，重新安装后两样本可读 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-07 | 受控下载源 | 提交包管理阶段取消 | 说明安全停止点 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 进入提交后取消无效，控件隐藏且明确说明安全停止点 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-08 | 受控下载源 | 安装验证链逐阶段检查 | 全部成功并解码真实样本才报告可用 | 2d87ed0b91 / 0.1.0-17 / 13182562daef / 5ca90a6a1eaf | 校验、授权、签名安装及两张图验证完成后报告成功，安装一次 · transfer-real-17a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M3-09 | 受控下载源 | 回退失败 | 说明残留与下一步 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | 首次安装验图失败，回退时取消授权，保留故障记录并说明残留，手动重试移除和重装通过 · rollback-real-22a/journey/events.json | 通过 | 仅在私有挂载中令探测失败，两次另行确认授权，未自动卸载依赖 |
| M4-01 | 本地隔离签名仓与已装格式 | 注入网络断开并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 下载中 M-OFFLINE，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-01/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-02 | 本地隔离签名仓与已装格式 | 注入请求超时并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 下载中 M-TIMEOUT，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-02/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-03 | 本地隔离签名仓与已装格式 | 注入服务器返回故障并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 下载中 M-SERVER，HTTP 503，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-03/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-04 | 本地隔离签名仓与已装格式 | 注入目标磁盘不足并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，显示所需、可用和差额，不清理用户文件 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 检查 M-SPACE，需 6672 B，可用 4096 B，差 2576 B，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-04/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-05 | 本地隔离签名仓与已装格式 | 注入缓存不足并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，显示所需、可用和差额，不清理用户文件 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 检查 M-CACHE，需 6672 B，可用 4096 B，差 2576 B，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-05/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-06 | 本地隔离签名仓与已装格式 | 注入拒绝授权并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 等待授权 M-AUTH，独立读回一致，旧包未变，手动重试卸装并实开两样本 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| M4-07 | 本地隔离签名仓与已装格式 | 注入包管理器锁定并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，不强删锁、依赖或绕过检查 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 检查 M-LOCK，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-07/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-08 | 本地隔离签名仓与已装格式 | 注入缺依赖并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，不强删锁、依赖或绕过检查 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 检查 M-DEPEND，sky-gallery-lab-missing，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-08/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-09 | 本地隔离签名仓与已装格式 | 注入版本冲突并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，不强删锁、依赖或绕过检查 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 检查 M-CONFLICT，sky-gallery=99.99.99-99，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-09/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-10 | 本地隔离签名仓与已装格式 | 注入包被截断并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，拒绝坏包 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 下载中 M-TRUNCATED，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-10/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-11 | 本地隔离签名仓与已装格式 | 注入摘要错误并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，拒绝坏包 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 校验中 M-HASH，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-11/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-12 | 本地隔离签名仓与已装格式 | 注入签名错误并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，拒绝坏包 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 校验中 M-SIGN，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-12/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-13 | 本地隔离签名仓与已装格式 | 注入暂停后取消并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 已暂停 M-CANCEL，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-13/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-14 | 本地隔离签名仓与已装格式 | 注入下载连接中断并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 下载中 M-DISCONNECT，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-14/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-15 | 本地隔离签名仓与已装格式 | 注入事务进程崩溃并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，对账无重复安装和假成功 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 客户端在安装中退出，系统正常完成一次提交，重启后核验成功，M-RESTART 剪贴板与 PNG、QOI 通过 · reconcile-15a-15/journey/events.json | 通过 | 隔离 Arch 来宾正常关机重启，不模拟突然掉电 |
| M4-16 | 本地隔离签名仓与已装格式 | 注入下载中重启并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，对账无重复安装和假成功 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 下载中重启，未自动安装，手动续传偏移 2048，只安装一次，M-RESTART 剪贴板与 PNG、QOI 通过 · reconcile-15a-16b/journey/events.json | 通过 | 隔离 Arch 来宾正常关机重启，不模拟突然掉电 |
| M4-17 | 本地隔离签名仓与已装格式 | 注入事务后重启并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图，对账无重复安装和假成功 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 系统提交后、程序验证前重启，重新核验成功，未重复安装，M-RESTART 剪贴板与 PNG、QOI 通过 · reconcile-15b-17/journey/events.json | 通过 | 隔离 Arch 来宾正常关机重启，不模拟突然掉电 |
| M4-18 | 本地隔离签名仓与已装格式 | 注入已装解码器加载失败并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 验证中 M-LOADER，对账 verified，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-18/result.json | 通过 | 开发实装，最终候选重跑 |
| M4-19 | 本地隔离签名仓与已装格式 | 注入未知错误并修复条件 | 脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | extra 等待授权 M-UNKNOWN，对账 unconfirmed，一次安装，两样本可读，剪贴板读回一致 · tx-25a/M4-19/result.json | 通过 | 开发实装，最终候选重跑 |
| I1-01 | 核对三仓版本 | 检查 Harbor 源码和运行接口 | 记录有序列表、当前项和会话能力 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 已核 Harbor 版本、搜索、剪贴板顺序、选中行与定位接口 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I1-02 | 核对三仓版本 | 检查 Mirror 源码和运行接口 | 记录放置及焦点能力 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 已核 Mirror Nested 席位、四格快捷键与聚焦行为 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I1-03 | 核对三仓版本 | 非本会话客户端请求 | 不接收私密内容 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 同 UID 两次 PAM 登录共享总线，定位、启动转交与异会话直调全部隔离，核对两窗口像素 · session-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I1-04 | 核对三仓版本 | 迟到旧身份或 PID 复用 | 不错误绑定 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 对端退出后拒绝旧连接，重新启动两次均定位至新连接。另测失效进程描述符和换主 · session-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-01 | 真实 Harbor，两个目录 30 张图 | 跨目录筛出 20 张按拍摄时间倒序 | 记录完整基准顺序 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Harbor 传回文件名顺序，只有 Gallery 另行完成 EXIF 倒序 · trip-real-25a/journey/events.json | 阻塞 | 当前受测 Harbor 未提供拍摄时间倒序的有序选择 |
| I2-02 | 真实 Harbor，两个目录 30 张图 | 打开第 7 张再前进 | 精确第 8 张 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 文件名次序下第 7 张前进到第 8 张，屏幕颜色正确 · trip-real-25a/journey/events.json | 未测 | 等待 Harbor 自身的日期顺序 |
| I2-03 | 真实 Harbor，两个目录 30 张图 | 后退一步 | 精确第 7 张 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 文件名次序下后退到第 7 张，屏幕颜色正确 · trip-real-25a/journey/events.json | 未测 | 等待 Harbor 自身的日期顺序 |
| I2-04 | 真实 Harbor，两个目录 30 张图 | 前后完整遍历 | 不越界不混入其他图 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两种顺序各遍历 20 张且边界不越界 · trip-real-25a/journey/events.json | 未测 | 日期倒序来自 Gallery，待对端传入 |
| I2-05 | 真实 Harbor，两个目录 30 张图 | 从 Gallery 反向定位 | 复用正确标签并选中原文件 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两次反向定位均选中原件并保持两个目录标签 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I2-06 | 真实 Harbor，两个目录 30 张图 | 重命名后双向核对 | 身份保持，无循环 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Harbor 改名后同一文件编号与摘要，Gallery 改名并反向定位到正确行 · change-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-07 | 真实 Harbor，两个目录 30 张图 | 跨目录移动后核对 | 双方指向相同文件 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 跨目录剪切粘贴，画面未变，反向定位命中目标文件夹且只收到一次移动 · change-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-08 | 真实 Harbor，两个目录 30 张图 | 删除后核对 | 不再展示已删内容 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 确认回收并核对恢复信息与原摘要，旧图撤下，可继续翻图 · change-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-09 | 真实 Harbor，两个目录 30 张图 | 同名替换后核对 | 不误认原文件 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 同名替换不自动显示，离开再返回仍拒绝，Harbor 重新选择后才显示新内容 · change-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-10 | 真实 Harbor，两个目录 30 张图 | 修改标签 | 双向一致，无循环 | — | — | 未测 | — |
| I2-11 | 真实 Harbor，两个目录 30 张图 | 切换收藏 | 双向一致，无循环 | — | — | 未测 | — |
| I2-12 | 真实 Harbor，两个目录 30 张图 | 对方离线 | 保留本地数据并提示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 退出 Harbor 后定位保持原图与列表，未自动启动对方，提示路径未发出 · session-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I2-13 | 真实 Harbor，两个目录 30 张图 | 冲突事件 | 保留本地数据并提示 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 替换原图后保留旋转草稿并提示，拒绝两个已有名称，另选目录保存新文件并逐像素复开 · conflict-real-25a/journey/events.json | 通过 | 隔离 Arch 实装，人工生成图片 |
| I3-01 | 真实 Mirror 四格与 Harbor | 主格打开 Harbor，指定另一格放 Gallery | 布局匹配 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Nested 四格第一格 Harbor、第二格 Gallery，核对实际画面 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I3-02 | 真实 Mirror 四格与 Harbor | 连续方向键 30 次 | Harbor 输入回执完整 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 向下 18 次、向上 12 次，选中行和 30 个唯一回执逐一对应 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I3-03 | 真实 Mirror 四格与 Harbor | 核对最终图和焦点 | 主格保焦，旧结果不覆盖 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 最后第 7 张颜色正确，延迟复核未遭覆盖，主格持有键盘焦点 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I3-04 | 真实 Mirror 四格与 Harbor | 跨格翻图 | 键盘目标与内容正确 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 切至 Gallery 前进、后退，回到 Harbor 仍选中第 7 张 · trip-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I3-05 | 真实 Mirror 四格与 Harbor | 切换隐藏卡 | 可见卡和焦点同步 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 叠卡切换三次，键盘翻图只影响当前卡，返回仍为第 7 张 · kms-real-25a/journey/events.json | 通过 | 独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告 |
| I3-06 | 真实 Mirror 四格与 Harbor | 关闭重开 | 身份重新绑定 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 关闭窗口 2 后进程正常退出，新窗口 3 接收按键，位置与像素吻合 · kms-real-25a/journey/events.json | 通过 | 独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告 |
| I3-07 | 真实 Mirror 四格与 Harbor | 注销再登录 | 选择继续后恢复布局、标签、可见卡 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 确认后恢复两个窗口、三个标签和观察位置。桌面跳过旧窗口，新窗口分居两格，手动叠卡后正确 · kms-again-25a/journey/events.json | 阻塞 | P1 · 受测 Mirror 未提供跨登录的窗口重绑和自动叠卡 |
| I3-08 | 真实 Mirror 四格与 Harbor | 恢复时设备离线 | 显示离线 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 专用虚拟 USB 在再次登录前断开，原标签显示 SG-OFFLINE，其他图片可用，重接核对同一卷 · kms-again-25b/journey/events.json | 通过 | 独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告 |
| I3-09 | 真实 Mirror 四格与 Harbor | 检查恢复行为 | 不重跑命令，不自动恢复敏感内容 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两次重登均无历史进程重启，空桌面和空画廊无旧图片，确认后才发出图像请求 · kms-again-25a/journey/events.json | 通过 | 独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告 |
| I3-10 | 真实 Mirror 四格与 Harbor | 无 Mirror 启动 | 普通窗口可用 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 无 Mirror 的独立 Sway 桌面正常打开、显示并切换窗口 · layout-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| I4-01 | 可用服务真测，未来服务另列契约 | 核对 Sky Welcome 安装目录和状态 | 共享一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Welcome 可调用同一只读入口，三次结果一致，12 份组件版本与选择正确 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-02 | 可用服务真测，未来服务另列契约 | 核对 Sky Modules | 共享一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Modules 契约可读取 12 份组件的依赖、格式、状态及实图探测结果 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-03 | 可用服务真测，未来服务另列契约 | 核对系统设置 | 共享一致 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 系统设置契约区分系统安装、个人选择与样本验证，未更改偏好与包清单 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-04 | 可用服务真测，未来服务另列契约 | 首登选择跳过 | 不强制安装 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 选择跳过后离线再联网均不提示，不触发安装 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-05 | 可用服务真测，未来服务另列契约 | 离线后再继续 | 用户主动决定 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 两次离线均保留稍后继续状态，仅主动继续时提供目录 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-06 | 可用服务真测，未来服务另列契约 | 恢复网络多次 | 最多一次非打扰提醒 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 重复离线和联网，只在首次恢复时返回一次内嵌提示 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| I4-07 | 可用服务真测，未来服务另列契约 | 检查首登所有权 | Gallery 不接管首登 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 四次目录响应和 11 次状态转换均不接管首登，无包操作，偏好不变 · catalogue-real-25a/results.json | 通过 | 仅实装本机契约，外部服务待联调 |
| PERF-01 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 记录渲染器和宿主负载 | 固定环境可复建 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 4 vCPU、8 GiB、NVMe SSD、1920×1080、Cairo 与 Pixman，宿主 CPU p50/p95 44/81% · bench-real-25a/host.csv | 通过 | 软件渲染，详见测试报告 |
| PERF-02 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 30 次进程冷启记录原始数据 | 首幅正确可见 p95 ≤ 1500 ms，另记完整清晰 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 进程冷启 30 次 p50/p95 621.71/944.15 ms，完整清晰 p95 1536.76 ms · bench-real-25a-gallery/journey/measurements.jsonl | 通过 | 软件渲染，详见测试报告 |
| PERF-03 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 区分文件冷缓存和热缓存 | 各报 p50、p95、CPU 与峰值内存 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 文件冷 15 次 p50/p95 621.71/1187.94 ms，热 15 次 p50/p95 624.22/906.34 ms，各组核对 CPU 与峰值内存 · bench-real-25a-gallery/journey/measurements.jsonl | 通过 | 软件渲染，详见测试报告 |
| PERF-04 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 至少 200 次翻图 | 预取命中 p95 ≤ 150 ms | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 共 240 次，预取命中 198 次 p50/p95 50.70/90.86 ms · bench-real-25a-gallery/journey/measurements.jsonl | 通过 | 软件渲染，详见测试报告 |
| PERF-05 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 单列预取未命中 | 记录真实内容及完整清晰时间 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 未命中 21 次 p50/p95 236.84/450.54 ms，完整清晰 p95 1163.05 ms · bench-real-25a-gallery/journey/measurements.jsonl | 通过 | 软件渲染，详见测试报告 |
| PERF-06 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 万图目录指定一张 | 无需等待全扫描 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 万图目录首幅正确可见 705.85 ms，另阻塞枚举先核对完整画面，再解除并读到 10000 项 · scan-real-25a/journey/events.json | 通过 | 软件渲染，详见测试报告 |
| PERF-07 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 对照成熟查看器 | 同机同集同口径 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 同机同图 imv 首图 30 次 p50/p95 318.49/492.07 ms，翻图 240 次 p50/p95 158.41/266.46 ms，仅测首次正确可见 · bench-real-25a-imv/journey/measurements.jsonl | 通过 | 软件渲染，详见测试报告 |
| PERF-08 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 连续 8 小时混合负载且至少一万次切换 | 每分钟记进程树内存、线程、句柄、缓存，无错图丢编辑崩溃或无界增长 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 正式运行已启动，混合负载目标 11520 次，每五秒采样 · soak-full-25a/journey/activity.jsonl | 未测 | 进行中，结束后检查 480 分钟、导出内容、资源趋势与退出回执 |
| PERF-09 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 空闲回收 | 任务与缓存可回收 | 8796af99fd / 0.1.0-12 / 7c67c637d5c1 / 097445f82b15 | 空闲回收后缓存字节和待处理任务均为 0，画面保留 · large-real-12a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| PERF-10 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 超大图浏览 | 分块或降采样受控 | 8796af99fd / 0.1.0-12 / 7c67c637d5c1 / 097445f82b15 | 四张 9600 万像素图在原大各核对 120 个屏幕像素，含方向、平移、并排和迟到拒绝 · large-real-12a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| PERF-11 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 低内存 | 可恢复且无数据损坏 | 8796af99fd / 0.1.0-12 / 7c67c637d5c1 / 097445f82b15 | 内核限流 218 次，未发生 OOM 终止，原件摘要不变。另注入 GIO 通知并恢复细节 · large-real-12a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| PERF-12 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 断开移动设备 | 保留记录 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | 块设备消失后收藏、四星及身份保留，重连等待重扫，第二次扫描同卷恢复，原件摘要不变 · usb-real-22a/journey/events.json | 通过 | 来宾内核停用及重新授权专用虚拟 USB 存储，未接触物理外设 |
| PERF-13 | 4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG | 断开网络目录 | 界面可用且可恢复 | a2beb944b2 / 0.1.0-22 / 61ac9a13cc65 / 4a64a7417a55 | SSHFS 读图中断，调用 1.2 ms 返回，界面回调最大间隔 40.3 ms，提示离线，本地图及重连成功 · network-real-22a/journey/events.json | 通过 | 私有回环 TCP、只读 OpenSSH SFTP 与 SSHFS |
| PKG-01 | 干净 Arch 独立来宾 | 从 PKGBUILD 构建核心 | 产生可校验包 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 核心审核及 SHA-256 复核通过 · logs/pkg-audit-25.log | 通过 | 开发实装，最终候选重跑 |
| PKG-02 | 干净 Arch 独立来宾 | 从 PKGBUILD 构建模块 | 真实可拆分包 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 12 个独立模块审核及 SHA-256 复核通过 · logs/pkg-audit-25.log | 通过 | 开发实装，最终候选重跑 |
| PKG-03 | 干净 Arch 独立来宾 | 普通用户桌面启动 | 看到正确图片 | 359beaeffe / 0.1.0-20 / 06cca4390588 / 96da5107b2a5 | 以普通用户经 GIO 启动已安装桌面项，核对独立进程、两张图的标题与中心色 · open-real-20a/journey/events.json | 通过 | 独立中文 Wayland 会话，原 PNG 关联保持 imv |
| PKG-04 | 干净 Arch 独立来宾 | 首次配置 | 按选择启用 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 空配置选择 JPEG、PNG 和图库，收藏及三星在独立进程保留 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| PKG-05 | 干净 Arch 独立来宾 | 断网重启 | 已装功能可用 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 外网隔离启动，仓不可达，13 包完整，实图已验证 · reconcile-15b-17/journey/events.json | 通过 | 隔离 Arch 来宾正常关机重启，不模拟突然掉电 |
| PKG-06 | 干净 Arch 独立来宾 | 两个构建升级 | 保留设置 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 整批升级 13 包，设置、数据库和两张原图摘要未变 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| PKG-07 | 干净 Arch 独立来宾 | 旧版本回退 | 功能和数据可用 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 整批回退 13 包，独立进程实图、收藏和三星正确 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| PKG-08 | 干净 Arch 独立来宾 | 卸载后重装 | 配置和原图完好 | 0a0151853f / 0.1.0-15 / 42cb2dbd9baf / 42c0e1244f25 | 移除后仅核心、补常规组件再重装全套，其他包版本及个人数据未变 · lifecycle-real-15a/journey/events.json | 通过 | 开发构建 0.1.0-14（a0b5ea39fe），无历史正式版 |
| PKG-09 | 干净 Arch 独立来宾 | 移除共享模块之一 | 其他模块和应用可用 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 移除 extra 后基本位图仍可解码，Pillow 保留 · auth-real-25a/journey/events.json | 通过 | 开发实装，最终候选重跑 |
| PKG-10 | 干净 Arch 独立来宾 | 真实 Mirror 会话启动 | 记录版本、输入和结果 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 普通用户四次独立 KMS 登录，核对 DRM、协议、三个安装包、输入与屏幕 · kms-real-25a/journey/events.json | 通过 | 独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告 |
| PKG-11 | 干净 Arch 独立来宾 | Sky Linux 候选安装 | 独立列出发行版验证 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 已核实可用测试环境为 Arch x86_64，安装及批次检查仅覆盖 Arch · catalogue-real-25a/results.json | 阻塞 | 尚无可供实测的 Sky Linux 候选，见联动矩阵 |
| PKG-12 | 干净 Arch 独立来宾 | 最小特性检查 | 格式、静态、测试和构建通过 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 最小特性格式、Clippy、2 项 Rust 测试及构建通过 · logs/features-real-25a.log | 通过 | 另核对默认特性及 Arch 上 154 项 Python 测试 |
| PKG-13 | 干净 Arch 独立来宾 | 完整特性检查 | 格式、静态、测试和构建通过 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | 完整特性格式、Clippy、2 项 Rust 测试及构建通过 · logs/features-real-25a.log | 通过 | 另核对默认特性及 Arch 上 154 项 Python 测试 |
| PKG-14 | 干净 Arch 独立来宾 | 互斥特性组合 | 非法组合拒绝或说明无互斥项 | 252edb5de4 / 0.1.0-25 / d77c1744b3b4 / e569d1f59415 | Cargo 元数据仅 desktop 一个开关，默认开启，关闭与全开均通过 · logs/features-real-25a.log | 通过 | 无互斥特性组合，如新增特性需重新审查 |
| DEL-01 | 最终同一候选 | 核对源码提交与构建说明 | 可复建 | — | — | 未测 | — |
| DEL-02 | 最终同一候选 | 列出依赖和许可 | 版本、条件和待决许可透明 | — | — | 未测 | — |
| DEL-03 | 最终同一候选 | 核对全部包 SHA-256 | 与实装文件一致 | — | — | 未测 | — |
| DEL-04 | 最终同一候选 | 离线阅读中文指南 | 首次打开、模块修复、卸载回退可执行 | — | — | 未测 | — |
| DEL-05 | 最终同一候选 | 审阅测试报告与联动矩阵 | 缺陷、限制、证据和恢复入口可追踪 | — | — | 未测 | — |
| DEL-06 | 最终同一候选 | 复核所有必测 | 无 P0/P1 且必测同候选通过，公开发布另授权 | — | — | 未测 | — |
