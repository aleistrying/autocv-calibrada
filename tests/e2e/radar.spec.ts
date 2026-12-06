/** Radar states (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB. */
import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

test("cards open the drawer, empty filters can be cleared, nothing overflows", async ({ page }) => {
  await signIn(page);
  const cards = page.getByTestId("job-card");
  await expect(cards.first().getByTestId("fit-label")).toBeVisible();
  await expect(cards.first().getByTestId("reason-chip").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  // A click anywhere on the card opens the drawer.
  await cards.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("This is fit, not a hiring probability.")).toBeVisible();
  await drawer.getByRole("button", { name: "Thumbs up" }).click();
  await expect(drawer.getByRole("button", { name: "Thumbs up" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");

  // On-site in a city with no jobs gives the empty state (the filters sit behind one click).
  await page.getByTestId("filters-toggle").click();
  await page.getByLabel("City").fill("Nowhereville");
  await page.getByLabel("Work mode").selectOption("onsite");
  await expect(page.getByText(/No strong matches today\. We checked \d+ jobs\./)).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(cards.first()).toBeVisible();
});

test("a failing feed shows an error with retry", async ({ page }) => {
  let fail = true;
  await page.route("**/v1/jobs/feed**", (route) =>
    fail
      ? route.fulfill({ status: 500, json: { code: "boom", message: "Server error", trace_id: "t1" } })
      : route.continue(),
  );
  await signIn(page);
  await expect(page.getByRole("alert")).toContainText("Server error");
  fail = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
});

test("an unknown requirement shows a chip that opens its question", async ({ page }) => {
  // The demo data has no unknown requirement in the feed, so force one onto the first job (card and drawer).
  const unknown = {
    name: "licence",
    status: "UNKNOWN",
    reason: "Needs your answer: do you hold PMP?",
    posting_quote: "PMP certification is required.",
  };
  let firstId = 0;
  await page.route("**/v1/jobs/feed**", async (route) => {
    const response = await route.fetch();
    const feed = await response.json();
    const match = feed.items[0].match;
    firstId = feed.items[0].posting.id;
    match.eligibility = "UNKNOWN";
    match.gates = [unknown];
    await route.fulfill({ response, json: feed });
  });
  await page.route(/\/v1\/jobs\/\d+$/, async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    if (job.posting.id === firstId && job.match) {
      job.match.eligibility = "UNKNOWN";
      job.match.gates = [unknown];
    }
    await route.fulfill({ response, json: job });
  });
  await signIn(page);
  const card = page.getByTestId("job-card").first();
  await expect(card).toContainText("Needs your answer");
  await expect(card.getByRole("list", { name: "Needs your answer" })).toContainText("Licence?");

  // The chip opens the drawer on the question; "No" saves nothing.
  await card.getByTestId("unknown-chip").click();
  const question = page.getByRole("dialog").getByTestId("unknown-question");
  await expect(question).toContainText("Do you hold PMP?");
  await expect(question.getByTestId("unknown-answer-yes")).toBeVisible();
  await question.getByTestId("unknown-answer-no").click();
  await expect(question.getByTestId("unknown-answer-result")).toContainText("nothing saved");
});

test("at 1366x768 the first cards and the assistant's Approve need no scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await signIn(page);
  const inView = async (testId: string) => {
    const box = await page.getByTestId(testId).first().boundingBox();
    expect(box, testId).not.toBeNull();
    expect(box!.y + box!.height, testId).toBeLessThanOrEqual(768);
  };
  await inView("job-card");
  await inView("reason-chip");

  await page.getByTestId("ask-open").click();
  await page.getByTestId("assistant-input").fill("Save the Rideau Health Data Analyst job");
  await page.getByTestId("assistant-send").click();
  await expect(page.getByTestId("approve-button")).toBeVisible();
  await inView("approve-button");
  await page.getByTestId("cancel-action").click();
});
