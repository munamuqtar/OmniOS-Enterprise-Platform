// Dashboard drill-down in Chromium: every linked card, for every role, opens a list whose count (or total)
// equals the card. Read only: it changes no data.
// Usage: node dashboards.e2e.mjs <base-url>   (DEMO_PASS from the environment: the seed_demo password)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
const USERS = ["admin", "hr", "sales_manager", "sales", "pm", "finance", "finance_clerk", "employee"];
const LOGIN_GAP_MS = 13000;          // the login endpoint allows 5 attempts a minute

let failures = 0, checked = 0;
const fail = (msg) => { failures++; console.log(`FAIL  ${msg}`); };
const num = (t) => Number(String(t).replace(/[^0-9.]/g, ""));

async function signIn(page, user) {
  await page.goto(`${base}/login`);
  await page.fill("#username", user);
  await page.fill("#password", pass);
  await page.click("button.auth-submit");
  await page.waitForSelector(".sidebar", { timeout: 15000 });
}

async function checkCards(page, user, tab) {
  await page.waitForSelector(".kpi-grid [data-kpi]");
  const cards = await page.$$eval(".kpi-grid [data-kpi]", (els) => els.map((e) => ({
    kpi: e.dataset.kpi, tag: e.tagName, href: e.getAttribute("href"), label: e.getAttribute("aria-label"),
    value: e.querySelector(".kpi-body strong")?.textContent ?? "" })));
  const linked = cards.filter((c) => c.tag === "A");
  const plain = cards.filter((c) => c.tag !== "A").map((c) => c.kpi);
  console.log(`  ${user} / ${tab}: ${linked.length} linked cards${plain.length ? `, not linked: ${plain.join(", ")}` : ""}`);
  for (const c of linked) {
    const dash = page.url();
    const before = failures;
    await page.click(`.kpi-grid a[data-kpi="${c.kpi}"]`);
    await page.waitForURL((u) => u.pathname + u.search === c.href || `${u.pathname}${u.search}` === c.href, { timeout: 10000 })
      .catch(() => fail(`${user}/${tab}/${c.kpi}: went to ${page.url()}, expected ${c.href}`));
    await page.waitForFunction(() => {
      const s = document.querySelector(".list-summary strong");
      return s && s.textContent !== "…";
    }, null, { timeout: 15000 }).catch(() => {});
    const summary = await page.locator(".list-summary").textContent().catch(() => null);
    if (!summary) { fail(`${user}/${tab}/${c.kpi}: no list summary on ${c.href}`); }
    else {
      const count = num(await page.locator(".list-summary strong").textContent());
      const isMoney = /[A-Z]{3} /.test(c.value) || c.label.includes(", ");
      if (isMoney) {
        const totals = await page.locator(".list-totals").textContent().catch(() => "");
        const want = c.value.split(" · ")[0];
        if (!totals.replace(/\s+/g, " ").includes(want.replace(/^0\.00$/, "0"))) {
          if (!(num(want) === 0 && !totals)) fail(`${user}/${tab}/${c.kpi}: card ${c.value}, list totals "${totals}"`);
        }
        if (failures === before) console.log(`    ok  ${c.kpi.padEnd(26)} ${c.value.padEnd(14)} -> ${c.href}  [totals: ${totals.trim() || "none"}]`);
      } else {
        const rows = await page.locator(".table-card tbody tr").count();
        if (count !== num(c.value)) fail(`${user}/${tab}/${c.kpi}: card ${c.value}, list ${count}`);
        if (rows !== Math.min(count, 20)) fail(`${user}/${tab}/${c.kpi}: ${count} matching but ${rows} rows shown`);
        if (!c.label.startsWith(`View ${c.value} `)) fail(`${user}/${tab}/${c.kpi}: aria-label "${c.label}"`);
        if (failures === before) console.log(`    ok  ${c.kpi.padEnd(26)} ${c.value.padStart(4)} = ${String(count).padStart(4)} rows  -> ${c.href}`);
      }
      checked++;
    }
    await page.goBack();                                     // Back returns to the same tab and branch
    if (page.url() !== dash) fail(`${user}/${tab}/${c.kpi}: Back went to ${page.url()}, not ${dash}`);
    await page.waitForSelector(`.kpi-grid a[data-kpi="${c.kpi}"]`);
  }
}

const browser = await chromium.launch();
for (const [i, user] of USERS.entries()) {
  if (i) await new Promise((r) => setTimeout(r, LOGIN_GAP_MS));
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => fail(`${user}: page error ${e.message}`));
  await signIn(page, user);
  await page.goto(`${base}/dashboard`);
  await page.waitForSelector(".kpi-grid [data-kpi]");
  const tabs = await page.$$eval(".tabs.seg button", (b) => b.map((x) => x.textContent));
  for (const tab of tabs.length ? tabs : ["default"]) {
    if (tab !== "default") { await page.click(`.tabs.seg button:has-text("${tab}")`); await page.waitForTimeout(300); }
    await checkCards(page, user, tab);
  }
  if (user === "admin") {                                   // the branch selector carries over
    const select = page.getByLabel("Branch", { exact: true });
    const opt = await select.locator("option").nth(1);
    const [id, name] = [await opt.getAttribute("value"), await opt.textContent()];
    await page.click(`.tabs.seg button:has-text("Executive")`);
    await select.selectOption(id);
    await page.waitForFunction((b) => document.querySelector('a[data-kpi="total_employees"]')?.href.includes(`branch=${b}`), id);
    console.log(`  admin / Executive with branch ${name}:`);
    await checkCards(page, user, "Executive");
    const href = await page.getAttribute('a[data-kpi="total_employees"]', "href");
    await page.click('a[data-kpi="total_employees"]');
    await page.waitForSelector(".list-summary .chip");
    const chips = await page.locator(".list-summary").textContent();
    if (!chips.includes(`Branch: ${name}`)) fail(`branch chip missing: "${chips}"`);
    await page.click(".list-summary .clear-filters");
    await page.waitForFunction(() => !document.querySelector(".list-summary .chip"));
    console.log(`    ok  clear filters: ${href} -> ${new URL(page.url()).pathname}${new URL(page.url()).search}`);
    // keyboard: Tab to a card and press Enter
    await page.goto(`${base}/dashboard`);
    await page.waitForSelector('a[data-kpi="total_leads"]');
    await page.focus('a[data-kpi="total_leads"]');
    const ring = await page.$eval('a[data-kpi="total_leads"]', (e) => getComputedStyle(e).outlineStyle);
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/crm\/leads/);
    console.log(`    ok  keyboard: focus + Enter opens ${new URL(page.url()).pathname} (focus outline: ${ring})`);
  }
  await ctx.close();
}
await browser.close();
console.log(failures ? `\n${failures} problem(s), ${checked} cards checked` : `\nall ${checked} linked cards match their lists`);
process.exit(failures ? 1 : 0);
