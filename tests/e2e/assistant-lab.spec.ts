/**
 * Assistant sheet and Lab (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB
 * and fake providers. Write actions are mocked, so the demo DB is never changed by these tests.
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

async function openAssistant(page: Page) {
  await page.getByRole("button", { name: /Ask/ }).click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: "Assistant" })).toBeVisible();
}

const PROPOSAL = {
  answer: "I can move that job to Applied.",
  tools_used: [{ tool: "update_application", args: {}, why: "The user asked to change an application status, which needs their approval." }],
  sources: [],
  no_match: false,
  confidence: "high",
  proposed_action: { type: "update_application", args: { posting_id: 1, status: "applied" }, summary: "Move “Data Analyst” to Applied", run_id: 999 },
  run_id: 999,
};

test("assistant: tools with why, sources open the job, feedback, and a no-match answer", async ({ page }) => {
  await signIn(page);
  await openAssistant(page);
  const sheet = page.getByRole("dialog");

  // Ask stays off until there is a question.
  const ask = sheet.getByTestId("assistant-send");
  await expect(ask).toBeDisabled();
  await sheet.getByTestId("assistant-input").fill("Which jobs match me in Ottawa?");
  await expect(ask).toBeEnabled();
  await ask.click();

  // The answer shows the question, the tool in plain words with its reason, and the sources.
  await expect(sheet.getByTestId("assistant-question")).toHaveText("Which jobs match me in Ottawa?");
  const chip = sheet.getByTestId("tool-chip").first();
  await expect(chip).toContainText("Search your matches");
  await expect(chip).toContainText("The user asked");
  await noSideScroll(page);

  // Thumbs on the answer (the feedback call is mocked).
  await page.route("**/v1/feedback", (route) => route.fulfill({ json: { id: 1 } }));
  await sheet.getByTestId("answer-feedback-up").click();
  await expect(sheet.getByTestId("answer-feedback-up")).toHaveAttribute("aria-pressed", "true");
  await expect(sheet.getByTestId("answer-feedback").getByText("Thanks, noted.")).toBeVisible();

  // A posting source opens the job drawer.
  const source = sheet.getByTestId("source-chip").filter({ hasText: /Analyst/ }).first();
  const title = ((await source.textContent()) ?? "").trim();
  await source.click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: "Requirements" })).toBeVisible();
  expect(title.length).toBeGreaterThan(0);
  await page.keyboard.press("Escape");

  // A question the jobs cannot answer is shown as "no match", not as a failure.
  await openAssistant(page);
  const next = page.getByRole("dialog");
  await next.getByLabel("Your question").fill("Do you know the weather on Mars?");
  await next.getByTestId("assistant-send").click();
  await expect(next.getByText("No match in your jobs or profile")).toBeVisible();
  await noSideScroll(page);
});

test("assistant: a failing call shows an error with retry; changes need Approve, and Cancel changes nothing", async ({ page }) => {
  await signIn(page);
  await openAssistant(page);
  const sheet = page.getByRole("dialog");

  // The API fails once; Try again repeats the same question.
  let calls = 0;
  await page.route("**/v1/agent/ask", async (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 500, json: { code: "internal", message: "Something went wrong on our side.", trace_id: "abc123" } });
    return route.fulfill({ json: PROPOSAL });
  });
  await sheet.getByLabel("Your question").fill("Please mark the Data Analyst job as applied");
  await sheet.getByTestId("assistant-send").click();
  await expect(sheet.getByRole("alert")).toContainText("Something went wrong on our side.");
  // The question stays on screen next to the error.
  await expect(sheet.getByTestId("assistant-question")).toHaveText("Please mark the Data Analyst job as applied");
  await sheet.getByRole("button", { name: "Try again" }).click();

  // Nothing changes until Approve.
  const action = sheet.getByRole("region", { name: "Proposed action" });
  await expect(action).toContainText("Move “Data Analyst” to Applied");
  await expect(action).toContainText("Nothing changes until you approve.");
  await action.getByRole("button", { name: "Cancel" }).click();
  await expect(sheet.getByTestId("action-result")).toHaveText("Cancelled. Nothing was changed.");
  await expect(sheet.getByTestId("action-result")).toHaveAttribute("data-cancelled", "true");
  await expect(action).toHaveCount(0);

  // Ask again and approve (the server call is mocked).
  await page.route("**/v1/agent/approve", (route) => route.fulfill({ json: { ok: true, message: "Moved Data Analyst to Applied.", application: {} } }));
  // The box empties after an answer (the question stays as a bubble), so it is typed again.
  await expect(sheet.getByLabel("Your question")).toHaveValue("");
  await sheet.getByLabel("Your question").fill("Please mark the Data Analyst job as applied");
  await sheet.getByTestId("assistant-send").click();
  await sheet.getByTestId("approve-button").click();
  await expect(sheet.getByTestId("action-result")).toHaveText("Moved Data Analyst to Applied.");
  await expect(page.getByTestId("toast")).toHaveCount(0); // the result shows once, inline, not again as a toast
  await expect(sheet.getByRole("region", { name: "Proposed action" })).toHaveCount(0);
});

test("assistant: approving a suggestion whose run is gone says it expired and disables Approve", async ({ page }) => {
  await signIn(page);
  await openAssistant(page);
  const sheet = page.getByRole("dialog");
  await page.route("**/v1/agent/ask", (route) => route.fulfill({ json: PROPOSAL }));
  // The run no longer exists (e.g. the demo database was reset after the answer was shown).
  await page.route("**/v1/agent/approve", (route) =>
    route.fulfill({ status: 404, json: { code: "not_found", message: "Assistant answer not found.", trace_id: "gone1" } }),
  );
  await sheet.getByLabel("Your question").fill("Please mark the Data Analyst job as applied");
  await sheet.getByTestId("assistant-send").click();
  const action = sheet.getByRole("region", { name: "Proposed action" });
  await action.getByTestId("approve-button").click();
  await expect(action.getByTestId("action-expired")).toHaveText("This suggestion has expired. Ask again.");
  await expect(action.getByTestId("approve-button")).toBeDisabled();
  await expect(action.getByText("Assistant answer not found.")).toHaveCount(0); // never the raw API message
  // Cancel still dismisses the card.
  await action.getByRole("button", { name: "Cancel" }).click();
  await expect(sheet.getByRole("region", { name: "Proposed action" })).toHaveCount(0);
});

test("lab: suites with plain titles, charts, LLM stats and ingest runs", async ({ page }) => {
  await signIn(page);
  // The Lab is a header button next to Ask, never a nav item; wider screens show the Dev badge on it.
  for (const nav of await page.getByRole("navigation", { name: "Main" }).all()) {
    await expect(nav.getByRole("link", { name: "Lab" })).toHaveCount(0);
  }
  const lab = page.getByTestId("lab-open");
  if ((page.viewportSize()?.width ?? 0) >= 640) await expect(lab.getByTestId("dev-badge")).toBeVisible();
  else await expect(lab.getByTestId("dev-badge")).toBeHidden();
  await page.getByRole("link", { name: "Lab" }).click();
  // The Lab page is loaded on demand (charts).
  await expect(page.getByRole("heading", { name: "Lab", exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { name: /^Matching:/ })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("heading", { name: /^Answer quality:/ })).toBeVisible();
  await expect(page.getByText("Latest run per variant").first()).toBeVisible();
  await expect(page.getByText("Share of the answer's claims that its sources support.")).toBeVisible();
  await expect(page.getByText("(lower is better)").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "LLM calls" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ingest runs" })).toBeVisible();
  await noSideScroll(page);
});

test("lab: a failing load shows an error with retry", async ({ page }) => {
  await signIn(page);
  let fail = true;
  await page.route("**/v1/evals/runs**", (route) =>
    fail ? route.fulfill({ status: 500, json: { code: "internal", message: "Something went wrong on our side.", trace_id: "lab1" } }) : route.continue(),
  );
  await page.getByRole("link", { name: "Lab" }).click();
  await expect(page.getByRole("alert").first()).toContainText("Something went wrong on our side.");
  fail = false;
  await page.getByRole("button", { name: "Try again" }).first().click();
  await expect(page.getByRole("heading", { name: /^Matching:/ })).toBeVisible();
});
