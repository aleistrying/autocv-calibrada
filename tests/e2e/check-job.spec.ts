/** Check a job (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB. */
import { expect, test } from "@playwright/test";

const posting =
  "Junior Data Analyst in Toronto, hybrid. Requirements: Python, SQL and a bachelor degree. Pay 60,000 CAD per year.";

test("a pasted job gets a private result card that can be saved", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/check");

  const box = page.getByLabel(/Job description/);
  const score = page.getByRole("button", { name: "Score this job" });
  await box.fill("Too short");
  await expect(page.getByText(/9 \/ 20,000 characters · 41 more needed/)).toBeVisible();
  await expect(score).toBeDisabled();

  await page.getByLabel("Job title (optional)").fill("Junior Data Analyst");
  await box.fill(posting);
  await score.click();
  await expect(page.getByText("Private, source not verified.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  await page.getByTestId("job-card").click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("This is fit, not a hiring probability.")).toBeVisible();
  await drawer.getByRole("button", { name: "Save" }).click();
  await expect(drawer.getByText("Tracked as")).toBeVisible();
});
