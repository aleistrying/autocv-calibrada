/**
 * Check a job (Playwright): the one smart input. Same setup as journey.spec.ts: API on :8000 with a seeded DB.
 * Paste text -> result; drop a .md file -> result; paste a link -> result (the link fetch is mocked at the
 * route level, so the test never touches the network); a bad file gets a plain error.
 */
import { expect, test, type Page } from "@playwright/test";

const posting =
  "Junior Data Analyst in Toronto, hybrid. Requirements: Python, SQL and a bachelor degree. Pay 60,000 CAD per year.";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue as Ana (demo)" }).click();
  await expect(page.getByRole("heading", { name: "Radar" })).toBeVisible();
  await page.goto("/check");
  await expect(page.getByTestId("intake-dropzone")).toBeVisible();
}

/** A real browser drop: the same DataTransfer the browser builds, fired as dragenter -> dragover -> drop. */
async function dropFile(page: Page, name: string, mime: string, content: string) {
  const dt = await page.evaluateHandle(
    ({ name, mime, content }) => {
      const d = new DataTransfer();
      d.items.add(new File([content], name, { type: mime }));
      return d;
    },
    { name, mime, content },
  );
  const zone = page.getByTestId("intake-dropzone");
  await zone.dispatchEvent("dragenter", { dataTransfer: dt });
  await zone.dispatchEvent("dragover", { dataTransfer: dt });
  await expect(page.getByTestId("intake-drop-overlay")).toBeVisible();
  await zone.dispatchEvent("drop", { dataTransfer: dt });
}

test("pasted text gets a private result card that can be fixed and saved", async ({ page }) => {
  await signIn(page);
  const box = page.getByTestId("intake-input");
  const score = page.getByTestId("intake-submit");
  await expect(page.getByText("Job title")).toHaveCount(0); // no title or company fields any more
  await box.fill("Too short");
  await expect(page.getByTestId("intake-hint")).toHaveText("41 more characters needed");
  await expect(score).toBeDisabled();

  await box.fill(`${posting} Ref ${Date.now()}.`);
  await score.click();
  await expect(page.getByTestId("intake-result")).toBeVisible();
  await expect(page.getByText("Private, source not verified.")).toBeVisible();
  // No title given anywhere: the intake makes a short one from the first sentence (the place is on the card).
  await expect(page.getByTestId("job-open")).toHaveText("Junior Data Analyst");
  await expect(score).toBeDisabled(); // the same text can't be sent twice by accident
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

  // The title and company were guessed; fix them.
  await page.getByTestId("intake-edit").click();
  const form = page.getByTestId("intake-edit-form");
  await form.getByLabel("Title").fill("Junior Data Analyst II");
  await form.getByLabel("Company").fill("Example Co");
  await page.getByTestId("intake-edit-save").click();
  await expect(page.getByTestId("job-open")).toHaveText("Junior Data Analyst II");
  await expect(page.getByTestId("job-card")).toContainText("Example Co");

  await page.getByTestId("job-card").click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("heading", { name: "Requirements" })).toBeVisible();
  await drawer.getByRole("button", { name: "Save" }).click();
  await expect(drawer.getByText("Tracked as")).toBeVisible();
});

test("a dropped Markdown file is read and scored at once", async ({ page }) => {
  await signIn(page);
  const md = `# Analytics Engineer\n\n**Company:** Example Transit Co (fictional)\n\n## Must have\n- **SQL** and *dbt*\n- Python\n\nRemote in Canada. Salary $85,000 a year. Ref ${Date.now()}.`;
  await dropFile(page, "posting.md", "text/markdown", md);
  await expect(page.getByTestId("intake-file-chip")).toContainText("posting.md");
  await expect(page.getByTestId("intake-result")).toBeVisible();
  await expect(page.getByTestId("job-open")).toHaveText("Analytics Engineer");
  await expect(page.getByTestId("job-card")).toContainText("Example Transit Co (fictional)");
  await expect(page.getByText("Read from Markdown file.")).toBeVisible();
});

test("a pasted link switches to link mode and gets a result", async ({ page }) => {
  await signIn(page);
  // The API's link fetcher is replaced at the route level: no network in tests. The backend's own fetch
  // rules (SSRF guard, redirects, size cap) are covered by tests/unit/test_intake.py with a fake fetcher.
  const postingText = posting;
  await page.route("**/v1/analyze/source", async (route) => {
    const body = route.request().postData() ?? "";
    expect(body).toContain('name="url"');
    expect(body).toContain("https://jobs.lever.co/northwind/42");
    const posting = {
      id: 999001, scope: "private", source: "private", url: "https://jobs.lever.co/northwind/42", title: "Junior Data Analyst",
      company: "Northwind Example Co", location_text: null, city: "Toronto", province: "ON", work_mode: "hybrid",
      salary_min: 60000, salary_max: 70000, salary_currency: "CAD", salary_unit: "year", published_at: null,
      deadline: null, status: "active", last_seen: new Date().toISOString(), description: postingText, requirements: null,
    };
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        posting,
        match: {
          posting_id: 999001, fit: 0.8, fit_label: "strong", eligibility: "PASS", gates: [], active_scorer: "weighted",
          reasons: [{ text: "Skills match: SQL, Python.", source: "posting", quote: null }], scorers: [], coverage: 1,
          missing_skills: [], explanations: [], scorer_version: "test",
        },
        source_kind: "url", truncated: false, chars: postingText.length,
      }),
    });
  });
  await page.getByTestId("intake-input").fill("https://jobs.lever.co/northwind/42");
  await expect(page.getByTestId("intake-url-mode")).toHaveText("Link · jobs.lever.co");
  await page.getByTestId("intake-submit").click();
  await expect(page.getByTestId("job-open")).toHaveText("Junior Data Analyst");
  await expect(page.getByText("Read from link.")).toBeVisible();
});

test("an image or a LinkedIn link gets a plain error with a way forward", async ({ page }) => {
  await signIn(page);
  await dropFile(page, "shot.png", "image/png", "not really a png");
  await expect(page.getByTestId("intake-error")).toContainText("Images can't be read yet");
  await expect(page.getByTestId("intake-error-action")).toHaveText("Choose another file");

  await page.getByTestId("intake-file-remove").click();
  await page.getByTestId("intake-input").fill("https://www.linkedin.com/jobs/view/123");
  await page.getByTestId("intake-submit").click();
  await expect(page.getByTestId("intake-error")).toContainText("Paste the text instead");
  await page.getByTestId("intake-error-action").click();
  await expect(page.getByTestId("intake-input")).toBeFocused();
  await expect(page.getByTestId("intake-input")).toHaveValue("");
});

test("a job off the user's target titles says so with an amber 'lower' mark, never a green check", async ({ page }) => {
  await signIn(page);
  await page.getByTestId("intake-input").fill(
    `Office Coordinator at Example Logistics (fictional), Toronto, ON. On-site.\nRequirements: Excel, scheduling, customer service. High school diploma. 2+ years of experience. Ref ${Date.now()}.`,
  );
  await page.getByTestId("intake-submit").click();
  await expect(page.getByTestId("intake-result")).toBeVisible();
  const reason = page.getByTestId("reason-chip").filter({ hasText: "Not like your target titles." });
  await expect(reason).toHaveAttribute("data-kind", "lower");
  await expect(page.locator('[data-testid="reason-chip"][data-kind="ok"]').filter({ hasText: "target titles" })).toHaveCount(0);
});
