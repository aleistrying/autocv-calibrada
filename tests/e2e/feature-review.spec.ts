/**
 * Fixes from the feature-by-feature review (Playwright). Same setup as journey.spec.ts: API with the seeded DB
 * and fake providers. Nothing here writes to Ana's data except through mocks; the CV upload uses a fresh
 * "New user (demo)" account.
 */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

test("radar: work modes read as words, never twice, and one match is 'match'", async ({ page }) => {
  await signIn(page);
  await expect(page.getByTestId("job-card").first()).toBeVisible(); // the feed answers after the heading shows
  const places = await page.getByTestId("job-card").allInnerTexts();
  expect(places.length).toBeGreaterThan(0);
  for (const text of places) {
    expect(text).not.toMatch(/· (onsite|hybrid|remote)\b/); // the API's raw values
    expect(text).not.toMatch(/Remote \(Canada\) · Remote/); // the place already says it
  }
  expect(places.join("\n")).toMatch(/· (On-site|Hybrid|Remote)/);

  // A feed with one item says "1 match", not "1 matches".
  await page.route("**/v1/jobs/feed**", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.items = body.items.slice(0, 1);
    await route.fulfill({ response, json: body });
  });
  await page.reload();
  await expect(page.getByTestId("feed-summary")).toContainText(/^1 match ·/);
});

test("drawer: closing it puts the focus back on the card that opened it", async ({ page }) => {
  await signIn(page);
  const open = page.getByTestId("job-open").nth(1);
  await open.focus();
  await page.keyboard.press("Enter");
  const drawer = page.getByTestId("job-drawer");
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await expect(open).toBeFocused(); // a keyboard user keeps their place in the list
});

test("profile: a CV previewed first can be uploaded from the preview, and the result names what was removed", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-new").click();
  await page.getByTestId("onboarding-skip").click(); // a new account opens on the onboarding's CV step
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/profile");

  const chooser = page.waitForEvent("filechooser");
  await page.getByTestId("redact-preview-open").click();
  await (await chooser).setFiles(path.join(__dirname, "fixtures", "cv_ben_synthetic.docx"));
  const sheet = page.getByTestId("redact-preview");
  await expect(sheet.getByTestId("redact-text")).toContainText("[EMAIL]");
  await sheet.getByTestId("redact-upload").click();

  await expect(sheet).toHaveCount(0);
  await expect(page.getByText(/Removed before AI: .*1 postal code/)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/postal_code/)).toHaveCount(0);
  await expect(page.getByTestId("pending-facts")).toBeVisible();
  await page.getByTestId("cv-done").click(); // the upload sheet that followed

  // The same file, already uploaded, is not offered again.
  await page.getByTestId("redact-preview-open").click();
  await expect(sheet.getByTestId("redact-text")).toBeVisible();
  await expect(sheet.getByTestId("redact-upload")).toHaveCount(0);
});

test("profile: fact dates the server refuses show next to the dates, not as a page error", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  // Pinned by id: the row's Edit button goes away while it is being edited.
  const id = await page.getByTestId("fact-row").first().getAttribute("data-fact-id");
  const row = page.locator(`[data-testid="fact-row"][data-fact-id="${id}"]`);
  // Mock the refusal, so Ana's real fact is never changed (backend/app/services/profile.py _check_fact_dates).
  await page.route("**/v1/profile/facts/*", (route) =>
    route.request().method() === "PATCH"
      ? route.fulfill({ status: 422, json: { code: "invalid_dates", message: "The end date is before the start date.", trace_id: "d1" } })
      : route.continue(),
  );
  await row.getByRole("button", { name: /^Edit / }).click();
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByTestId("fact-date-problem")).toHaveText("The end date is before the start date.");
  await expect(row.getByText(/trace d1/)).toHaveCount(0); // no raw error box with a trace id
  await expect(row.getByRole("button", { name: "Save" })).toBeVisible(); // the editor stays open to fix it
  await row.getByRole("button", { name: "Cancel" }).click();
  await expect(row.getByTestId("fact-date-problem")).toHaveCount(0);
});

test("profile: a licence that expires before it was issued is caught before saving", async ({ page }) => {
  await signIn(page);
  await page.goto("/profile");
  let patched = false;
  await page.route("**/v1/profile/facts/*", (route) => {
    if (route.request().method() === "PATCH") patched = true;
    return route.continue();
  });
  const licence = page.getByTestId("fact-row").filter({ has: page.getByRole("button", { name: /^Edit Microsoft/ }) }).first();
  const id = await licence.getAttribute("data-fact-id");
  const row = page.locator(`[data-testid="fact-row"][data-fact-id="${id}"]`);
  await row.getByRole("button", { name: /^Edit / }).click();
  await row.getByLabel("Issued").fill("2024");
  await row.getByLabel("Expires").fill("2022");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row.getByTestId("fact-date-problem")).toHaveText("It expires before it was issued.");
  expect(patched).toBe(false);
});

test("focus ring: at least 3:1 on the light paper (dark brown), marigold in dark mode", async ({ page }) => {
  await signIn(page);
  // Tab from the top of the page to the first control after "Skip to content", as a keyboard user would. Polled:
  // the outline colour fades in with the element's colour transition.
  const ring = async () => {
    await page.reload();
    await expect(page.getByTestId("job-card").first()).toBeVisible();
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    return () => page.evaluate(() => getComputedStyle(document.activeElement as Element).outlineColor);
  };
  await page.emulateMedia({ colorScheme: "light" });
  await expect.poll(await ring()).toBe("rgb(154, 90, 0)"); // #9a5a00, 4.8:1 on the Field notes paper #f5efe3 (marigold was 2.0:1)
  await page.emulateMedia({ colorScheme: "dark" });
  await expect.poll(await ring()).toBe("rgb(234, 166, 64)"); // #eaa640, the Field notes dark marigold: 8.9:1 on #15120e
});
