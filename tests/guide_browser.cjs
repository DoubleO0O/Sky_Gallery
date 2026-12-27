// Run with playwright-core against a local copy. A real network request is always an error.
"use strict";
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");
const [browserExe, pageFile, output] = process.argv.slice(2);
const local = pathToFileURL(path.resolve(pageFile)).href;
const folder = path.dirname(pageFile);
const summaryFile = path.join(folder, "docs", "CANDIDATE.json");
const ledger = fs.existsSync(summaryFile) ? JSON.parse(fs.readFileSync(summaryFile, "utf8")) : null;
const tableFile = path.join(folder, "docs", "ACCEPTANCE.md");
const states = ["失败", "阻塞", "未测", "通过"];
const reportURL = new URL("docs/CANDIDATE.html", local).href;
const topics = ["看懂特殊文件名", "窗口和工具栏", "保存和继续浏览", "连拍、动图和多页文件",
  "从文件管理器传入一组照片", "管理图库与缩略图", "检查照片", "编辑和另存", "组件与错误恢复", "升级、回退与卸载"];
function inputs() {
  const files = ["index.html", "README.txt", "samples/01 云海 #1.png", "samples/02 山谷 (青).png"];
  if (ledger) files.push("SHA256SUMS", "BUILD.json", "docs/CANDIDATE.html", "docs/CANDIDATE.json");
  return Object.fromEntries(files.map(name =>
    [name, createHash("sha256").update(fs.readFileSync(path.join(folder, name))).digest("hex")]));
}

function readCases(markdown, build) {
  for (const key of ["candidate", "version", "source"]) assert.equal(ledger[key], build[key], key);
  assert.equal(ledger.approved, false);
  assert.match(ledger.review, /^[a-f0-9]{40}$/);
  const lines = markdown.split(/^## 其他批次记录\r?$/m, 1)[0].split(/\r?\n/);
  const rows = lines.filter(line => line.startsWith("|"));
  assert.equal(rows.shift(), "| 编号 | 前置与输入 | 命令或操作 | 通过条件 | 候选及包摘要 | 实测及证据 | 状态 | 缺陷或复测 |");
  assert.equal(rows.shift(), "|---|---|---|---|---|---|---|---|");
  const cases = new Map();
  for (const line of rows) {
    const cells = line.split("|").map(cell => cell.trim());
    assert.equal(cells.length, 10);
    const [, id, setup, action, expected, candidate, actual, state, note] = cells;
    assert.ok(!cases.has(id) && states.includes(state), id);
    assert.ok(candidate === ledger.candidate || (candidate === "—" && state === "未测"), id);
    assert.deepEqual([state, actual, note], ledger.rows[id], id+" markdown");
    const fields = [["前提", setup], ["期望", expected], ["实际", actual], ["复测", note]];
    cases.set(id, {state, title: id+"　"+action, fields: fields.filter(([, value]) => value !== "—")});
  }
  assert.deepEqual([...cases.keys()].sort(), Object.keys(ledger.rows).sort());
  assert.deepEqual(ledger.counts, Object.fromEntries(states.map(state =>
    [state, [...cases.values()].filter(row => row.state === state).length])));
  return cases;
}

async function inspectCases(page, cases) {
  assert.equal(await page.locator("main > h1").innerText(), "本批验收清单");
  assert.match(await page.locator("main > .warning").innerText(), /开发候选，未批准放行/);
  assert.deepEqual(await page.locator("main > p > code").allTextContents(), [ledger.candidate, ledger.review]);
  const nav = page.locator("nav.results");
  assert.equal(await nav.getAttribute("aria-label"), "共 "+cases.size+" 项");
  const labels = states.map(state => state+" "+ledger.counts[state]);
  assert.deepEqual(await nav.locator(":scope > *").evaluateAll(items => items.map(n =>
    [n.tagName, n.textContent, n.getAttribute("href")])), labels.map((label, i) =>
    ledger.counts[states[i]] ? ["A", label, "#state-"+i] : ["SPAN", label, null]));
  const groups = await page.locator("section").evaluateAll(items => items.map(s =>
    [s.id, s.querySelector("h2").textContent]));
  assert.deepEqual(groups, labels.flatMap((label, i) =>
    ledger.counts[states[i]] ? [["state-"+i, label+" 项"]] : []));
  const rows = await page.locator("details").evaluateAll(items => items.map(d => ({
    id: d.id, group: d.parentElement.id, open: d.open, title: d.querySelector("summary").textContent,
    fields: [...d.querySelectorAll("p")].map(p => {
      const label = p.querySelector("strong").textContent;
      return [label, p.textContent.slice(label.length)];
    }),
  })));
  assert.deepEqual(rows.map(row => row.id).sort(), [...cases.keys()].sort());
  for (const {id, group, open, title, fields} of rows) {
    const expected = cases.get(id);
    assert.equal(group, "state-"+states.indexOf(expected.state), id);
    assert.equal(open, ["失败", "阻塞"].includes(expected.state), id);
    assert.equal(title, expected.title, id+" summary");
    assert.deepEqual(fields, expected.fields, id+" details");
  }
}

async function toggleCases(page) {
  for (const id of ["U1-01", "I2-01", "DEL-06"]) {
    const item = page.locator("#"+id);
    const heading = item.locator("summary");
    const body = item.locator("p").last();
    const open = await item.evaluate(node => node.open);
    for (const visible of [!open, open]) {
      await heading.press("Enter");
      assert.equal(await body.isVisible(), visible, id);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <=
        document.documentElement.clientWidth), id+" overflow");
    }
  }
}

async function run() {
  assert.ok(fs.statSync(pageFile).isFile());
  const hashes = inputs();
  const markdown = ledger && fs.readFileSync(tableFile, "utf8");
  const build = ledger && JSON.parse(fs.readFileSync(path.join(folder, "BUILD.json"), "utf8"));
  const cases = ledger && readCases(markdown, build);
  fs.mkdirSync(output, {mode: 0o700});
  const browser = await chromium.launch({
    executablePath: browserExe, headless: true, chromiumSandbox: true,
    args: ["--disable-background-networking", "--disable-component-update", "--disable-sync"],
  });
  try {
    const events = [];
    const checks = [];
    const captures = {};
    for (const [width, height, scripting] of [[1380,950,true], [780,1000,true], [390,850,true],
                                              [320,720,true], [1100,800,false]]) {
      const context = await browser.newContext({viewport: {width, height}, offline: true,
        javaScriptEnabled: scripting, locale: "zh-CN", acceptDownloads: false, serviceWorkers: "block"});
      const page = await context.newPage();
      page.setDefaultTimeout(6000);
      page.on("pageerror", e => events.push(e.message));
      page.on("console", msg => { if (msg.type() === "error") events.push(msg.text()); });
      page.on("request", req => { if (!req.url().startsWith("data:") && ![local, reportURL].includes(req.url())) events.push("network"); });
      await page.goto(local);
      const size = () => page.evaluate(() => ({
        width: document.documentElement.scrollWidth, visible: document.documentElement.clientWidth,
        images: [...document.images].map(img => [img.complete, img.naturalWidth, img.naturalHeight]),
      }));
      const fits = async () => {
        const current = await size();
        assert.ok(current.width <= current.visible, "overflow at "+width+": "+current.width);
        assert.deepEqual(current.images, [[true,960,640],[true,960,640]]);
      };
      await fits();
      const capture = async name => {
        const file = width+"-"+name+".png";
        assert.equal(captures[file], undefined);
        const bytes = await page.screenshot({path: path.join(output, file)});
        captures[file] = createHash("sha256").update(bytes).digest("hex");
      };
      await capture("open");
      const picker = page.locator("#picker");
      assert.equal(await picker.isVisible(), scripting);
      assert.equal(await page.locator("#valley").isVisible(), !scripting);
      const command = page.locator("#command");
      const first = await command.textContent();
      assert.match(first, /^sudo pacman -U \.\/packages\/sky-gallery-(\d+\.\d+\.\d+-\d+)-x86_64\.pkg\.tar\.zst \.\/packages\/sky-gallery-raster-\1-x86_64\.pkg\.tar\.zst$/);
      const repair = page.locator("#repair");
      assert.equal(await repair.textContent(), "sudo pacman -U "+first.split(" ").at(-1));
      assert.ok(await repair.isVisible());
      assert.ok((await page.locator("#help").textContent()).includes("核心版本"));
      assert.ok((await page.locator("#remove").textContent()).includes("暂停回退"));
      assert.match(await page.locator("#remove").innerText(), /0\.1\.0-26.*错误图片/);
      const warning = page.locator("#remove .warning");
      assert.ok(await warning.isVisible());
      const rollback = await warning.innerText();
      assert.match(rollback, /0\.1\.0-32.*Btrfs.*重启.*0\.1\.0-31.*意外索引.*复合图片.*隔离测试机/);
      assert.ok(fs.readFileSync(path.join(folder, "README.txt"), "utf8").includes(rollback));
      assert.match(await page.locator("#remove").innerText(), /注销前.*草稿/);
      assert.ok((await page.locator("#remove").innerText()).includes("旧记录来自上一次开机"));
      assert.ok((await page.locator("#manual").innerText()).includes("入库后才能评分或整理"));
      if (scripting) {
        await page.locator("#pic1").focus();
        await page.keyboard.press("ArrowRight");
        assert.equal(await page.locator("#valley").isVisible(), true);
        assert.equal(await page.locator("#sunset").isVisible(), false);
        assert.equal(await page.locator("#caption").textContent(), "02 山谷 (青).png");
        await page.keyboard.press("ArrowLeft");
        assert.equal(await page.locator("#sunset").isVisible(), true);
        await page.locator(".start a").first().click();
        assert.equal(page.url(), local+"#setup");
        const formats = ["raster", "modern", "raw", "design", "hdr", "extra", "pages", "archives"];
        const features = ["metadata", "editor", "library", "video"];
        assert.equal(await picker.getByRole("checkbox").count(), 12);
        for (const [name, keys] of [["图片格式", formats], ["其他功能", features]]) {
          const group = picker.getByRole("group", {name, exact: true});
          assert.deepEqual(await group.getByRole("checkbox").evaluateAll(nodes => nodes.map(n => n.value)), keys);
        }
        const option = key => picker.locator('input[value="'+key+'"]');
        const missing = page.locator("#missing");
        const core = first.split(" ")[3];
        const selection = async (keys, warning) => {
          const packages = [core, ...keys.map(key => core.replace("sky-gallery-", "sky-gallery-"+key+"-"))];
          assert.equal(await command.textContent(), "sudo pacman -U "+packages.join(" "));
          assert.equal(await page.locator("#count").textContent(),
            "已选核心和 "+keys.length+" 个组件，共 "+packages.length+" 个包");
          assert.equal(await missing.isVisible(), Boolean(warning));
          if (warning) assert.match(await missing.textContent(), warning);
        };
        await selection(["raster"]);
        await option("raster").uncheck();
        await selection([], /尚未选择解码格式/);
        for (const key of features) {
          await option(key).check();
          await selection([key], /尚未选择解码格式/);
          await option(key).uncheck();
        }
        await option("raw").check();
        await selection(["raw"], /未选常规图像.*PNG/);
        for (const key of features) await option(key).check();
        await selection(["raw", ...features], /未选常规图像.*PNG/);
        await option("raw").uncheck();
        await selection(features, /尚未选择解码格式/);
        await fits();
        for (const key of formats) await option(key).check();
        await selection([...formats, ...features]);
        const selected = await page.locator("[data-package]").evaluateAll(nodes => nodes.map(n => n.dataset.package));
        assert.equal(new Set(selected).size, 13);
        const expected = "sudo pacman -U "+selected.map(name => "./packages/"+name).join(" ");
        assert.equal(await command.textContent(), expected);
        assert.equal(await page.locator("#missing").isVisible(), false);
        await fits();
        await page.locator("#select").click();
        assert.equal(await page.evaluate(() => getSelection().toString()), expected);
        await page.locator("#reset").click();
        assert.equal(await command.textContent(), first);
        await selection(["raster"]);
        assert.equal(await page.locator("#hint").textContent(), "");
        await page.locator("#choose").evaluate(node => node.scrollIntoView());
        await capture("options");
      }
      const headings = page.locator("#manual details summary");
      const shown = await headings.allTextContents();
      assert.deepEqual(shown, topics);
      for (let i=0; i<shown.length; i++) await headings.nth(i).click();
      assert.equal(await page.locator("#manual details[open]").count(), shown.length);
      assert.ok((await page.locator("#manual details").last().innerText()).includes(rollback));
      const section = page.locator("#manual details").first();
      assert.ok(await section.locator("p").isVisible());
      assert.deepEqual(await section.locator("code").allTextContents(), ["\\xff", "\\n", "\\\\"]);
      assert.ok((await section.innerText()).includes("原文件名"));
      await section.evaluate(node => node.scrollIntoView({block: "center"}));
      await capture("names");
      await fits();
      if (ledger) {
        const valid = Object.keys(build.packages);
        const links = await page.locator("[data-package]").evaluateAll(items => items.map(n => n.dataset.package));
        assert.deepEqual(links.sort(), valid.sort());
        await page.locator(".warning a").first().click();
        await page.waitForURL(reportURL);
        await inspectCases(page, cases);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <=
          document.documentElement.clientWidth), true);
        await capture("status");
        await toggleCases(page);
        await page.locator("header a").first().click();
        await page.waitForURL(local);
      }
      await page.locator("#help").evaluate(node => node.scrollIntoView());
      await capture("repair");
      checks.push({width, height, scripting, sections: shown, images: 2, repair: await repair.textContent(),
                   cases: ledger && Object.keys(ledger.rows).length});
      await context.close();
    }
    assert.deepEqual(events, []);
    assert.deepEqual(inputs(), hashes);
    if (ledger) assert.equal(fs.readFileSync(tableFile, "utf8"), markdown);
    const result = {browser: path.basename(browserExe), version: browser.version(), hashes, checks, events, captures};
    fs.writeFileSync(path.join(output,"report.json"), JSON.stringify(result,null,2)+"\n", {flag:"wx"});
    console.log(JSON.stringify(result));
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode=1; });
