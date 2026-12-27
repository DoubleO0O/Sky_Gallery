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
    const input = leaf => {
      const name = "evidence/soak-full-"+trend[0]+"/journey/"+leaf;
      assert.ok(files.has(name));
      return checked(path.join(lab, name), files.get(name)).toString("utf8");
    };
    const {start, end} = JSON.parse(input("report.json")).mixed;
    const raw = input("resources.jsonl").trim().split("\n").map(line => JSON.parse(line));
    samples = raw.filter(s => s.ns >= start && s.ns < end).length;
    assert.ok(samples > 0);
    assert.equal(await page.locator("#trend polyline").evaluate(line => line.points.numberOfItems), samples);
    assert.equal(await page.locator("#trend circle").count(), 8);
    assert.equal(await page.locator("#trend tbody tr").count(), 8);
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
      if (result.samples) targets.push(["#trend details", "trend"]);
      for (const [selector, label] of targets) {
        const item = page.locator(selector);
        await item.locator("summary").press("Enter");
        assert.ok(await item.evaluate(el => el.open));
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
