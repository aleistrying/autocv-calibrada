/**
 * First-run spotlight tour (frontend/src/components/Tour.tsx). Same setup as the other specs: API on :8000
 * with the seeded DB and fake providers. Only real (non-demo) accounts get the tour automatically, and the
 * demo login always returns a demo user, so the sign-in answer is rewritten to look like a new real user.
 */
import { expect, test, type Page } from "@playwright/test";

async function signInAsNewUser(page: Page) {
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
  // A new real user with facts first gets the preferences onboarding (onboarding.spec.ts); mark it done here.
  await page.addInitScript(() => localStorage.setItem("autocv.onboardingSeen.990001", "1"));
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

async function replay(page: Page) {
  await page.getByTestId("help-menu").click();
  await page.getByTestId("tour-open").click();
}

test("the tour shows once for a new user, can be skipped, and can be replayed", async ({ page }) => {
  await signInAsNewUser(page);

  // It starts on its own, on the real Radar, with Skip and Next.
  const tour = page.getByTestId("tour");
  await expect(tour).toBeVisible();
  await expect(page.getByTestId("tour-step")).toHaveText("Step 1 of 4");
  await expect(page.getByTestId("tour-next")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("tour-step")).toHaveText("Step 2 of 4");
  await page.getByTestId("tour-skip").click();
  await expect(tour).toHaveCount(0);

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
