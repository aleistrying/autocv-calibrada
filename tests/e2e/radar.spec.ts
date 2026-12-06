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
  await expect(cards.first()).toContainText(/Apply by|No deadline stated/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  // A click anywhere on the card opens the drawer.
  await cards.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("This is fit, not a hiring probability.")).toBeVisible();
  await drawer.getByRole("button", { name: "Thumbs up" }).click();
  await expect(drawer.getByRole("button", { name: "Thumbs up" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");

  // On-site in a city with no jobs gives the empty state.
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

test("an unknown requirement shows a chip on the card", async ({ page }) => {
  // The demo data has no unknown requirement in the feed, so force one onto the first job.
  await page.route("**/v1/jobs/feed**", async (route) => {
    const response = await route.fetch();
    const feed = await response.json();
    const match = feed.items[0].match;
    match.eligibility = "UNKNOWN";
    match.gates = [{ name: "licence", status: "UNKNOWN", reason: "Needs your answer.", posting_quote: null }];
    await route.fulfill({ response, json: feed });
  });
  await signIn(page);
  const card = page.getByTestId("job-card").first();
  await expect(card).toContainText("Needs your answer");
  await expect(card.getByRole("list", { name: "Not checked yet" })).toContainText("licence unknown");
});
