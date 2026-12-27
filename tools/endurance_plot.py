"""Show every in-run RSS sample beside the eight comparable windows in the private index."""
from math import ceil

from endurance_report import verify_resources
from payloads import approved_bytes, require
from record_endurance import SECOND, comparable_windows, require_comparable, sample_types
from record_modules import decode

MIB = 1 << 20
STYLE = """
.trend {font-variant-numeric:tabular-nums}
.trend figure {display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:.55rem;margin:1.5rem 0}
.trend svg {width:100%;display:block;background:white}
.trend .ticks {display:flex;flex-direction:column;justify-content:space-between;text-align:right;
  line-height:1;color:var(--muted);font-size:.8rem;margin-block:-.5em}
.trend .periods {grid-column:2;display:grid;grid-template-columns:repeat(8,1fr);
  text-align:center;color:var(--muted);font-size:.84rem}
.trend figcaption {grid-column:1/-1;display:block}
.trend .raw {color:var(--blue)}
.trend .median {color:#9b461d}
.trend table {border-collapse:collapse;width:100%;white-space:nowrap;font-size:.9rem}
.trend caption {text-align:left;white-space:normal;margin-bottom:.6rem}
.trend th,.trend td {border-bottom:1px solid var(--line);padding:.38rem .55rem;text-align:right}
.trend tbody th {text-align:left}
.trend tr:hover {background:var(--cool)}
.trend .scroll {overflow-x:auto}
@media screen and (max-width: 40rem) {
  .trend circle {r:10px;stroke-width:3px}
  .trend table,.trend caption,.trend tbody {display:block}
  .trend thead {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  .trend tbody tr {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin-top:.9rem;
    border:1px solid var(--line);border-radius:.5rem;overflow:hidden}
  .trend tbody th {grid-column:1/-1;background:var(--cool);padding:.22rem .6rem}
  .trend td {border:0;padding:.45rem .2rem;text-align:center;line-height:1.45;white-space:normal;
    overflow-wrap:anywhere}
  .trend td::before {display:block;color:var(--muted);font-size:.8rem;content:attr(data-label);
    content:attr(data-label) / ""}
}
"""


def plot(root, build, tag, pins):
    """Use only the two files linked in the replay, with no downsampling or startup/idle tail."""
    folder = f"evidence/soak-full-{tag}/journey/"

    def contents(name):
        path = folder+name
        require(path in pins, "unlisted trend source")
        return approved_bytes(root/path, pins[path])

    report = decode(contents("report.json"))
    mixed = report["mixed"]
    start, end = mixed["start"], mixed["end"]
    require(report["source"] == build["source"] and report["package"] == "sky-gallery "+build["version"]
            and report["pilot"] is False and mixed["released"] is True and end-start >= 28800*SECOND
            and type(mixed["flips"]) is int and mixed["flips"] >= 10000, "not a matching full run")
    samples = [decode(line) for line in contents("resources.jsonl").splitlines()]
    sample_types(samples)
    summary = verify_resources(samples, mixed)
    require((summary | {"unused_module": "sky-gallery-video"}) == report["resources"], "resource summary changed")
    baseline = comparable_windows(samples, mixed)
    require_comparable(baseline)
    periods = baseline["eighths"]
    active = [s for s in samples if start <= s["ns"] < end]
    peak = max(s["rss"] for s in active)/MIB
    scale = 100*ceil(peak/100)
    points = " ".join(f'{800*(s["ns"]-start)/(end-start):.2f},{240*(1-s["rss"]/MIB/scale):.2f}' for s in active)
    markers, table = [], []
    columns = ("样本", "最低", "中位数", "最高", "线程", "句柄")
    for i, period in enumerate(periods, 1):
        median = period["rss"]/MIB
        markers.append(f'<circle cx="{i*100-50}" cy="{240*(1-median/scale):.2f}" r="6">'
                       f'<title>第 {i} 段中位数 {median:.2f} MiB</title></circle>')
        values = (period["n"], f'{period["min"]/MIB:.2f}', f'{median:.2f}', f'{period["max"]/MIB:.2f}',
                  f'{period["threads"]:g}', f'{period["handles"]:g}')
        cells = "".join(f'<td data-label="{k}">{v}</td>' for k, v in zip(columns, values, strict=True))
        table.append(f'<tr><th scope="row">第 {i} 段</th>{cells}</tr>')
    headings = "".join(f'<th scope="col">{label}</th>' for label in ("时段", *columns))
    ticks = "".join(f"<span>{scale*n//4}</span>" for n in range(4, -1, -1))
    labels = "".join(f"<span>{i}</span>" for i in range(1, 9))
    grid = " ".join([*(f"M{x} 0v240" for x in range(0, 801, 100)), *(f"M0 {y}h800" for y in range(0, 241, 60))])
    return f"""<section class="trend" id="trend"><h2>混合负载下的内存</h2>
<p>连续 {(end-start)/SECOND/3600:.2f} 小时内切换 {mixed['flips']} 次。
画廊进程树共 {len(active)} 次采样，常驻内存（RSS）观测峰值为 {peak:.2f} MiB。</p>
<figure aria-label="沿时间轴展示进程树内存，单位为 MiB">
<div class="ticks" aria-hidden="true">{ticks}</div>
<svg viewBox="0 0 800 240" role="img" aria-label="混合负载的内存变化。各段数值见图下明细。">
<path d="{grid}" fill="none" stroke="#d8e1ed"/>
<polyline points="{points}" fill="none" stroke="#3973ad" stroke-width="1.25"/>
<g fill="#b44b12" stroke="white" stroke-width="2">{"".join(markers)}</g></svg>
<div class="periods" aria-hidden="true">{labels}</div>
<figcaption><strong class="raw">蓝线</strong>显示混合阶段每次采样的 RSS，包含解码子进程。
按时长等分为八段，<strong class="median">圆点</strong>表示每段可比样本的中位数。空闲回收阶段另计。</figcaption>
</figure>
<details><summary>查看八段内存、线程和句柄明细</summary>
<p>共 {sum(p['n'] for p in periods)} 个可比样本。每次都只有一个进程和一个标签，
图像缓存为 {baseline['fixed_cache']:,} 字节，无后台任务、草稿或缩略图缓存。</p>
<div class="scroll" role="region" tabindex="0" aria-label="可比样本明细">
<table><caption>内存以 MiB 计。线程和句柄取中位数。</caption>
<thead><tr>{headings}</tr></thead>
<tbody>{"".join(table)}</tbody></table></div></details></section>"""
