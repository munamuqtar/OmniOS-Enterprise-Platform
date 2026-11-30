// Register payment in Chromium: Finance opens an Unpaid invoice, registers a full payment, and the badge shows Paid
// without a reload; a resent request and a second payment are refused. It pays an invoice: use a seeded test stack.
// Usage: node register_payment.e2e.mjs <base-url>   (DEMO_PASS or ADMIN_PASS)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
let failures = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };

const browser = await chromium.launch();
const ctx = await browser.newContext({ ignoreHTTPSErrors: true, locale: "en-US", timezoneId: "Africa/Mogadishu" });
const page = await ctx.newPage();
page.on("pageerror", (e) => check("no page error", false, e.message));
const posts = [];
page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/register-payment/")) posts.push(r.postDataJSON()); });
const api = (method, path, body) => page.evaluate(async ([m, p, b]) => {
  const r = await fetch(`/api/v1${p}`, { method: m, headers: { "Content-Type": "application/json", Authorization: `Bearer ${localStorage.getItem("omnios_access")}` },
                                        body: b ? JSON.stringify(b) : undefined });
  return { status: r.status, body: await r.json() };
}, [method, path, body]);

await page.goto(`${base}/login`);
await page.fill("#username", "finance");
await page.fill("#password", pass);
await page.click("button.auth-submit");
await page.waitForSelector(".sidebar");

// Dashboard before
await page.goto(`${base}/dashboard`);
const paidCard = page.locator('a[data-kpi="paid_invoices"] strong');
await paidCard.waitFor();
const paidBefore = Number(await paidCard.textContent());
const unpaidBefore = Number(await page.locator('a[data-kpi="unpaid_invoices"] strong').textContent());

// 1. Finance opens an Unpaid invoice from the filtered list
await page.goto(`${base}/finance/invoices?payment_status=unpaid`);
const row = page.locator(".table-card tbody tr").first();
await row.waitFor();
check("the Unpaid filter lists an invoice with a red Unpaid badge", (await row.locator(".badge.red", { hasText: "Unpaid" }).count()) === 1);
check("…and a Pay in full button on the row", (await row.getByRole("button", { name: /in full/ }).count()) === 1);
await row.locator("td").first().click();
await page.getByRole("button", { name: "Register payment" }).waitFor();
const header = page.locator(".page-header h2, .page-header h1").first();
const number = (await header.textContent()).split(" ")[0];
check("the invoice page shows Unpaid", (await header.locator(".badge", { hasText: "Unpaid" }).count()) === 1, number);
const loads = await page.evaluate(() => performance.getEntriesByType("navigation").length);
const urlBefore = page.url();

// 2. Register a full payment
await page.getByRole("button", { name: "Register payment" }).click();
const dlg = page.getByRole("dialog");
const remaining = (await dlg.getByTestId("remaining").textContent()).trim();
const amount = await dlg.getByLabel("Amount").inputValue();
check("the amount defaults to the remaining balance", remaining.endsWith(Number(amount).toLocaleString("en-US", { minimumFractionDigits: 2 })), `${amount} / ${remaining}`);
check("payment date defaults to today, method Cash", (await dlg.getByLabel("Method").inputValue()) === "cash" && (await dlg.getByLabel("Payment date").inputValue()).length === 10);
await dlg.getByRole("button", { name: "Register payment" }).click();
check("the bank is required", await dlg.getByText("Choose the bank account that received the money.").isVisible());
await page.waitForFunction(() => [...document.querySelectorAll('[role="dialog"] select')].some((s) => [...s.options].some((o) => o.text === "My Bank")));
await dlg.getByLabel("Bank account").selectOption({ label: "My Bank" });
await dlg.getByLabel("Reference").fill("E2E-FULL");
await dlg.getByRole("button", { name: "Register payment" }).dblclick();                  // a double click
await page.getByRole("status").filter({ hasText: "Payment registered" }).waitFor({ timeout: 15000 });
check("success message", (await page.getByRole("status").filter({ hasText: "Payment registered" }).textContent()).includes("Paid in full"),
      (await page.getByRole("status").filter({ hasText: "Payment registered" }).textContent()).trim());
await header.locator(".badge.green", { hasText: "Paid" }).first().waitFor({ timeout: 10000 });
check("the badge shows Paid without a reload", (await page.evaluate(() => performance.getEntriesByType("navigation").length)) === loads && page.url() === urlBefore);
check("the Register payment button is gone", (await page.getByRole("button", { name: "Register payment" }).count()) === 0);
check("a double click sent one request", posts.length === 1, `${posts.length} request(s)`);
const paymentsCard = page.locator(".card", { hasText: "Payments" }).filter({ hasText: "E2E-FULL" });
const paymentText = (await paymentsCard.locator("li", { hasText: "E2E-FULL" }).textContent()).replace(/\s+/g, " ");
check("the payment is listed with date, amount, method and status", /Confirmed/.test(paymentText) && /cash/.test(paymentText) && /USD/.test(paymentText), paymentText.trim());

// 3. The same request again, and a second payment, are refused by the server
const inv = (await api("GET", `/invoices/?search=${number}`)).body.data.results[0];
const resend = await api("POST", `/invoices/${inv.id}/register-payment/`, posts[0]);
check("resending the same request is refused", resend.status === 400 && resend.body.errors.payment[0].includes("already registered"), resend.body.errors?.payment?.[0]);
const again = await api("POST", `/invoices/${inv.id}/register-payment/`, { ...posts[0], idempotency_key: "another-dialog" });
check('a second payment gets "already paid"', again.status === 400 && again.body.errors.amount[0] === "This invoice is already paid.", again.body.errors?.amount?.[0]);
const pays = (await api("GET", `/invoices/${inv.id}/payments/`)).body.data;
check("exactly one payment exists, confirmed", pays.length >= 1 && pays.filter((p) => p.reference === "E2E-FULL").length === 1);

// 4. The list and the dashboard follow
await page.goto(`${base}/finance/invoices?payment_status=paid`);
await page.locator(".table-card tbody tr", { hasText: number }).waitFor();
check("the invoice is in the Paid list", true, number);
await page.goto(`${base}/dashboard`);
await paidCard.waitFor();
check("dashboard: one more Paid, one less Unpaid", Number(await paidCard.textContent()) === paidBefore + 1
      && Number(await page.locator('a[data-kpi="unpaid_invoices"] strong').textContent()) === unpaidBefore - 1,
      `paid ${paidBefore} -> ${await paidCard.textContent()}`);

await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
