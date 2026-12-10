/**
 * The CV upload's privacy sequence (Profile, profile/RedactPreview.tsx): the CV text appears, its personal details
 * are struck and swapped for the [TAG]s the AI gets, a line says what is sent where, then the facts rise in one by
 * one, ready to confirm. Then the same with reduced motion, where everything shows at once.
 *
 * Same setup as journey.spec.ts (API with the seeded DB and fake providers). Each test uses a fresh "New user (demo)"
 * account and the synthetic tests/e2e/fixtures/cv_ben_synthetic.docx (made from data/fixtures/cv_ben.txt, no real
 * person: "Ben Demo", ben.demo@example.com, 416-555-0199, 45 Sample Avenue).
 */
import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const CV = path.join(__dirname, "fixtures", "cv_ben_synthetic.docx");

async function newUserProfile(page: Page) {
  await page.goto("/login");
  await page.getByTestId("login-new").click();
  // A new account starts in the onboarding's CV step; these tests exercise the Profile page, so skip it.
  await page.getByTestId("onboarding-skip").click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/profile");
  await expect(page.getByTestId("cv-choose")).toBeVisible();
}

/** Each fact row's stagger index and computed animation delay, in order. */
async function staggers(page: Page) {
  return page
    .getByTestId("cv-facts")
    .getByTestId("fact-row")
    .evaluateAll((rows) =>
      rows.map((r) => ({ i: getComputedStyle(r).getPropertyValue("--i").trim(), delay: getComputedStyle(r).animationDelay })),
    );
}

test("upload: the real redaction plays out, then the facts rise in one by one", async ({ page }) => {
  await newUserProfile(page);
  // Where the AI is used, the app says which one; the test server runs the offline fake.
  await expect(page.getByTestId("cv-ai-mode")).toContainText("AI: offline demo");

  await page.getByLabel("CV file").setInputFiles(CV);
  const sheet = page.getByTestId("cv-sequence");
  await expect(sheet.getByTestId("ai-mode")).toHaveText("AI: offline demo · your CV is cleaned first");
  await expect(sheet.getByTestId("cv-stage")).toContainText("Cleaning personal details");

  // 1-2. The CV's own personal details, from the server's redaction of this file, are marked before they go.
  const text = sheet.getByTestId("redact-text");
  await expect(text.locator('[data-testid="redact-pii"][data-tag="email"]')).toHaveText("ben.demo@example.com");
  await expect(text.locator('[data-testid="redact-pii"][data-tag="phone"]')).toHaveText("416-555-0199");
  await expect(text).toHaveAttribute("data-phase", "struck");
  // ... then each one is replaced by the tag the model gets, and the original is gone from the text.
  await expect(text.getByTestId("redact-mark").filter({ hasText: "[EMAIL]" })).toBeVisible();
  await expect(text.getByTestId("redact-mark").filter({ hasText: "[NAME]" }).first()).toBeVisible();
  await expect(text).not.toContainText("ben.demo@example.com");
  await expect(text).not.toContainText("Ben Demo");
  await expect(sheet.getByTestId("redact-count").filter({ hasText: "1 email" })).toBeVisible();

  // 3. What is sent where.
  await expect(sheet.getByTestId("cv-sent")).toHaveText("Nothing is sent to an outside AI (offline demo)");

  // 4. The facts, staggered 50 ms apart, each with the CV line it came from and its Confirm button.
  const rows = sheet.getByTestId("cv-facts").getByTestId("fact-row");
  await expect(rows.first()).toBeVisible();
  await expect(sheet.getByTestId("cv-stage")).toHaveText(/^\d+ facts? found$/);
  const s = await staggers(page);
  expect(s.length).toBeGreaterThan(2);
  expect(s.slice(0, 3)).toEqual([
    { i: "0", delay: "0s" },
    { i: "1", delay: "0.05s" },
    { i: "2", delay: "0.1s" },
  ]);
  await expect(rows.first().getByText(/From your CV: “.+”/)).toBeVisible();
  await expect(rows.first().getByRole("button", { name: /^Confirm / })).toBeVisible();
  // The result is announced once, in one status line.
  await expect(sheet.getByRole("status")).toHaveText(/facts? found\. Removed before AI: .*1 email.*\. Nothing is sent/);

  // Once the facts are in, the sheet is about checking them: its title says so, "Confirm all N" is the main
  // button and closing is a quiet "Later" (the facts stay in the Profile's list).
  await expect(sheet.getByRole("heading", { name: "Check your facts" })).toBeVisible();
  const count = await rows.count();
  await expect(sheet.getByTestId("confirm-all")).toHaveText(`Confirm all ${count}`);
  await expect(sheet.getByTestId("cv-done")).toHaveText("Later");
  // Confirming in the sheet drops the row from it; Later closes the sheet on the same page.
  await rows.first().getByRole("button", { name: /^Confirm / }).click();
  await expect(rows).toHaveCount(count - 1);
  await expect(sheet.getByTestId("confirm-all")).toHaveText(`Confirm all ${count - 1}`);
  await sheet.getByTestId("cv-done").click();
  await expect(sheet).toHaveCount(0);
  await expect(page.getByTestId("pending-facts")).toBeVisible();
});

test("upload: Skip jumps to the end of the sequence", async ({ page }) => {
  await newUserProfile(page);
  await page.getByLabel("CV file").setInputFiles(CV);
  const sheet = page.getByTestId("cv-sequence");
  await sheet.getByTestId("cv-skip").click();
  await expect(sheet.getByTestId("cv-facts").getByTestId("fact-row").first()).toBeVisible();
  await expect(sheet.getByTestId("cv-skip")).toHaveCount(0);
});

test.describe("with reduced motion", () => {
  test.use({ reducedMotion: "reduce" });

  test("upload: everything shows at once, no strike-through step and no stagger", async ({ page }) => {
    await newUserProfile(page);
    const start = Date.now();
    await page.getByLabel("CV file").setInputFiles(CV);
    const sheet = page.getByTestId("cv-sequence");
    const rows = sheet.getByTestId("cv-facts").getByTestId("fact-row");
    await expect(rows.first()).toBeVisible();
    // The fake answers in well under a second; with no animation to wait for, the facts follow straight away.
    expect(Date.now() - start).toBeLessThan(2000);
    await expect(sheet.getByTestId("cv-sent")).toBeVisible();
    await expect(sheet.getByTestId("cv-skip")).toHaveCount(0);
    for (const { delay } of await staggers(page)) expect(delay).toBe("0s");
  });

  test("preview: the cleaned text, chips and counts show at once", async ({ page }) => {
    await newUserProfile(page);
    const chooser = page.waitForEvent("filechooser");
    await page.getByTestId("redact-preview-open").click();
    await (await chooser).setFiles(CV);
    const sheet = page.getByTestId("redact-preview");
    const text = sheet.getByTestId("redact-text");
    await expect(text).toHaveAttribute("data-phase", "clean", { timeout: 2000 });
    await expect(text.getByTestId("redact-pii")).toHaveCount(0);
    await expect(text.getByTestId("redact-mark").filter({ hasText: "[EMAIL]" })).toBeVisible();
    const delays = await text.getByTestId("redact-mark").evaluateAll((m) => m.map((e) => getComputedStyle(e).animationDelay));
    expect(new Set(delays)).toEqual(new Set(["0s"]));
  });
});

test("assistant: its sheet names the AI too", async ({ page }) => {
  await newUserProfile(page);
  await page.getByRole("button", { name: "Ask" }).first().click();
  await expect(page.getByTestId("assistant-ai-mode")).toContainText("AI: offline demo");
});
