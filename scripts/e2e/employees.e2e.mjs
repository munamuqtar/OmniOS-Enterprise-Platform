// Employee form without Org. unit, and simple employee passwords, in Chromium.
// It creates an employee and changes passwords: use a seeded test stack, not production.
// Usage: node employees.e2e.mjs <base-url>   (DEMO_PASS: the seed_demo password, for hr and admin)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;   // run.sh passes ADMIN_PASS
const stamp = Date.now().toString(36).slice(-5);
const username = `e2e${stamp}`;
const GAP = 13000;                                   // the login endpoint allows 5 attempts a minute
let failures = 0, logins = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };

const browser = await chromium.launch();
async function session(user, password) {
  if (logins++) await new Promise((r) => setTimeout(r, GAP));
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => check(`no page error (${user})`, false, e.message));
  await page.goto(`${base}/login`);
  await page.fill("#username", user);
  await page.fill("#password", password);
  await page.click("button.auth-submit");
  const ok = await page.waitForSelector(".sidebar", { timeout: 8000 }).then(() => true).catch(() => false);
  return { ctx, page, ok };
}

// 1. HR: no Org. unit anywhere on employees; recruitment still there
let { ctx, page, ok } = await session("hr", pass);
check("hr signs in", ok);
await page.goto(`${base}/hr/employees`);
await page.waitForSelector(".table-card tbody tr");
const headers = await page.$$eval("th", (t) => t.map((x) => x.textContent));
check("Employees list has no Org. unit column", !headers.includes("Org. unit"), headers.join(" | "));
check("Employees list has a Department column", headers.includes("Department"));
check("no Org. unit filter", (await page.locator('select[aria-label="Org. unit"]').count()) === 0);
await page.click(".table-card tbody tr");
await page.waitForSelector(".info-grid, dl");
check("employee detail shows no Org. unit", !(await page.locator("main").textContent()).includes("Org. unit"));
await page.goto(`${base}/hr/recruitment`);
await page.waitForSelector('[role="tab"]');
const tabs = await page.$$eval('[role="tab"]', (t) => t.map((x) => x.textContent));
check("Recruitment still has its tabs", ["Pipeline", "Vacancies", "Candidates"].every((t) => tabs.includes(t)), tabs.join(", "));
check("Recruitment is still in the HR menu", (await page.locator('.sidebar a[href="/hr/recruitment"]').count()) === 1);

// 2. HR creates an employee: 12 refused, 123 accepted
await page.goto(`${base}/hr/employees`);
await page.click('button:has-text("New employee")');
const dlg = page.getByRole("dialog");
check("new employee form has no Org. unit field", (await dlg.getByLabel("Org. unit").count()) === 0);
const hint = await dlg.locator(".field", { has: page.getByLabel("Initial password", { exact: false }) }).textContent();
check('password hint says "Minimum 3 characters"', hint.includes("Minimum 3 characters"), hint.trim());
check("no 8/12-character rule in the form", !/(8|10|12) characters/.test(await dlg.textContent()));
await dlg.getByLabel("Full name").fill(`Test ${stamp} Person`);
await dlg.getByLabel("Email").fill(`${username}@example.test`);
await dlg.getByLabel("Department", { exact: false }).first().selectOption("project");
await dlg.getByLabel("Username").fill(username);
const branchSel = dlg.getByLabel("Branch");
if (await branchSel.count()) await branchSel.selectOption({ index: 1 }).catch(() => {});
await dlg.getByLabel("Initial password").fill("12");
await page.click('button:has-text("Create employee and login")');
check('"12" shows a field error', await dlg.getByText("Use at least 3 characters.").isVisible().catch(() => false));
await dlg.getByLabel("Initial password").fill("123");
await page.click('button:has-text("Create employee and login")');
const creds = await page.getByLabel("Login details").textContent({ timeout: 10000 }).catch(() => "");
check('"123" creates the employee and login', creds.includes(`Username: ${username}`) && creds.includes("Password: 123"), creds);
await page.click('button:has-text("I have noted the password")');
await ctx.close();

// 3. The new employee signs in with 123
({ ctx, page, ok } = await session(username, "123"));
check("the employee signs in with 123", ok);
await ctx.close();

// 4. HR resets it to 456 (12 refused), the employee signs in with 456
({ ctx, page, ok } = await session("hr", pass));
await page.goto(`${base}/hr/employees?search=${username}`);
await page.locator("input[type=search]").fill(username);
await page.waitForSelector(`.table-card tbody tr:has-text("${username}@example.test")`);
await page.click(`.table-card tbody tr:has-text("${username}@example.test")`);
await page.click('button:has-text("Reset password")');
const rdlg = page.getByRole("dialog");
await rdlg.getByLabel("New password").fill("12");
await rdlg.getByRole("button", { name: "Reset password" }).click();
check('reset to "12" shows a field error', await rdlg.getByText("Use at least 3 characters.").isVisible().catch(() => false));
await rdlg.getByLabel("New password").fill("456");
await rdlg.getByRole("button", { name: "Reset password" }).click();
check('HR resets the password to "456"', await rdlg.getByText(/Password changed/).waitFor({ timeout: 8000 }).then(() => true).catch(() => false));
await ctx.close();
({ ctx, page, ok } = await session(username, "456"));
check("the employee signs in with 456", ok);
await ctx.close();

// 5. Super Admin: a Finance user with 123 is still refused
({ ctx, page, ok } = await session("admin", pass));
await page.goto(`${base}/settings/users`);
await page.click('button:has-text("New user")');
const u = page.getByRole("dialog");
await u.getByLabel("Username").fill(`fin${stamp}`);
await u.getByLabel("Email").fill(`fin${stamp}@example.test`);
await u.getByLabel("Password", { exact: false }).first().fill("123");
await u.getByLabel("Role").selectOption("finance");
const boxes = u.locator('input[type="checkbox"]');
if (await boxes.count()) await boxes.first().check();
const strongHint = await u.textContent();
check("Users form: Finance role keeps the strong hint", !strongHint.includes("Minimum 3") && strongHint.includes("not a common password"));
await page.click('button:has-text("Save user")');
const refused = await u.getByText(/too short|too common|entirely numeric/i).first().waitFor({ timeout: 8000 }).then(() => true).catch(() => false);
check("Finance user with 123 is refused by the server", refused);
await ctx.close();

await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
