"""Render an HTML animation to video, frame by frame, so the result is exact and never drops frames.

Each animation is a self-contained `scene.html` that defines `window.DURATION_MS` and
`window.renderAt(ms)`, which draws the scene as it looks at time `ms` (no CSS transitions, no timers).
This script opens the page in headless Chromium, calls `renderAt` once per frame, screenshots it, and
pipes the frames into ffmpeg.

    python3 docs/slides/anim/render.py docs/slides/anim/cv-facts/scene.html --out docs/slides/media/cv-facts
    python3 docs/slides/anim/render.py <scene.html> --out <base> --fps 30 --theme dark --preview 1500

Outputs <base>.webm (VP9, for the HTML deck), <base>.mp4 (H.264, for PowerPoint or Google Slides) and
<base>.png (the last frame, used as the poster and for reduced motion). The same scene.html plays live in a
browser through player.js; `--speed` (or the scene's window.PLAY_SPEED) slows the video the same way.
`--preview MS` writes only a PNG at that time, to check one moment without rendering the whole video.
Needs: ffmpeg on PATH and Python Playwright with Chromium (`python3 -m playwright install chromium`).
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

WIDTH, HEIGHT = 1280, 720


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="output path without extension")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--theme", choices=["light", "dark"], default="light")
    ap.add_argument("--preview", type=int, help="only write one PNG at this time (ms)")
    ap.add_argument("--speed", type=float, help="playback speed; default: the scene's PLAY_SPEED, else 1")
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, color_scheme=args.theme)
        page.goto(args.scene.resolve().as_uri() + "?render")  # ?render keeps the live player (player.js) off
        page.wait_for_function("typeof window.renderAt === 'function'")
        page.evaluate("document.fonts.ready")
        if args.preview is not None:
            page.evaluate(f"window.renderAt({args.preview})")
            page.screenshot(path=f"{args.out}.preview-{args.preview}.png")
            print(f"wrote {args.out}.preview-{args.preview}.png")
            return
        duration = page.evaluate("window.DURATION_MS")
        speed = args.speed or page.evaluate("window.PLAY_SPEED || 1")
        step = 1000 / args.fps * speed  # scene time per video frame
        frames = int(duration / step) + 1
        raw = f"{args.out}.frames.mkv"
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(args.fps),
                               "-i", "-", "-c:v", "ffv1", raw], stdin=subprocess.PIPE)
        for n in range(frames):
            page.evaluate(f"window.renderAt({min(n * step, duration)})")
            ff.stdin.write(page.screenshot(type="png"))
        page.screenshot(path=f"{args.out}.png")
        ff.stdin.close()
        ff.wait()
        browser.close()

    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "34",
                    "-row-mt", "1", "-pix_fmt", "yuv420p", f"{args.out}.webm"], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-c:v", "libx264", "-crf", "20",
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", f"{args.out}.mp4"], check=True)
    Path(raw).unlink()
    print(f"wrote {args.out}.webm, {args.out}.mp4, {args.out}.png ({frames} frames)")


if __name__ == "__main__":
    main()
