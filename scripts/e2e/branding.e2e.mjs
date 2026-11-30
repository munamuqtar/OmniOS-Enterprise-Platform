// End-to-end check of the Organization branding flow in Chromium.
// Usage: node branding.e2e.mjs <base-url>   (ADMIN_USER / ADMIN_PASS from the environment)
import { chromium } from "playwright";
import { writeFileSync } from "node:fs";
import zlib from "node:zlib";

const base = process.argv[2];
const user = process.env.ADMIN_USER || "admin";
const pass = process.env.ADMIN_PASS;
const stamp = Date.now().toString(36);
const newName = `E2E Brand ${stamp}`;

// A 64x64 solid-colour PNG, distinct from the OmniTeckno fallback.
function png(path) {
  const w = 64, h = 64;
  const crcTable = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (buf) => { let c = 0xffffffff; for (const b of buf) c = crcTable[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => { const len = Buffer.alloc(4); len.writeUInt32BE(data.length); const td = Buffer.concat([Buffer.from(type), data]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([len, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.alloc((w * 3 + 1) * h); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) raw.set([200, 40, 120], y * (w * 3 + 1) + 1 + x * 3);
  writeFileSync(path, Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]));
}

let failures = 0;
const check = (label, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  (${detail})` : ""}`); if (!ok) failures++; };
const imgState = (loc) => loc.evaluate((i) => ({ src: i.getAttribute("src"), loaded: i.complete && i.naturalWidth > 0 }));

const browser = await chromium.launch();
const page = await browser.newPage({ ignoreHTTPSErrors: true });
const brandingCalls = [];
page.on("response", (r) => { if (r.url().includes("/api/v1/branding/")) brandingCalls.push(r.status()); });
page.on("pageerror", (e) => console.log("pageerror:", e.message));

await page.goto(`${base}/login`);
await page.fill("#username", user);
await page.fill("#password", pass);
await page.click("button.auth-submit");
await page.waitForSelector(".sidebar .brand-name");
const before = await page.locator(".sidebar .brand-name").textContent();
console.log(`before: sidebar="${before}" title="${await page.title()}" logo=${JSON.stringify(await imgState(page.locator(".sidebar img.sidebar-logo")))}`);

// In-app navigation (no reload): click the sidebar link.
await page.click(".sidebar button.nav-group-btn:has-text('Settings')");
await page.click(".sidebar a.nav-link:has-text('Organization')");
await page.waitForSelector("form.card input[type=file]");
const navigations = [];
page.on("framenavigated", (f) => { if (f === page.mainFrame()) navigations.push(f.url()); });
const loadsBefore = await page.evaluate(() => performance.getEntriesByType("navigation").length);

png("/tmp/e2e-logo.png");
const nameInput = page.getByLabel(/Company name/);
await nameInput.fill(newName);
await page.setInputFiles("form.card input[type=file]", "/tmp/e2e-logo.png");
await page.click("button:has-text('Save changes')");
await page.waitForSelector(".banner.success");

// Sidebar, title and logo must change in place.
await page.waitForFunction((n) => document.querySelector(".sidebar .brand-name")?.textContent === n, newName, { timeout: 5000 }).catch(() => {});
const sidebarText = await page.locator(".sidebar .brand-name").textContent();
check("sidebar name changed without reload", sidebarText === newName, `"${sidebarText}"`);
check("document.title changed", (await page.title()) === `Organization · ${newName}`, `"${await page.title()}"`);
await page.waitForFunction(() => document.querySelector(".sidebar img.sidebar-logo")?.getAttribute("src")?.startsWith("/media/logos/"), null, { timeout: 5000 }).catch(() => {});
await page.waitForTimeout(500);
const side = await imgState(page.locator(".sidebar img.sidebar-logo"));
check("sidebar logo src is the uploaded file and it loaded", side.src.startsWith("/media/logos/") && side.loaded, JSON.stringify(side));
const prev = await imgState(page.locator("img.logo-preview"));
check("Organization page preview shows the uploaded file", prev.src.startsWith("/media/logos/") && prev.src === side.src && prev.loaded, JSON.stringify(prev));
check("no full page load happened", navigations.length === 0 && (await page.evaluate(() => performance.getEntriesByType("navigation").length)) === loadsBefore, `navigations=${navigations.length}`);
const head = await page.request.get(`${base}${side.src}`);
check("logo URL answers 200 image/* through Nginx", head.status() === 200 && head.headers()["content-type"].startsWith("image/"), `${head.status()} ${head.headers()["content-type"]}`);

// Sign out: the login page shows the new branding.
await page.click("button.sign-out");
await page.waitForSelector(".auth-brand-name");
const loginName = await page.locator(".auth-brand-name").textContent();
check("login page shows the new name after logout", loginName === newName, `"${loginName}"`);
await page.waitForTimeout(500);
const loginLogo = await imgState(page.locator("img.auth-logo"));
check("login page shows the new logo after logout", loginLogo.src === side.src && loginLogo.loaded, JSON.stringify(loginLogo));
check("login page title", (await page.title()) === newName, `"${await page.title()}"`);

console.log(`branding responses: ${brandingCalls.join(",")}`);
await browser.close();
console.log(failures ? `\n${failures} check(s) FAILED` : "\nall checks passed");
process.exit(failures ? 1 : 0);
