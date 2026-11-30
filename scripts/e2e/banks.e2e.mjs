// Bank accounts and payments in Chromium: a Super Admin creates a bank, a Finance employee records a payment into
// it (Pending), the Finance manager confirms it and sees the balance go up; the employee never sees balances.
// It creates data: use a seeded test stack. Usage: node banks.e2e.mjs <base-url>   (DEMO_PASS or ADMIN_PASS)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
const stamp = Date.now().toString(36).slice(-4);
const bankName = `E2E Bank ${stamp}`;
const reference = `E2E-${stamp}`;
const GAP = 13000;                                     // the login endpoint allows 5 attempts a minute
let failures = 0, logins = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };
const browser = await chromium.launch();

async function session(user) {
  if (logins++) await new Promise((r) => setTimeout(r, GAP));
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, locale: "en-US" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => check(`no page error (${user})`, false, e.message));
  await page.goto(`${base}/login`);
  await page.fill("#username", user);
  await page.fill("#password", pass);
  await page.click("button.auth-submit");
  await page.waitForSelector(".sidebar");
  console.log(`  -- signed in as ${user}`);
  return { ctx, page };
}
const api = (page, path) => page.evaluate(async (p) => {
  const r = await fetch(`/api/v1${p}`, { headers: { Authorization: `Bearer ${localStorage.getItem("omnios_access")}` } });
  return { status: r.status, body: await r.text() };
}, path);
const financeMenu = (page) => page.$$eval("#nav-finance a", (a) => a.map((x) => x.textContent));
async function balanceOf(page) {
  await page.goto(`${base}/finance/accounts`);
  const row = page.locator(".table-card tbody tr", { hasText: bankName });
  await row.waitFor();
  return (await row.locator("[data-balance]").textContent()).trim();
}

// 1. Super Admin creates the bank
let { ctx, page } = await session("admin");
await page.goto(`${base}/finance/accounts`);
await page.click('button:has-text("New account")');
const dlg = page.getByRole("dialog");
await dlg.getByLabel("Name").fill(bankName);
await dlg.getByLabel("Account number").fill(`ACC-${stamp}`);
await dlg.getByLabel("Opening balance").fill("1000");
await page.waitForFunction(() => document.querySelector('[role="dialog"] select')?.options.length > 1);
await dlg.getByLabel("Branch").selectOption({ label: "Mogadishu" });
await page.click('button:has-text("Save account")');
await page.locator(".table-card tbody tr", { hasText: bankName }).waitFor();
check("Super Admin creates the bank on Finance > Accounts", true, bankName);
check("its balance starts at the opening balance", (await balanceOf(page)) === "USD 1,000.00", await balanceOf(page));
await ctx.close();

// 2. The Finance employee records a payment into it (no balances anywhere)
({ ctx, page } = await session("finance_clerk"));
await page.click('.sidebar button.nav-group-btn:has-text("Finance")');
check("employee's Finance menu has no Accounts", !(await financeMenu(page)).includes("Accounts"), (await financeMenu(page)).join(", "));
await page.goto(`${base}/finance/accounts`);
check("employee opening /finance/accounts is refused", (await page.locator(".kanban, .table-card").count()) === 0
      && /permission|not allowed|access/i.test(await page.locator("main").textContent()), (await page.locator("main").textContent()).trim().slice(0, 60));
for (const path of ["/bank-accounts/", "/bank-accounts/selector/?currency=USD"]) {
  const r = await api(page, path);
  console.log(`      GET ${path} -> ${r.status}`);
}
check("API: employee gets 403 on the accounts list", (await api(page, "/bank-accounts/")).status === 403);
const selector = await api(page, "/bank-accounts/selector/?currency=USD");
check("API: the selector answers with id and name only", selector.status === 200 && selector.body.includes(bankName) && !selector.body.includes("balance"));
await page.goto(`${base}/dashboard`);
await page.waitForSelector(".kpi-grid [data-kpi]");
check("employee dashboard has invoice counts but no bank cards",
      (await page.locator('[data-kpi="unpaid_invoices"]').count()) === 1 && (await page.locator('[data-kpi^="bank_"]').count()) === 0);
await page.goto(`${base}/finance/invoices?payment_status=partial`);
await page.locator(".table-card tbody tr").first().click();
await page.click('button:has-text("Record payment")');
const pay = page.getByRole("dialog");
const bankSelect = pay.getByLabel("Bank account");
await page.waitForFunction((n) => [...document.querySelectorAll('[role="dialog"] select')].some((s) => [...s.options].some((o) => o.text === n)), bankName);
const options = await bankSelect.locator("option").allTextContents();
check("the payment form offers the new bank, without balances", options.includes(bankName) && !options.some((o) => /\d/.test(o) && /USD|,/.test(o)), options.join(" | "));
check("…and no Status choice: the employee's payment is Pending", (await pay.getByLabel("Status").count()) === 0 && (await pay.getByRole("note").textContent()).includes("Pending"));
await pay.getByLabel("Amount").fill("100");
await pay.getByLabel("Transaction reference").fill(reference);
await pay.getByRole("button", { name: "Record payment" }).click();
check("a payment without a bank is refused", await pay.getByText("Choose the bank account that received the money.").first().isVisible());
await bankSelect.selectOption({ label: bankName });
await pay.getByRole("button", { name: "Record payment" }).click();
await page.getByRole("dialog").waitFor({ state: "detached", timeout: 10000 });
const invoiceUrl = page.url();
const row = page.locator("ul.activity > li", { hasText: reference }).filter({ hasText: bankName });
check("the invoice lists the payment with its bank", (await row.count()) === 1, (await row.first().textContent()).replace(/\s+/g, " ").trim());
check("…as Pending", (await row.first().textContent()).includes("Pending"));
await ctx.close();

// 3. The Finance manager confirms it and sees the balance go up
({ ctx, page } = await session("finance"));
await page.click('.sidebar button.nav-group-btn:has-text("Finance")');
check("manager's Finance menu", (await financeMenu(page)).slice(0, 4).join(", ") === "Accounts, Invoices, Payments, Orders", (await financeMenu(page)).join(", "));
const before = await balanceOf(page);
check("balance before confirmation (pending does not count)", before === "USD 1,000.00", before);
await page.goto(`${base}/finance/payments?search=${reference}`);
await page.locator("input[type=search]").fill(reference);
const payRow = page.locator(".table-card tbody tr", { hasText: reference });
await payRow.waitFor();
check("the payment shows its bank", (await payRow.textContent()).includes(bankName));
await payRow.getByRole("button", { name: "Confirm" }).click();
await page.locator(".table-card tbody tr", { hasText: reference }).getByText("Confirmed").waitFor();
const after = await balanceOf(page);
check("after confirmation the balance went up by 100", after === "USD 1,100.00", `${before} -> ${after}`);
await page.locator(".table-card tbody tr", { hasText: bankName }).click();
await page.getByTestId("account-balance").waitFor();
check("the account's transactions list the payment", (await page.locator("tbody").textContent()).includes("USD 100.00"));
await page.goto(`${base}/dashboard`);
const bankCard = page.locator(".kpi-grid a[data-kpi^='bank_']", { hasText: bankName });
await bankCard.waitFor();
const cardValue = (await bankCard.locator("strong").textContent()).trim();
check("the dashboard has a card for the bank with its balance", cardValue === "USD 1,100.00", cardValue);
await bankCard.click();
await page.waitForURL(/\/finance\/accounts\?id=/);
await page.locator(".list-totals").waitFor();
check("the card opens the account; list total = card", (await page.locator(".list-totals").textContent()).includes(cardValue),
      (await page.locator(".list-totals").textContent()).trim());
await page.goto(invoiceUrl);
await page.locator("li", { hasText: bankName }).waitFor();
check("the invoice now shows the payment Confirmed", (await page.locator("li", { hasText: bankName }).textContent()).includes("Confirmed"));
await ctx.close();

// 4. The employee still cannot see the balance
({ ctx, page } = await session("finance_clerk"));
const again = await api(page, "/bank-accounts/");
check("employee still gets 403 on balances", again.status === 403 && !again.body.includes("1100"), again.body.slice(0, 90));
await page.goto(`${base}/dashboard`);
await page.waitForSelector(".kpi-grid [data-kpi]");
check("employee dashboard still shows no bank balances", (await page.locator('[data-kpi^="bank_"]').count()) === 0 && !(await page.locator("main").textContent()).includes(bankName));
await ctx.close();

await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
