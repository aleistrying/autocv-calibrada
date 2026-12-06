/**
 * Profile and Applications (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB.
 * The demo DB keeps state between runs, so each test puts back what it changes.
 */
import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

test("profile: wrong file type, add / edit / remove a fact, strictness toggles, skill gaps", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "Your facts" })).toBeVisible();

  // A file that is not PDF or DOCX is refused before upload, in plain words.
  await page.getByLabel("CV file").setInputFiles({ name: "cv.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByText("Please choose a PDF or DOCX file.")).toBeVisible();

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

  // Remove it again.
  await page.getByRole("button", { name: `Remove ${value}` }).click();
  await expect(page.getByText(value, { exact: true })).toHaveCount(0);

  // Hard / nice toggles for the user's own wishes.
  const location = page.getByRole("radiogroup", { name: "Location (your cities)" });
  await expect(location.getByLabel("Must match")).toBeVisible();
  await expect(location.getByLabel("Nice to have")).toBeVisible();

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
  await card.getByLabel(/Your deadline for/).fill(ymd);
  await card.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByTestId("toast").filter({ hasText: "Changes saved" })).toBeVisible();
  await expect(card.getByText("Closes in 5 days", { exact: false })).toBeVisible();
  const deadlines = page.locator("section", { has: page.getByRole("heading", { name: "Coming deadlines" }) });
  await expect(deadlines.getByText("Closes in 5 days", { exact: false }).first()).toBeVisible();
  await noSideScroll(page);
});
