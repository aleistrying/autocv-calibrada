# ruff: noqa: E501  (long lines are inline JavaScript)
"""Check the deck in a real browser: every slide reachable with →, no console errors, and the Live demo
slide (inline app, focus in/out, backup video with seeking, auto demo step by step, back a step, pause,
restart three times, leaving and re-entering the slide from both sides, fallback when the app is down).

    python3 docs/slides/demo/serve.py &          # in another terminal
    python3 docs/slides/demo/check_deck.py       # about 8 minutes; screenshots: docs/slides/demo/shots/deck-*.png

Exits non-zero if any check fails.
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

EXPECTED_SLIDES = 12   # Tools merged into Under the hood, "Who finds the jobs?" cut, Safeguards added (Dec 9)

HERE = Path(__file__).resolve().parent
SHOTS = HERE / "shots"
DECK = HERE.parent / "deck.html"

HAS_LICENCE = ("(async () => { const w = document.querySelector('iframe.dl-app').contentWindow;"
               " const t = w.localStorage.getItem('calibrada.token'); if (!t) return null;"
               " const r = await w.fetch('/v1/profile', {headers: {Authorization: 'Bearer ' + t}});"
               " const d = await r.json(); return d.facts.some(f => f.value === 'PMP' || f.value.includes('Class G')); })()")
APP_PATH = "document.querySelector('iframe.dl-app').contentWindow.location.pathname"
OVERLAY = "!!document.querySelector('iframe.dl-app').contentDocument.getElementById('ad-root')"
POINTER = ("(() => { const d = document.querySelector('iframe.dl-app').contentDocument.getElementById('ad-ptr');"
           " return d ? d.style.transform : null; })()")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:8765")
    args = ap.parse_args()
    SHOTS.mkdir(exist_ok=True)
    errors: list[str] = []
    results: list[tuple[str, bool]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1600, "height": 900})
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(f"{page.url}: {m.text}"))
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def slide() -> int:
            return int(re.match(r"(\d+) /", page.inner_text("#count")).group(1))

        def state() -> str:
            return page.evaluate("document.querySelector('section.demo-live').dataset.demo || 'off'")

        def mode() -> str:
            return page.evaluate("document.querySelector('.dl-body').dataset.mode")

        def until(pred, what: str, timeout: float = 120) -> float:
            t0 = time.time()
            while time.time() - t0 < timeout:
                if pred():
                    return time.time() - t0
                page.wait_for_timeout(150)
            page.screenshot(path=str(SHOTS / "deck-FAILED.png"))
            raise SystemExit(f"FAIL timed out waiting for {what}; demo state {state()}, slide {slide()}; "
                             f"errors {errors[-3:]}")

        def until_state(s: str, timeout: float = 120) -> float:
            return until(lambda: state() == s, s, timeout)

        def key(k: str, pause: int = 250) -> None:
            page.keyboard.press(k)
            page.wait_for_timeout(pause)

        # 1. → through every slide.
        page.goto(args.base + "/slides/deck.html#1")
        page.wait_for_timeout(800)
        total = int(re.search(r"/ (\d+)", page.inner_text("#count")).group(1))
        seen, demo = {slide()}, None
        for _ in range(300):
            key("ArrowRight")
            if slide() not in seen:
                seen.add(slide())
                page.wait_for_timeout(300)
                page.screenshot(path=str(SHOTS / f"deck-{slide():02d}.png"))
                if page.evaluate("slides[i].dataset.title") == "Live demo":
                    demo = slide()
            if len(seen) == total:
                break
        check(f"the deck has {EXPECTED_SLIDES} slides", total == EXPECTED_SLIDES, f"{total}")
        check("→ reaches every slide", len(seen) == total, f"{len(seen)}/{total}")
        back_seen = {slide()}
        for _ in range(300):
            key("ArrowLeft", 150)
            back_seen.add(slide())
            if slide() == 1:
                break
        check("← reaches every slide back to 1", len(back_seen) == total, f"{len(back_seen)}/{total}")

        # 1b. Speaker notes (N) follow the step; the presenter view (S) mirrors the deck both ways.
        NOW = "[...document.querySelectorAll('#notes li.now')].map(l => l.innerText).join(' | ')"
        STEP = "JSON.stringify(stepNow())"
        page.goto(args.base + "/slides/deck.html#2")
        until(lambda: page.evaluate("stepNow().total") > 0, "scene beats", 10)
        key("n", 300)
        before, s0 = page.evaluate(NOW), page.evaluate(STEP)
        n_now = page.evaluate("document.querySelectorAll('#notes li.now').length")
        key("ArrowRight", 400)
        after, s1 = page.evaluate(NOW), page.evaluate(STEP)
        check("notes: one cue lit at step 0, → moves it", n_now == 1 and before != after and s0 != s1,
              f"{s0} -> {s1}")
        page.goto(args.base + "/slides/deck.html#3")
        until(lambda: page.evaluate("stepNow().total") > 0, "scene beats", 10)
        page.wait_for_timeout(800)
        check("title first: a scene waits at step 0 on arrival", page.evaluate("stepNow().beat") == 0)
        a = page.evaluate(NOW)
        key("ArrowRight", 2600)
        b = page.evaluate(NOW)
        check("notes: scene beat moves the highlight", a != b and page.evaluate("stepNow().beat") == 1, b[:60])
        page.screenshot(path=str(SHOTS / "notes-light.png"))
        pres = ctx.new_page()
        pres.on("pageerror", lambda e: errors.append(f"pageerror (presenter): {e}"))
        pres.goto(args.base + "/slides/presenter.html")
        pres.wait_for_function("document.querySelector('#title').textContent === 'The daily pipeline'", timeout=5000)
        key("ArrowLeft", 300)
        check("title first: ← from step 1 goes back to step 0", page.evaluate("stepNow().beat") == 0
              and slide() == 3)
        key("ArrowRight", 2600)
        check("presenter: shows the deck's slide and step",
              pres.inner_text("#num") == f"3 / {total}" and "step 1 of 7" in pres.inner_text("#steps"))
        check("presenter: highlights the same cue", pres.inner_text("#cues li.now") == b.split(" | ")[0])
        pres.keyboard.press("ArrowRight")
        page.wait_for_timeout(2600)
        check("presenter → advances the deck", page.evaluate("stepNow().beat") == 2)
        pres.click("#plan [data-go='9']")
        page.wait_for_timeout(600)
        check("presenter: slide list jumps the deck", slide() == 9)
        key("ArrowRight", 400)
        pres.wait_for_timeout(300)
        check("deck → updates the presenter",
              "Under the hood" in pres.inner_text("#title") and "step" in pres.inner_text("#steps"))
        check("presenter: timer runs after the first slide change", pres.inner_text("#clock").split()[0] != "0:00"
              or pres.evaluate("document.getElementById('pace').textContent") != "timer starts on the first →")
        pres.screenshot(path=str(SHOTS / "presenter-light.png"))
        for pg in (page, pres):
            pg.emulate_media(color_scheme="dark")
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS / "notes-dark.png"))
        pres.screenshot(path=str(SHOTS / "presenter-dark.png"))
        for pg in (page, pres):
            pg.emulate_media(color_scheme="light")
        pres.close()
        key("n", 200)
        check("N hides the notes again", not page.is_visible("#notes"))
        page.goto(args.base + "/slides/deck.html#1")
        page.wait_for_timeout(500)

        def open_demo() -> None:
            page.goto(args.base + f"/slides/deck.html#{demo}")
            until(lambda: mode() == "live", "live mode", 10)

        # 2. Live app, focus in and out.
        open_demo()
        page.frame_locator("iframe.dl-app").get_by_text("Continue as Ana").wait_for(timeout=10000)
        page.screenshot(path=str(SHOTS / "deck-demo-live.png"))
        check("live mode shows the app", True)
        check("frame says LIVE APP", page.inner_text(".dl-badgetxt") == "LIVE APP")
        box = page.evaluate("(() => { const v = document.querySelector('.dl-view').getBoundingClientRect(),"
                            " a = document.querySelector('.dl-app').getBoundingClientRect();"
                            " const k = v.width / document.querySelector('.dl-view').offsetWidth;"
                            " return [(v.bottom - a.bottom) / k, (v.right - a.right) / k, (a.top - v.top) / k]; })()")
        check("app fills the frame below the title bar (nothing clipped)",
              0 <= box[0] < 3 and 0 <= box[1] < 3 and 34 <= box[2] < 40, str([round(x, 1) for x in box]))
        page.locator("iframe.dl-app").click(position={"x": 30, "y": 300})
        key("ArrowRight", 300)
        check("→ inside the app stays in the app", slide() == demo)
        check("focus hint shown", page.evaluate("document.querySelector('section.demo-live').classList.contains('dl-infocus')"))
        page.screenshot(path=str(SHOTS / "deck-demo-focus.png"))
        key("Escape")
        key("ArrowRight", 400)
        check("Esc, then → moves to the next slide", slide() == demo + 1)
        open_demo()
        page.locator("iframe.dl-app").click(position={"x": 30, "y": 300})
        page.locator(".dl-steps li").first.click()
        key("ArrowRight", 400)
        check("click outside the app, then → moves on", slide() == demo + 1)
        open_demo()
        page.click(".dl-nav [data-act=next]")
        page.wait_for_timeout(300)
        check("Next ▶ button (no auto demo)", slide() == demo + 1)
        open_demo()
        page.click(".dl-nav [data-act=back]")
        page.wait_for_timeout(300)
        check("◀ Back button (no auto demo)", slide() == demo - 1)

        # 3. Backup video: plays, seekable timeline, ← → seek when focused, pause, restart, Esc, arrows not swallowed.
        open_demo()
        vt = lambda: page.evaluate("document.querySelector('.dl-video').currentTime")  # noqa: E731
        key("v", 2500)
        check("V plays the backup video", mode() == "video" and vt() > 0.5, f"{vt():.1f}s")
        check("frame says VIDEO / recorded in video mode", page.inner_text(".dl-badgetxt") == "VIDEO"
              and "recorded" in page.inner_text(".dl-urltxt"))
        page.screenshot(path=str(SHOTS / "deck-demo-video.png"))
        page.evaluate("document.querySelector('.dl-video').currentTime = 60")
        page.wait_for_timeout(1200)
        check("timeline is seekable (jump to 60 s)", 59.5 < vt() < 63, f"{vt():.1f}s")
        page.locator(".dl-video").focus()
        a = vt()
        key("ArrowRight", 200)
        b = vt()
        key("ArrowLeft", 200)
        key("ArrowLeft", 200)
        c = vt()
        check("video focused: → +5 s, ← −5 s", 4 < b - a < 6 and 8 < b - c < 11 and slide() == demo,
              f"{a:.1f} → {b:.1f} → {c:.1f}")
        check("video focus hint shown", page.is_visible(".dl-vhint"))
        page.screenshot(path=str(SHOTS / "deck-demo-video.png"))
        key("p", 300)
        a = vt()
        page.wait_for_timeout(1200)
        check("P pauses the video", abs(vt() - a) < 0.05, f"{a:.2f} → {vt():.2f}")
        key("p", 1200)
        check("P resumes the video", vt() > a + 0.6)
        key("0", 400)
        check("0 restarts the video", vt() < 1.2, f"{vt():.2f}s")
        page.click(".dl-nav [data-act=pause]")
        page.click(".dl-nav [data-act=restart]")
        page.wait_for_timeout(300)
        check("Pause / Restart buttons on the video", vt() < 1.2)
        key("Escape", 200)
        key("ArrowRight", 400)
        check("Esc, then → is not swallowed by the video", slide() == demo + 1)
        key("ArrowLeft", 600)
        check("returning: the video is where it was, playing", slide() == demo and mode() == "video"
              and not page.evaluate("document.querySelector('.dl-video').paused"))
        key("v", 300)
        check("V again returns to the live app", mode() == "live")

        # 4. Live off shows the four big cards.
        key("l", 300)
        page.screenshot(path=str(SHOTS / "deck-demo-cards.png"))
        check("L switches to the four cards", mode() == "cards")
        key("l", 600)

        # 5. Auto demo, step mode (the default is Click; M once switches to Step).
        key("m", 100)
        key("a")
        until_state("stop-0", 40)
        page.screenshot(path=str(SHOTS / "deck-demo-step0.png"))
        check("A: auto demo signs in and waits at stop 0", page.evaluate(APP_PATH) == "/")
        page.wait_for_timeout(2000)
        check("step mode waits for → (still at stop 0 after 2 s)", state() == "stop-0")
        key("ArrowRight", 100)
        d1 = until_state("stop-1")
        check("→ runs step 1 and stops", slide() == demo, f"{d1:.0f} s")
        page.screenshot(path=str(SHOTS / "deck-demo-step1.png"))
        key("ArrowRight", 100)
        until_state("run-2", 5)
        page.wait_for_timeout(2500)
        key("p", 1200)
        before = page.evaluate(POINTER)
        page.wait_for_timeout(3500)
        check("P pauses a running step (nothing moves)", state() == "run-2-paused" and page.evaluate(POINTER) == before)
        page.screenshot(path=str(SHOTS / "deck-demo-paused.png"))
        page.click(".dl-nav [data-act=pause]")
        d2 = until_state("stop-2")
        check("Resume button continues; step 2 stops", page.evaluate(HAS_LICENCE) is True, f"{d2:.0f} s")
        page.screenshot(path=str(SHOTS / "deck-demo-step2.png"))
        key("ArrowLeft", 100)
        db = until_state("stop-1", 60)
        check("← goes back one step: stop 1, the answer (licence fact) undone", page.evaluate(HAS_LICENCE) is False
              and page.evaluate(OVERLAY), f"{db:.1f} s")
        page.screenshot(path=str(SHOTS / "deck-demo-back.png"))

        # 6. Restart three times in a row, from different places.
        def go_to_stop(k: int) -> None:
            cur = int(state().split("-")[1])   # called while resting at a stop
            while cur < k:
                key("ArrowRight", 100)
                until_state(f"stop-{cur + 1}", 150)
                cur += 1

        for n, setup in enumerate(["stop-1", "run-2", "stop-2"], 1):
            if setup == "run-2":
                go_to_stop(1)
                key("ArrowRight", 100)
                until_state("run-2", 5)
                page.wait_for_timeout(3000)
            else:
                go_to_stop(int(setup[-1]))
            if setup == "stop-2":
                check("before restart 3: Ana has the licence fact", page.evaluate(HAS_LICENCE) is True)
            if n == 2:
                page.click(".dl-nav [data-act=restart]")
            else:
                key("0" if n == 1 else "R", 100)
            dr = until_state("stop-0", 40)
            ok = page.evaluate(HAS_LICENCE) is False and page.evaluate(APP_PATH) == "/" and page.evaluate(OVERLAY)
            check(f"restart {n}/3 from {setup}: clean stop 0, data reset", ok, f"{dr:.1f} s")
        page.screenshot(path=str(SHOTS / "deck-demo-restarted.png"))

        # 7. Leaving and re-entering the slide.
        key("ArrowLeft", 500)
        check("← at stop 0 goes to the previous slide", slide() == demo - 1)
        key("ArrowRight", 600)
        check("re-enter from the left: still at stop 0", slide() == demo and state() == "stop-0")
        key("ArrowRight", 100)
        until_state("run-1", 5)
        page.wait_for_timeout(2000)
        page.evaluate(f"location.hash = '#{demo + 2}'")
        page.wait_for_timeout(2500)
        left_state = state()
        page.evaluate(f"location.hash = '#{demo}'")
        page.wait_for_timeout(300)
        check("leaving mid-step pauses it; returning resumes", left_state == "run-1-paused" and state() == "run-1",
              left_state)
        until_state("stop-1")
        check("…and it finishes the step", True)
        for k in (2, 3, 4):
            key("ArrowRight", 100)
            until_state(f"stop-{k}", 150)
            page.screenshot(path=str(SHOTS / f"deck-demo-step{k}.png"))
        check("steps 3 and 4 complete (saved after Approve)", True)
        key("ArrowRight", 600)
        check("→ at the last stop continues the talk", slide() == demo + 1)
        key("ArrowLeft", 800)
        check("re-enter from the right: still at stop 4", slide() == demo and state() == "stop-4")
        key("ArrowLeft", 100)
        until_state("stop-3", 90)
        check("← from stop 4 goes back to stop 3", True)
        key("Escape", 300)
        check("Esc stops the auto demo", state() == "off")
        for _ in range(3):
            key("ArrowRight", 500)
            key("ArrowLeft", 800)
            key("ArrowLeft", 500)
            key("ArrowRight", 800)
        check("leave/re-enter 3× each side with no demo: live, arrows work",
              slide() == demo and mode() == "live" and state() == "off")

        # 8. Play mode runs by itself.
        key("m", 100)
        key("a")
        until_state("run-1", 60)   # play mode never rests at a stop waiting for →
        check("Mode: Play runs on without →", True)
        key("Escape", 300)
        key("m", 100)

        # 9. App down: deck opened as a file, the app blocked -> fallback, video still plays.
        page2 = ctx.new_page()
        page2.on("pageerror", lambda e: errors.append(f"pageerror (file): {e}"))
        page2.route(re.compile(r"http://localhost:8765/.*"), lambda r: r.abort())
        page2.goto(DECK.as_uri() + f"#{demo}")
        page2.wait_for_function("document.querySelector('.dl-body').dataset.mode === 'down'", timeout=8000)
        page2.screenshot(path=str(SHOTS / "deck-demo-fallback.png"))
        check("app down: fallback shown", True)
        page2.click(".dl-fallback [data-act=video]")
        page2.wait_for_timeout(2000)
        check("fallback button plays the video", page2.evaluate("document.querySelector('.dl-video').currentTime") > 0.3)

        # 10. Slow API: the app's sign-in options (/v1/auth/config) take 3 s, as right after the API starts.
        # The driver used to sign the app out while that request was in flight; the app's logout clears its
        # query cache, which cancelled the request and left the login card on "Loading..." forever.
        slow = browser.new_context(viewport={"width": 1600, "height": 900})
        slow.add_init_script("""(() => { const f = window.fetch;
          window.fetch = (u, o) => String(u.url || u).includes('/v1/auth/config')
            ? new Promise(r => setTimeout(r, 3000)).then(() => f(u, o)) : f(u, o); })();""")
        page3 = slow.new_page()
        page3.goto(f"{args.base}/slides/deck.html#{demo}")
        page3.wait_for_function("document.querySelector('.dl-body').dataset.mode === 'live'", timeout=15000)
        page3.click("section.demo-live [data-act=auto]")
        t0 = time.time()
        signed = False
        while time.time() - t0 < 45:
            st = page3.evaluate("document.querySelector('section.demo-live').dataset.demo || 'off'")
            if st == "stop-0":
                signed = True
                break
            page3.wait_for_timeout(200)
        page3.screenshot(path=str(SHOTS / "deck-demo-slowapi.png"))
        err = page3.evaluate("(e => e.hidden ? '' : e.textContent)(document.querySelector('section.demo-live .dl-err'))")
        check("slow API (sign-in options take 3 s): auto demo still signs in", signed and not err,
              f"{time.time() - t0:.1f} s" + (f"; {err}" if err else ""))
        slow.close()

        # 11. Hardest-problem slide: each weight icon sits under the middle of its bar, during the build and after.
        page4 = ctx.new_page()
        page4.goto(f"{args.base}/slides/anim/hardest/scene.html?render")
        page4.wait_for_function("typeof window.renderAt === 'function'")
        worst = 0.0
        for t in range(0, int(page4.evaluate("window.DURATION_MS")) + 1, 50):
            page4.evaluate(f"renderAt({t})")
            worst = max(worst, page4.evaluate("""() => {
              const bars = [...document.querySelectorAll('.wbar i')], icons = [...document.querySelectorAll('.wic svg')];
              return Math.max(0, ...bars.map((b, i) => {
                const a = b.getBoundingClientRect(), c = icons[i].getBoundingClientRect();
                const shown = a.width > 0 && +getComputedStyle(icons[i].parentNode).opacity > 0.05;
                return shown ? Math.abs((a.left + a.width / 2) - (c.left + c.width / 2)) : 0;
              }));
            }"""))
        check("weight icons centred on their bars (within 2 px, every 50 ms)", worst <= 2, f"worst {worst:.2f} px")
        page4.close()
        browser.close()

    # Google's sign-in button frame logs its own report-only CSP note when the app runs inside the deck's iframe
    # ("has been logged, but no further action has been taken"): Google's message, nothing blocked, not ours.
    def google_note(e: str) -> bool:
        return "accounts.google.com" in e and "report-only Content Security Policy" in e
    real = [e for e in errors if "ERR_FAILED" not in e and "ERR_CONNECTION_REFUSED" not in e and not google_note(e)]
    check("no console errors", not real, "; ".join(real[:5]))
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
