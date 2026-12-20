"""Generate a reviewable release ledger. A new artifact cannot inherit past passes."""
from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = {}
STATUS = ("失败", "阻塞", "未测", "通过")


def add(key, setup, step, expect):
    if key in CASES:
        raise ValueError(key)
    CASES[key] = (setup, step, expect)


def group(prefix, setup, rows):
    for n, row in enumerate(rows.splitlines(), start=1):
        step, expect = row.split("→", 1)
        add(f"{prefix}-{n:02}", setup, step, expect)


group("U1", "普通用户，有两张不同色图", """文件管理器右键用 Gallery 打开→当前图像像素正确，原关联不变
命令行传入含中文路径→标题、像素与输入一致
按给定次序传入多选文件→顺序和范围保持
从文件管理器拖入多张→按拖放列表打开
点打开选择本地文件→首项可见
打开含空格文件→路径未分词
打开含引号、#、% 和前导短横线文件→不执行命令，命中正确文件
打开只读目录内文件→可浏览，源哈希不变
打开未安装格式→解释组件，提供手动安装入口
离线重启打开已装格式→无需网络可用
安装前后查询 MIME 默认值→未抢占关联
打开与已启用静态格式共用后缀的未选动画或多页图片→提示实际所需组件，从提示进入可找到正确选项，启用后能浏览各帧或各页""")
add("U1-13", "Linux 原生目录，六个易混淆的名称及不同色 PNG",
    "双向遍历非 UTF-8 名、字面转义、替代符、控制字符和方向覆盖符，查看缩略图和属性",
    "顺序、标题、缩略图、属性、文件字节和画面逐张一致")
add("U1-14", "普通用户，三张图、视频和文档", "按给定顺序打开含重复项的混合多选，翻图并重开，再筛至一图",
    "仅保留所选图且顺序不变，剩一图时不扩展目录，首尾均不越界")
group("U2", "新配置与两组图", """首次连续打开→默认使用同一窗口
选择独立窗口后重启再打开→窗口相互独立
选择替换后重启再打开→复用当前窗口
选择新标签后重启再打开→新标签保留旧页
存在未保存编辑时外部打开→原草稿保留
各标签切到不同项后往返→次序、当前项独立
分别缩放平移再切换→各自恢复视区
打开未激活标签→隐藏页无主动解码""")
group("U3", "连拍、异尺寸、动图及对照图", """前进一次→到下一张
后退一次→回原图
到达边界继续按键→不越界
适应窗口并改变大小→全图可见且等比
切原大→像素倍率正确
偏离中心滚轮缩放→指针下像素保持
按住临时放大再松开→恢复原视区
拖动画布→跟手平移
触摸板双指缩放→缩放连续且可恢复
进入全屏再退出→窗口状态复原
启动幻灯片后停止→按间隔前进并停止
暂停动图→帧保持
逐帧前后移动→命中相邻帧
并排两张→两张内容正确
并排同步缩放→倍率和检查区域同步
锁倍率翻同尺寸连拍→检查区域保持
默认滚轮操作→缩放
修改滚轮为翻图再重启→按偏好切换
指针跨越图边继续滚动→不会改变动作
连续快速切换 30 次→最后图正确，无迟到覆盖""")
group("U4", "宽窗、窄窗、重启", """顶部前进与后退→与键盘一致
顶部缩放→倍率正确
顶部旋转→预览可撤销
顶部全屏→可退出
顶部编辑→可编辑
顶部信息→显示当前项
顶部收藏→状态持久
顶部删除→先确认，只入回收站
顶部更多→命令可发现
缩到窄窗→所有操作仍可达
目录面板隐藏、调整后重启→尺寸和显隐保留
左侧切相册和标签→列表匹配
右侧属性面板调整后重启→尺寸和显隐保留
独立切换直方图→按状态显示
底部缩略图调整后重启→尺寸和显隐保留
状态栏切换后重启→显隐恢复
拖放或设定工具顺序→按新顺序显示
切换密度→间距变化，重启保留
恢复默认布局→返回默认
搜索裁剪→可操作或说明所缺模块
搜索压缩→可操作或说明所缺模块
搜索直方图→可操作或说明所缺模块""")
group("U5", "图形桌面，键盘和混合目录", """浅色主题→文字可读
深色主题→文字可读
仅键盘打开、翻图、退出→全程可操作
Tab 巡回控件→焦点可见
用辅助技术枚举按钮→名称明确且不重复歧义
切中文环境→中文无方框
以 125% 和 150% 显示→无截断或错位
小窗口操作→菜单和对话框可达
高分屏实测→图标、像素检查正确
全屏 Esc→返回正常布局
在搜索框输入快捷键字符→不触发全局误操作
关闭再启动→偏好恢复
普通目录中混入视频→翻图跳过
图库打开视频缩略图选项→仅生成缩略图
用户点击视频→交给默认播放器，之前不自动播放
用辅助技术逐一检查组件动作→十二个名称分别含动作和组件名，可准确操作常规图像""")
group("U6", "两个可移除测试目录", """只浏览文件→无自动索引
明确选择目录→仅索引授权范围
新建相册并增删成员→原图不变
建带名称和彩色标签→保存正确
收藏后重启→收藏保留
评分后重启→星级保留
组合筛选→只返回符合项
名称搜索→返回匹配项
按拍摄时间查找→缺失时间不伪造
输入完全相同的副本→哈希后再逐字节核对
输入相近非相同图→单列相似候选，不自动删除
设备断开→记录保留并标离线
原设备重连→复核身份后恢复
同路径换不同文件→不继承旧标记""")
add("U6-15", "临时图库与含特殊字节的目录", "收藏非 UTF-8 名图片，重新扫描，分别搜索六个显示名称",
    "仅授权后入库，六个标识保持且各自查到原件，收藏不串到相似名")
group("U7", "有完整标记与无标记两组文件", """核对像素尺寸→与基准一致
核对实际格式→不依赖扩展名
核对文件长度→与 stat 一致
核对快门光圈感光度→与参考工具一致
核对 EXIF 方向→显示方向正确
查看 EXIF→字段可读
查看 IPTC→字段可读
查看 XMP→字段可读
查看 ICC→标注源和输出
查看 GPS→有值才展示
打开无元数据图→不伪造字段
扫描日志→无定位、私有路径或原图内容
切透明背景→透明区显示变化
点取已知像素→坐标和 RGBA 一致
显示直方图→与参考分布一致
嵌入非 sRGB 配置→转换后像素在容差内
切 RAW 内嵌预览→明确标识内嵌
切 RAW 实解→与预览区分
打开 HDR 或 EXR→显示 SDR 映射提示
打开 16 位灰度 PNG、两种字节序 TIFF 及归档中的灰度 PNG→显示 256 个灰阶，直方图逐项正确，明确区分原样本精度与显示精度""")
group("U8", "原图与独立参考，逐项另存后复开", """裁剪已知区域→尺寸和基准像素正确
旋转九十度→方向和像素正确
水平和垂直翻转→坐标映射正确
调整尺寸→目标尺寸正确
更改压缩率→质量与大小有变化
转码不同格式→文件头与目标一致
叠加文字→标注可见
绘制箭头→端点和箭头可见
画笔涂写→轨迹正确
区域马赛克→仅选区像素化
调色→目标通道按预期变化
批量重命名→逐项复开且哈希不变
批量导出→逐项复开核对
撤销多次→回到初始像素
重做多次→恢复结果
编辑后关闭标签或退出→提示并能取消
默认导出→强制另存，原图不变
透明图转 JPEG→确认前提示透明度损失
导出动图单帧→提示动画损失
导出含 ICC 图→提示配置转换或丢失
导出含 EXIF 图→提示元数据损失
尝试覆盖源→明确二次确认
外部修改源后确认覆盖→阻止覆盖且保留新内容
导出带文字说明的 PNG、JPEG 和 TIFF→操作前提示元数据损失，原件及文字完整，副本复开正确""")

LEVELS = [
    ("常规", "JPEG:jpg,jpeg PNG:png BMP:bmp GIF:gif GIF动画:gif WebP:webp ICO:ico TIFF:tif,tiff"),
    ("高级", "AVIF:avif HEIC:heic HEIF:heif JPEG-XL:jxl APNG:apng,png 动态WebP:webp 动态AVIF:avif"),
    ("专业", "CR2:cr2 CR3:cr3 NEF:nef ARW:arw RAF:raf DNG:dng PSD:psd PSB:psb XCF:xcf KRA:kra SVG:svg SVGZ:svgz EPS:eps EXR:exr HDR:hdr"),
    ("终极", "DDS:dds TGA:tga QOI:qoi PCX:pcx JP2:jp2 PDF:pdf 多页TIFF:tif,tiff 多页PDF:pdf"),
    ("全部", "ZIP:zip RAR:rar 7Z:7z CBZ:cbz CBR:cbr"),
]
for tier, (_, entries) in enumerate(LEVELS, start=1):
    for n, spec in enumerate(entries.split(), start=1):
        name, suffixes = spec.split(":")
        for i, suffix in enumerate(suffixes.split(","), start=1):
            key = f"F{tier}-{n:02}-{i}"
            label = f"{name} (.{suffix})"
            extra = "像素、尺寸、方向、透明度与独立基准相符"
            if "动画" in name or "动态" in name or name == "APNG":
                extra += "，核对帧序、时长和循环"
            if name.startswith("多页"):
                extra += "，核对首中末页"
            if tier == 5:
                extra += "，逐条浏览且无落地解压"
            if name in ("PSD", "PSB", "KRA", "XCF"):
                extra += "，记录合成或预览来源及无预览行为"
            add(key + "-V", label, "核对清单来源、权利、哈希，解码合法样本", extra)
            add(key + "-X", label, "打开损坏样本再开正常图", "拒绝坏样本，恢复正确像素")

group("F0", "空配置与独立勾选", """安装器查看最小核心→说明必要依赖
不选格式→提示后果且能返回
逐级快捷选择→五级累进，仅影响格式
按名称查找→命中对应项
按后缀查找→命中对应项
逐一增减→反映自定义状态
选择较低等级→不自动卸载
两个格式共用库→只计一次空间
停用一个共享格式→另一个仍能解码
选择全部→不擅自启用图库和编辑
逐项开关其他功能→互相独立
只允许动画或多页变体时批量另存→可导出该变体的首帧或第一页，只允许静态格式时应拒绝且不写文件""")
group("SAFE", "隔离测试副本，保存前后 SHA-256", """同目录暂存及复开→验证失败不发布，源未变
批量预览同名冲突→明确成功、失败和跳过
批量中途取消→未处理项记录取消，原图完好
只读目标→无写入，保留草稿
目标文件系统写满→报告不足且源未变
断开外盘→无误写或静默丢失
写入中终止→原文件完整，残留可说明
并发重名目标→不覆盖既有数据
占用或锁定目标→提示并保护旧内容
删除到回收站→可找回
回收站不可用→停止，不永久删除
源或目标为替换符号链接→拒绝写到无关位置
恶意归档越界名→拒绝且无外部写入
归档超量展开→在限额内拒绝
超像素输入→降采样或安全拒绝
帧数过多→安全拒绝
嵌套归档→受深度限制
解码超时→终止进程树并能继续浏览
文档或矢量外部引用→不访问外部文件
解码器尝试联网→被拒绝
解码器尝试写任意路径→被拒绝
加密归档→提示限制
分卷归档→提示限制
非 UTF-8 条目名→安全展示或说明编码限制
归档含可执行内容→不执行
交换后另一进程通过原句柄更改内容→拒绝成功并恢复外部修改
复核过程中原件的暂存名称被其他文件占用→保留另存的原件和新占用者，提示冲突
交换后另一进程改写目标→原件可找回，外部内容保留，不报告成功
发布副本时同长度写入并还原修改时间→检出字节差异，原件完整，不报告成功
批量改名时其他程序调换源文件→不改名换入的文件，回退不覆盖后来者
改名后在读取内容和同步目录时改变文件或目录→不误报成功，不丢失原件或外部内容
移入回收站的最后一步调换源文件→检测冲突，保全两份文件，恢复信息正确
第一次编辑仍在渲染时切走标签，从另一窗口尝试回收、改名和覆盖→阻止冲突，后台草稿可见可另存，两份原件保持不变
切回编辑中的标签，延迟原图读取至渲染完成之后→保留已编辑画面，另存再打开全部像素与草稿相同
在有默认访问控制表的目录覆盖原图→不新增原图未授权的读取者，所有者、组及权限保持不变
原图有指定账号的拒绝规则，目录有相反的默认权限→保留拒绝规则，不能核实权限时拒绝覆盖并保留原件
配置与事务目录指向另一份用户资料，另测空路径和相对路径→拒绝经链接读写，原记录与文件身份未变，无工作目录落盘
设置及事务记录为命名管道，启动并切换图片→无阻塞，正常出图和退出，管道保留
在事务记录更新与清除前换入另一份文件，另测锁被替换→保留换入内容及身份，不允许第二个写入者并发进入
通过链接的数据目录申请建立图库→拒绝建库，链接指向处无新增目录或文件
将 SQLite 辅助文件换成其他文件的链接→拒绝打开，所有外部内容和已有图库标记保持完整
下载时替换缓存目录、分段或续传标记→不沿链接或新路径写入，外部文件的内容及身份保持不变
缓存校验和发布时换入其他文件→不覆盖、不清除换入的内容，冲突后不报告下载成功
等待授权及授权后传递包数据之前调换锁或包→拒绝继续，换入文件未被发送，未启动软件包修改
保存和清除会话确认期间，另一个进程写入新的浏览记录→停止旧操作并提示重新确认，新记录的内容和文件身份不变
继续浏览确认期间，另一个进程换入不同记录→不打开新窗口或图片，重新确认后才恢复，离线项与同名替换项不显示
编辑 16 位 PNG 和 TIFF 后尝试覆盖及另存→界面和保存层均阻止降精度覆盖，告知 8 位副本限制，复开旋转后的副本像素正确""")
add("SAFE-48", "含非 UTF-8 文件名的六张样图", "查看并取消删除，保存后切换图片，再恢复会话、旋转、另存和复开",
    "确认提示和恢复路径指向选中图，副本名称安全、所有像素符合预期，六张原件摘要不变")
add("SAFE-49", "含未选图、视频、文档和重复项的隔离目录", "用 Ctrl+B 预览并确认两张图片改名，复开并核对目录",
    "仅两张选图按预览改名，所有内容不变，未选图、视频和文档保持原名")
add("SAFE-50", "未建库，手动选目录与首次收藏各用独立资料", "在确认时换入同名目录，确认后恢复原目录并重新选择",
    "首次拒绝且未建库，重选后仅有原目录两张图，仅收藏入口为首图添加收藏，原件保持不变")
add("SAFE-51", "单张渐进 JPEG 与附带五帧视频的动态照片", "比较覆盖选项，旋转动态照片，尝试覆盖并另存静态副本",
    "界面及写入层拒绝覆盖，说明静态副本限制，原件和视频帧保持不变，副本像素正确")
add("SAFE-52", "普通 TIFF、大小端子图、隐藏图层与 BigTIFF 子图", "比较覆盖选项，旋转并导出，复核原件及附属数据",
    "普通单图保留覆盖选项，复合图两层阻止覆盖，原件及子图层完整，五张副本像素正确")
group("M1", "干净 Arch 与隔离签名仓", """无 Sky 服务启动→核心可用
普通用户请求合法模块→经授权后端执行系统包事务
提交未知模块 ID 或动作→拒绝且无命令注入
下载并安装签名模块→签名可信，功能样本通过
检查交付包→无测试密钥或仓配置
外部 pacman 变更→重新探测真实状态
外部 yay 变更→重新探测真实状态
Sky Linux 选择同批次依赖→不混源和部分升级""")
group("M2", "安装与启用偏好分离", """首次探测→显示未安装
下载包时→显示下载中
校验时→显示校验中
事务中→显示安装中
安装后关闭开关→已安装停用，释放任务，保留配置
再次打开同一开关→启用并能解码
破坏加载条件→显示故障
需要重启时→显示需重启
点击单独卸载→展示影响和共享依赖
确认卸载→其他应用及用户资料保留
连续重复请求→去重和互斥
重启对账→与实际包一致
切换测试用户→系统包共享，个人启停独立
长时间闲置→不自动卸载
手动重新检测后验证常规图像→检测结束提示与实际安装和样本状态相符，单独验证可用""")
group("M3", "受控下载源", """勾选缺失模块→展示下载量、落盘、依赖、版本及权限
下载过程中→显示进度、速度与剩余量
暂停后同一对象继续→支持时按 Range 续传
暂停后远端对象变化→丢弃不匹配分段并重新验证
取消下载→停止且状态可恢复
手动重试→不自动无限重试
提交包管理阶段取消→说明安全停止点
安装验证链逐阶段检查→全部成功并解码真实样本才报告可用
回退失败→说明残留与下一步""")
for n, fault in enumerate("网络断开 请求超时 服务器返回故障 目标磁盘不足 缓存不足 拒绝授权 包管理器锁定 缺依赖 版本冲突 包被截断 摘要错误 签名错误 暂停后取消 下载连接中断 事务进程崩溃 下载中重启 事务后重启 已装解码器加载失败 未知错误".split(), 1):
    expect = "脱敏错误码、阶段、原因、下一步可复制。保留已装功能，恢复后手动重试并实开两种图"
    if n in (4, 5):
        expect += "，显示所需、可用和差额，不清理用户文件"
    if n in (7, 8, 9):
        expect += "，不强删锁、依赖或绕过检查"
    if n in (10, 11, 12):
        expect += "，拒绝坏包"
    if n in (15, 16, 17):
        expect += "，对账无重复安装和假成功"
    add(f"M4-{n:02}", "本地隔离签名仓与已装格式", f"注入{fault}并修复条件", expect)

group("I1", "核对三仓版本", """检查 Harbor 源码和运行接口→记录有序列表、当前项和会话能力
检查 Mirror 源码和运行接口→记录放置及焦点能力
非本会话客户端请求→不接收私密内容
迟到旧身份或 PID 复用→不错误绑定""")
group("I2", "真实 Harbor，两个目录 30 张图", """跨目录筛出 20 张按拍摄时间倒序→记录完整基准顺序
打开第 7 张再前进→精确第 8 张
后退一步→精确第 7 张
前后完整遍历→不越界不混入其他图
从 Gallery 反向定位→复用正确标签并选中原文件
重命名后双向核对→身份保持，无循环
跨目录移动后核对→双方指向相同文件
删除后核对→不再展示已删内容
同名替换后核对→不误认原文件
修改标签→双向一致，无循环
切换收藏→双向一致，无循环
对方离线→保留本地数据并提示
冲突事件→保留本地数据并提示""")
group("I3", "真实 Mirror 四格与 Harbor", """主格打开 Harbor，指定另一格放 Gallery→布局匹配
连续方向键 30 次→Harbor 输入回执完整
核对最终图和焦点→主格保焦，旧结果不覆盖
跨格翻图→键盘目标与内容正确
切换隐藏卡→可见卡和焦点同步
关闭重开→身份重新绑定
注销再登录→选择继续后恢复布局、标签、可见卡
恢复时设备离线→显示离线
检查恢复行为→不重跑命令，不自动恢复敏感内容
无 Mirror 启动→普通窗口可用""")
add("I3-11", "真实 Mirror 四格，Harbor 跨目录选中含特殊文件名的 20 张图",
    "粘贴并确认跟随，方向键选图 30 次，再选列表外两项，最后关闭跟随",
    "逐次核对原始字节、焦点、回执和像素，列表外保留原图并提示，30 份原件不变")
group("I4", "可用服务真测，未来服务另列契约", """核对 Sky Welcome 安装目录和状态→共享一致
核对 Sky Modules→共享一致
核对系统设置→共享一致
首登选择跳过→不强制安装
离线后再继续→用户主动决定
恢复网络多次→最多一次非打扰提醒
检查首登所有权→Gallery 不接管首登""")
group("PERF", "4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG", """记录渲染器和宿主负载→固定环境可复建
30 次进程冷启记录原始数据→首幅正确可见 p95 ≤ 1500 ms，另记完整清晰
区分文件冷缓存和热缓存→各报 p50、p95、CPU 与峰值内存
至少 200 次翻图→预取命中 p95 ≤ 150 ms
单列预取未命中→记录真实内容及完整清晰时间
万图目录指定一张→无需等待全扫描
对照成熟查看器→同机同集同口径
连续 8 小时混合负载且至少一万次切换→每分钟记进程树内存、线程、句柄、缓存，无错图丢编辑崩溃或无界增长
空闲回收→任务与缓存可回收
超大图浏览→分块或降采样受控
低内存→可恢复且无数据损坏
断开移动设备→保留记录
断开网络目录→界面可用且可恢复""")
group("PKG", "干净 Arch 独立来宾", """从 PKGBUILD 构建核心→产生可校验包
从 PKGBUILD 构建模块→真实可拆分包
普通用户桌面启动→看到正确图片
首次配置→按选择启用
断网重启→已装功能可用
两个构建升级→保留设置
旧版本回退→功能和数据可用
卸载后重装→配置和原图完好
移除共享模块之一→其他模块和应用可用
真实 Mirror 会话启动→记录版本、输入和结果
Sky Linux 候选安装→独立列出发行版验证
最小特性检查→格式、静态、测试和构建通过
完整特性检查→格式、静态、测试和构建通过
互斥特性组合→非法组合拒绝或说明无互斥项""")
group("DEL", "最终同一候选", """核对源码提交与构建说明→可复建
列出依赖和许可→版本、条件和待决许可透明
核对全部包 SHA-256→与实装文件一致
离线阅读中文指南→首次打开、模块修复、卸载回退可执行
审阅测试报告与联动矩阵→缺陷、限制、证据和恢复入口可追踪
复核所有必测→无 P0/P1 且必测同候选通过，公开发布另授权""")


def validate(results):
    if not isinstance(results, dict):
        raise ValueError("验收记录须按编号索引")
    unknown = results.keys() - CASES.keys()
    if unknown:
        raise ValueError(unknown)
    for key, result in results.items():
        if (not isinstance(result, list) or len(result) != 4
                or not all(isinstance(v, str) and not any(c in v for c in "|\n\r") for v in result)
                or result[2] not in STATUS):
            raise ValueError(key)
        if result[2] == "通过" and any(v.strip() in ("", "—") for v in result[:2]):
            raise ValueError(key)


def read_results(raw):
    def unique(pairs):
        rows = dict(pairs)
        if len(pairs) != len(rows):
            raise ValueError("验收记录含重复编号")
        return rows

    results = json.loads(raw, object_pairs_hook=unique)
    validate(results)
    return results


def current_cases(results, candidate):
    validate(results)
    rows = {}
    for key in CASES:
        ref, observed, state, note = results.get(key, ["—", "—", "未测", "—"])
        if ref != candidate:
            state, observed = "未测", "本批无通过证据"
            note = "请在本批复测，历史记录见逐项验收表" if ref != "—" else "待验证"
        rows[key] = [state, observed, note]
    counts = Counter(r[0] for r in rows.values())
    return dict(schema=1, approved=False, candidate=candidate, counts={s: counts[s] for s in STATUS}, rows=rows)


def summary(results):
    """Use the reviewed dependency row, never the largest or most recent-looking batch."""
    validate(results)
    lock = results.get("DEL-02")
    if not lock or lock[2] != "通过":
        return "缺少已核对的构建标识，暂不汇总跨批结果。"
    status = current_cases(results, lock[0])
    counts = "，".join(f"{s} {status['counts'][s]}" for s in ("通过", "失败", "阻塞", "未测"))
    lines = [f"按 DEL-02 的构建 `{lock[0]}` 统计，共 {len(CASES)} 项。{counts}。"]
    for state in ("失败", "阻塞", "未测"):
        ids = [key for key, row in status["rows"].items() if row[0] == state]
        if ids:
            suffix = f" 等 {len(ids)} 项" if len(ids) > 20 else ""
            lines.append(f"{state}项包括 "+"、".join(ids[:20])+suffix+"。")
    return "\n\n".join(lines)


def render(results):
    lines = ["# Sky Gallery 逐项验收", "", summary(results), "",
             "下表保留历史记录，其他构建的通过项在上方统计中计为未测。通过仅适用于列明的提交、包摘要和环境。"
             "原始证据单独保存，表中只记录相对路径。外部依赖与本地契约分列。由 tools/acceptance.py 和 docs/results.json 生成。", "",
             "| 编号 | 前置与输入 | 命令或操作 | 通过条件 | 候选及包摘要 | 实测及证据 | 状态 | 缺陷或复测 |",
             "|---|---|---|---|---|---|---|---|"]
    for key, details in CASES.items():
        result = results.get(key, ["—", "—", "未测", "—"])
        lines.append("| " + " | ".join((key, *details, *result)) + " |")
    return "\n".join(lines) + "\n"


def require_candidate(results, candidate):
    status = current_cases(results, candidate)
    outstanding = [key for key, row in status["rows"].items() if row[0] != "通过"]
    if outstanding:
        raise ValueError(f"{len(outstanding)} 项缺少该候选通过证据，首项 {outstanding[0]}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--candidate", help="Require every row to pass on this exact build identifier")
    args = parser.parse_args()
    report = ROOT / "docs/ACCEPTANCE.md"
    results = read_results((ROOT / "docs/results.json").read_bytes())
    current = render(results)
    if args.check or args.candidate is not None:
        if report.read_text(encoding="utf-8") != current:
            sys.exit("验收表未更新")
        if args.candidate is not None:
            try:
                require_candidate(results, args.candidate)
            except ValueError as exc:
                sys.exit(str(exc))
    else:
        report.write_text(current, encoding="utf-8")
    print(summary(results))
