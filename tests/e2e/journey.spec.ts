/**
 * One end-to-end journey (Playwright). Needs the API on :8000 with a seeded DB and fake providers:
 *   python scripts/dev.py db && python scripts/dev.py api      # terminal 1
 *   cd frontend && npm run e2e                                  # terminal 2 (starts Vite itself)
 * Not part of CI.
 */
import { expect, test } from "@playwright/test";

test("Ana logs in, saves a job, sees it tracked, and asks the assistant", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();

  // Radar shows matched cards.
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  const cards = page.getByTestId("job-card");
  await expect(cards.first()).toBeVisible();

  // Open the first card's drawer and save it (or it is already tracked from an earlier run).
  await cards.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  const title = (await drawer.getByRole("heading").first().textContent())?.trim() ?? "";
  const save = drawer.getByRole("button", { name: "Save", exact: true });
  if (await save.isVisible()) await save.click();
  await expect(drawer.getByText(/Tracked as/)).toBeVisible();
  await page.keyboard.press("Escape");

  // Applications lists the saved job.
  await page.getByRole("link", { name: "Applications" }).click();
  await expect(page.getByRole("button", { name: title }).first()).toBeVisible();

  // Assistant answers with a tool chip.
  await page.getByRole("button", { name: /Ask/ }).click();
  await page.getByLabel("Your question").fill("Which jobs match me in Ottawa?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("tool-chip").first()).toBeVisible();
  await expect(page.getByTestId("source-chip").first()).toBeVisible();

  // A write is only proposed: it waits for Approve, and Cancel leaves everything as it was. (The job was saved
  // above, so asking to "save" it again now gets "already saved, nothing to change": a new status is asked.)
  await page.getByTestId("assistant-input").fill("Mark the Rideau Health Data Analyst job as interview");
  await page.getByTestId("assistant-send").click();
  const proposal = page.getByTestId("proposed-action");
  await expect(proposal).toContainText("Nothing changes until you approve.");
  await expect(proposal.getByTestId("approve-button")).toBeVisible();
  await proposal.getByTestId("cancel-action").click();
  await expect(proposal).toHaveCount(0);
});
