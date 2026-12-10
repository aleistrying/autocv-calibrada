/** Radar while the server is still ranking (Playwright). The status and the feed are answered by the test, so the
 * states are exact; sign-in is the real demo button (API on :8000, as in radar.spec.ts). */
import { expect, test, type Page, type Route } from "@playwright/test";

const status = (body: Record<string, unknown>) => (route: Route) => route.fulfill({ json: body });

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

test("while ranking with nothing found, the Radar shows a calm state with no numbers", async ({ page }) => {
  await page.route("**/v1/jobs/ranking-status", status({ state: "ranking", top_picks_ready: false, stage: "sorting" }));
  await page.route("**/v1/jobs/feed*", (route) =>
    route.fulfill({ json: { items: [], checked_count: 0, last_checked_at: null, hidden_blocked: 0, hidden_weak: 0, active_scorer: "weighted" } }));
  await signIn(page);
  await expect(page.getByTestId("ranking-calm")).toContainText("Finding your best matches…");
  await expect(page.getByTestId("ranking-stage")).toHaveText("Sorting it out for you…");
  await expect(page.getByTestId("feed-empty")).toHaveCount(0);
  await expect(page.getByTestId("feed-summary")).toHaveCount(0);
  expect(await page.getByTestId("ranking-calm").innerText()).not.toMatch(/\d/);
});

test("with top picks ready the cards show and one quiet line stays until ranking ends", async ({ page }) => {
  let ranking = true;
  await page.route("**/v1/jobs/ranking-status", (route) =>
    route.fulfill({ json: ranking ? { state: "ranking", top_picks_ready: true, stage: "enough" } : { state: "ready", top_picks_ready: true, stage: "done" } }));
  await signIn(page);
  await expect(page.getByTestId("ranking-quiet")).toHaveText("Still looking — new matches will appear here");
  await expect(page.getByTestId("ranking-calm")).toHaveCount(0);
  ranking = false;
  await expect(page.getByTestId("ranking-quiet")).toHaveCount(0, { timeout: 10_000 });
});
