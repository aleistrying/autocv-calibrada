/**
 * First-run spotlight tour (frontend/src/components/Tour.tsx). Same setup as the other specs: API on :8000
 * with the seeded DB and fake providers. Only real (non-demo) accounts get the tour automatically, and the
 * demo login always returns a demo user, so the sign-in answer is rewritten to look like a new real user.
 * "Seen" lives on the server (preferences.tour_seen_at): the specs answer POST /v1/preferences/tour-seen themselves
 * and rewrite the profile's flag, so Ana's real account is never marked.
 */
import { expect, test, type Page } from "@playwright/test";

async function signInAsNewUser(page: Page, opts: { tourSeenAt?: string | null } = {}) {
  const asRealUser = async (route: Parameters<Parameters<Page["route"]>[1]>[0], wrap: boolean) => {
    const response = await route.fetch();
    const body = await response.json();
    const user = wrap ? body.user : body;
    user.is_demo = false;
    user.id = 990001; // a user id the browser has never seen, so the tour counts as not seen yet
    await route.fulfill({ response, json: body });
  };
  await page.route("**/v1/auth/demo", (route) => asRealUser(route, true));
  await page.route("**/v1/me", (route) => asRealUser(route, false));
  const marked: string[] = [];
  await page.route("**/v1/preferences/tour-seen", async (route) => {
    marked.push(route.request().method());
    await route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/v1/profile", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const body = await response.json();
    body.preferences.tour_seen_at = opts.tourSeenAt ?? (marked.length ? "2026-12-07T12:00:00Z" : null);
    await route.fulfill({ response, json: body });
  });
  // A new real user with facts first gets the preferences onboarding (onboarding.spec.ts); mark it done here.
  await page.addInitScript(() => localStorage.setItem("autocv.onboardingSeen.990001", "1"));
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  return { marked };
}

async function replay(page: Page) {
  await page.getByTestId("help-menu").click();
  await page.getByTestId("tour-open").click();
}

test("the tour shows once for a new user, can be skipped, and can be replayed", async ({ page }) => {
  const { marked } = await signInAsNewUser(page);

  // It starts on its own, on the real Radar, with Skip and Next.
  const tour = page.getByTestId("tour");
  await expect(tour).toBeVisible();
  await expect(page.getByTestId("tour-step")).toHaveText("Step 1 of 4");
  await expect(page.getByTestId("tour-next")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("tour-step")).toHaveText("Step 2 of 4");
  await page.getByTestId("tour-skip").click();
  await expect(tour).toHaveCount(0);
  await expect.poll(() => marked).toEqual(["POST"]); // remembered for the account, not only this browser

  // Not again after a reload.
  await page.reload();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800); // longer than the tour's start check
  await expect(tour).toHaveCount(0);

  // "Take the tour" in the "?" help menu replays it, Escape closes it, and the last step says Done.
  await replay(page);
  await expect(page.getByTestId("tour-step")).toHaveText("Step 1 of 4");
  await page.keyboard.press("Escape");
  await expect(tour).toHaveCount(0);
  await replay(page);
  for (let i = 0; i < 3; i++) await page.getByTestId("tour-next").click();
  await expect(page.getByTestId("tour-step")).toHaveText("Step 4 of 4");
  await expect(page.getByTestId("tour-skip")).toHaveCount(0);
  await page.getByTestId("tour-next").click();
  await expect(tour).toHaveCount(0);
});

test("the seeded demo user never gets the tour on its own (the presentation's auto-demo signs in as Ana)", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800);
  await expect(page.getByTestId("tour")).toHaveCount(0);
});

test("a tour seen in another browser does not start again here (the flag is per account)", async ({ page }) => {
  await signInAsNewUser(page, { tourSeenAt: "2026-12-07T12:00:00Z" });
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800); // longer than the tour's start check
  await expect(page.getByTestId("tour")).toHaveCount(0);
  // This browser now remembers it too, and the "?" button still replays it.
  expect(await page.evaluate(() => localStorage.getItem("autocv.tourSeen.990001"))).toBe("1");
  await page.getByTestId("help-menu").click(); // the replay lives in the header's help menu (About PR)
  await page.getByTestId("tour-open").click();
  await expect(page.getByTestId("tour-step")).toHaveText("Step 1 of 4");
});
