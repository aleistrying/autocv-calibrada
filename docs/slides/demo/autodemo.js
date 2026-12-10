/* Auto demo: drives the real AutoCV app by itself, as Ana, with a visible fake mouse pointer.

   Load it INTO the app's page (same origin), then call `AutoDemo.start(options)`:
     - the deck's "Live demo" slide injects it into its app iframe (docs/slides/deck.html, "Live demo" block);
     - docs/slides/demo/record.py injects it with Playwright to record the backup video.
   It clicks real buttons and types into real inputs, so every screen is the app's own output from the
   fake providers; nothing on screen is mocked.

   Stops: 0 = signed in on Radar, k = the end of step k (1..4). The four steps match the slide's cards:
     1. A short feed, 3 reasons   Radar: capped feed, three reasons per card, what was hidden
     2. "Unknown" asks you        Check a job: a licence the CV never mentions is UNKNOWN and the job asks;
                                  Ana answers in her Profile; the same job scored again is Eligible
     3. Answers show their source Assistant: answer, the tool it used and why, its sources with quotes
     4. Saved only on Approve     Assistant proposes "save"; Applications stays empty until Approve

   options:
     mode: "step" (default; waits at every stop for next()) or "play" (dwells STOP_DWELL_MS at each stop)
     upTo: fast-forward silently to stop k first (used by "back a step": the deck reloads the app,
           resets the data and replays steps 1..k without showing them)
     reset: POST /demo/reset first (served by serve.py), default true
     exitAtEnd: resolve start() after stop 4 (record.py); otherwise it idles at stop 4 until stop()
     onState({stop, running, step, paused}) after every change; shot(name) awaited at key moments
   Controls: next() runs the next step (or finishes the running one at once), pause(on?), stop().

   The app's frontend may be redesigned: every selector and visible text this script relies on is in
   SEL and TEXT below, so a redesign means editing that block only. Prefer roles, labels, visible text and
   data-testid. The posting in step 2 is invented for the demo. */
(function () {
  if (window.AutoDemo) return;

  /* ---------- what the script needs from the app (edit here after a UI change) ----------
     Each SEL entry lists selectors in order of preference: the data-testids of the redesigned UI
     (PR #50, feat/frontend-ui-refresh) first, then what the current UI on main offers. The first one that
     matches a visible element wins, so the script runs on both. TEXT is visible copy, used only where no
     testid exists (navigation, page copy) or as the last fallback. */
  const SEL = {
    loginAna: ['[data-testid="login-ana"]'],
    jobCard: ['[data-testid="job-card"]'],                       // carries data-posting-id in #50
    jobOpen: ['[data-testid="job-open"]', "h2 button", "button"], // inside a card
    fitLabel: ['[data-testid="fit-label"]'],
    reasons: ['[data-testid="reason-chip"]', 'ul:not([aria-label="Not checked yet"]) > li'],
    unknownChip: ['[data-testid="unknown-chip"]', 'ul[aria-label="Not checked yet"] > li'],   // data-gate in #50
    drawer: ['[data-testid="job-drawer"]', '[role="dialog"]'],
    unknownQuestion: ['[data-testid="unknown-question"]'],      // data-gate in #50
    answerYes: ['[data-testid="unknown-answer-yes"]'],
    answerResult: ['[data-testid="unknown-answer-result"]'],
    askOpen: ['[data-testid="ask-open"]'],
    sheet: ['[data-testid="assistant-sheet"]', '[role="dialog"]'],
    suggestion: ['[data-testid="assistant-suggestion"]'],
    input: ['[data-testid="assistant-input"]', "#assistant-q"],
    send: ['[data-testid="assistant-send"]', 'form button[type="submit"]'],
    answer: ['[data-testid="assistant-answer"]'],
    toolChip: ['[data-testid="tool-chip"]'],
    sourceChip: ['[data-testid="source-chip"]'],                // carries data-posting-id in #50
    proposal: ['[data-testid="proposed-action"]', '[role="region"][aria-label="Proposed action"]'],
    approve: ['[data-testid="approve-button"]'],
    actionResult: ['[data-testid="action-result"]', '[role="status"]'],
    dialog: ['[role="dialog"]'],
    mainNav: ['nav[aria-label="Main"] a', "nav a", "header a"],
    feedSummary: ['[data-testid="feed-summary"]', "main header p"],   // "... jobs checked ..."
    intakeInput: ['[data-testid="intake-input"]'],              // Check a job: one box, no title/company (intake rebuild)
    intakeSubmit: ['[data-testid="intake-submit"]'],
    feedHidden: ['[data-testid="feed-hidden"]'],
    application: ['[data-testid^="application-"]', "main section"],
    closeJob: ['[data-testid="job-drawer"] button[aria-label^="Close"]', 'button[aria-label="Close job details"]'],
    closeAssistant: ['[data-testid="assistant-sheet"] button[aria-label^="Close"]', 'button[aria-label="Close assistant"]'],
  };
  const TEXT = {
    demoLogin: "Continue as Ana",       // fallback for SEL.loginAna (the login card on main)
    demoSectionAna: "Ana",              // fallback for SEL.loginAna in a "Try the demo" section (login redesign)
    jobsChecked: "jobs checked",        // Radar subtitle
    hidden: "Hidden",                   // Radar footnote with hidden counts
    whyHeading: "Why this match",       // drawer section heading (fallback for reasons in the drawer)
    gatesHeading: "Requirements check", // drawer section heading (fallback for the question)
    gateQuestion: "do you hold",        // the licence gate's question ("Needs your answer: do you hold PMP?")
    needsAnswer: "Needs your answer",   // eligibility chip for UNKNOWN (fallback)
    eligible: "Eligible",
    navRadar: "Radar", navCheck: "Check a job", navProfile: "Profile", navApps: "Applications",
    labelTitle: "Job title", labelCompany: "Company", labelText: "Job description",
    scoreButton: "Score this job",
    labelKind: "Kind", labelFact: "Add a fact", addButton: "Add",
    askButton: "Ask",                   // fallback for SEL.askOpen and SEL.send
    example: "Which jobs match me in Ottawa?",  // fallback for SEL.suggestion
    sources: "Sources",
    approve: "Approve",
    appsEmpty: "Nothing tracked yet",
  };
  const TOKEN_KEY = "calibrada.token";  // where the app keeps the JWT (frontend/src/api/client.ts)

  const STEPS = ["Signing in as Ana", "A short feed, 3 reasons", "“Unknown” asks you",
    "Answers show their source", "Saved only on Approve"];
  const POSTING = {
    title: "Field Data Analyst",
    company: "Ottawa Example Agency (fictional)",
    text: [
      "Field Data Analyst",
      "Ottawa, ON (hybrid)",
      "We are looking for a data analyst with 3+ years of experience in SQL and Power BI.",
      "You will visit regional offices across eastern Ontario.",
      "Must hold Class G driver's licence",
      "Salary $75,000 - $85,000 a year.",
    ].join("\n"),
  };
  const ANSWER = "Class G driver's licence";
  const STOP_LINES = ["Ana's feed: ready", "Short feed, every job explained", "Asked once, answered, now Eligible",
    "Every answer shows its source", "Saved only after Approve"];
  const ASK_SAVE = "Save the Insurance Data Analyst job";
  const SAVED_JOB = "Insurance Data Analyst";
  const HOLD_MS = 5000;        // minimum time a highlight stays on screen (step mode)
  const HOLD_MIN_MS = 1200;   // a press during a hold shortens it, never below this
  const HOLD_PLAY_MS = 4500;   // same, in play-through mode
  const STOP_DWELL_MS = 4500;  // play-through: pause at the end of each step

  let opts = {}, aborted = false, running = false, paused = false, fast = false, finishStep = false, hurry = false;
  let stopNo = -1, stepNo = 0, advance = null, lastScore = 0, answered = null;
  const ui = {};

  /* ---------- timing and lookup ---------- */
  class Aborted extends Error {}
  const tick = (ms) => new Promise((r) => setTimeout(r, ms));
  const quick = () => fast || finishStep;
  /* Waits `ms` of UNPAUSED time; skipped when fast-forwarding. */
  async function sleep(ms) {
    let left = quick() ? 0 : ms;
    for (;;) {
      if (aborted) throw new Aborted();
      if (left <= 0 && !paused) return;
      await tick(paused ? 80 : Math.min(left, 50));
      if (!paused) left -= 50;
      if (quick()) left = 0;
    }
  }
  let lastError = null, stage = "start";   // why the last run failed ({stage, message}), for the deck
  async function waitFor(fn, what, timeout = 20000) {
    let waited = 0;
    for (;;) {
      if (aborted) throw new Aborted();
      const v = !paused && fn();
      if (v) return v;
      if (waited > timeout) throw new Error("auto demo: timed out waiting for " + what);
      await tick(80);
      if (!paused) waited += 80;
    }
  }
  const visible = (el) => !!el && el.getClientRects().length > 0;
  const all = (sel, root = document) => [...root.querySelectorAll(sel)].filter(visible);
  const withText = (sel, text, root) => all(sel, root).find((el) => !text || el.textContent.includes(text));
  const need = (sel, text, root, timeout) => waitFor(() => withText(sel, text, root), `${sel} "${text || ""}"`, timeout);
  /* The form control inside (or pointed to by) the label whose text starts with `text`. */
  const field = (text, kind = "input,textarea,select") => waitFor(() => {
    const l = all("label").find((x) => x.textContent.trim().startsWith(text));
    return l && (l.querySelector(kind) || (l.htmlFor && document.getElementById(l.htmlFor)));
  }, `field "${text}"`);
  /* The section under a heading with this text (heading's closest section, else its parent). */
  const sectionOf = (text, root) => {
    const h = all("h1,h2,h3,h4", root).find((x) => x.textContent.trim().startsWith(text));
    return h && (h.closest("section") || h.parentElement);
  };
  /* A button whose visible label starts with `text`, ignoring a leading icon or emoji ("💬 Ask"). */
  const label = (el) => el.textContent.replace(/^[^\p{L}\p{N}]+/u, "").trim();
  const button = (text, root) => all("button", root).find((b) => label(b).startsWith(text));
  const needButton = (text, root) => waitFor(() => button(text, root), `button "${text}"`);
  const nav = (text) => needQ("mainNav", undefined, text);
  /* First visible element for a SEL entry (selectors tried in order), optionally containing `text`. */
  const q = (name, root, text) => {
    for (const sel of SEL[name]) { const el = withText(sel, text, root); if (el) return el; }
    return undefined;
  };
  const qAll = (name, root) => { for (const sel of SEL[name]) { const els = all(sel, root); if (els.length) return els; } return []; };
  const needQ = (name, root, text, timeout) => waitFor(() => q(name, root, text), `${name}${text ? ` "${text}"` : ""}`, timeout);
  const dialog = () => q("dialog");

  /* ---------- overlay: pointer, ripple, highlight box, caption ---------- */
  function mountOverlay() {
    if (ui.root && document.body.contains(ui.root)) return;
    const css = `
#ad-root{position:fixed;inset:0;pointer-events:none;z-index:2147483647;font-family:Inter,system-ui,sans-serif}
#ad-root.ff #ad-ptr,#ad-root.ff #ad-box{visibility:hidden}
#ad-ptr{position:absolute;left:0;top:0;width:34px;height:34px;transition:transform 700ms cubic-bezier(.45,0,.2,1);
  filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
#ad-ptr.press svg{transform:scale(.86);transform-origin:4px 3px;transition:transform 90ms}
.ad-ripple{position:absolute;width:48px;height:48px;margin:-24px 0 0 -24px;border-radius:50%;
  border:3px solid #E8A33D;background:rgba(232,163,61,.25);animation:ad-rip 650ms ease-out forwards}
@keyframes ad-rip{from{transform:scale(.2);opacity:1}to{transform:scale(1.6);opacity:0}}
#ad-box{position:absolute;border:4px solid #E8A33D;border-radius:12px;
  opacity:0;transition:opacity 250ms, left 350ms, top 350ms, width 350ms, height 350ms}
#ad-box.on{opacity:1}
.ad-dim{position:absolute;background:var(--scrim,rgba(31,27,22,.45));opacity:0;transition:opacity 250ms}
.ad-dim.on{opacity:1}
#ad-root.ff .ad-dim{visibility:hidden}
#ad-cap{position:absolute;left:50%;bottom:20px;transform:translateX(-50%);max-width:min(760px,90vw);
  background:#1B2A41;color:#fff;border-radius:14px;padding:10px 20px;box-shadow:0 8px 24px rgba(0,0,0,.3);
  display:flex;gap:14px;align-items:center;opacity:0;transition:opacity 250ms}
#ad-cap.on{opacity:1}
#ad-cap .n{flex:none;width:38px;height:38px;border-radius:50%;background:#E8A33D;color:#1B2A41;font-weight:800;
  display:grid;place-items:center;font-size:20px}
#ad-cap b{display:block;font-size:16px;color:#F3C77E;font-weight:700}
#ad-cap span{display:block;font-size:24px;line-height:1.2;font-weight:700;margin-top:2px}
#ad-cap .hint{font-size:14px;color:#C9D2DE;font-weight:600;margin-top:3px}
#ad-pause{position:absolute;right:22px;top:76px;background:#1B2A41;color:#fff;border-radius:999px;padding:10px 18px;
  font-weight:800;font-size:18px;display:none;box-shadow:0 6px 18px rgba(0,0,0,.3)}
#ad-root.paused #ad-pause{display:block}
@media (prefers-reduced-motion: reduce){#ad-ptr,#ad-box{transition:none}.ad-ripple{animation-duration:1ms}}`;
    ui.root = document.createElement("div");
    ui.root.id = "ad-root";
    ui.root.setAttribute("aria-hidden", "true");
    ui.root.innerHTML = `<style>${css}</style><div class="ad-dim"></div><div class="ad-dim"></div><div class="ad-dim"></div><div class="ad-dim"></div><div id="ad-box"></div><div id="ad-pause">❚❚ Paused</div>
<div id="ad-cap"><div class="n"></div><div><b></b><span></span><div class="hint"></div></div></div>
<div id="ad-ptr"><svg width="34" height="34" viewBox="0 0 30 30"><path d="M4 3 L4 24 L9.5 18.8 L13.2 27 L17 25.3 L13.4 17.3 L21 17.3 Z"
 fill="#fff" stroke="#1B2A41" stroke-width="2" stroke-linejoin="round"/></svg></div>`;
    document.body.appendChild(ui.root);
    ui.ptr = ui.root.querySelector("#ad-ptr");
    ui.box = ui.root.querySelector("#ad-box");
    ui.dims = [...ui.root.querySelectorAll(".ad-dim")];
    ui.cap = ui.root.querySelector("#ad-cap");
    ui.x = innerWidth * 0.6; ui.y = innerHeight * 0.55;
    ui.ptr.style.transform = `translate(${ui.x}px,${ui.y}px)`;
    ui.pad = document.body.style.paddingBottom;
    document.body.style.paddingBottom = "220px";   // room for the last card to scroll above the caption
  }
  function unmountOverlay() {
    if (ui.root) { ui.root.remove(); document.body.style.paddingBottom = ui.pad || ""; }
    ui.root = null;
  }

  /* Caption: small step title, then ONE short line (8 words at most), large. */
  function caption(n, line, hint = "") {
    const num = ui.cap.querySelector(".n");
    num.textContent = n ? String(n) : "";
    num.style.display = n ? "" : "none";
    ui.cap.querySelector("b").textContent = n ? STEPS[n] : "Auto demo";
    ui.cap.querySelector("span").textContent = line;
    ui.cap.querySelector(".hint").textContent = hint;
    ui.cap.classList.add("on");
    placeCaption();
  }
  // Manual mode: a new line while the demo works says so, so a press that has to wait does not look ignored.
  const say = (line) => { if (!fast) caption(stepNo, line, opts.mode === "click" ? "Working…" : ""); };
  /* The element(s) the viewer should be looking at: the caption keeps out of their way. */
  const setFocus = (els) => { ui.focus = [].concat(els).filter(Boolean); };
  function focusRect() {
    const rs = (ui.focus || []).filter((e) => e.isConnected && visible(e)).map((e) => e.getBoundingClientRect());
    if (!rs.length) return null;
    return { left: Math.min(...rs.map((r) => r.left)), top: Math.min(...rs.map((r) => r.top)),
      right: Math.max(...rs.map((r) => r.right)), bottom: Math.max(...rs.map((r) => r.bottom)) };
  }
  const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  /* With a side sheet open: the free space on its left. Otherwise bottom-centre, unless that covers the element
     in focus; then the bottom corner on the side away from it; then the top of the app. */
  function placeCaption() {
    const d = dialog() && dialog().getBoundingClientRect();
    const s = ui.cap.style;
    const at = (o) => Object.assign(s, { top: "", bottom: "20px", left: "50%", right: "", transform: "translateX(-50%)", maxWidth: "" }, o);
    if (d && d.left > 360) { at({ left: "24px", transform: "none", maxWidth: d.left - 48 + "px" }); return; }
    at({});
    const f = focusRect();
    if (!f) return;
    const away = (f.left + f.right) / 2 > innerWidth / 2 ? { left: "24px", transform: "none" } : { left: "auto", right: "24px", transform: "none" };
    for (const o of [{}, away, { top: "16px", bottom: "auto" }]) {
      at(o);
      if (!overlaps(ui.cap.getBoundingClientRect(), f)) return;
    }
  }

  async function scrollTo(el) {
    placeCaption();
    const r = el.getBoundingClientRect();
    const inSheet = !!el.closest(SEL.dialog[0]);
    if (r.top < 70 || r.bottom > innerHeight - (inSheet ? 20 : 150)) {
      el.scrollIntoView({ block: "center", behavior: quick() ? "auto" : "smooth" });
      // Wait until the smooth scroll has really finished (the element stops moving), at most 2 s.
      let last = null;
      for (let t = 0; t < 25; t++) {
        await sleep(80);
        const y = el.getBoundingClientRect().top;
        if (last !== null && Math.abs(y - last) < 0.5) break;
        last = y;
      }
    }
  }
  async function moveTo(el, dx = 0.5, dy = 0.5) {
    if (fast) return;
    setFocus(el);
    await scrollTo(el);
    const r = el.getBoundingClientRect();
    const x = r.left + Math.min(r.width * dx, 160), y = r.top + r.height * dy;
    const ms = quick() ? 0 : Math.round(Math.min(900, 320 + Math.hypot(x - ui.x, y - ui.y) * 0.6));
    ui.ptr.style.transitionDuration = ms + "ms";
    ui.ptr.style.transform = `translate(${x - 4}px,${y - 3}px)`;
    ui.x = x; ui.y = y;
    await sleep(ms + 60);
  }
  async function click(el, dx, dy) {
    await moveTo(el, dx, dy);
    if (!quick()) {
      ui.ptr.classList.add("press");
      const rip = document.createElement("div");
      rip.className = "ad-ripple";
      rip.style.left = ui.x + "px"; rip.style.top = ui.y + "px";
      ui.root.appendChild(rip);
      setTimeout(() => rip.remove(), 900);
      await sleep(120);
      ui.ptr.classList.remove("press");
    }
    el.click();
    await sleep(250);
  }
  /* Highlight one or more elements (their union) and hold long enough to read. */
  async function spot(els, hold = HOLD_MS, pad = 6) {
    els = [].concat(els).filter(Boolean);
    if (!els.length || quick()) return;
    setFocus(els);
    await scrollTo(els[0]);
    placeCaption();
    const rs = els.map((e) => e.getBoundingClientRect());
    const l = Math.min(...rs.map((r) => r.left)) - pad, t = Math.min(...rs.map((r) => r.top)) - pad;
    const R = Math.max(...rs.map((r) => r.right)) + pad, B = Math.max(...rs.map((r) => r.bottom)) + pad;
    Object.assign(ui.box.style, { left: l + "px", top: t + "px", width: R - l + "px", height: B - t + "px" });
    ui.box.classList.add("on");
    // The page around the highlight is dimmed by four plain panels (not one huge box-shadow, which browser
    // extensions that restyle pages, such as dark-mode ones, can drop).
    const W = innerWidth, H = innerHeight, rects = [[0, 0, W, Math.max(0, t)], [0, B, W, Math.max(0, H - B)],
      [0, t, Math.max(0, l), B - t], [R, t, Math.max(0, W - R), B - t]];
    ui.dims.forEach((d, i) => { const [x, y, w, h] = rects[i];
      Object.assign(d.style, { left: x + "px", top: y + "px", width: w + "px", height: h + "px" }); d.classList.add("on"); });
    // Hold to read. A press (→ or Next) during the hold moves on to the next highlight sooner, but every highlight
    // still shows for at least HOLD_MIN_MS: a press never skips one.
    if (opts.mode === "click") {
      // Click mode: every highlight is its own press. It stays until → (at least half a second, so a double press
      // cannot skip one); a press made while the demo was busy clicking or loading does not count.
      hurry = false;
      const hint = ui.cap.querySelector(".hint");
      hint.textContent = "Press → to continue";
      for (let waited = 0; !(hurry && waited >= 500); waited += 100) await sleep(100);
      hurry = false;
      hint.textContent = "Working…";   // the demo is clicking or waiting on the app; → counts again at the next highlight
      return;
    }
    const total = Math.max(hold, opts.mode === "play" ? HOLD_PLAY_MS : HOLD_MS);
    hurry = false;
    for (let waited = 0; waited < total; waited += 100) {
      await sleep(100);
      if (hurry && waited >= HOLD_MIN_MS) break;
    }
    hurry = false;
  }
  const unspot = () => { ui.box.classList.remove("on"); ui.dims.forEach((d) => d.classList.remove("on")); };

  /* React-controlled inputs: set through the native setter, then fire the event React listens to. */
  function setValue(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : el instanceof HTMLSelectElement ? HTMLSelectElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
  }
  async function type(el, text, perChar = 45) {
    await click(el);
    el.focus({ preventScroll: true });
    if (quick()) { setValue(el, text); return; }
    for (let k = 1; k <= text.length; k++) { setValue(el, text.slice(0, k)); await sleep(perChar); }
  }
  async function paste(el, text) {
    await click(el);
    el.focus({ preventScroll: true });
    setValue(el, text);
    await sleep(400);
  }
  async function shot(name) { if (opts.shot && !quick()) await opts.shot(name); }
  function report() {
    if (opts.onState) try {
      opts.onState({ stop: stopNo, running: running && advance === null, step: stepNo, paused });
    } catch { /* deck gone */ }
  }

  async function closeDialog(name) {
    const b = q(name);
    if (b) await click(b);
    else if (dialog()) dialog().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await waitFor(() => !dialog(), "dialog to close", 5000);
    await sleep(300);
  }
  const openCard = async (card) => { await click(q("jobOpen", card), 0.3); return needQ("drawer"); };

  /* ---------- the walkthrough ---------- */
  async function signIn() {
    stepNo = 0;
    if (!fast) caption(0, "Signing in as Ana", "Synthetic user · fake AI · offline");
    if (opts.reset !== false) {
      const r = await fetch("/demo/reset", { method: "POST" }).catch(() => null);
      if (!r || !r.ok) console.warn("auto demo: /demo/reset is not available (not served by serve.py); data not reset");
    }
    // Sign out only an app that is signed in. The app's logout clears its whole query cache, and clearing it
    // while the login card is still fetching its sign-in options (/v1/auth/config, slow right after the API
    // starts) silently cancels that request: the card then shows "Loading…" forever. The deck reloads the
    // app signed out, so in the deck there is nothing to sign out.
    const signedIn = !!localStorage.getItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
    if (signedIn) window.dispatchEvent(new Event("calibrada:logout"));
    stage = "signin";
    const ana = await waitFor(() => q("loginAna") || button(TEXT.demoLogin)
      || all('[data-testid="demo-section"] button').find((x) => /\bAna\b/.test(x.textContent)),
      "the demo sign-in button (the app's login card did not load)", 15000);
    await sleep(600);
    await click(ana);
    await needQ("jobCard");
    stage = "demo";
    await sleep(500);
  }

  async function step1() {
    say("Every job checked, every day");
    const sub = await needQ("feedSummary", undefined, TEXT.jobsChecked);
    await moveTo(sub, 0.4);
    say(sub.textContent.split("·").map((x) => x.trim()).find((x) => x.includes(TEXT.jobsChecked)) || "Every job checked");
    await spot(sub);
    const cards = qAll("jobCard");
    say(`Only ${cards.length} made the feed`);
    await spot(cards.slice(0, 2));
    const card = cards.find((c) => !q("unknownChip", c)) || cards[0];
    const reasons = qAll("reasons", card);
    say("Three plain reasons per job");
    await moveTo(reasons[0], 0.3);
    await spot(reasons.slice(0, 3));
    await shot("1-feed");
    const hidden = q("feedHidden") || withText("main p", TEXT.hidden);
    if (hidden) { say("Weak and blocked jobs stay hidden"); await moveTo(hidden, 0.3); await spot(hidden); }
    unspot();
    say("Each reason quotes where it came from");
    const drawer = await openCard(card);
    await sleep(500);
    const why = sectionOf(TEXT.whyHeading, drawer);
    const chips = all(SEL.reasons[0], drawer);      // #50 reason chips; else the "Why this match" list
    await spot(chips.length ? chips.slice(0, 3) : (why && all("ol,ul", why)[0]) || why || drawer);
    await shot("1-reasons");
    unspot();
    await closeDialog("closeJob");
  }

  /* The licence (or other) gate question in an open drawer: the #50 question block, else the gate row. */
  const gateQuestion = (drawer) => q("unknownQuestion", drawer) || (() => {
    const sec = sectionOf(TEXT.gatesHeading, drawer);
    return sec && all("li", sec).find((li) => li.textContent.includes(TEXT.gateQuestion));
  })();

  async function step2() {
    const card = await waitFor(() => qAll("jobCard").find((c) => q("unknownChip", c)), "a job with an unknown", 5000)
      .catch((e) => { if (e instanceof Aborted) throw e; return null; });
    if (!card) return step2Pasted();     // demo database without the demo posting (seed_demo.py)
    say("One job needs Ana's answer");
    const chip = q("unknownChip", card);
    await moveTo(chip);
    await spot(card);
    say("Not blocked: the job asks her");
    await spot(chip);
    await shot("2-unknown");
    unspot();
    say("The question quotes the posting");
    const id = card.dataset.postingId;
    const drawer = await openCard(card);
    const question = await waitFor(() => gateQuestion(drawer), "the gate question");
    await moveTo(question, 0.4);
    await spot(question);
    await shot("2-question");
    unspot();
    const yes = q("answerYes", drawer);
    if (yes) {                                       // #50: answer right in the drawer
      say("She answers right here: yes");
      await click(yes);
      // The answer saves a fact; the job is rescored and the question may disappear before its result shows.
      await waitFor(() => q("answerResult", drawer) || !q("unknownQuestion", drawer), "the answer to register", 10000);
      const result = q("answerResult", drawer);
      if (result) { say("Saved to her profile, once"); await spot(result); }
      const chip = await waitFor(() => withText("span", TEXT.eligible, drawer), "Eligible in the drawer", 10000)
        .catch((e) => { if (e instanceof Aborted) throw e; return null; });
      if (chip) { say("Answered once: now Eligible"); await moveTo(chip); await spot(chip); await shot("2-answered-drawer"); }
      unspot();
      await closeDialog("closeJob");
    } else {
      // UI before #50: the answer is a confirmed fact in her Profile, then the feed is rescored.
      const held = (question.textContent.match(/do you hold (.+?)\?/) || [])[1] || "PMP";
      await closeDialog("closeJob");
      say("She answers once, in her Profile");
      await addFact("licence", held);
      await click(await nav(TEXT.navRadar));
    }
    say("Back on Radar: now Eligible");
    const again = await waitFor(() => qAll("jobCard").find((c) => (id ? c.dataset.postingId === id : true)
      && c.textContent.includes(card.querySelector("h2, h3")?.textContent || "") && !q("unknownChip", c)), "the answered job", 15000);
    answered = again;
    const ok = withText("span", TEXT.eligible, again) || again;
    await moveTo(ok);
    await spot(again);
    await shot("2-answered");
    unspot();
  }

  async function addFact(kindValue, value) {
    await click(await nav(TEXT.navProfile));
    const kind = await field(TEXT.labelKind, "select");
    await click(kind);
    setValue(kind, kindValue);
    await sleep(500);
    await type(await field(TEXT.labelFact), value, 40);
    await click(await waitFor(() => all("button", kind.closest("form")).find((b) => b.textContent.trim() === TEXT.addButton && !b.disabled), "Add button"));
    await need("li", value, undefined, 10000);
    await sleep(600);
  }

  async function scorePosting(typed) {
    await click(await nav(TEXT.navCheck));
    await sleep(300);
    const box = q("intakeInput");
    if (box) {
      // Intake rebuild: one box; the title and company are guessed from the text.
      await paste(box, POSTING.title + " at " + POSTING.company + "\n\n" + POSTING.text);
    } else {
      const t = await field(TEXT.labelTitle), c = await field(TEXT.labelCompany);
      if (typed) { await type(t, POSTING.title, 30); await type(c, POSTING.company, 20); }
      else { setValue(t, POSTING.title); setValue(c, POSTING.company); }
      await paste(await field(TEXT.labelText, "textarea"), POSTING.text);
    }
    // The API names a pasted posting by text hash + the current SECOND, so the same text scored twice
    // within one second fails with a 500 (backend/app/services/jobs.py). Keep the two scorings apart.
    const gap = 1200 - (Date.now() - lastScore);
    if (gap > 0) await tick(gap);
    lastScore = Date.now();
    await click(q("intakeSubmit") || await needButton(TEXT.scoreButton));
    await sleep(300);
    return needQ("jobCard");
  }

  /* Fallback for step 2 when the feed has no unknown: score a pasted posting that needs a licence. */
  async function step2Pasted() {
    say("A job she found elsewhere");
    const card = await scorePosting(true);
    await sleep(400);
    say("Licence not in her CV: UNKNOWN");
    const chip = q("unknownChip", card) || withText("span", TEXT.needsAnswer, card);
    await moveTo(chip);
    await spot(card);
    await shot("2-unknown");
    unspot();
    say("The question quotes the posting");
    const drawer = await openCard(card);
    const question = await waitFor(() => gateQuestion(drawer), "the gate question");
    await moveTo(question, 0.4);
    await spot(question);
    await shot("2-question");
    unspot();
    await closeDialog("closeJob");
    say("She answers once, in her Profile");
    await addFact("licence", ANSWER);
    say("Same job again: now Eligible");
    const card2 = await scorePosting(false);
    await sleep(400);
    answered = card2;
    const ok = withText("span", TEXT.eligible, card2) || card2;
    await moveTo(ok);
    await spot(card2);
    await shot("2-answered");
    unspot();
  }

  async function openAssistant() {
    await click(await waitFor(() => q("askOpen") || button(TEXT.askButton, document.querySelector("header")), "Ask button"));
    return needQ("sheet");
  }
  const sendButton = (sheet) => q("send", sheet) || all("button", sheet).find((b) => label(b) === TEXT.askButton);

  async function step3() {
    say("She asks the assistant");
    const sheet = await openAssistant();
    // The suggestion button asks at once (it fills the box and sends), so there is no Ask click after it.
    await click(await waitFor(() => q("suggestion", sheet) || withText("button", TEXT.example, sheet), "a suggestion"));
    const ans = await needQ("answer");
    await sleep(500);
    say("Answer from her own matches");
    await spot(ans);
    say("It names the tool, and why");
    const tool = q("toolChip");
    await moveTo(tool, 0.2);
    await spot(tool);
    say("Every source, with its quote");
    const chips = qAll("sourceChip", sheet);
    const src = sectionOf(TEXT.sources, sheet);
    await spot(chips.length ? chips.slice(0, 2) : src && [all("h1,h2,h3,h4", src)[0], all("li", src)[0]]);
    await shot("3-sources");
    unspot();
    const first = chips[0] || (src && all("button", src)[0]);
    if (first) {
      say("Click a source: that job opens");
      await click(first, 0.3);
      await waitFor(() => q("drawer") && (q("reasons", q("drawer")) || sectionOf(TEXT.whyHeading, q("drawer"))), "job drawer", 8000);
      await sleep(2200);
      await closeDialog("closeJob");
      // Back to the answer (the sheet keeps it), so stop 3 holds on the answer with its sources in view.
      say("Back to the answer and its sources");
      const again = await openAssistant();
      await needQ("answer", again);
      await sleep(300);
    }
  }

  async function step4() {
    if (q("sheet")) await closeDialog("closeAssistant");   // stop 3 holds on the open assistant
    say("Applications: nothing saved yet");
    await click(await nav(TEXT.navApps));
    const empty = await need("main p", TEXT.appsEmpty);
    await spot(empty.parentElement);
    unspot();
    say("She asks it to save a job");
    const sheet = await openAssistant();
    const box = await waitFor(() => q("input", sheet) || null, "question box").catch(async (e) => {
      if (e instanceof Aborted) throw e; return field("Your question", "textarea");
    });
    setValue(box, "");
    await type(box, ASK_SAVE, 35);
    await click(await waitFor(() => sendButton(sheet), "send button"));
    const prop = await needQ("proposal");
    await sleep(400);
    say("Only a proposal: nothing written yet");
    await moveTo(prop, 0.3);
    await spot(prop);
    await shot("4-proposed");
    unspot();
    await click(await waitFor(() => q("approve", prop) || button(TEXT.approve, prop), "Approve"));
    const done = await needQ("actionResult", sheet, undefined, 10000);
    say("Approved: now it is saved");
    await spot(done, 2000);
    unspot();
    await closeDialog("closeAssistant");
    say("Saved in her Applications");
    const saved = await needQ("application", undefined, SAVED_JOB, 10000);
    await moveTo(saved, 0.3);
    await spot(saved);
    await shot("4-saved");
    unspot();
  }

  const STEP_FNS = [null, step1, step2, step3, step4];

  /* What each stop is about: [where the pointer rests, what the caption must not cover]. */
  const STOP_FOCUS = [
    null,
    () => { const cards = qAll("jobCard").slice(0, 3);
      return cards.length && [qAll("reasons", cards[0])[0] || cards[0], cards]; },
    () => { const card = answered && answered.isConnected ? answered : null;   // the job step 2 answered
      return card && [q("fitLabel", card) || card.querySelector("h2, h3") || card, card]; },
    () => { const sheet = q("sheet"); const chips = sheet ? qAll("sourceChip", sheet) : [];
      return chips.length ? [chips[0], chips.slice(0, 2)] : sheet && q("answer", sheet) && [q("answer", sheet), q("answer", sheet)]; },
    () => { const app = q("application", undefined, SAVED_JOB); return app && [app, app]; },
  ];
  async function parkAt(k) {
    const f = STOP_FOCUS[k] && STOP_FOCUS[k]();
    if (!f || !f[0]) return;
    await moveTo(f[0], 0.3);
    setFocus(f[1]);
  }

  async function atStop(k) {
    stopNo = k; stepNo = k;
    if (fast) return;
    const last = k === STEP_FNS.length - 1;
    const hint = opts.mode === "play" ? "" : last ? "Press → to continue the talk" : k === 0 ? "Press → to start" : "Press → for the next step";
    await parkAt(k);
    caption(k, STOP_LINES[k], hint);
    if (opts.mode === "play") {
      if (last && opts.exitAtEnd) { await sleep(3000); return "end"; }
      if (!last) { await sleep(STOP_DWELL_MS); return; }
    }
    if (last && opts.exitAtEnd) return "end";
    advance = { go: false };
    report();
    await new Promise((ok, no) => {
      const iv = setInterval(() => {
        if (aborted) { clearInterval(iv); no(new Aborted()); }
        else if (advance.go) { clearInterval(iv); ok(); }
      }, 60);
    });
    advance = null;
  }

  async function start(options = {}) {
    if (running) return false;
    opts = Object.assign({ mode: "step", upTo: 0, reset: true }, options);
    aborted = false; running = true; paused = false; finishStep = false; stopNo = -1; stepNo = 0;
    lastError = null; stage = "start";
    mountOverlay();
    try {
      fast = opts.upTo > 0;
      if (fast) { ui.root.classList.add("ff"); caption(0, `Going back to step ${opts.upTo}…`); }
      report();
      await signIn();
      for (let k = 0; k < STEP_FNS.length; k++) {
        if (k > 0) {
          stepNo = k; finishStep = false; report();
          if (!fast) caption(k, "");
          await STEP_FNS[k]();
          finishStep = false;
        }
        if (fast && k === opts.upTo) { fast = false; ui.root.classList.remove("ff"); }
        if ((await atStop(k)) === "end") return true;
        report();
      }
      for (;;) await atStop(STEP_FNS.length - 1);   // idle at the last stop until stop()
    } catch (e) {
      if (!(e instanceof Aborted)) {
        console.error(e);
        lastError = { stage, message: String(e.message || e) };   // the deck retries a failed sign-in
        if (ui.cap) { fast = false; caption(0, "Auto demo stopped", String(e.message || e)); await tick(3000); }
      }
      return false;
    } finally {
      running = false; fast = false; advance = null;
      unmountOverlay();
      report();
    }
  }

  /* At a stop: run the next step. While a step runs, a press is ignored: the step always plays to its stop, so an
     early press (presenters press → by habit) never skips a highlight. Pressing → while paused resumes. */
  function next() {
    if (!running) return false;
    if (advance) { advance.go = true; return true; }
    if (paused) { paused = false; if (ui.root) ui.root.classList.remove("paused"); report(); }
    else hurry = true;   // shortens the current highlight's hold; nothing is skipped
    return true;
  }
  function stop() { aborted = true; paused = false; }
  function pause(on = !paused) {
    if (!running || advance) return paused;
    paused = on;
    if (ui.root) ui.root.classList.toggle("paused", paused);
    report();
    return paused;
  }

  window.AutoDemo = {
    start, next, pause, stop, STEPS, SEL, TEXT,
    get running() { return running; }, get paused() { return paused; }, get lastError() { return lastError; },
    get stop_() { return stopNo; }, get atStop() { return running && advance !== null; },
  };
})();
