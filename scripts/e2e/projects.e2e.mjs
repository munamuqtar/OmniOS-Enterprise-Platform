// Projects in Chromium: a quotation is confirmed, the PM plans the handed-over project, adds a stage, creates a task
// for a Project employee with a deadline and subtasks, and the employee sees it in My tasks.
// It changes data: use a seeded test stack. Usage: node projects.e2e.mjs <base-url>   (DEMO_PASS or ADMIN_PASS)
import { chromium } from "playwright";

const base = process.argv[2];
const pass = process.env.DEMO_PASS || process.env.ADMIN_PASS;
const QUOTE = process.env.QUOTE || "QT-2026-00002";          // the seeded quotation waiting for the Sales Manager
const stamp = Date.now().toString(36).slice(-4);
const taskTitle = `Build the API ${stamp}`;
const GAP = 13000;                                          // the login endpoint allows 5 attempts a minute
let failures = 0, logins = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };
const pad = (n) => String(n).padStart(2, "0");
const day = (offset) => { const d = new Date(Date.now() + offset * 86400000); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const browser = await chromium.launch();

async function session(user) {
  if (logins++) await new Promise((r) => setTimeout(r, GAP));
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, timezoneId: "Africa/Mogadishu", locale: "en-US" });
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

// 1. The Sales Manager confirms the quotation: it is handed over as a project "To plan"
let { ctx, page } = await session("sales_manager");
await page.goto(`${base}/sales/quotations?status=pending_approval`);
await page.locator(".table-card tbody tr", { hasText: QUOTE }).click();
await page.click('button:has-text("Approve and confirm")');
await page.getByText(/Confirmed: sales order/).waitFor({ timeout: 15000 });
check("quotation confirmed and handed over", true, QUOTE);
await ctx.close();

// 2. The PM finds it in the hand-overs with "Needs planning", takes it over and plans it
({ ctx, page } = await session("pm"));
await page.goto(`${base}/projects/handovers`);
const handover = page.locator(".table-card tbody tr", { hasText: "Needs planning" }).filter({ hasText: QUOTE });
await handover.waitFor();
check('hand-over listed with a "Needs planning" badge', (await handover.count()) === 1, (await handover.textContent()).replace(/\s+/g, " ").slice(0, 110));
await handover.getByRole("button", { name: "Take over" }).click();
await page.locator(".table-card tbody tr", { hasText: QUOTE }).getByText("pm").first().waitFor().catch(() => {});
await page.locator(".table-card tbody tr", { hasText: QUOTE }).click();
await page.getByText("Set the planned start and end dates to begin.").waitFor();
check("project page shows the planning banner", true);
check("no New task before planning", (await page.getByRole("button", { name: /New task/ }).count()) === 0);
await page.getByRole("button", { name: "Plan project" }).first().click();
const plan = page.getByRole("dialog");
await plan.getByLabel("Planned end").fill(day(-1));
await plan.getByLabel("Planned start").fill(day(0));
await plan.getByRole("button", { name: "Save plan" }).click();
check("end before start is refused in the form", await plan.getByText("The planned end cannot be before the planned start.").isVisible());
await plan.getByLabel("Planned end").fill(day(45));
await plan.getByLabel("Notes").fill("E2E planning");
await plan.getByRole("button", { name: "Save plan" }).click();
await page.getByRole("region", { name: "Project board" }).waitFor({ timeout: 15000 });
const columns = await page.$$eval(".kanban-col", (c) => c.map((x) => x.getAttribute("aria-label")));
check("planning created the board", columns.join(",") === "To do,In progress,Review,Done", columns.join(", "));
check("the planned dates are shown", (await page.locator(".card", { hasText: "Planned start" }).first().textContent()).includes("E2E planning"));

// 3. The PM adds a stage
await page.getByRole("button", { name: "Stages" }).click();
const stagesDlg = page.getByRole("dialog");
await stagesDlg.getByLabel("New stage name").fill("Testing");
await stagesDlg.getByRole("button", { name: "Add stage" }).click();
await stagesDlg.getByLabel("Name of stage 5").waitFor();
await stagesDlg.getByRole("button", { name: "Done", exact: true }).click();
await page.locator('.kanban-col[aria-label="Testing"]').waitFor();
check("the PM added a stage", (await page.$$eval(".kanban-col", (c) => c.map((x) => x.getAttribute("aria-label")))).includes("Testing"));

// 4. The PM creates a task in "To do" for a Project employee, with a deadline (date and time)
await page.getByRole("button", { name: "New task in To do" }).click();
const tf = page.getByRole("dialog");
await tf.getByLabel("Title").fill(taskTitle);
await page.waitForFunction(() => [...document.querySelectorAll('[role="dialog"] select')].some((s) => [...s.options].some((o) => o.text.startsWith("Eman Employee"))));
const assignee = tf.locator("select").filter({ has: page.locator("option", { hasText: "Eman Employee" }) });
const assigneeOptions = await assignee.locator("option").allTextContents();
check("assignee list holds Project employees of the branch only", assigneeOptions.some((o) => o.startsWith("Eman Employee")) && !assigneeOptions.some((o) => /Samir|Sales/.test(o)), assigneeOptions.join(" | "));
await assignee.selectOption({ label: assigneeOptions.find((o) => o.startsWith("Eman Employee")) });
await tf.locator('input[type="datetime-local"]').fill(`${day(50)}T14:30`);
await tf.getByLabel("Estimated hours").fill("16");
await tf.getByRole("button", { name: "Save task" }).click();
check("a deadline after the planned end asks for confirmation", await tf.getByLabel("Keep this deadline after the project's planned end").isVisible());
await tf.locator('input[type="datetime-local"]').fill(`${day(20)}T14:30`);
await tf.getByRole("button", { name: "Save task" }).click();
const card = page.locator(".kanban-col[aria-label='To do'] article", { hasText: taskTitle });
await card.waitFor();
check("the task card is in To do with the assignee's initials", (await card.locator(".avatar").textContent()) === "EE");
check("…and its deadline with the time", /2:30 PM/.test(await card.getByTestId("deadline").textContent()), await card.getByTestId("deadline").textContent());

// 5. Subtasks from the task detail
await card.locator(".kanban-card-title").click();
const detail = page.getByRole("dialog");
await detail.getByRole("region", { name: "Subtasks" }).waitFor();
for (const [title, offset] of [["Endpoints", 10], ["API docs", 15]]) {
  await detail.getByRole("button", { name: "+ Add subtask" }).click();
  const sf = detail.getByRole("form", { name: "New subtask" });
  await page.waitForFunction(() => [...document.querySelectorAll('[aria-label="New subtask"] select')].some((s) => s.value));
  check(`subtask "${title}": assignee defaults to the task's`, (await sf.locator("select").evaluate((s) => s.options[s.selectedIndex].text)).startsWith("Eman Employee"));
  await sf.getByLabel("Subtask").fill(title);
  await sf.getByLabel("Deadline").fill(`${day(offset)}T10:00`);
  await sf.getByLabel("Estimated hours").fill("4");
  await sf.getByRole("button", { name: "Add subtask" }).click();
  await detail.locator(".subtask-list li", { hasText: title }).waitFor();
}
check("the task shows its subtasks progress", (await detail.getByTestId("subtask-progress").textContent()) === "0/2");
await detail.getByText("Close", { exact: true }).click();
await page.waitForFunction((t) => [...document.querySelectorAll(".kanban-card")].some((c) => c.textContent.includes(t) && c.textContent.includes("0/2")), taskTitle);
check("the board card shows 0/2", true);
const projectUrl = page.url();
await ctx.close();

// 6. The employee sees it in My tasks, with deadlines, stage and subtasks, and ticks a subtask
({ ctx, page } = await session("employee"));
await page.goto(`${base}/my/tasks`);
const row = page.locator(".table-card tbody tr", { hasText: taskTitle }).filter({ hasNotText: "↳" });
await row.waitFor();
const rowText = (await row.textContent()).replace(/\s+/g, " ");
check("My tasks lists the task with its stage and deadline", rowText.includes("To do") && /2:30 PM/.test(rowText), rowText.slice(0, 140));
const subRows = await page.locator(".table-card tbody tr", { hasText: `↳ ${taskTitle}` }).allTextContents();
check("My tasks lists the subtasks under it", subRows.length === 2 && subRows.some((r) => r.includes("Endpoints")), subRows.map((r) => r.replace(/\s+/g, " ").slice(0, 60)).join(" | "));
await row.locator("td").first().click();                     // the title cell (the row also has status buttons)
const mine = page.getByRole("dialog");
await mine.getByLabel("Done: Endpoints").click();                  // ticked once the server confirms
await page.waitForFunction(() => document.querySelector('[data-testid="subtask-progress"]')?.textContent === "1/2");
check("the employee ticks their own subtask", true, "1/2");
check("…but cannot add subtasks", (await mine.getByRole("button", { name: "+ Add subtask" }).count()) === 0);
await mine.getByText("Close", { exact: true }).click();
await page.goto(projectUrl);
const myCard = page.locator(".kanban-col[aria-label='To do'] article", { hasText: taskTitle });
await myCard.waitFor();
await myCard.getByLabel(`Move ${taskTitle} to stage`).selectOption({ label: "In progress" });
await page.locator(".kanban-col[aria-label='In progress'] article", { hasText: taskTitle }).waitFor();
check("the employee moves their own card to In progress", true);
await page.locator(".kanban-col[aria-label='In progress'] article", { hasText: taskTitle }).getByLabel(`Move ${taskTitle} to stage`).selectOption({ label: "Done" });
await page.getByText("Only a project manager can complete or reopen a task.").waitFor();
check("…but cannot complete it", true);
await ctx.close();

await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
