/**
 * A double click sends one request (Playwright). QA review 2026-12-07: a double click on "Yes, I hold it" saved the
 * licence twice ("PMP, PMP"), and a double click on the assistant's Approve gave a 409 in the console. The write
 * calls are intercepted and counted, and slowed down so the second click lands while the first is in flight.
 * Approve is fully mocked; the licence answer goes to the server, as Ana (demo), once.
 */
import { expect, test, type Page } from "@playwright/test";

// A licence name of its own per run: the licence answered on one viewport must not be held already on the next.
const LICENCE_POSTING = `Site Coordinator (fictional)
Example Field Services

Requirements
- Excel and SQL
- Must hold a Class ${Date.now() % 100000} crane licence`;

const PROPOSAL = {
  answer: "Mark “Data Analyst” as saved.",
  tools_used: [{ tool: "update_application", args: {}, why: "You asked to change an application status." }],
  sources: [],
  no_match: false,
  confidence: "high",
  proposed_action: { type: "update_application", args: { posting_id: 1, status: "saved" }, summary: "Mark “Data Analyst” as saved.", run_id: 999 },
  run_id: 999,
};

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

const slow = () => new Promise((r) => setTimeout(r, 600));

test("a double click on Approve sends one approve request", async ({ page }) => {
  await signIn(page);
  await page.route("**/v1/agent/ask", (route) => route.fulfill({ json: PROPOSAL }));
  let approves = 0;
  await page.route("**/v1/agent/approve", async (route) => {
    approves += 1;
    await slow();
    await route.fulfill({ json: { ok: true, message: "Marked “Data Analyst” as saved.", application: {} } });
  });
  await page.getByRole("button", { name: /Ask/ }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByTestId("assistant-input").fill("Save the Data Analyst job");
  await sheet.getByTestId("assistant-send").click();
  await sheet.getByTestId("approve-button").dblclick();
  await expect(sheet.getByTestId("action-result")).toHaveText("Marked “Data Analyst” as saved.");
  expect(approves).toBe(1);
});

test("a double click on “Yes, I hold it” saves the licence once", async ({ page }) => {
  test.setTimeout(90_000);
  await signIn(page);
  let saves = 0;
  await page.route("**/v1/profile", async (route) => {
    if (route.request().method() !== "PUT") return route.fallback();
    saves += 1;
    await slow();
    await route.continue();
  });
  await page.goto("/check");
  await page.getByTestId("intake-input").fill(LICENCE_POSTING);
  await page.getByTestId("intake-submit").click();
  const card = page.getByTestId("intake-result").getByTestId("job-card");
  await expect(card).toBeVisible({ timeout: 30_000 });
  await card.locator('[data-testid=unknown-chip][data-gate="licence"]').click();
  const licence = page.getByRole("dialog").locator('[data-testid=unknown-question][data-gate="licence"]');
  await licence.getByTestId("unknown-answer-yes").dblclick();
  await expect(page.getByRole("dialog").getByTestId("unknown-outcome").first()).toBeVisible({ timeout: 30_000 });
  expect(saves).toBe(1);
});
