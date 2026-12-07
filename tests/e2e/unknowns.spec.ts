/**
 * "Needs your answer" (Playwright): answering an unknown requirement in one step, where it is asked.
 * Same setup as the other specs (API with the seeded DB and fake providers), plus PASSWORD_LOGIN so each test
 * gets a fresh account of its own: answers add facts, and a shared demo user would carry them into other tests.
 *
 * Bugs these reproduce (fix/frontend-unknowns-answer-flow):
 * - after "Yes, I hold it" the Check-a-job card kept its question chips (it showed the first result, never the
 *   rescored job);
 * - a posting with two missing licences showed the second question as "Added to your profile" with no buttons;
 * - the licence question and the saved fact were the posting's whole sentence, and another wording of the same
 *   driver's licence asked again;
 * - work permit, years and degree questions only offered "Answer in Profile", which opened the top of Profile;
 * - Profile could not give a language a level, so "What is your French level?" could never be answered there.
 */
import { expect, test, type Page } from "@playwright/test";

const POSTING = `Field Service Technician
Northgate Packaging Inc.

Requirements
- Valid G2 driver's licence with a clean driving abstract
- 313A certificate of qualification
- Bilingual: French required
- Must be eligible to work in Canada
- Skills: preventive maintenance, electrical troubleshooting`;

// The same kind of licence in other words: answered once, it must not be asked again.
const OTHER_WORDING = `Delivery Coordinator
Example Logistics

Requirements
- Minimum Class 5 driver's license with a clean driving record
- Skills: scheduling, customer service`;

/** A new account with two confirmed skills, onboarding and tour done; the page is signed in as it. */
async function freshUser(page: Page) {
  const config = await (await page.request.get("/v1/auth/config")).json();
  test.skip(!config.password_login, "PASSWORD_LOGIN is off on this server");
  const email = `unknowns-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
  const reg = await page.request.post("/v1/auth/register", { data: { email, password: "e2e-password-123" } });
  expect(reg.status()).toBe(201);
  const token: string = (await reg.json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };
  await page.request.put("/v1/profile", {
    headers,
    data: { new_facts: [{ kind: "skill", value: "preventive maintenance" }, { kind: "skill", value: "electrical troubleshooting" }] },
  });
  await page.request.post("/v1/preferences/onboarded", { headers });
  await page.request.post("/v1/preferences/tour-seen", { headers });
  await page.addInitScript((t) => localStorage.setItem("calibrada.token", t), token);
  return token;
}

async function check(page: Page, text: string) {
  await page.goto("/check");
  await page.getByTestId("intake-input").fill(text);
  await page.getByTestId("intake-submit").click();
  const card = page.getByTestId("intake-result").getByTestId("job-card");
  await expect(card).toBeVisible({ timeout: 30_000 });
  return card;
}

const chipGates = (card: ReturnType<Page["getByTestId"]>) =>
  card.getByTestId("unknown-chip").evaluateAll((els) => els.map((e) => e.getAttribute("data-gate")));

test("every answer is one click in the drawer, and the drawer and the card update", async ({ page }) => {
  test.setTimeout(120_000);
  await freshUser(page);
  const card = await check(page, POSTING);
  expect(await chipGates(card)).toEqual(expect.arrayContaining(["licence", "language", "authorization"]));

  await card.locator('[data-testid=unknown-chip][data-gate="licence"]').click();
  const drawer = page.getByRole("dialog");
  const licence = drawer.locator('[data-testid=unknown-question][data-gate="licence"]');
  // A short licence name, not the posting's sentence.
  await expect(licence.getByTestId("unknown-question-text")).toHaveText("Do you hold a G2 driver's licence?");
  await licence.getByTestId("unknown-answer-yes").click();

  // The second missing licence is asked next, with its own buttons (it used to say "Added" with none).
  const outcomes = drawer.getByTestId("unknown-outcome");
  await expect(outcomes.first()).toContainText("Saved “G2 driver's licence”. One more licence question below.", { timeout: 30_000 });
  await expect(licence.getByTestId("unknown-question-text")).toHaveText("Do you hold a 313A certificate of qualification?");
  await licence.getByTestId("unknown-answer-yes").click();
  await expect(drawer.locator('[data-testid=unknown-outcome][data-gate="licence"]').last()).toContainText("Licence: met now", { timeout: 30_000 });
  await expect(licence).toHaveCount(0);

  const language = drawer.locator('[data-testid=unknown-question][data-gate="language"]');
  await expect(language.getByTestId("unknown-question-text")).toHaveText("What is your French level?");
  await language.getByTestId("unknown-answer-level-3").click();
  await expect(drawer.locator('[data-testid=unknown-outcome][data-gate="language"]')).toContainText("Language: met now", { timeout: 30_000 });

  // Work permit: answered in place, no trip to Profile.
  const permit = drawer.locator('[data-testid=unknown-question][data-gate="authorization"]');
  await expect(permit.getByTestId("unknown-question-text")).toHaveText("Can you work in Canada?");
  await permit.getByTestId("unknown-answer-auth-work-permit").click();
  await expect(drawer.locator('[data-testid=unknown-outcome][data-gate="authorization"]')).toContainText("Work permit: met now", { timeout: 30_000 });

  // What only the employer can answer says so, with no button that pretends otherwise.
  for (const q of await drawer.getByTestId("unknown-question").all()) {
    await expect(q).toHaveAttribute("data-ask", "employer");
    await expect(q.getByTestId("unknown-employer-note")).toBeVisible();
    await expect(q.getByTestId("unknown-answer-profile")).toHaveCount(0);
  }

  // The Check-a-job card follows the rescored job.
  await page.keyboard.press("Escape");
  await expect.poll(() => chipGates(card)).not.toContain("licence");
  expect(await chipGates(card)).not.toContain("language");
  expect(await chipGates(card)).not.toContain("authorization");

  // The saved facts are short and not duplicated.
  const token = await page.evaluate(() => localStorage.getItem("calibrada.token"));
  const profile = await (await page.request.get("/v1/profile", { headers: { Authorization: `Bearer ${token}` } })).json();
  const values = profile.facts.map((f: { kind: string; value: string }) => `${f.kind}:${f.value}`);
  expect(values).toEqual(
    expect.arrayContaining([
      "licence:G2 driver's licence",
      "licence:313A certificate of qualification",
      "language:French",
      "authorization:Authorized to work in Canada",
    ]),
  );

  // Another posting that words the same driver's licence differently does not ask again.
  const other = await check(page, OTHER_WORDING);
  expect(await chipGates(other)).not.toContain("licence");
});

test("Edit in Profile opens the add form on that kind, filled in and focused, with a level for languages", async ({ page }) => {
  test.setTimeout(90_000);
  await freshUser(page);
  const card = await check(page, POSTING);
  await card.locator('[data-testid=unknown-chip][data-gate="language"]').click();
  const language = page.getByRole("dialog").locator('[data-testid=unknown-question][data-gate="language"]');
  await language.getByTestId("unknown-answer-profile").click();

  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const form = page.getByTestId("add-fact");
  await expect(form).toHaveAttribute("data-kind", "language");
  const input = page.getByTestId("add-fact-value");
  await expect(input).toHaveValue("French");
  await expect(input).toBeFocused();
  await expect(input).toBeInViewport();

  // A level can be given here too, so the job's question is really answered.
  await form.getByTestId("level-picker").getByRole("button", { name: "Fluent" }).click();
  await form.getByRole("button", { name: "Add" }).click();
  const row = page.getByTestId("fact-group").filter({ hasText: "Languages" });
  await expect(row.getByTestId("level-chip")).toHaveAttribute("data-level", "3");

  await page.goto("/check");
  const again = await check(page, POSTING);
  expect(await chipGates(again)).not.toContain("language");
});

test("a date the server refuses (422 invalid_dates) shows in the fact's edit form, not as a loose error box", async ({ page }) => {
  const token = await freshUser(page);
  await page.request.put("/v1/profile", {
    headers: { Authorization: `Bearer ${token}` },
    data: { new_facts: [{ kind: "licence", value: "313A certificate of qualification" }] },
  });
  // Dates this form accepts can still be refused by the server (its check reads the saved dates too).
  await page.route(/\/v1\/profile\/facts\/\d+$/, (route) =>
    route.fulfill({ status: 422, json: { code: "invalid_dates", message: "The expiry date is before the start date.", trace_id: "t" } }),
  );
  await page.goto("/profile");
  const group = page.getByTestId("fact-group").filter({ hasText: "Licences" });
  await group.getByRole("button", { name: /Edit/ }).first().click();
  await group.getByRole("button", { name: "Save" }).click();
  await expect(group.getByTestId("fact-edit-problem")).toHaveText("The expiry date is before the start date.");
  await expect(page.getByText("(trace t)")).toHaveCount(0);
});
