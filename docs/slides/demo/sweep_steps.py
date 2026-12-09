# ruff: noqa: E501  (long lines are inline JavaScript)
"""Screenshot every step of every slide, and the middle of every step's motion, then build one contact sheet
per slide and theme, so a person can look at everything the audience will see.

    python3 docs/slides/demo/serve.py &                     # in another terminal
    python3 docs/slides/demo/sweep_steps.py --out /tmp/deck-sweep

For each slide, in light and dark, at 1280x720:
  - scene slides (an animation): step 0 (the title), then for each step its mid-motion frame and its stop;
    the frames are drawn by calling the scene's own renderAt(ms), the same function the player uses;
  - plain slides with build steps: step 0 and each build step (and a frame 100 ms into each fade);
  - the Live demo slide: step 0 only (the app inside is checked by check_deck.py).
It also probes every frame for overlapping visible text (in the deck and inside the scene), text outside the
1280x720 stage, and the deck's chrome (count, help, progress bar) covering the stage. The stops are probed again
at 1644x1076 and 1920x1080. Contact sheets: <out>/sheet-NN-<theme>.png; problems: <out>/problems.txt.
Exit code 1 if any problem was found. Needs Python Playwright with Chromium, and Pillow.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

OVERLAP = r"""(doc) => {
  const vis = el => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) { const cs = getComputedStyle(e);
      if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity < 0.2) return false; } return true; };
  const els = [...doc.querySelectorAll('body *')]
    .filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
    .filter(e => !e.closest('aside.n, #notes, .dl-view, script, style, svg, #help, #count'));
  const rs = [];
  for (const e of els) { if (!vis(e)) continue; const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue; rs.push([e, r]); }
  const bad = [];
  for (let a = 0; a < rs.length; a++) for (let b = a + 1; b < rs.length; b++) {
    const [e1, r1] = rs[a], [e2, r2] = rs[b];
    if (e1.contains(e2) || e2.contains(e1)) continue;
    const w = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left);
    const h = Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top);
    if (w > 4 && h > 4) bad.push(`text overlap: "${e1.textContent.trim().slice(0, 28)}" x "${e2.textContent.trim().slice(0, 28)}"`);
  }
  const W = doc.defaultView.innerWidth, H = doc.defaultView.innerHeight, st = doc.getElementById('stage');
  const box = st && doc === document ? st.getBoundingClientRect() : { left: 0, top: 0, right: W, bottom: H };
  for (const [e, r] of rs) if (r.left < box.left - 2 || r.right > box.right + 2 || r.top < box.top - 2 || r.bottom > box.bottom + 2)
    bad.push(`outside the stage: "${e.textContent.trim().slice(0, 40)}"`);
  return bad;
}"""
CHROME = """(() => { const s = document.getElementById('stage').getBoundingClientRect();
  return ['count', 'help', 'bar'].map(id => document.getElementById(id))
    .filter(e => e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0)
    .filter(e => { const r = e.getBoundingClientRect();
      return r.top < s.bottom - 1 && r.bottom > s.top + 1 && r.left < s.right && r.right > s.left; })
    .map(e => 'chrome #' + e.id + ' covers the stage'); })()"""


def frames_of(page, n: int, with_mid: bool):
    """Yield (label, setter) for every frame of slide n; the setter puts the slide in that state."""
    kind = page.evaluate(f"(() => {{ const s = slides[{n - 1}]; return s.querySelector('iframe.frame') ? 'scene'"
                         f" : s.classList.contains('demo-live') ? 'demo' : 'plain'; }})()")
    if kind == "scene":
        fr = page.query_selector("section.slide.on iframe.frame").content_frame()
        fr.wait_for_function("typeof window.renderAt === 'function' && window.DURATION_MS > 0")
        stops = [0] + fr.evaluate("(window.BEATS && window.BEATS.length ? window.BEATS : [window.DURATION_MS])")
        out = [("step 0", 0)]
        for k in range(1, len(stops)):
            if with_mid:
                out.append((f"step {k} mid", (stops[k - 1] + stops[k]) / 2))
            out.append((f"step {k}", stops[k]))
        for label, t in out:
            fr.evaluate(f"window.renderAt({t})")
            page.wait_for_timeout(60)
            yield label, fr
    elif kind == "plain":
        total = page.evaluate(f"stepsOf({n - 1})")
        yield "step 0", None
        for k in range(1, total + 1):
            page.evaluate("next()")
            if with_mid:
                page.wait_for_timeout(100)
                yield f"step {k} mid", None
            page.wait_for_timeout(350)
            yield f"step {k}", None
    else:
        page.wait_for_timeout(1500)
        yield "step 0", None


def sheet(shots: list[tuple[str, Path]], title: str, dest: Path) -> None:
    tw, th, pad, lab = 480, 270, 12, 26
    cols = 3 if len(shots) > 4 else 2
    rows = (len(shots) + cols - 1) // cols
    img = Image.new("RGB", (cols * (tw + pad) + pad, 44 + rows * (th + lab + pad) + pad), "white")
    d = ImageDraw.Draw(img)
    d.text((pad, 14), title, fill="black")
    for i, (label, path) in enumerate(shots):
        x, y = pad + (i % cols) * (tw + pad), 44 + (i // cols) * (th + lab + pad)
        d.text((x, y + 6), label, fill="black")
        img.paste(Image.open(path).convert("RGB").resize((tw, th)), (x, y + lab))
        d.rectangle([x - 1, y + lab - 1, x + tw, y + lab + th], outline="#999999")
    img.save(dest)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:8765")
    ap.add_argument("--out", type=Path, default=Path("deck-sweep"))
    ap.add_argument("--slides", default="", help="comma-separated slide numbers (default: all)")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for (w, h) in [(1280, 720), (1644, 1076), (1920, 1080)]:
            shots_mode = (w, h) == (1280, 720)
            for theme in ("light", "dark"):
                ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=theme)
                page = ctx.new_page()
                page.goto(args.base + "/slides/deck.html?mute#1")
                page.wait_for_timeout(1200)
                count = page.evaluate("slides.length")
                wanted = [int(x) for x in args.slides.split(",") if x] or range(1, count + 1)
                for n in wanted:
                    page.evaluate(f"go({n - 1}, 1)")
                    page.wait_for_timeout(700)
                    shots = []
                    for label, fr in frames_of(page, n, with_mid=shots_mode):
                        where = f"{w}x{h} {theme} slide {n} {label}"
                        for msg in page.evaluate(f"({OVERLAP})(document)") + page.evaluate(CHROME):
                            problems.append(f"{where}: {msg}")
                        if fr:
                            for msg in fr.evaluate(f"({OVERLAP})(document)"):
                                problems.append(f"{where}: [scene] {msg}")
                        if shots_mode:
                            path = args.out / f"s{n:02d}-{theme}-{label.replace(' ', '_')}.png"
                            page.screenshot(path=str(path))
                            shots.append((label, path))
                    if shots_mode:
                        title = page.evaluate(f"slides[{n - 1}].dataset.title")
                        sheet(shots, f"{n}. {title} ({theme})", args.out / f"sheet-{n:02d}-{theme}.png")
                ctx.close()
        browser.close()
    # The same problem at several frames is one problem to fix: report each once, with where it was first seen.
    seen: dict[str, str] = {}
    for line in problems:
        where, msg = line.split(": ", 1)
        key = msg
        seen.setdefault(key, where)
    report = "\n".join(f"{msg}   [first: {where}]" for msg, where in seen.items())
    (args.out / "problems.txt").write_text(report + "\n")
    print(report or "no problems found")
    print(f"\ncontact sheets: {args.out}/sheet-*.png")
    return 1 if seen else 0


if __name__ == "__main__":
    raise SystemExit(main())
