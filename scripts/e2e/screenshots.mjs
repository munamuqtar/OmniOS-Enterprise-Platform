// README screenshots in Chromium, desktop 1440x900 at deviceScaleFactor 1. Read only: it opens forms but saves nothing.
// Use a freshly seeded stack (seed_demo) so the pictures show the demo data.
// Usage: node screenshots.mjs <base-url> <output-dir>   (ADMIN_PASS or DEMO_PASS: the seed_demo password)
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const [base, out = "screenshots"] = process.argv.slice(2);
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
mkdirSync(out, { recursive: true });

const browser = await chromium.launch();
const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1,
  timezoneId: "Africa/Mogadishu", locale: "en-US" });
const page = await ctx.newPage();
let failures = 0;

const settle = async () => {
  await page.waitForLoadState("networkidle");
  await page.waitForFunction(() => !document.querySelector(".spinner, [aria-busy='true']"), null, { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(400);
};
async function shot(name, prepare) {
  try {
    await prepare();
    await settle();
    await page.screenshot({ path: `${out}/${name}.png` });
    console.log(`PASS  ${name}.png`);
  } catch (e) {
    failures++;
    console.log(`FAIL  ${name}.png  (${e.message.split("\n")[0]})`);
  }
}
const open = (path, selector) => async () => {
  await page.goto(`${base}${path}`);
  if (selector) await page.waitForSelector(selector, { timeout: 10000 });
};

await shot("01-login", open("/login", "#username"));

await page.fill("#username", process.env.ADMIN_USER || "admin");
await page.fill("#password", pass);
await page.click("button.auth-submit");
await page.waitForSelector(".sidebar", { timeout: 10000 });

await shot("02-dashboard", open("/dashboard", "main a, main .card"));
await shot("03-crm-kanban", open("/crm/opportunities", ".kanban-card"));
await shot("04-quotation-form", async () => {
  await open("/sales/quotations/new", "main form")();
});
await shot("05-orders", open("/sales/orders", ".table-card tbody tr"));
await shot("06-project-board", async () => {
  await open("/projects", ".table-card tbody tr")();
  // the planned ERP project from seed_demo has the board with the extra "Testing" stage
  await page.locator(".table-card tbody tr", { hasText: "ERP" }).first().click();
  await page.waitForSelector(".kanban-card.task-card", { timeout: 10000 });
  // scroll the board under the sticky top bar (64px), so its title, stage columns and cards are in the picture
  await page.locator('section[aria-label="Project board"]').evaluate((el) => window.scrollBy(0, el.getBoundingClientRect().top - 76));
});
await shot("07-hr-employee-form", async () => {
  await open("/hr/employees", ".table-card tbody tr")();
  await page.click("text=New employee");
  await page.waitForSelector(".modal");
});
await shot("08-attendance", open("/hr/attendance", ".table-card tbody tr"));
await shot("09-time-off", open("/hr/time-off", ".table-card tbody tr"));
await shot("10-expenses", open("/hr/expenses", ".table-card tbody tr"));
await shot("11-payroll", open("/hr/payroll", ".table-card tbody tr"));
await shot("12-finance-invoices", open("/finance/invoices", ".table-card tbody tr"));
await shot("13-settings-organization", open("/settings/organization", "main form"));

await browser.close();
console.log(failures ? `${failures} screenshot(s) failed` : "all screenshots taken");
process.exit(failures ? 1 : 0);
