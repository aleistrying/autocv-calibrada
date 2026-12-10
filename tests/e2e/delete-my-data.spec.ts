/**
 * Profile > Danger zone: "Delete my data" (checkbox, keeps the login, lands on the CV upload) and "Delete my
 * account" (type DELETE, signs out, lands on the login page), plus the guard for the shared demo accounts.
 *
 * Same setup as journey.spec.ts (API with the seeded DB and fake providers). Every test uses its own "New user
 * (demo)" guest or its own e-mail account, so Ana and Ben are never touched.
 */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const CV = path.join(__dirname, "fixtures", "cv_ben_synthetic.docx");

async function newUserProfile(page: Page) {
  await page.goto("/login");
  await page.getByTestId("login-new").click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/profile");
  await expect(page.getByTestId("cv-choose")).toBeVisible();
}

/** Upload the synthetic CV, wait for the facts in its sheet, then close the sheet ("Later"). */
async function uploadCv(page: Page) {
  await page.getByLabel("CV file").setInputFiles(CV);
  const sheet = page.getByTestId("cv-sequence");
  await expect(sheet.getByTestId("cv-facts").getByTestId("fact-row").first()).toBeVisible({ timeout: 30_000 });
  await sheet.getByTestId("cv-done").click();
  await expect(sheet).toBeHidden();
  await expect(page.getByTestId("fact-row").first()).toBeVisible();
}

test("delete my data: needs the checkbox, keeps the login, and starts again from the CV upload", async ({ page }) => {
  await newUserProfile(page);
  await uploadCv(page);
  await page.getByTestId("danger-zone").scrollIntoViewIfNeeded();

  await page.getByTestId("delete-data-open").click();
  const dialog = page.getByTestId("delete-data-dialog");
  await expect(dialog).toContainText("This deletes");
  await expect(dialog).toContainText("This keeps");
  await expect(dialog).toContainText("Your account and how you sign in");
  const confirm = page.getByTestId("delete-data-confirm");
  await expect(confirm).toBeDisabled();
  await page.getByTestId("delete-data-check").check();
  await expect(confirm).toBeEnabled();
  await confirm.click();

  await expect(page.getByText("Your data was deleted")).toBeVisible();
  await expect(dialog).toBeHidden();
  // Still signed in, on the Profile, with no facts and the CV upload ready.
  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByTestId("cv-choose")).toBeVisible();
  await expect(page.getByTestId("fact-row")).toHaveCount(0);
  const me = await page.request.get("/v1/me", { headers: await auth(page) });
  expect(me.status()).toBe(200);
});

test("delete my account: needs DELETE typed, signs out and lands on the login page", async ({ page }) => {
  await newUserProfile(page);
  const headers = await auth(page);
  await page.getByTestId("danger-zone").scrollIntoViewIfNeeded();

  await page.getByTestId("delete-account-open").click();
  const dialog = page.getByTestId("delete-account-dialog");
  await expect(dialog).toContainText("can't sign in again");
  const confirm = page.getByTestId("delete-account-confirm");
  await expect(confirm).toBeDisabled();
  await page.getByTestId("delete-account-input").fill("delete");
  await expect(confirm).toBeDisabled(); // case matters
  await page.getByTestId("delete-account-input").fill("DELETE");
  await expect(confirm).toBeEnabled();
  await confirm.click();

  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  // The account is gone on the server: its old token is refused.
  expect((await page.request.get("/v1/me", { headers })).status()).toBe(401);
});

test("the shared demo accounts show a note instead of the delete buttons, and the server refuses too", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  const headers = await auth(page);
  await page.goto("/profile");
  const zone = page.getByTestId("danger-zone");
  await expect(zone).toBeVisible();
  await expect(page.getByTestId("danger-demo-note")).toContainText("shared demo account");
  await expect(page.getByTestId("delete-data-open")).toHaveCount(0);
  await expect(page.getByTestId("delete-account-open")).toHaveCount(0);
  for (const url of ["/v1/me/data", "/v1/me"]) {
    const r = await page.request.delete(url, { headers, data: { confirm: "DELETE" } });
    expect(r.status()).toBe(403);
    expect((await r.json()).code).toBe("demo_account_protected");
  }
});

/** The signed-in user's bearer header, read from the app's own localStorage. */
async function auth(page: Page): Promise<Record<string, string>> {
  const token = await page.evaluate(() => localStorage.getItem("calibrada.token"));
  return { Authorization: `Bearer ${token}` };
}
