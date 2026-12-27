// Inspect a pinned private index offline. Never navigate to the linked raw data.
"use strict";
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");
const [browserExe, file, expected, out] = process.argv.slice(2);
const index = path.resolve(file);
const lab = path.dirname(index);
const local = pathToFileURL(index).href;
const ledger = JSON.parse(fs.readFileSync(path.join(__dirname, "../docs/results.json"), "utf8"));
const candidate = ledger["DEL-02"][0];
const sha = data => createHash("sha256").update(data).digest("hex");

function checked(name, pin) {
  assert.match(pin, /^[0-9a-f]{64}$/);
  assert.equal(fs.realpathSync.native(name), name);
  const stat = fs.lstatSync(name);
  assert.ok(stat.isFile() && stat.nlink === 1 && stat.size > 0 && stat.size <= 16*1024*1024);
  const bytes = fs.readFileSync(name);
  assert.equal(sha(bytes), pin, "different private input");
  return bytes;
}

function median(values) {
  const sorted = [...values].sort((a, b) => a-b);
  return (sorted[Math.floor((sorted.length-1)/2)] + sorted[Math.floor(sorted.length/2)])/2;
}

async function inspectTrend(page, report, raw) {
  const {start, end, flips} = report.mixed;
  const samples = raw.filter(s => s.ns >= start && s.ns < end);
  assert.equal(report.pilot, false);
  assert.equal(report.mixed.released, true);
  assert.ok(samples.length && end-start >= 28800e9 && flips >= 10000);
  const mib = 1024*1024;
  const peak = Math.max(...samples.map(s => s.rss))/mib;
  const scale = Math.ceil(peak/100)*100;
  const y = rss => 240*(1-rss/mib/scale);
  // The page prints two decimals. SVG exposes the rounded points as float32.
  const near = (value, expected, label) => assert.ok(Math.abs(value-expected) <= 0.0051, label);
  const trend = page.locator("#trend");
  const summary = await trend.locator(":scope > p").textContent();
  assert.ok(summary.includes("切换 "+flips+" 次") && summary.includes("共 "+samples.length+" 次采样"));
  near(Number(summary.match(/峰值为 (\d+\.\d{2}) MiB/)[1]), peak, "RSS peak");
  assert.deepEqual(await trend.locator(".ticks span").allTextContents(),
    [4, 3, 2, 1, 0].map(tick => String(scale*tick/4)));
  const points = await trend.locator("polyline").evaluate(line =>
    Array.from(line.points, point => [point.x, point.y]));
  assert.equal(points.length, samples.length);
  for (const [i, sample] of samples.entries()) {
    near(points[i][0], 800*(sample.ns-start)/(end-start), "sample "+i+" time");
    near(points[i][1], y(sample.rss), "sample "+i+" RSS");
  }

  const caption = await trend.locator("details > p").textContent();
  const cache = Number(caption.match(/图像缓存为 ([\d,]+) 字节/)[1].replaceAll(",", ""));
  const settled = samples.filter(s => s.cache === cache && s.processes === 1 && s.tabs === 1 &&
    !s.jobs && !s.drafts && !s.thumbnails);
  assert.ok(caption.includes("共 "+settled.length+" 个可比样本"));
  const markers = await trend.locator("circle").evaluateAll(circles => circles.map(c =>
    [c.cx.baseVal.value, c.cy.baseVal.value, c.querySelector("title").textContent]));
  const rows = await trend.locator("tbody tr").evaluateAll(items => items.map(tr =>
    Array.from(tr.cells, cell => cell.textContent)));
  assert.equal(markers.length, 8);
  assert.equal(rows.length, 8);
  for (const [i, row] of rows.entries()) {
    const period = settled.filter(s => Math.floor(8*(s.ns-start)/(end-start)) === i);
    const label = "第 "+(i+1)+" 段";
    assert.ok(period.length, label);
    const rss = period.map(s => s.rss);
    const middle = median(rss);
    assert.equal(row.length, 7);
    assert.deepEqual(row.slice(0, 2), [label, String(period.length)], label+" samples");
    near(Number(row[2]), Math.min(...rss)/mib, label+" minimum");
    near(Number(row[3]), middle/mib, label+" median");
    near(Number(row[4]), Math.max(...rss)/mib, label+" maximum");
    assert.equal(Number(row[5]), median(period.map(s => s.threads)), label+" threads");
    assert.equal(Number(row[6]), median(period.map(s => s.handles)), label+" handles");
    assert.equal(markers[i][0], i*100+50, label+" position");
    near(markers[i][1], y(middle), label+" marker");
    assert.equal(markers[i][2], label+"中位数 "+row[3]+" MiB");
  }
  return samples.length;
}

function inspectEnduranceLinks(rows, files, run) {
  assert.match(run, /^[a-z0-9][a-z0-9-]{0,79}$/);
  const log = "evidence/soak-full-"+run+"/";
  const host = "evidence/soak-host-"+run+"/";
  const folder = log+"journey/";
  const links = id => rows.find(row => row.id === id).links.map(([name]) => name);
  assert.deepEqual(links("M2-14"), ["resources.jsonl", "packages-before.json", "packages-after.json"]
    .map(name => folder+name), "idle module receipts");
  const expected = ["report.json", "resources.jsonl", "activity.jsonl", "inputs.json", "events.json"]
    .map(name => folder+name);
  expected.push(log+"test.log", "logs/soak-full-"+run+".log", host+"host.json", host+"host.csv", host+"guest.txt");
  const meta = host+"host.json";
  assert.ok(files.has(meta), "missing host metadata");
  const config = JSON.parse(checked(path.join(lab, meta), files.get(meta)));
  if (Object.hasOwn(config, "seat")) expected.push(host+"guest-after.txt");
  assert.deepEqual(links("PERF-08"), expected, "mixed workload receipts");
}

async function inspect(page, tag) {
  assert.equal(await page.locator("main > p > code").first().textContent(), candidate);
  const plan = await page.locator("main > p:has(> a)").evaluate(el =>
    [el.querySelector("a").getAttribute("href"), el.querySelector("code").textContent]);
  assert.equal(plan[0], "evidence/qualification-"+tag+"/plan.json");
  const config = JSON.parse(checked(path.join(lab, plan[0]), plan[1]));
  const rows = await page.locator("details[id]").evaluateAll(items => items.map(item => ({
    id: item.id, title: item.querySelector("summary").textContent,
    section: item.closest("section").querySelector("h2").textContent,
    text: [...item.querySelectorAll("p")].map(p => p.textContent),
    links: [...item.querySelectorAll("li")].map(li => {
      const a = li.querySelector("a");
      return [a.getAttribute("href"), a.textContent, li.querySelector("code").textContent];
    }),
  })));
  assert.deepEqual(rows.map(r => r.id).sort(), Object.keys(ledger).sort());
  const files = new Map(), counts = new Map();
  let refs = 0;
  for (const row of rows) {
    const [build, observed, state, note] = ledger[row.id];
    const actual = build === candidate;
    assert.ok(row.title.startsWith(row.id+"　"));
    assert.equal(row.section, actual ? state : "未测", row.id);
    assert.deepEqual(row.text, actual ? [observed, note] :
      ["本批无通过证据", build === "—" ? "待验证" : "请在本批复测，历史记录见逐项验收表"], row.id);
    const manual = ["DEL-05", "DEL-06"].includes(row.id);
    assert.equal(row.links.length > 0, actual && !manual, row.id);
    counts.set(row.section, (counts.get(row.section) || 0)+1);
    for (const [relative, label, pin] of row.links) {
      assert.match(relative, /^(?:evidence|logs)\/(?:[a-zA-Z0-9_-]+\/)*[a-zA-Z0-9_-]+\.(?:jsonl?|txt|log|csv)$/);
      assert.equal(relative, label);
      if (!files.has(relative)) {
        checked(path.join(lab, relative), pin);
        files.set(relative, pin);
      }
      assert.equal(files.get(relative), pin);
      refs++;
    }
  }
  const nav = await page.locator("nav a[href^='#part-']").evaluateAll(links => links.map(a =>
    [a.textContent, document.querySelector(a.hash).querySelector("h2").textContent]));
  assert.deepEqual(nav, [...counts].map(([state, n]) => [state+" "+n, state]));
  const trend = config.runs.endurance;
  assert.equal(await page.locator("#trend, a[href='#trend']").count(), trend ? 2 : 0);
  let samples = 0;
  if (trend) {
    inspectEnduranceLinks(rows, files, trend[0]);
    const input = leaf => {
      const name = "evidence/soak-full-"+trend[0]+"/journey/"+leaf;
      assert.ok(files.has(name));
      return checked(path.join(lab, name), files.get(name)).toString("utf8");
    };
    const report = JSON.parse(input("report.json"));
    assert.equal(report.source, config.source);
    assert.equal(report.package, "sky-gallery "+candidate.split(" / ")[1]);
    const raw = input("resources.jsonl").trim().split("\n").map(line => JSON.parse(line));
    samples = await inspectTrend(page, report, raw);
  }
  return {cases: rows.length, refs, files: files.size, samples, counts: Object.fromEntries(counts)};
}

async function run() {
  const name = path.basename(index);
  assert.match(name, /^index-[a-z0-9][a-z0-9-]{0,79}\.html$/);
  checked(index, expected);
  fs.mkdirSync(out, {mode: 0o700});
  const browser = await chromium.launch({executablePath: browserExe, headless: true, chromiumSandbox: true,
    args: ["--disable-background-networking", "--disable-component-update", "--disable-sync"]});
  const events = [], observations = [], captures = {};
  try {
    for (const [width, height] of [[1360,1000], [768,1024], [390,850], [320,720]]) {
      const context = await browser.newContext({viewport: {width, height}, offline: true, javaScriptEnabled: false,
        locale: "zh-CN", acceptDownloads: false, serviceWorkers: "block"});
      const page = await context.newPage();
      page.setDefaultTimeout(6000);
      page.on("request", req => { if (req.url() !== local) events.push("unexpected request"); });
      page.on("pageerror", error => events.push(error.message));
      page.on("console", msg => { if (msg.type() === "error") events.push(msg.text()); });
      await page.goto(local);
      const result = await inspect(page, name.slice(6, -5));
      const capture = async label => {
        const base = width+"-"+label+".png";
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <=
          document.documentElement.clientWidth), "overflow at "+base);
        captures[base] = sha(await page.screenshot({path: path.join(out, base)}));
      };
      await capture("open");
      const targets = [["#M2-12", "restart"], ["#U6-20", "migration"], ["#I2-01", "order"]];
      if (result.samples) targets.push(["#M2-14", "idle"], ["#PERF-08", "soak"], ["#trend details", "trend"]);
      for (const [selector, label] of targets) {
        if (label === "trend") {
          await page.locator("nav a[href='#trend']").click();
          await page.waitForURL(local+"#trend");
          await capture("graph");
        }
        const item = page.locator(selector);
        await item.locator("summary").press("Enter");
        assert.ok(await item.evaluate(el => el.open));
        if (label === "trend") {
          assert.ok(await item.locator(".scroll").evaluate(box => box.scrollWidth <= box.clientWidth),
            "clipped trend table at "+width);
        }
        await item.evaluate(el => el.scrollIntoView({block: "start"}));
        await capture(label);
      }
      observations.push({width, height, ...result});
      await context.close();
    }
    assert.deepEqual(events, []);
    checked(index, expected);
    const report = {sha256: expected, version: browser.version(), observations, events, captures};
    fs.writeFileSync(path.join(out, "report.json"), JSON.stringify(report, null, 2)+"\n", {flag: "wx"});
    console.log(JSON.stringify(observations));
  } finally { await browser.close(); }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
