/**
 * The full user journey (Playwright): sign in, upload a CV, confirm the facts it found, open a strong
 * match, read why it fits, mark it applied, and see it in Applications. Runs on desktop and at 360 px.
 *
 * Setup is the same as journey.spec.ts (API on :8000, seeded DB, fake providers). The CV is the synthetic
 * tests/e2e/fixtures/cv_ben_synthetic.docx (made from data/fixtures/cv_ben.txt, no real person).
 * The demo DB keeps state between runs, so the test undoes what it changed (see restore()). An application the
 * journey had to create is removed only on the demo server (docs/slides/demo/serve.py, POST /demo/reset); on the
 * normal dev setup it is moved to "withdrawn" instead, so it stays out of Ben's Saved and Applied lists.
 *
 * To refresh the README screenshots: SHOTS=1 npx playwright test full-journey
 */
import { expect, test, type APIRequestContext, type Page, type TestInfo } from "@playwright/test";
import path from "node:path";

const CV = path.join(__dirname, "fixtures", "cv_ben_synthetic.docx");
/** One fact's Confirm button ("Confirm solidworks"), not the "Confirm all N" button above the list. */
const ONE_CONFIRM = /^Confirm (?!all \d)/;

async function noSideScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

type Api = APIRequestContext;
const bearer = async (api: Api) => ({ Authorization: `Bearer ${(await (await api.post("/v1/auth/demo", { data: { user: "ben" } })).json()).access_token}` });

/** Statuses of Ben's applications by id, to put them back after the test. */
async function applicationStatuses(api: Api): Promise<Record<number, string>> {
  const res = await api.get("/v1/applications", { headers: await bearer(api) });
  expect(res.ok(), `GET /v1/applications: ${res.status()}`).toBeTruthy();
  const apps = await res.json();
  return Object.fromEntries(apps.map((a: { id: number; status: string }) => [a.id, a.status]));
}

/** How to walk an application back to the status it had, by its status now (the API's allowed moves). "saved" is
 * an application reopenWithdrawn() moved from withdrawn that the journey did not pick. */
const BACK: Record<string, Record<string, string[]>> = {
  applied: { saved: ["withdrawn", "saved"], withdrawn: ["withdrawn"], rejected: ["rejected"] },
  saved: { withdrawn: ["withdrawn"] },
};
/** Statuses the API lets move to "withdrawn" (TRANSITIONS in backend/app/services/applications.py). */
const CAN_WITHDRAW = ["saved", "applied", "interview", "offer"];

/**
 * Undo what the journey changed, even when it failed half way, and check every call worked.
 * - The CV facts it confirmed are deleted.
 * - An application Ben already had goes back to its old status. Its event log keeps the extra moves: the API
 *   never deletes events, and the list only shows the status.
 * - An application the journey created cannot be removed through the app's API (there is no
 *   DELETE /v1/applications/{id}). In order: (1) POST /demo/reset, which only the demo server
 *   (docs/slides/demo/serve.py) has and which puts the whole demo database back to its template; (2) otherwise
 *   PATCH it to "withdrawn" when the API allows that move, so it leaves Ben's Saved and Applied lists; (3)
 *   otherwise a console warning names it. The test does not fail on a leftover: the normal dev setup has no reset.
 */
async function restore(api: Api, before: Record<number, string>, factValues: string[]) {
  const headers = await bearer(api);
  const profileRes = await api.get("/v1/profile", { headers });
  expect(profileRes.ok(), `GET /v1/profile: ${profileRes.status()}`).toBeTruthy();
  for (const f of (await profileRes.json()).facts as { id: number; value: string }[]) {
    if (!factValues.includes(f.value)) continue;
    const res = await api.delete(`/v1/profile/facts/${f.id}`, { headers });
    expect(res.ok(), `DELETE fact ${f.id}: ${res.status()}`).toBeTruthy();
  }
  const created: number[] = [];
  for (const [key, now] of Object.entries(await applicationStatuses(api))) {
    const id = Number(key);
    const was = before[id];
    if (was === undefined) {
      created.push(id);
      continue;
    }
    if (now === was) continue;
    const steps = BACK[now]?.[was];
    expect(steps, `application ${id} is ${now}, was ${was}: no way back through the API`).toBeDefined();
    for (const status of steps!) {
      const res = await api.patch(`/v1/applications/${id}`, { headers, data: { status } });
      expect(res.ok(), `PATCH application ${id} -> ${status}: ${res.status()}`).toBeTruthy();
    }
  }
  if (created.length === 0) return;
  const reset = await api.post("/demo/reset");
  if (reset.ok()) return;
  const statuses = await applicationStatuses(api);
  for (const id of created) {
    if (!CAN_WITHDRAW.includes(statuses[id])) {
      console.warn(
        `full-journey left application ${id} (${statuses[id]}) for Ben: the API cannot delete it and ` +
          `POST /demo/reset answered ${reset.status()}. Re-seed the demo database, or run against docs/slides/demo/serve.py.`,
      );
      continue;
    }
    const res = await api.patch(`/v1/applications/${id}`, { headers, data: { status: "withdrawn" } });
    expect(res.ok(), `PATCH application ${id} -> withdrawn: ${res.status()}`).toBeTruthy();
  }
}

/**
 * On the normal dev setup restore() can only withdraw an application the journey created, and the API cannot move
 * withdrawn to applied, so a second run found Ben's strong matches all "Tracked as withdrawn" and failed. Move them
 * back to saved first (an allowed move) so the journey can mark one applied; restore() withdraws them again.
 */
async function reopenWithdrawn(api: Api, before: Record<number, string>) {
  const headers = await bearer(api);
  for (const [id, status] of Object.entries(before)) {
    if (status !== "withdrawn") continue;
    const res = await api.patch(`/v1/applications/${id}`, { headers, data: { status: "saved" } });
    expect(res.ok(), `PATCH application ${id} -> saved: ${res.status()}`).toBeTruthy();
  }
}

/** Only when SHOTS=1: save a README screenshot named after the step and the screen size. */
async function shot(page: Page, info: TestInfo, step: string) {
  if (!process.env.SHOTS) return;
  // Let toasts leave and panels finish sliding in, so the picture shows the screen and nothing else.
  await expect(page.getByTestId("toast")).toHaveCount(0, { timeout: 10_000 });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(__dirname, "..", "..", "docs", "screenshots", `journey-${step}-${info.project.name}.png`) });
}

test("journey: upload a CV, confirm facts, open a strong match, mark it applied", async ({ page, request }, info) => {
  const before = await applicationStatuses(request);
  const added: string[] = [];
  try {
    await reopenWithdrawn(request, before);
    await journey(page, info, added);
  } finally {
    await restore(request, before, added);
  }
});

async function journey(page: Page, info: TestInfo, added: string[]) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ben (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();

  // 1. Upload the CV. The facts it finds wait for review, nothing is trusted yet.
  await page.getByRole("link", { name: "Profile" }).click();
  // The profile can take a few seconds right after the desktop run restored Ben's facts.
  await expect(page.getByRole("heading", { name: "Your facts" })).toBeAttached({ timeout: 15_000 });
  await page.getByLabel("CV file").setInputFiles(CV);
  // Contact details are removed before any AI sees the text, and the page says so.
  await expect(page.getByText(/Read cv_ben_synthetic\.docx: \d+ facts to review\. Removed before AI: .*email/)).toBeVisible();
  // The removed items read as words ("1 postal code"), never as API keys ("1 postal_code").
  await expect(page.getByText(/Removed before AI: .*1 postal code/)).toBeVisible();
  await expect(page.getByText(/postal_code/)).toHaveCount(0);
  // The upload sheet (cleaning, then the facts found) closes onto the page's own review list.
  await page.getByTestId("cv-done").click();
  await expect(page.getByTestId("cv-sequence")).toHaveCount(0);
  const pending = page.getByTestId("pending-facts");
  await expect(pending).toBeVisible();
  await shot(page, info, "1-profile-review");
  await noSideScroll(page);
  // The "Add a fact" box and each Confirm button must be readable, not squeezed or clipped on a phone.
  const width = page.viewportSize()?.width ?? 0;
  for (const box of [page.getByLabel("Add a fact"), pending.getByRole("button", { name: ONE_CONFIRM }).first()]) {
    const b = (await box.boundingBox())!;
    expect(b.width).toBeGreaterThan(80);
    expect(b.x + b.width).toBeLessThanOrEqual(width);
  }

  // 2. Confirm what the CV says (one fact at a time), and remember what we added to undo it at the end.
  while ((await pending.count()) > 0 && (await pending.getByRole("button", { name: ONE_CONFIRM }).count()) > 0) {
    const button = pending.getByRole("button", { name: ONE_CONFIRM }).first();
    const label = (await button.getAttribute("aria-label")) ?? "";
    added.push(label.replace(/^Confirm /, ""));
    await button.click();
    await expect(page.getByTestId("toast").filter({ hasText: `Confirmed “${added.at(-1)}”` })).toBeVisible();
  }
  expect(added.length).toBeGreaterThan(0);
  await expect(pending).toHaveCount(0);

  // 3. The Radar has a strong match. Open one that is not applied yet.
  await page.getByRole("link", { name: "Radar" }).click();
  const strong = page.getByTestId("job-card").filter({ has: page.getByTestId("fit-label").filter({ hasText: "Strong" }) });
  await expect(strong.first()).toBeVisible();
  await shot(page, info, "2-radar");
  await noSideScroll(page);

  const drawer = page.getByRole("dialog");
  let title = "";
  for (let i = 0; i < (await strong.count()); i++) {
    await strong.nth(i).click();
    // The drawer loads the job first: wait until it shows either "Tracked as ..." or Save.
    await expect(drawer.getByTestId("tracked-status").or(drawer.getByTestId("save-job"))).toBeVisible();
    if (await drawer.getByTestId("mark-applied").isVisible()) {
      title = ((await drawer.getByRole("heading").first().textContent()) ?? "").trim();
      break;
    }
    await page.keyboard.press("Escape");
  }
  expect(title, "a strong match that is not applied yet").not.toBe("");

  // 4. Why it fits, in plain words, and the requirements.
  await expect(drawer.getByRole("heading", { name: "Why it fits" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  await shot(page, info, "3-why");

  // 5. Mark applied.
  await drawer.getByTestId("mark-applied").click();
  await expect(drawer.getByTestId("tracked-status")).toContainText("applied");
  await page.keyboard.press("Escape");

  // 6. It shows up under Applied in Applications.
  await page.getByRole("link", { name: "Applications" }).click();
  const appliedSection = page.locator("section", { has: page.getByRole("heading", { name: /^Applied \(/ }) });
  const row = appliedSection.locator("li", { has: page.getByRole("button", { name: title, exact: true }) }).first();
  await expect(row).toBeVisible();
  await shot(page, info, "4-applications");
  await noSideScroll(page);
}

test("smoke: every screen loads without side scroll, and the assistant works from the keyboard", async ({ page }, info) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();

  const screens: [string, string][] = [
    ["Radar", "Radar"],
    ["Check a job", "Check a job"],
    ["Applications", "Applications"],
    ["Profile", "Profile"],
    ["Lab", "Lab"],
  ];
  for (const [link, heading] of screens) {
    await page.getByRole("link", { name: link, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: heading, exact: true })).toBeVisible();
    await noSideScroll(page);
  }

  // Keyboard only: focus Ask, open it with Enter, close with Escape and land back on Ask.
  const ask = page.getByRole("button", { name: /Ask/ });
  await ask.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog").getByRole("heading", { name: "Assistant" })).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeVisible();
  await noSideScroll(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(ask).toBeFocused();
  if (info.project.name === "mobile-360") await expect(page.viewportSize()).toEqual({ width: 360, height: 780 });
});
