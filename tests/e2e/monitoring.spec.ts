/**
 * Monitoring page and the admin-only header buttons (Playwright). Same setup as journey.spec.ts: an API with a
 * seeded DB where Ana is an admin (ADMIN_EMAILS, or DEV_MODE with the list empty, as `dev.py api` runs).
 * The normal-user case rewrites `is_admin` to false in the sign-in and /v1/me responses, so it holds either way.
 */
import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

test("monitoring: admin sees the buttons and every measured card, with no side scroll", async ({ page }) => {
  await signIn(page);
  await expect(page.getByTestId("monitoring-open")).toBeVisible();
  await expect(page.getByTestId("lab-open")).toBeVisible();
  await page.getByTestId("monitoring-open").click();
  await expect(page.getByRole("heading", { name: "Monitoring", exact: true })).toBeVisible({ timeout: 20_000 });
  for (const id of ["kpi-health", "kpi-rpm", "kpi-errors", "kpi-p95", "kpi-cost", "kpi-uptime"]) {
    await expect(page.getByTestId(id)).toBeVisible();
  }
  for (const id of ["sec-service", "sec-ai", "sec-guardrails", "sec-jobs", "sec-matching"]) {
    await expect(page.getByTestId(id)).toBeVisible();
  }
  // The numbers are the API's: active postings on the page equal the JSON the page polled.
  const metrics = await (await page.waitForResponse("**/v1/admin/metrics")).json();
  await expect(page.getByTestId("jobs-active")).toHaveText(metrics.jobs.active.toLocaleString("en-CA"));
  await expect(page.getByTestId("monitoring-age")).toContainText(/Live|Stale/);
  // A "how measured" tooltip opens on keyboard focus.
  await page.getByTestId("kpi-errors").locator("xpath=ancestor::*[@tabindex='0'][1]").focus();
  await expect(page.getByRole("tooltip").filter({ hasText: "status ≥ 400" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
});

test("monitoring: a normal user sees no admin buttons and is sent to the Radar", async ({ page }) => {
  const notAdmin = async (route: import("@playwright/test").Route) => {
    const res = await route.fetch();
    const body = await res.json();
    if (body.user) body.user.is_admin = false;
    else body.is_admin = false;
    await route.fulfill({ response: res, json: body });
  };
  await page.route("**/v1/auth/demo", notAdmin);
  await page.route("**/v1/me", notAdmin);
  await signIn(page);
  await expect(page.getByTestId("monitoring-open")).toHaveCount(0);
  await expect(page.getByTestId("lab-open")).toHaveCount(0);
  await page.goto("/monitoring");
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/lab");
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
});

test("monitoring: a failing load shows the error with retry", async ({ page }) => {
  await signIn(page);
  let fail = true;
  await page.route("**/v1/admin/metrics", (route) =>
    fail ? route.fulfill({ status: 500, json: { code: "internal", message: "Something went wrong on our side.", trace_id: "mon1" } }) : route.continue(),
  );
  await page.getByTestId("monitoring-open").click();
  await expect(page.getByRole("alert").first()).toContainText("Something went wrong on our side.");
  fail = false;
  await page.getByRole("button", { name: "Try again" }).first().click();
  await expect(page.getByTestId("kpis")).toBeVisible();
});
