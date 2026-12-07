/**
 * Profile and Applications (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB.
 * The demo DB keeps state between runs, so each test puts back what it changes.
 */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

/** The app's bearer token, for checking the server's state directly. */
async function authHeader(page: Page) {
  return { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("calibrada.token"))}` };
}

async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

test("profile: wrong file type, add / edit / date / remove a fact, preferences summary, skill gaps", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "Your facts" })).toBeAttached(); // for screen readers only
  // One title per level, the count once: the page subtitle has it, the section label does not.
  await expect(page.getByText(/\d+ confirmed facts/)).toBeVisible();
  await expect(page.locator("#confirmed-heading")).toHaveText(/^Confirmed\s*· most important first$/);

  // The CV picker is a real button (keyboard reachable) with the file name next to it, not the browser's
  // native input with its "No file chosen" text.
  await expect(page.getByTestId("cv-filename")).toHaveText("or drop it here");
  await expect(page.getByLabel("CV file")).toBeHidden();
  const choose = page.getByTestId("cv-choose");
  await choose.focus();
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  // A file that is not PDF or DOCX is refused before upload, in plain words, and its name stays shown.
  await (await chooser).setFiles({ name: "cv.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByText("Please choose a PDF or DOCX file.")).toBeVisible();
  await expect(page.getByTestId("cv-filename")).toHaveText("cv.txt");
  await expect(choose).toHaveText(/Choose another/);

  // Facts are grouped by kind, kinds a job can require as a must first (backend/app/services/fact_order.py).
  const groups = await page.getByTestId("fact-group").evaluateAll((els) => els.map((e) => e.getAttribute("data-kind")));
  expect(groups).toEqual(["experience", "education", "licence", "authorization", "language", "skill", "domain"]);
  // The CV quote opens on demand.
  const sql = page.getByTestId("fact-row").filter({ has: page.getByText("sql", { exact: true }) });
  await sql.getByRole("button", { name: "Show quote for sql" }).click();
  await expect(sql.getByText("Wrote SQL queries against a 40-table data warehouse", { exact: false })).toBeVisible();

  // The kind picker is a custom list (not an OS <select>): keyboard and pointer both work.
  await page.getByTestId("kind-picker").click();
  await expect(page.getByRole("listbox", { name: "Kind" })).toBeFocused();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("kind-picker")).toHaveAccessibleName("Kind: Domain");
  await page.getByTestId("kind-picker").click();
  await page.getByRole("option", { name: "Experience" }).click();
  await expect(page.getByTestId("kind-picker")).toHaveAccessibleName("Kind: Experience");

  // Add a fact; it lands in Confirmed with a toast.
  const value = `Playwright skill ${Date.now()}`;
  await page.getByLabel("Add a fact").fill(value);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByTestId("toast").filter({ hasText: `Added “${value}”` })).toBeVisible();
  await expect(page.getByText(value, { exact: true })).toBeVisible();

  // Edit, then Cancel keeps the old value.
  await page.getByRole("button", { name: `Edit ${value}` }).click();
  await page.getByLabel(`New value for ${value}`).fill("changed");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText(value, { exact: true })).toBeVisible();

  // Dates: a bad one says how to fix it; good ones show as a range with its length.
  const row = page.getByTestId("fact-row").filter({ hasText: value });
  await row.getByRole("button", { name: `Add dates to ${value}` }).click();
  await row.getByRole("textbox", { name: "Start" }).fill("last spring");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByText("Start: use a year like 2021")).toBeVisible();
  await row.getByRole("textbox", { name: "Start" }).fill("Mar 2019");
  await row.getByRole("textbox", { name: "End" }).fill("2022");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row).toContainText("Mar 2019 – 2022 · 2 yrs 10 mos");

  // Remove it: it disappears at once, and the toast's Undo brings it back (nothing reached the server yet).
  await page.getByRole("button", { name: `Remove ${value}` }).click();
  await expect(page.getByText(value, { exact: true })).toHaveCount(0);
  const undo = page.getByTestId("toast").filter({ hasText: `Removed “${value}”` }).getByTestId("toast-action");
  await expect(undo).toHaveText("Undo");
  await undo.click();
  await expect(page.getByText(value, { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText(value, { exact: true })).toBeVisible();

  // Remove it for real: once the Undo toast is gone (6 s) the server removes it, and a reload agrees.
  await page.getByRole("button", { name: `Remove ${value}` }).click();
  await expect(page.getByText(value, { exact: true })).toHaveCount(0);
  await expect(page.getByTestId("toast").filter({ hasText: `Removed “${value}”` })).toHaveCount(0, { timeout: 10_000 });
  await expect
    .poll(async () => (await (await page.request.get("/v1/profile", { headers: await authHeader(page) })).json()).facts
      .some((f: { value: string }) => f.value === value), { timeout: 5_000 })
    .toBe(false);
  await page.reload();
  await expect(page.getByTestId("fact-row").first()).toBeVisible();
  await expect(page.getByText(value, { exact: true })).toHaveCount(0);

  // Preferences are a short summary; editing opens the onboarding wizard (onboarding.spec.ts).
  const prefs = page.getByTestId("prefs-summary");
  await expect(prefs).toContainText("Ottawa, ON (must match)");
  await expect(prefs).toContainText("$65k a year");
  await expect(page.getByTestId("prefs-edit")).toBeVisible();

  // Skill gaps load (a list with checkboxes, or a plain empty message).
  await expect(page.getByText(/Nothing picked yet|You picked|Save some jobs|No gaps/)).toBeVisible();
  await noSideScroll(page);
});

test("applications: deadlines and only the allowed status moves", async ({ page }) => {
  await signIn(page);

  // Make sure at least one job is tracked as saved (an earlier run may already have done it).
  await page.getByTestId("job-card").first().click();
  const drawer = page.getByRole("dialog");
  const save = drawer.getByRole("button", { name: "Save", exact: true });
  // Wait for the drawer to load first: isVisible() does not wait, so a slow load skipped the Save click.
  await expect(save.or(drawer.getByText(/Tracked as/))).toBeVisible();
  if (await save.isVisible()) await save.click();
  await expect(drawer.getByText(/Tracked as/)).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Applications" }).click();
  await expect(page.getByRole("heading", { name: "Coming deadlines" })).toBeVisible();

  const savedSection = page.locator("section", { has: page.getByRole("heading", { name: /^Saved \(/ }) });
  await expect(savedSection).toBeVisible();
  // Follow one row by its id: titles can repeat, and the row moves between sections.
  const testId = (await savedSection.locator("li").first().getAttribute("data-testid")) ?? "";
  const row = page.getByTestId(testId).getByRole("combobox");

  // From Saved you can only apply or withdraw.
  await expect(row.locator("option")).toHaveText(["Saved", "Mark applied", "Mark withdrawn"]);

  // Move it to Applied and back (applied → withdrawn → saved) so the demo DB stays as it was.
  await row.selectOption("applied");
  await expect(page.getByTestId("toast").filter({ hasText: "Moved to Applied" })).toBeVisible();
  await expect(row).toHaveValue("applied");
  await expect(row.locator("option")).toHaveText(["Applied", "Mark interview", "Mark rejected", "Mark withdrawn"]);
  await row.selectOption("withdrawn");
  await expect(row).toHaveValue("withdrawn");
  await row.selectOption("saved");
  await expect(row).toHaveValue("saved");

  // Set your own deadline 5 days from today; it shows on the row and in Coming deadlines.
  const due = new Date();
  due.setDate(due.getDate() + 5);
  const ymd = `${due.getFullYear()}-${String(due.getMonth() + 1).padStart(2, "0")}-${String(due.getDate()).padStart(2, "0")}`;
  const card = page.getByTestId(testId);
  // Collapsed by default: status and deadline show, notes and your own deadline open with "Details".
  await expect(card.getByLabel(/Your deadline for/)).toHaveCount(0);
  await expect(card.getByRole("combobox")).toBeVisible();
  const toggle = card.getByTestId("application-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  const deadlineInput = card.getByLabel(/Your deadline for/);
  // Another project may have set this same date on the shared demo DB; then there is nothing to save.
  if ((await deadlineInput.inputValue()) !== ymd) {
    await deadlineInput.fill(ymd);
    await card.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByTestId("toast").filter({ hasText: "Changes saved" })).toBeVisible();
  }
  await expect(card.getByText("Closes in 5 days", { exact: false })).toBeVisible();
  // Collapsing keeps the deadline in view and hides the form again.
  await toggle.click();
  await expect(card.getByLabel(/Your deadline for/)).toHaveCount(0);
  await expect(card.getByText("Closes in 5 days", { exact: false })).toBeVisible();
  const deadlines = page.locator("section", { has: page.getByRole("heading", { name: "Coming deadlines" }) });
  await expect(deadlines.getByText("Closes in 5 days", { exact: false }).first()).toBeVisible();
  await noSideScroll(page);
});

test("profile: 'See what the AI sees' shows the redacted CV and what was removed, and stores nothing", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  await expect(page.getByTestId("fact-row").first()).toBeVisible();
  const before = await page.getByTestId("fact-row").count();
  const link = page.getByTestId("redact-preview-open");
  await expect(link).toBeVisible(); // the server has POST /v1/cv/redact-preview
  const chooser = page.waitForEvent("filechooser");
  await link.click();
  await (await chooser).setFiles(path.join(__dirname, "fixtures", "cv_ben_synthetic.docx"));
  const sheet = page.getByTestId("redact-preview");
  await expect(sheet.getByTestId("redact-text")).toContainText("[EMAIL]");
  await expect(sheet.getByTestId("redact-count").filter({ hasText: "1 email" })).toBeVisible();
  for (const chip of await sheet.getByTestId("redact-count").allTextContents()) expect(chip).not.toMatch(/^0 /); // zeros get no chip
  await page.keyboard.press("Escape");
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId("fact-row")).toHaveCount(before); // nothing was added
});

test("profile: the preview link stays hidden on a server without the endpoint", async ({ page }) => {
  await page.route("**/v1/cv/redact-preview", (route) => route.fulfill({ status: 404, json: { code: "not_found", message: "Not Found" } }));
  await signIn(page);
  await page.goto("/profile");
  await expect(page.getByTestId("cv-choose")).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByTestId("redact-preview-open")).toHaveCount(0);
});
