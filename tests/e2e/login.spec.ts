/**
 * Login page (frontend/src/pages/Login.tsx): email + password, its disabled state, and the three demo accounts.
 * Same setup as the other specs (API with the seeded DB and fake providers). The password tests need the server
 * to have PASSWORD_LOGIN on (`python scripts/dev.py api` does); they skip themselves when it is off.
 */
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "e2e-password-123";
const uniqueEmail = () => `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

async function passwordLoginOn(page: Page): Promise<boolean> {
  const config = await (await page.request.get("/v1/auth/config")).json();
  return !!config.password_login;
}

async function signOut(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByTestId("password-card")).toBeVisible();
}

test("the page shows the sign-in form, the demo accounts and the About link", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Fewer jobs. Better fits." })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByLabel("Email")).toBeVisible();
  await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
  const demo = page.getByTestId("demo-section");
  await expect(demo.getByRole("heading", { name: "Try the demo" })).toBeVisible();
  for (const id of ["login-ana", "login-ben", "login-new"]) await expect(page.getByTestId(id)).toBeVisible();
  await expect(page.getByTestId("login-about")).toBeVisible();
  // The live preview card is the desktop's product visual; phones keep the page short.
  const wide = (page.viewportSize()?.width ?? 0) >= 1024;
  await expect(page.getByTestId("login-preview")).toBeVisible({ visible: wide });
});

test("create an account, sign out, then sign in with the password", async ({ page }) => {
  await page.goto("/login");
  test.skip(!(await passwordLoginOn(page)), "PASSWORD_LOGIN is off on this server");
  const email = uniqueEmail();

  await page.getByTestId("login-switch").click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.getByTestId("login-name").fill("Test Person");
  await page.getByTestId("login-email").fill(email);
  await page.getByTestId("login-password").fill(PASSWORD);
  await page.getByTestId("login-submit").click();
  // A brand-new account has no CV yet: the onboarding opens on the CV step; skipping it lands on the Radar.
  await expect(page.getByTestId("onboarding")).toHaveAttribute("data-step", "cv");
  await page.getByTestId("onboarding-skip").click();
  await expect(page.getByTestId("feed-empty-no-facts")).toBeVisible();
  await signOut(page);

  // Wrong password: a plain message next to the form, and the page stays.
  await page.getByTestId("login-email").fill(email);
  await page.getByTestId("login-password").fill("not-the-password");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("login-error")).toHaveText(/Email or password is wrong/);

  // Right password, submitted with Enter.
  await page.getByTestId("login-password").fill(PASSWORD);
  await page.getByTestId("login-password").press("Enter");
  // Skipped before: not asked again, so the Radar comes straight up.
  await expect(page.getByTestId("feed-empty-no-facts")).toBeVisible();
});

test("a taken email offers to sign in instead", async ({ page }) => {
  await page.goto("/login");
  test.skip(!(await passwordLoginOn(page)), "PASSWORD_LOGIN is off on this server");
  const email = uniqueEmail();
  await page.request.post("/v1/auth/register", { data: { email, password: PASSWORD } });

  await page.getByTestId("login-switch").click();
  await page.getByTestId("login-email").fill(email);
  await page.getByTestId("login-password").fill(PASSWORD);
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("login-error")).toContainText("already exists");
  await page.getByRole("button", { name: "Sign in instead" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByTestId("login-email")).toHaveValue(email);
});

test("the form checks its fields before sending anything", async ({ page }) => {
  await page.goto("/login");
  test.skip(!(await passwordLoginOn(page)), "PASSWORD_LOGIN is off on this server");
  let sent = 0;
  await page.route("**/v1/auth/register", (route) => {
    sent++;
    return route.continue();
  });
  await page.getByTestId("login-switch").click();
  await page.getByTestId("login-email").fill("not-an-email");
  await page.getByTestId("login-password").fill("short");
  await page.getByTestId("login-submit").click();
  await expect(page.getByText("Enter an email like name@example.com.")).toBeVisible();
  await expect(page.getByText("Use at least 10 characters.")).toBeVisible();
  await expect(page.getByTestId("login-email")).toHaveAttribute("aria-invalid", "true");
  expect(sent).toBe(0);
});

test("the show-password button reveals and hides the password", async ({ page }) => {
  await page.goto("/login");
  test.skip(!(await passwordLoginOn(page)), "PASSWORD_LOGIN is off on this server");
  const input = page.getByTestId("login-password");
  await input.fill(PASSWORD);
  await expect(input).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Show password" }).click();
  await expect(input).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Hide password" }).click();
  await expect(input).toHaveAttribute("type", "password");
});

test("with email sign-in off, the form stays visible, greyed out, with the reason", async ({ page }) => {
  await page.route("**/v1/auth/config", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), password_login: false } });
  });
  await page.goto("/login");
  await expect(page.getByTestId("password-disabled")).toHaveText(/Email sign-in is off on this server/);
  await expect(page.getByTestId("login-email")).toBeDisabled();
  await expect(page.getByTestId("login-submit")).toBeDisabled();
  // The demo still works.
  await page.getByTestId("login-ana").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
});

test("with demo login off, the demo section says so", async ({ page }) => {
  await page.route("**/v1/auth/config", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), demo_login: false } });
  });
  await page.goto("/login");
  await expect(page.getByTestId("demo-disabled")).toBeVisible();
  await expect(page.getByTestId("login-ana")).toHaveCount(0);
});

test("Ana (demo) lands on her Radar", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
});

test("New user (demo) gets a fresh, empty account every time", async ({ page }) => {
  await page.goto("/login");
  const first = page.waitForResponse("**/v1/auth/demo");
  await page.getByTestId("login-new").click();
  const a = await (await first).json();
  expect(a.user.auth_provider).toBe("guest");
  await expect(page.getByTestId("onboarding")).toHaveAttribute("data-step", "cv");
  await page.getByTestId("onboarding-skip").click();
  await expect(page.getByTestId("feed-empty-no-facts")).toBeVisible();
  await signOut(page);

  const second = page.waitForResponse("**/v1/auth/demo");
  await page.getByTestId("login-new").click();
  const b = await (await second).json();
  expect(b.user.email).not.toBe(a.user.email);
  // A different, fresh account: the onboarding opens again.
  await expect(page.getByTestId("onboarding")).toHaveAttribute("data-step", "cv");
});

test("a sign-out while the sign-in options load does not leave the card spinning", async ({ page }) => {
  // The deck's auto demo signed out right after loading /login; on a slow API that cancelled the sign-in options
  // request and the card showed "Loading..." forever. Logout must keep that query.
  await page.route("**/v1/auth/config", async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.goto("/login");
  await page.evaluate(() => window.dispatchEvent(new Event("calibrada:logout")));
  await expect(page.getByTestId("login-ana")).toBeVisible({ timeout: 10_000 });
});
