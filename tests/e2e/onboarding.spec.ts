/**
 * Preferences onboarding (frontend/src/pages/onboarding/). Same setup as the other specs: API with the
 * seeded DB and fake providers.
 *
 * Only real (non-demo) accounts get the onboarding on their own, and the demo login always returns a demo
 * user, so (as in tour.spec.ts) the sign-in answer is rewritten to look like a new real user. That user is
 * Ana underneath, with confirmed facts, so the onboarding opens at sign-in. Every test that saves puts Ana's
 * preferences back, so the other specs see the seeded values.
 *
 * The "onboarding done" flag also lives on the server (preferences.onboarded_at). These tests keep Ana's real
 * flag untouched: the profile answer is rewritten to "not done yet" and POST /v1/preferences/onboarded is
 * answered here, unless a test asks for the server's answer.
 */
import path from "node:path";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/** The pay suggestion's reason: "Median pay of N jobs", "Average pay of the 2 jobs" or "Pay of the one job" (_pay_why). */
const PAY_WHY = /(Median|Average) pay of|Pay of the one job/;

let nextId = 991000 + Math.floor(Math.random() * 1000);

/** Sign in through the real button, but as a user id the browser has never seen and with is_demo false. */
async function signInAsNewUser(page: Page, opts: { onboardedAt?: string | null } = {}) {
  const id = nextId++;
  const onboarded: string[] = [];
  await page.route("**/v1/preferences/onboarded", async (route) => {
    onboarded.push(route.request().method());
    await route.fulfill({ status: 204 });
  });
  await page.route("**/v1/profile", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    try {
      const response = await route.fetch();
      const body = await response.json();
      body.preferences.onboarded_at = opts.onboardedAt ?? null;
      await route.fulfill({ response, json: body });
    } catch {
      // Saving moves to the Radar at once (optimistic), so the page can be gone before this read finishes.
    }
  });
  const asRealUser = async (route: Parameters<Parameters<Page["route"]>[1]>[0], wrap: boolean) => {
    const response = await route.fetch();
    const body = await response.json();
    const user = wrap ? body.user : body;
    user.is_demo = false;
    user.id = id;
    await route.fulfill({ response, json: body });
  };
  await page.route("**/v1/auth/demo", (route) => asRealUser(route, true));
  await page.route("**/v1/me", (route) => asRealUser(route, false));
  // The Radar's spotlight tour also starts once for a new user; keep it out of these tests (tour.spec.ts owns it).
  await page.addInitScript((uid) => localStorage.setItem(`autocv.tourSeen.${uid}`, "1"), id);
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  return { id, onboarded };
}

type Prefs = Record<string, unknown>;

async function anaPrefs(request: APIRequestContext): Promise<{ headers: Record<string, string>; prefs: Prefs }> {
  const login = await (await request.post("/v1/auth/demo", { data: { user: "ana" } })).json();
  const headers = { Authorization: `Bearer ${login.access_token}` };
  const profile = await (await request.get("/v1/profile", { headers })).json();
  const { updated_at: _ignored, ...prefs } = profile.preferences;
  return { headers, prefs };
}

async function restore(request: APIRequestContext, saved: { headers: Record<string, string>; prefs: Prefs }) {
  await request.put("/v1/profile", { headers: saved.headers, data: { preferences: saved.prefs } });
}

test("guess for me: one summary screen, change a line, save, and the Radar follows", async ({ page, request }) => {
  const before = await anaPrefs(request);
  try {
    await signInAsNewUser(page);
    // It opens on its own at sign-in, with the two trust notes.
    const wizard = page.getByTestId("onboarding");
    await expect(wizard).toHaveAttribute("data-step", "welcome");
    await expect(page.getByText("It is not your chance of being hired.")).toBeVisible();
    await expect(page.getByText("We only use the facts you confirmed.")).toBeVisible();

    await page.getByTestId("onboarding-guess").click();
    await expect(wizard).toHaveAttribute("data-step", "summary");
    // Every line is filled in and says where it came from.
    await expect(page.getByTestId("summary-work")).toContainText("Data Analyst");
    await expect(page.getByTestId("summary-place")).toContainText("Ottawa, ON");
    await expect(page.getByTestId("summary-pay")).toContainText(/\$\d+k a year/);
    await expect(page.getByTestId("summary-pay")).toContainText(PAY_WHY);

    // "Change" opens one question and comes straight back to the summary.
    await page.getByRole("button", { name: "Change jobs a day" }).click();
    await expect(page.getByRole("heading", { name: "How many jobs a day?" })).toBeVisible();
    await page.getByTestId("option-5").click();
    await expect(wizard).toHaveAttribute("data-step", "summary");
    await expect(page.getByTestId("summary-pace")).toContainText("5");

    await page.getByTestId("onboarding-save").click();
    await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
    await expect(page.getByTestId("toast").filter({ hasText: "Preferences saved" })).toBeVisible();
    await expect(page.getByTestId("job-card").first()).toBeVisible();
    // The Radar keeps the previous list on screen while the new one loads, so wait for the refetch.
    await expect.poll(() => page.getByTestId("job-card").count()).toBeLessThanOrEqual(5);
  } finally {
    await restore(request, before);
  }
});

test("I'll choose: one question per screen, prefilled, with Back, keys and the summary", async ({ page, request }) => {
  const before = await anaPrefs(request);
  try {
    await signInAsNewUser(page);
    const wizard = page.getByTestId("onboarding");
    await page.getByTestId("onboarding-choose").click();

    // Work: the saved titles are already chosen; add one by typing.
    await expect(wizard).toHaveAttribute("data-step", "work");
    await expect(page.getByRole("button", { name: "Data Analyst", pressed: true })).toBeVisible();
    await page.getByLabel("Add a title").fill("Reporting Analyst");
    await page.getByLabel("Add a title").press("Enter");
    await expect(page.getByRole("button", { name: "Reporting Analyst", pressed: true })).toBeVisible();
    await page.getByTestId("onboarding-next").click();

    // Focus: three big buttons; a pick moves on by itself.
    await expect(wizard).toHaveAttribute("data-step", "focus");
    await expect(page.getByRole("button", { name: /Jobs I'm good at/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Where I want to go/ })).toBeVisible();
    await page.getByTestId("option-mix").click();

    // Place: cities prefilled, work modes, and "only these cities" as a switch.
    await expect(wizard).toHaveAttribute("data-step", "place");
    await expect(page.getByRole("button", { name: "Ottawa, ON", pressed: true })).toBeVisible();
    const strict = page.getByRole("switch", { name: "Only these cities" });
    await expect(strict).toHaveAttribute("aria-checked", "true"); // Ana's saved "must match"
    await page.getByTestId("onboarding-next").click();

    // Pay: Back keeps the answers; the number key 4 picks "Any pay".
    await expect(wizard).toHaveAttribute("data-step", "pay");
    await page.getByTestId("onboarding-back").click();
    await expect(wizard).toHaveAttribute("data-step", "place");
    await expect(strict).toHaveAttribute("aria-checked", "true");
    await page.getByTestId("onboarding-next").click();
    await expect(wizard).toHaveAttribute("data-step", "pay");
    await page.getByRole("heading", { name: "Lowest pay you'd take?" }).focus();
    await page.keyboard.press("4");

    // Pace, then the degree question (Hide is the default), then the summary with everything chosen.
    await expect(wizard).toHaveAttribute("data-step", "pace");
    await page.getByTestId("option-10").click();
    await expect(wizard).toHaveAttribute("data-step", "degree");
    await expect(page.getByRole("heading", { name: "Jobs that ask for a degree above mine" })).toBeVisible();
    await expect(page.getByTestId("option-strict")).toHaveAttribute("aria-pressed", "true");
    await page.getByTestId("option-strict").click();
    await expect(wizard).toHaveAttribute("data-step", "summary");
    await expect(page.getByTestId("summary-degree")).toContainText("Hide");
    const summary = page.getByTestId("onboarding-summary");
    await expect(summary).toContainText("Reporting Analyst");
    await expect(summary).toContainText("Any pay");
    await expect(summary).toContainText("(must match)");
    // These are the user's own answers, not our guess: no "guess" title, and no stale reasons (the pay
    // reason "Median pay of ..." would sit under "Any pay").
    await expect(page.getByRole("heading", { name: "Check your answers" })).toBeVisible();
    await expect(page.getByText("Here's our guess")).toHaveCount(0);
    await expect(page.getByTestId("summary-pay")).not.toContainText(PAY_WHY);
    await page.getByTestId("onboarding-save").click();
    await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();

    // Saved for real: Profile shows the new title in the preferences summary.
    await page.goto("/profile");
    await expect(page.getByTestId("prefs-summary")).toContainText("Reporting Analyst");
  } finally {
    await restore(request, before);
  }
});

test("Skip leaves without saving and the onboarding does not come back", async ({ page }) => {
  const { onboarded } = await signInAsNewUser(page);
  await expect(page.getByTestId("onboarding")).toBeVisible();
  await page.getByTestId("onboarding-skip").click();
  // Skip is remembered on the server too, so another browser does not show it again.
  await expect.poll(() => onboarded).toEqual(["POST"]);
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800);
  await expect(page.getByTestId("onboarding")).toHaveCount(0);
});

test("Edit preferences on Profile reopens the wizard on the saved values", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.goto("/profile");
  await expect(page.getByTestId("prefs-summary")).toContainText("Data Analyst");
  await page.getByTestId("prefs-edit").click();
  const wizard = page.getByTestId("onboarding");
  await expect(wizard).toHaveAttribute("data-step", "summary");
  await expect(page.getByTestId("summary-work")).toContainText("Data Analyst, Business Intelligence Analyst");
  await expect(page.getByTestId("summary-pay")).toContainText("$65k a year");
  // Change one question, come back with Done, then Cancel: nothing is saved.
  await page.getByRole("button", { name: "Change ranks first" }).click();
  await expect(wizard).toHaveAttribute("data-step", "focus");
  await page.getByTestId("onboarding-next").click(); // labelled "Done" here
  await expect(wizard).toHaveAttribute("data-step", "summary");
  await page.getByTestId("onboarding-skip").click(); // labelled "Cancel" when editing
  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByTestId("prefs-summary")).toContainText("$65k a year");
});

test("degree above mine: Show lower in the list is saved, shown on Profile, and kept by other saves", async ({
  page,
  request,
}) => {
  const before = await anaPrefs(request);
  try {
    await page.goto("/login");
    await page.getByTestId("login-ana").click();
    await expect(page.getByTestId("job-card").first()).toBeVisible();
    await page.goto("/profile");
    await expect(page.getByTestId("prefs-summary")).toContainText("Degree above mine");
    await expect(page.getByTestId("prefs-summary")).toContainText("Hide");
    await page.getByTestId("prefs-edit").click();
    const wizard = page.getByTestId("onboarding");
    await page.getByRole("button", { name: "Change degree above mine" }).click();
    await expect(wizard).toHaveAttribute("data-step", "degree");
    await page.getByTestId("option-aim_high").click();
    await expect(wizard).toHaveAttribute("data-step", "summary");
    await expect(page.getByTestId("summary-degree")).toContainText("Show lower in the list");
    await page.getByTestId("onboarding-save").click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByTestId("prefs-summary")).toContainText("Show lower in the list");
    // The API has it, and a save that leaves the field out (an older client) keeps it.
    const { headers, prefs } = await anaPrefs(request);
    expect(prefs.degree_strictness).toBe("aim_high");
    const { degree_strictness: _left, ...rest } = prefs;
    await request.put("/v1/profile", { headers, data: { preferences: rest } });
    expect((await anaPrefs(request)).prefs.degree_strictness).toBe("aim_high");
  } finally {
    await restore(request, before);
  }
});

test("open to relocating: Only to… with chips, then Anywhere in Canada, saved and shown on Profile", async ({
  page,
  request,
}) => {
  const before = await anaPrefs(request);
  try {
    await page.goto("/login");
    await page.getByTestId("login-ana").click();
    await expect(page.getByTestId("job-card").first()).toBeVisible();
    await page.goto("/profile");
    await expect(page.getByTestId("prefs-summary")).toContainText("Relocate");
    await expect(page.getByTestId("prefs-summary")).toContainText(/Relocate\s*No/);
    await page.getByTestId("prefs-edit").click();
    const wizard = page.getByTestId("onboarding");
    await expect(page.getByTestId("summary-place-extra")).toHaveCount(0); // "No" adds no line
    await page.getByRole("button", { name: "Change where" }).click();
    await expect(wizard).toHaveAttribute("data-step", "place");

    // Three answers, one picked; each is a 44 px target.
    const group = page.getByRole("radiogroup", { name: "Open to relocating?" });
    await expect(group.getByRole("radio")).toHaveCount(3);
    await expect(page.getByTestId("relocate-no")).toHaveAttribute("aria-checked", "true");
    for (const box of await group.getByRole("radio").all()) expect((await box.boundingBox())!.height).toBeGreaterThanOrEqual(44);

    // Only to…: asks for a place, then the chips hold what was added (Enter or the Add button).
    await page.getByTestId("relocate-only").click();
    await expect(page.getByTestId("relocate-only")).toHaveAttribute("aria-checked", "true");
    await expect(page.getByTestId("relocate-hint")).toContainText("Add a city or province");
    const add = page.getByRole("textbox", { name: "Add a city or province" });
    await add.fill("Calgary, AB");
    await add.press("Enter");
    await add.fill("BC");
    await page.getByTestId("relocate").getByRole("button", { name: "Add" }).click();
    const places = page.getByRole("group", { name: "Places you'd move to" });
    await expect(places.getByRole("button")).toHaveText(["Calgary, AB", "BC"]);
    await expect(page.getByTestId("relocate-hint")).toHaveCount(0);
    // Unticking keeps the chip, so a mis-tap is one tap to undo.
    await places.getByRole("button", { name: "BC" }).click();
    await expect(places.getByRole("button", { name: "BC" })).toHaveAttribute("aria-pressed", "false");

    await page.getByTestId("onboarding-next").click(); // "Done"
    await expect(wizard).toHaveAttribute("data-step", "summary");
    await expect(page.getByTestId("summary-place-extra")).toHaveText("Would move to Calgary, AB");
    await page.getByTestId("onboarding-save").click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByTestId("prefs-summary")).toContainText("Only to Calgary, AB");
    let saved = (await anaPrefs(request)).prefs;
    expect([saved.open_to_relocate, saved.relocate_to]).toEqual([true, ["Calgary, AB"]]);

    // Anywhere in Canada: the flag stays on and the list is cleared.
    await page.getByTestId("prefs-edit").click();
    await page.getByRole("button", { name: "Change where" }).click();
    await expect(page.getByTestId("relocate-only")).toHaveAttribute("aria-checked", "true");
    await page.getByTestId("relocate-anywhere").click();
    await expect(page.getByTestId("relocate-hint")).toHaveText("Other cities show, lower in the list.");
    await page.getByTestId("onboarding-next").click();
    await expect(page.getByTestId("summary-place-extra")).toHaveText("Would move anywhere in Canada");
    await page.getByTestId("onboarding-save").click();
    await expect(page.getByTestId("prefs-summary")).toContainText("Anywhere in Canada");
    saved = (await anaPrefs(request)).prefs;
    expect([saved.open_to_relocate, saved.relocate_to]).toEqual([true, []]);
  } finally {
    await restore(request, before);
  }
});

test("the seeded demo user never gets the onboarding on its own (the auto-demo signs in as Ana)", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-ana").click();
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800);
  await expect(page.getByTestId("onboarding")).toHaveCount(0);
  await page.getByRole("link", { name: "Profile" }).first().click();
  await expect(page.getByRole("heading", { name: "Your facts" })).toBeAttached();
  await page.waitForTimeout(500);
  await expect(page.getByTestId("onboarding")).toHaveCount(0);
});

test("done in another browser (the server says so): the onboarding does not open", async ({ page }) => {
  await signInAsNewUser(page, { onboardedAt: "2026-12-07T01:00:00Z" });
  await expect(page.getByTestId("job-card").first()).toBeVisible();
  await page.waitForTimeout(800);
  await expect(page.getByTestId("onboarding")).toHaveCount(0);
});

test("guess for me: Back on the summary returns to the welcome screen, and no toast covers the wizard", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signInAsNewUser(page);
  const wizard = page.getByTestId("onboarding");
  await expect(wizard).toHaveAttribute("data-step", "welcome");
  // The sign-in toast ("Welcome Ana") is not drawn over the full-screen wizard and its Back/Next bar.
  await expect(page.getByTestId("toast")).toHaveCount(0);
  await page.getByTestId("onboarding-guess").click();
  await expect(wizard).toHaveAttribute("data-step", "summary");
  await page.getByTestId("onboarding-back").click();
  await expect(wizard).toHaveAttribute("data-step", "welcome");
  // From there, "I'll choose" starts at the first question.
  await page.getByTestId("onboarding-choose").click();
  await expect(wizard).toHaveAttribute("data-step", "work");
});

test("guess for me with no city on the CV: the Where line asks instead of guessing", async ({ page }) => {
  await page.route("**/v1/preferences/suggest", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.locations = { value: [], why: "Your CV names no city. Pick where you can work.", options: body.locations.options };
    await route.fulfill({ response, json: body });
  });
  await signInAsNewUser(page);
  await page.getByTestId("onboarding-guess").click();
  const where = page.getByTestId("summary-place");
  await expect(where).toContainText("Anywhere");
  await expect(where).toContainText("Your CV names no city");
  await where.getByRole("button", { name: "Change where" }).click();
  await expect(page.getByTestId("onboarding")).toHaveAttribute("data-step", "place");
  await expect(page.getByRole("heading", { name: "Where can you work?" })).toBeVisible();
});

test("a login with no CV opens the CV step first; the preferences questions follow only once every fact is confirmed", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-new").click();
  const wizard = page.getByTestId("onboarding");
  await expect(page).toHaveURL(/\/welcome/);
  await expect(wizard).toHaveAttribute("data-step", "cv");
  await expect(page.getByTestId("onboarding-guess")).toHaveCount(0);
  await page.locator('input[type="file"]').first().setInputFiles(path.join(__dirname, "fixtures", "cv_ben_synthetic.docx"));
  await page.getByRole("button", { name: /Confirm all/ }).first().click();
  // Every fact answered: the "Let's set up your Radar" screen opens by itself, with a guess built from the CV.
  await expect(wizard).toHaveAttribute("data-step", "welcome");
  await page.getByTestId("onboarding-guess").click();
  await expect(wizard).toHaveAttribute("data-step", "summary");
  await expect(page.getByText("Your CV names no city")).toHaveCount(0);
});

test("Skip on the CV step leaves to the Radar and the onboarding does not come back", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("login-new").click();
  await expect(page.getByTestId("onboarding")).toHaveAttribute("data-step", "cv");
  await page.getByTestId("onboarding-skip").click();
  await expect(page).toHaveURL(/\/$/);
  await page.reload();
  await expect(page).toHaveURL(/\/$/);
});
