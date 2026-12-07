/**
 * About page (frontend/src/pages/About.tsx): public from the login footer, and from the header's "?" help menu
 * once signed in. Same setup as the other specs.
 */
import { expect, test } from "@playwright/test";

const TEAM = ["Alejandro", "David", "Lili", "Carlos", "Brayan"];

test("About opens from the login footer and goes back to sign in", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-about").click();
  await expect(page).toHaveURL(/\/about$/);
  await expect(page.getByRole("heading", { name: "About AutoCV" })).toBeVisible();
  for (const h of ["How it works", "How matching works", "Your privacy", "The team"]) {
    await expect(page.getByRole("heading", { name: h })).toBeVisible();
  }
  for (const step of ["Add your CV", "Get a short feed", "See why"]) await expect(page.getByText(step)).toBeVisible();
  for (const row of ["Rules first", "Optional AI re-rank", "Evidence quotes", "Contact details removed", "Nothing without your OK"]) {
    await expect(page.getByText(row, { exact: true })).toBeVisible();
  }
  const team = page.getByTestId("about-team");
  for (const name of TEAM) await expect(team.getByText(name, { exact: true })).toBeVisible();
  await expect(page.getByText("AML-3303 Software Tools and Emerging Technologies · Lambton College · Fall 2026")).toBeVisible();

  await page.getByTestId("about-back").click();
  await expect(page.getByTestId("password-card")).toBeVisible();
});

test("signed in, the help menu opens About by keyboard and About goes back to the app", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();

  const help = page.getByTestId("help-menu");
  await help.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("menu", { name: "Help" })).toBeVisible();
  await expect(page.getByTestId("tour-open")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu")).toHaveCount(0);
  await expect(help).toBeFocused();

  await help.click();
  await page.getByTestId("about-open").click();
  await expect(page.getByRole("heading", { name: "About AutoCV" })).toBeVisible();
  await expect(page.getByTestId("about-back")).toHaveText(/Back to the app/);
  await page.getByTestId("about-back").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
});
