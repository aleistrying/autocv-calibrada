/**
 * One picture per main screen, for the README and the slides (Playwright, desktop and 360 px).
 * Setup is the same as journey.spec.ts: API on :8000 with a seeded DB and fake providers.
 *
 * Every run checks that each screen shows its real content (not a spinner or an error) with no side scroll.
 * Only SHOTS=1 writes the pictures to docs/screenshots/<screen>-<desktop|mobile-360>.png:
 *   cd frontend && SHOTS=1 npx playwright test screens.spec full-journey.spec
 * Like journey.spec.ts, it saves Ana's first Radar job when it is not tracked yet, so Applications is not empty.
 * Nothing else changes: the assistant's write is only proposed (never approved) and the Check a job paste is
 * private to Ana.
 */
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import path from "node:path";

const POSTING =
  "Junior Data Analyst in Toronto, hybrid. Requirements: Python, SQL and a bachelor degree. Pay 60,000 CAD per year.";

async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

/** Check the screen fits the width; with SHOTS=1 also save it, once toasts have left and panels have settled. */
async function shot(page: Page, info: TestInfo, screen: string) {
  await noSideScroll(page);
  if (!process.env.SHOTS) return;
  await expect(page.getByTestId("toast")).toHaveCount(0, { timeout: 10_000 });
  await page.evaluate(() => window.scrollTo(0, 0)); // the top of the screen, not where the last click left it
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(__dirname, "..", "..", "docs", "screenshots", `${screen}-${info.project.name}.png`) });
}

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

async function open(page: Page, link: string) {
  await page.getByRole("link", { name: link, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: link, exact: true })).toBeVisible();
}

test("screens: login and About", async ({ page }, info) => {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Continue as Ana (demo)" })).toBeVisible();
  await shot(page, info, "login");

  await page.getByTestId("login-about").click();
  await expect(page.getByRole("heading", { name: "About AutoCV" })).toBeVisible();
  await shot(page, info, "about");
});

test("screens: Radar, the job drawer, Check a job, Profile, Applications", async ({ page }, info) => {
  await signIn(page);
  const cards = page.getByTestId("job-card");
  await expect(cards.first()).toBeVisible();
  await shot(page, info, "radar");

  await cards.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  await expect(drawer.getByTestId("tracked-status").or(drawer.getByTestId("save-job"))).toBeVisible();
  await shot(page, info, "radar-drawer");
  if (await drawer.getByTestId("save-job").isVisible()) await drawer.getByTestId("save-job").click();
  await expect(drawer.getByTestId("tracked-status")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);

  await open(page, "Check a job");
  await page.getByTestId("intake-input").fill(POSTING);
  await page.getByTestId("intake-submit").click();
  await expect(page.getByTestId("intake-result")).toBeVisible();
  await expect(page.getByText("Private, source not verified.")).toBeVisible();
  await shot(page, info, "check-job");

  await open(page, "Profile");
  await expect(page.getByRole("heading", { name: "Your facts" })).toBeVisible();
  await shot(page, info, "profile");

  await open(page, "Applications");
  await expect(page.getByRole("heading", { level: 2, name: / \(\d+\)$/ }).first()).toBeVisible();
  await shot(page, info, "applications");
});

test("screens: the assistant, a proposed change, and the Lab", async ({ page }, info) => {
  await signIn(page);
  await page.getByRole("button", { name: /Ask/ }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByRole("heading", { name: "Assistant" })).toBeVisible();
  await sheet.getByTestId("assistant-input").fill("Which jobs match me in Ottawa?");
  await sheet.getByTestId("assistant-send").click();
  await expect(sheet.getByTestId("tool-chip").first()).toBeVisible();
  await expect(sheet.getByTestId("source-chip").first()).toBeVisible();
  await shot(page, info, "assistant");

  // A write is only proposed; the test never presses Approve, so nothing changes.
  await sheet.getByTestId("assistant-input").fill("Mark the Rideau Health Data Analyst job as interview");
  await sheet.getByTestId("assistant-send").click();
  await expect(sheet.getByTestId("proposed-action")).toContainText("Nothing changes until you approve.");
  await shot(page, info, "assistant-approve");
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Lab" }).click();
  await expect(page.getByRole("heading", { name: "Lab", exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { name: /^Answer quality:/ })).toBeVisible({ timeout: 20_000 });
  await shot(page, info, "lab");
});
