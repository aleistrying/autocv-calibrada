/** Radar states (Playwright). Same setup as journey.spec.ts: API on :8000 with a seeded DB. */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
}

/**
 * Sign in as a fresh copy of Ana: a new guest account ("New user (demo)", POST /v1/auth/demo {user: "new"}) given
 * Ana's preferences and confirmed facts through the real API, so it gets Ana's feed with nothing tracked yet.
 * For the tests that need untracked Strong/Possible jobs: other specs save Ana's jobs (the API cannot delete an
 * application), so after a full run the shared Ana may have none left and Today's 3 would be empty. The guest's
 * onboarding and tour are marked done, as Ana's never open. Guests are deleted after 24 h (services/demo_data.py).
 */
async function signInAsFreshAna(page: Page, request: APIRequestContext) {
  const auth = (token: string) => ({ Authorization: `Bearer ${token}` });
  const ana = await (await request.post("/v1/auth/demo", { data: { user: "ana" } })).json();
  const profile = await (await request.get("/v1/profile", { headers: auth(ana.access_token) })).json();
  const guest = await (await request.post("/v1/auth/demo", { data: { user: "new" } })).json();
  const headers = auth(guest.access_token);
  const { updated_at: _u, onboarded_at: _o, tour_seen_at: _t, ...preferences } = profile.preferences;
  const facts = (profile.facts as Record<string, unknown>[])
    .filter((f) => f.confirmed)
    .map(({ kind, value, level, years, evidence_quote, valid_until, start_date, end_date }) =>
      ({ kind, value, level, years, evidence_quote, valid_until, start_date, end_date }));
  const put = await request.put("/v1/profile", { headers, data: { preferences, new_facts: facts } });
  expect(put.ok(), `PUT /v1/profile: ${put.status()}`).toBeTruthy();
  for (const flag of ["onboarded", "tour-seen"]) {
    const res = await request.post(`/v1/preferences/${flag}`, { headers });
    expect(res.ok(), `POST /v1/preferences/${flag}: ${res.status()}`).toBeTruthy();
  }
  // The real sign-in button, answered with the guest's token instead of the shared Ana's.
  await page.route("**/v1/auth/demo", (route) => route.fulfill({ json: guest }));
  await signIn(page);
}

test("cards open the drawer, empty filters can be cleared, nothing overflows", async ({ page }) => {
  await signIn(page);
  const cards = page.getByTestId("job-card");
  await expect(cards.first().getByTestId("fit-label")).toBeVisible();
  // The fit is read first: "Strong fit" / "Possible fit" in words, and the card's top edge in the same colour.
  await expect(cards.first().getByTestId("fit-label")).toHaveText(/^(Strong|Possible|Weak) fit$/);
  const fit = await cards.first().getAttribute("data-fit");
  expect(["strong", "possible", "weak"]).toContain(fit);
  expect(await cards.first().evaluate((el) => getComputedStyle(el).borderTopWidth)).toBe("3px");
  await expect(cards.first().getByTestId("reason-chip").first()).toBeVisible();
  // Every reason carries the matcher's kind (Reason.kind), so the mark never comes from guessing the words.
  for (const kind of await cards.getByTestId("reason-chip").evaluateAll((els) => els.map((e) => e.getAttribute("data-kind")))) {
    expect(["ok", "lower", "open", "blocked"]).toContain(kind);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  // A click anywhere on the card opens the drawer.
  await cards.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  await drawer.getByRole("button", { name: "Thumbs up" }).click();
  await expect(drawer.getByRole("button", { name: "Thumbs up" })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");

  // On-site in a city with no jobs gives the empty state (the filters sit behind one click). The filters left
  // no job at all, so it says that, not "We checked 0 jobs".
  await page.getByTestId("filters-toggle").click();
  await page.getByLabel("City").fill("Nowhereville");
  await page.getByRole("radiogroup", { name: "Work mode" }).getByRole("radio", { name: "On-site" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByText("No jobs match these filters.")).toBeVisible();
  await expect(page.getByText(/checked 0 jobs/)).toHaveCount(0);
  await page.getByTestId("feed-clear-filters").click();
  await expect(cards.first()).toBeVisible();
});

test("filters: a choice applies at once, stays as a chip, and the chip removes it", async ({ page }) => {
  await signIn(page);
  const chips = page.getByTestId("active-filter");
  await expect(chips).toHaveCount(0);
  // No native <select> is left on the Radar (they render as OS widgets in dark mode).
  await expect(page.locator("main select")).toHaveCount(0);

  await page.getByTestId("filters-toggle").click();
  const panel = page.getByRole("dialog", { name: "Filters" });
  await panel.getByRole("radiogroup", { name: "Work mode" }).getByRole("radio", { name: "Remote" }).click();
  await expect(panel.getByRole("radio", { name: "Remote" })).toHaveAttribute("aria-checked", "true");
  // Keyboard: the arrow keys move the selection inside a group, like native radios.
  await panel.getByRole("radiogroup", { name: "Posted within" }).getByRole("radio", { name: "Default" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(panel.getByRole("radio", { name: "7 days" })).toHaveAttribute("aria-checked", "true");
  // Escape closes the popover and gives focus back to the button; the applied filters stay as chips.
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(page.getByTestId("filters-toggle")).toBeFocused();
  await expect(page.getByTestId("filters-toggle")).toContainText("2");
  await expect(chips).toHaveText(["Remote", "Last 7 days"]);
  for (const card of await page.getByTestId("job-card").all()) await expect(card).toContainText("Remote"); // "Remote" or "Remote (Canada)"

  // Removing a chip removes that filter only; "Clear all" removes the rest.
  await page.getByRole("button", { name: "Remove filter: Remote" }).click();
  await expect(chips).toHaveText(["Last 7 days"]);
  await page.getByTestId("filters-clear-all").click();
  await expect(page.getByTestId("active-filters")).toBeHidden();
  await expect(page.getByTestId("filters-toggle")).not.toContainText(/\d/);

  // A city typed and closed right away (inside the 300 ms pause) is still applied.
  await page.getByTestId("filters-toggle").click();
  await panel.getByLabel("City").pressSequentially("Ottawa");
  await panel.getByRole("button", { name: "Done" }).click();
  await expect(chips).toHaveText(["Ottawa"]);
  await page.getByRole("button", { name: "Remove filter: Ottawa" }).click();
  await expect(page.getByTestId("active-filters")).toBeHidden();
});

test("sort is a segmented control that works with the arrow keys", async ({ page }) => {
  await signIn(page);
  const sort = page.getByRole("radiogroup", { name: "Sort by" });
  await expect(sort.getByRole("radio", { name: "Best fit" })).toHaveAttribute("aria-checked", "true");
  const feed = page.waitForRequest((r) => r.url().includes("/v1/jobs/feed") && r.url().includes("sort=date"));
  await sort.getByRole("radio", { name: "Best fit" }).focus();
  await page.keyboard.press("ArrowRight");
  await feed;
  await expect(sort.getByRole("radio", { name: "Newest" })).toHaveAttribute("aria-checked", "true");
  await expect(sort.getByRole("radio", { name: "Newest" })).toBeFocused();
  await sort.getByRole("radio", { name: "Salary" }).click();
  await expect(sort.getByRole("radio", { name: "Salary" })).toHaveAttribute("aria-checked", "true");
});

test("drawer: requirement icons, no fit disclaimer, employer link; dev data only when the API sends it", async ({ page }) => {
  await signIn(page);
  await page.getByTestId("job-card").first().click();
  const drawer = page.getByTestId("job-drawer");
  await expect(drawer.getByTestId("gate-row").first()).toBeVisible();
  // Every requirement row has its own icon tile and a status word.
  for (const row of await drawer.getByTestId("gate-row").all()) {
    await expect(row.locator("svg").first()).toBeVisible();
    await expect(row).toContainText(/Pass|Ranked lower|Unknown|Fail/);
  }
  await expect(drawer.getByText("This is fit, not a hiring probability.")).toHaveCount(0);
  await expect(drawer.getByRole("link", { name: /Original posting/ })).toBeVisible();
  // The e2e API runs in dev mode (scripts/dev.py api): the developer panels are there, marked "Dev".
  await expect(drawer.getByTestId("dev-scoring")).toContainText("Dev");
  // One plain line says what the panel is for, readable while it is still closed (usability finding #2).
  const hint = drawer.getByTestId("dev-scoring").getByTestId("dev-panel-hint");
  await expect(hint).toBeVisible();
  await expect(hint).toHaveText("The fit number behind the label, what moved it most, and other scorers for comparison.");
  expect(parseFloat(await hint.evaluate((el) => getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(14);
  await drawer.getByText("How it was scored").click();
  await expect(drawer.getByRole("table", { name: "All scorer values for comparison" })).toBeVisible();
  await page.keyboard.press("Escape");

  // Without dev mode the API leaves those fields out (backend tests prove it); the drawer then has no Dev panel.
  await page.route(/\/v1\/jobs\/\d+$/, async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    delete job.posting.description;
    for (const k of ["fit", "active_scorer", "scorers", "coverage", "explanations", "scorer_version"]) delete job.match[k];
    await route.fulfill({ response, json: job });
  });
  await page.getByTestId("job-card").nth(1).click();
  await expect(drawer.getByTestId("gate-row").first()).toBeVisible();
  await expect(drawer.getByTestId("dev-badge")).toHaveCount(0);
  await expect(drawer.getByText("How it was scored")).toHaveCount(0);
  await expect(drawer.getByText("Full posting")).toHaveCount(0);
});

test("without dev mode the Lab is not in the navigation and its route sends you to the Radar", async ({ page }) => {
  await page.route("**/v1/auth/config", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), dev_mode: false } });
  });
  await signIn(page);
  await expect(page.getByRole("link", { name: "Lab" })).toHaveCount(0);
  await page.goto("/lab");
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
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
    // Untracked, so it is Today's #1 (the first card) even after another spec saved it (tracked jobs move down).
    feed.items[0].application_status = null;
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
  await expect(card.getByRole("list", { name: "Needs your answer" })).toContainText("PMP?"); // the chip names the licence it asks about

  // The chip opens the drawer on the question; "No" saves nothing.
  await card.getByTestId("unknown-chip").click();
  const question = page.getByRole("dialog").getByTestId("unknown-question");
  await expect(question).toContainText("Do you hold a PMP?");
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
  await page.getByTestId("assistant-input").fill("Mark the Rideau Health Data Analyst job as interview");
  await page.getByTestId("assistant-send").click();
  await expect(page.getByTestId("approve-button")).toBeVisible();
  await inView("approve-button");
  await page.getByTestId("cancel-action").click();
});

test("a blocked job shows Blocked only, and its failed requirement as the blocker, never as a fit reason", async ({ page }) => {
  await signIn(page);
  // Ana's demo data has one blocked job (Toronto, outside her required cities): show blocked jobs.
  await page.getByTestId("filters-toggle").click();
  await page.getByRole("switch", { name: "Show blocked" }).click();
  await page.keyboard.press("Escape");
  const card = page
    .getByTestId("job-card")
    .filter({ has: page.getByTestId("eligibility").filter({ hasText: "Blocked" }) })
    .first();
  await expect(card).toBeVisible();
  // No green/amber fit badge beside Blocked.
  await expect(card.getByTestId("fit-label")).toHaveCount(0);
  // The failed requirement comes first, as the blocker (red ✕), never with a green check.
  const first = card.getByTestId("reason-chip").first();
  await expect(first).toHaveAttribute("data-kind", "blocked");
  await expect(first).toContainText("outside your required cities");
  await expect(card.locator('[data-testid="reason-chip"][data-kind="ok"]').filter({ hasText: "outside your required" })).toHaveCount(0);

  // Same rule in the drawer; the fit it would have is muted text only.
  await card.click();
  const drawer = page.getByTestId("job-drawer");
  await expect(drawer.getByTestId("eligibility")).toHaveText("Blocked");
  await expect(drawer.getByTestId("fit-label")).toHaveCount(0);
  await expect(drawer.getByTestId("fit-if-unblocked")).toHaveText(/^Would be (Strong|Possible) if unblocked\.$/);
  await expect(drawer.getByRole("heading", { name: "What we found" })).toBeVisible();
  const reason = drawer.getByTestId("reason-chip").first();
  await expect(reason).toHaveAttribute("data-kind", "blocked");
  await expect(reason).toContainText("Blocks this job");
  await expect(drawer.getByTestId("gate-row").first()).toHaveAttribute("data-status", "FAIL");
});

test("empty with filters on: says what was checked, how many were weak or blocked, and offers Show blocked", async ({ page }) => {
  await signIn(page);
  await page.getByTestId("filters-toggle").click();
  // Ana's on-site jobs are all weak or blocked (her cities must match, and she prefers hybrid or remote).
  await page.getByRole("radiogroup", { name: "Work mode" }).getByRole("radio", { name: "On-site" }).click();
  await page.keyboard.press("Escape");
  const empty = page.getByTestId("feed-empty");
  await expect(empty).toContainText("No matches today.");
  // "We checked N filtered jobs: W weak, B blocked." with the real counts from the API.
  const detail = await page.getByTestId("feed-empty-detail").innerText();
  const m = /We checked (\d+) filtered jobs: (?:(\d+) weak)?(?:, )?(?:(\d+) blocked)?\./.exec(detail);
  expect(m, detail).not.toBeNull();
  expect(Number(m![1])).toBeGreaterThan(0);
  const blocked = Number(m![3] ?? 0);
  expect(blocked).toBeGreaterThan(0);
  await expect(page.getByTestId("feed-show-blocked")).toBeVisible();
  await expect(page.getByTestId("feed-clear-filters")).toBeVisible();
  // Show blocked adds its chip; the blocked jobs that fit show (marked Blocked), and the rest are counted as weak.
  await page.getByTestId("feed-show-blocked").click();
  await expect(page.getByTestId("active-filter").filter({ hasText: "Blocked shown" })).toBeVisible();
  await expect(page.getByTestId("job-card").first().or(page.getByTestId("feed-empty"))).toBeVisible();
  if (await page.getByTestId("feed-empty").isVisible()) {
    await expect(page.getByTestId("feed-empty-detail")).not.toContainText("blocked");
    await expect(page.getByTestId("feed-show-blocked")).toHaveCount(0);
  } else {
    await expect(page.getByTestId("job-card").first().getByTestId("fit-label")).toBeVisible();
  }
});

test("reasons that only rank a job lower get an amber mark, never the green check", async ({ page }) => {
  // The matcher's own words (ml/gates.py, ml/direction.py) put on Ana's first card, so all three kinds show.
  const lower = ["In Windsor, outside your preferred cities.", "Not like your target titles."];
  await page.route("**/v1/jobs/feed*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.items[0].application_status = null; // stays Today's #1, even if another spec saved it
    const reasons = body.items[0].match.reasons;
    reasons.splice(1, 2, ...lower.map((text) => ({ text, source: "preference", quote: null })));
    await route.fulfill({ response, json: body });
  });
  await signIn(page);
  const card = page.getByTestId("job-card").first();
  for (const text of lower) {
    await expect(card.getByTestId("reason-chip").filter({ hasText: text })).toHaveAttribute("data-kind", "lower");
  }
  // The skills reason keeps its green check, and is listed after the amber ones (what holds a job back first).
  await expect(card.getByTestId("reason-chip").filter({ hasText: "must-have" })).toHaveAttribute("data-kind", "ok");
  await expect(card.getByTestId("reason-chip").last()).toHaveAttribute("data-kind", "ok");
});

test("Today's 3: the best untracked jobs first, ranked; saving one moves it down and the next fills its place", async ({ page, request }) => {
  await signInAsFreshAna(page, request);
  const top = page.getByTestId("todays-3").getByTestId("job-card");
  const rest = page.getByTestId("also-worth").getByTestId("job-card");
  await expect(top.first()).toBeVisible();
  // Each hero card shows its rank 1..n in order, and is never blocked or already tracked.
  const n = await top.count();
  expect(n).toBeGreaterThan(0);
  expect(n).toBeLessThanOrEqual(3);
  await expect(top.getByTestId("job-rank")).toHaveText(Array.from({ length: n }, (_, i) => String(i + 1)));
  await expect(top.getByTestId("tracked-status")).toHaveCount(0);
  await expect(top.and(page.locator('[data-fit="blocked"]'))).toHaveCount(0);
  // The rest are compact rows, each with its fit in words and at most one reason.
  for (const row of await rest.all()) {
    await expect(row).toHaveAttribute("data-variant", "row");
    expect(await row.getByTestId("reason-chip").count()).toBeLessThanOrEqual(1);
  }

  // Save the first: it leaves Today's 3 (tracked jobs go to the rows) and the 3 refill from the rows.
  const firstId = await top.first().getAttribute("data-posting-id");
  const nextUp = await rest.evaluateAll((els) =>
    els.find((e) => !e.querySelector('[data-testid="tracked-status"]') && ["strong", "possible"].includes(e.getAttribute("data-fit") ?? ""))
      ?.getAttribute("data-posting-id") ?? null,
  );
  await top.first().click();
  const drawer = page.getByTestId("job-drawer");
  await drawer.getByTestId("save-job").click();
  await expect(drawer.getByTestId("tracked-status")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(`[data-testid="todays-3"] [data-posting-id="${firstId}"]`)).toHaveCount(0);
  await expect(page.locator(`[data-testid="also-worth"] [data-posting-id="${firstId}"]`).getByTestId("tracked-status")).toBeVisible();
  if (nextUp) {
    await expect(top).toHaveCount(n);
    await expect(top.last()).toHaveAttribute("data-posting-id", nextUp);
  }

  // Newest order has no "best", so no Today's 3: plain cards in date order.
  await page.getByRole("radio", { name: "Newest" }).click();
  await expect(page.getByTestId("todays-3")).toHaveCount(0);
  await expect(page.getByTestId("job-card").first()).toHaveAttribute("data-variant", "card");
});

test("filters and sort live in the URL: a reload and the back button keep them", async ({ page, request }) => {
  await signInAsFreshAna(page, request);
  await page.getByRole("radio", { name: "Newest" }).click();
  await page.getByTestId("filters-toggle").click();
  await page.getByRole("radiogroup", { name: "Work mode" }).getByRole("radio", { name: "Remote" }).click();
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(/[?&]sort=date\b/);
  await expect(page).toHaveURL(/[?&]work_mode=remote\b/);
  const chips = page.getByTestId("active-filter");
  await expect(chips).toHaveText(["Remote"]);

  // Reload: same sort, same chip, same list.
  await page.reload();
  await expect(page.getByRole("radio", { name: "Newest" })).toHaveAttribute("aria-checked", "true");
  await expect(chips).toHaveText(["Remote"]);
  for (const card of await page.getByTestId("job-card").all()) await expect(card).toContainText(/remote/i);

  // Away and back: the filters are still there.
  await page.getByRole("link", { name: "Profile" }).first().click();
  await expect(page.getByRole("heading", { name: "Profile" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("radio", { name: "Newest" })).toHaveAttribute("aria-checked", "true");
  await expect(chips).toHaveText(["Remote"]);

  // A filter change replaces the history entry (Back leaves the Radar, it does not undo one click at a time),
  // and clearing everything leaves a clean URL.
  await page.getByRole("button", { name: "Remove filter: Remote" }).click();
  await page.getByRole("radio", { name: "Best fit" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId("todays-3")).toBeVisible();

  // A hand-edited URL with a value the API would refuse falls back to the default instead of failing.
  await page.goto("/?sort=nonsense&work_mode=moon&days=9999");
  await expect(page.getByRole("radio", { name: "Best fit" })).toHaveAttribute("aria-checked", "true");
  await expect(chips).toHaveCount(0);
});

test("a withdrawn job offers Track again, not Mark applied (the server only allows saved -> applied)", async ({ page, request }) => {
  await signInAsFreshAna(page, request);
  const headers = { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("calibrada.token"))}` };
  const card = page.getByTestId("job-card").first();
  const id = Number(await card.getAttribute("data-posting-id"));
  const created = await (await request.post("/v1/applications", { headers, data: { posting_id: id, status: "saved" } })).json();
  const withdrawn = await request.patch(`/v1/applications/${created.id}`, { headers, data: { status: "withdrawn" } });
  expect(withdrawn.ok(), `PATCH withdrawn: ${withdrawn.status()}`).toBeTruthy();

  await page.reload();
  await page.locator(`[data-testid="job-card"][data-posting-id="${id}"]`).click();
  const drawer = page.getByTestId("job-drawer");
  await expect(drawer.getByTestId("tracked-status")).toContainText("withdrawn");
  await expect(drawer.getByTestId("mark-applied")).toHaveCount(0);

  // Track again moves it back to saved; then Mark applied is offered and the server accepts it.
  await drawer.getByTestId("track-again").click();
  await expect(page.getByTestId("toast").filter({ hasText: "Back in Saved" })).toBeVisible();
  await expect(drawer.getByTestId("tracked-status")).toContainText("saved");
  await expect(drawer.getByTestId("track-again")).toHaveCount(0);
  await drawer.getByTestId("mark-applied").click();
  await expect(drawer.getByTestId("tracked-status")).toContainText("applied");
  await expect(drawer.getByTestId("mark-applied")).toHaveCount(0);
  await expect(drawer.getByRole("alert")).toHaveCount(0); // no "Can't move from ..." error
});

test("a new user with CV facts still to confirm is sent to review them; Sort and Filters wait for facts", async ({ page, request }) => {
  const guest = await (await request.post("/v1/auth/demo", { data: { user: "new" } })).json();
  const headers = { Authorization: `Bearer ${guest.access_token}` };
  for (const flag of ["onboarded", "tour-seen"]) await request.post(`/v1/preferences/${flag}`, { headers });
  await page.route("**/v1/auth/demo", (route) => route.fulfill({ json: guest }));
  let pending = 0; // facts read from a CV but not confirmed, added to the real (empty) profile
  await page.route("**/v1/profile", async (route) => {
    const response = await route.fetch();
    const profile = await response.json();
    for (let i = 0; i < pending; i++) {
      profile.facts.push({ id: 900000 + i, kind: "skill", value: `skill ${i}`, confirmed: false, source: "cv",
        level: null, years: null, evidence_quote: null, valid_until: null, start_date: null, end_date: null,
        created_at: "2026-12-08T00:00:00Z" });
    }
    await route.fulfill({ response, json: profile });
  });
  await signIn(page);
  const empty = page.getByTestId("feed-empty-no-facts");
  await expect(empty).toContainText("Start with your CV.");
  await expect(page.getByTestId("sort-control")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Filters/ })).toHaveCount(0);

  pending = 3;
  await page.reload();
  await expect(empty).toContainText("3 facts wait for your OK.");
  await page.getByTestId("feed-review-facts").click();
  await expect(page).toHaveURL(/\/profile$/);
});
