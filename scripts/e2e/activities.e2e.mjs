// Activity popover on the kanban cards, in Chromium. It schedules an activity: use a seeded test stack.
// Usage: node activities.e2e.mjs <base-url>   (DEMO_PASS or ADMIN_PASS: the seed_demo password)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
const summary = `Call about fleet size ${Date.now().toString(36).slice(-4)}`;
let failures = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };
const pad = (n) => String(n).padStart(2, "0");

const browser = await chromium.launch();
const ctx = await browser.newContext({ ignoreHTTPSErrors: true, timezoneId: "Africa/Mogadishu", locale: "en-US" });
const page = await ctx.newPage();
page.on("pageerror", (e) => check("no page error", false, e.message));
const stageMoves = [];
page.on("request", (r) => { if (/\/opportunities\/[^/]+\/stage\//.test(r.url())) stageMoves.push(r.url()); });

await page.goto(`${base}/login`);
await page.fill("#username", "sales");
await page.fill("#password", pass);
await page.click("button.auth-submit");
await page.waitForSelector(".sidebar");

// 1. The Activities menu item and page are gone
await page.click('.sidebar button.nav-group-btn:has-text("CRM")');
const crm = await page.$$eval("#nav-crm a", (a) => a.map((x) => x.textContent));
check("CRM menu has no Activities item", !crm.includes("Activities"), crm.join(", "));
await page.goto(`${base}/crm/activities`);
await page.waitForSelector("main");
check("/crm/activities is no longer a page", (await page.locator(".page-header h2", { hasText: "Activities" }).count()) === 0,
      (await page.locator("main").textContent()).trim().slice(0, 60));

// 2. The board: a clock icon on a card with nothing planned, a red icon on an overdue one
await page.goto(`${base}/crm/opportunities`);
await page.waitForSelector(".kanban-card");
const clock = page.locator(".kanban-card .activity-trigger:not(.has-next)").first();
check("a card without a planned activity shows the clock icon", (await clock.locator("svg.lucide-clock").count()) === 1);
const cardName = (await clock.getAttribute("aria-label")).replace("Schedule an activity for ", "");
console.log(`      card: ${cardName}`);
const overdue = page.locator(".kanban-card .activity-trigger.overdue");
check("an overdue next activity is red", (await overdue.count()) > 0 && /rgb\(210, 59, 59\)/.test(await overdue.first().evaluate((e) => getComputedStyle(e).color)),
      await overdue.first().getAttribute("title"));

// 3. Pressing the icon and moving the mouse does not drag the card, open it, or move it
const box = await clock.boundingBox();
const target = await page.locator('section.kanban-col[aria-label="Qualified"]').boundingBox();
await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
await page.mouse.down();
await page.mouse.move(target.x + 40, target.y + 80, { steps: 12 });
await page.mouse.up();
await page.waitForTimeout(500);
check("dragging from the icon moves nothing", stageMoves.length === 0, `${stageMoves.length} stage request(s)`);
check("…and opens neither the card nor the popover", (await page.getByRole("dialog").count()) === 0);

// 4. Click opens the popover (not the card); Escape closes it and focus returns to the icon
const trigger = page.getByRole("button", { name: `Schedule an activity for ${cardName}` });
await trigger.click();
const pop = page.getByRole("dialog", { name: `Activities: ${cardName}` });
check("clicking the icon opens the activity popover", await pop.isVisible());
check("…and not the opportunity detail", (await page.getByRole("dialog", { name: /^Opportunity:/ }).count()) === 0);
check("focus moved into the popover", await pop.evaluate((p) => p.contains(document.activeElement)));
await page.keyboard.press("Escape");
check("Escape closes it", (await pop.count()) === 0);
check("focus returns to the icon", await trigger.evaluate((b) => b === document.activeElement));
await trigger.click();
await page.mouse.click(5, 5);
check("a click outside closes it", (await pop.count()) === 0);

// 5. Schedule a Call for tomorrow 15:30 from the popover
const loads = await page.evaluate(() => performance.getEntriesByType("navigation").length);
let urlBefore = page.url();
await trigger.click();
await pop.getByRole("button", { name: /Schedule an activity/ }).click();
const form = pop.getByRole("form", { name: "Schedule an activity" });
check("the form offers Call, Email, Meeting, To-do", (await form.getByLabel("Activity type").locator("option").allTextContents()).join("|") === "— select —|Call|Email|Meeting|To-do");
const assignee = form.getByLabel("Assigned to");
await page.waitForFunction(() => [...document.querySelectorAll(".activity-popover select")].some((s) => /Assigned to/.test(s.closest(".field")?.textContent ?? "") && s.options.length > 1));
const assigned = await assignee.evaluate((s) => s.options[s.selectedIndex]?.textContent);
check("Assigned to defaults to me", assigned && assigned !== "— select —", assigned);
await form.getByLabel("Summary").fill(summary);
const t = new Date(Date.now() + 24 * 3600 * 1000);
const local = `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}T15:30`;
await form.getByLabel("Due date and time").fill(local);
const saveBox = await form.getByRole("button", { name: "Save" }).boundingBox();
const viewport = page.viewportSize();
check("the whole form fits in the window (Save is visible)", saveBox && saveBox.y >= 0 && saveBox.y + saveBox.height <= viewport.height,
      `Save at y=${Math.round(saveBox?.y)} of ${viewport.height}`);
await form.getByRole("button", { name: "Save" }).click();
await pop.getByText(summary).waitFor({ timeout: 10000 });
check("the new Call is listed in the popover", true, summary);
const listed = await pop.locator("li", { hasText: summary }).textContent();
check("…with its date and time", /3:30 PM/.test(listed), listed.trim());

// 6. The card icon changes to a phone with the date and time as its tooltip, without a reload
const icon = page.getByRole("button", { name: new RegExp(`^Next activity\\. Call: ${summary}, due .*3:30 PM\\. Open activities$`) });
await icon.waitFor({ timeout: 10000 });
check("the card icon is now a phone", (await icon.locator("svg.lucide-phone").count()) === 1);
check("its tooltip shows the date and time", /^Call: .*, due .*3:30 PM$/.test(await icon.getAttribute("title")), await icon.getAttribute("title"));
check("no page reload or navigation happened", (await page.evaluate(() => performance.getEntriesByType("navigation").length)) === loads && page.url() === urlBefore);
await page.keyboard.press("Escape");
await icon.click();
check("clicking the new icon opens the same popover", await page.getByRole("dialog", { name: `Activities: ${cardName}` }).isVisible());
await page.keyboard.press("Escape");

// 7. The opportunity detail form has no activities panel any more
await page.locator(".kanban-card", { hasText: cardName }).locator(".kanban-card-title").click();
const detail = page.getByRole("dialog", { name: new RegExp(`Opportunity: ${cardName}`) });
await detail.waitFor();
check("the opportunity detail has no activities panel", (await detail.getByRole("region", { name: "Activities" }).count()) === 0
      && (await detail.getByText("Schedule activity").count()) === 0);
await page.keyboard.press("Escape");

// 8. The list view has the same icon, and the dashboard card opens the filtered list with the same count
await page.goto(`${base}/crm/opportunities?view=list`);
await page.waitForSelector(".table-card tbody tr");
check("list rows have the activity icon", (await page.locator(".table-card tbody tr .activity-trigger").count()) > 0);
await page.goto(`${base}/dashboard`);
const dueCard = page.locator('a[data-kpi="my_activities_due_today"]');
await dueCard.waitFor();
const shown = (await dueCard.locator("strong").textContent()).trim();
await dueCard.click();
await page.waitForURL(/activity_due=today/);
await page.waitForFunction(() => document.querySelector(".list-summary strong")?.textContent !== "…");
const count = (await page.locator(".list-summary strong").textContent()).trim();
check('dashboard "activities due today" opens the filtered opportunities, same count', count === shown,
      `${shown} on the card, ${count} in ${new URL(page.url()).pathname}${new URL(page.url()).search}`);

await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
