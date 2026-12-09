"""Record the auto demo as the backup video, and screenshot every step.

Needs docs/slides/demo/serve.py running (it serves the app and resets the demo database), ffmpeg on PATH,
and Python Playwright with Chromium (`python3 -m playwright install chromium`).

    python3 docs/slides/demo/serve.py &                 # in another terminal
    python3 docs/slides/demo/record.py                  # -> docs/slides/media/demo-ana.{webm,mp4,png}
    python3 docs/slides/demo/record.py --no-video        # screenshots only

The browser window is 1280x720 at device scale 1.5, so the frames are 1920x1080 and the app looks the same
as on the slide. Frames come from Chromium's screencast (JPEG, quality 92) with their real timestamps and
are re-timed to a constant 30 fps, which keeps text sharper than Playwright's built-in recorder.
Screenshots of each step go to docs/slides/demo/shots/.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
MEDIA = HERE.parent / "media"
SHOTS = HERE / "shots"


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:8765", help="where serve.py listens")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--out", type=Path, default=MEDIA / "demo-ana", help="output path without extension")
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()
    SHOTS.mkdir(exist_ok=True)
    errors: list[str] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=not args.headed)
        ctx = await browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5,
                                        color_scheme="light")
        page = await ctx.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))

        async def shot(name: str) -> None:
            path = SHOTS / f"{name}.png"
            await page.screenshot(path=str(path))
            print("  shot", path.relative_to(HERE.parents[2]))

        await page.expose_function("__demoShot", shot)
        await page.goto(args.base + "/")
        await page.add_script_tag(url=args.base + "/slides/demo/autodemo.js")
        await page.evaluate("document.fonts.ready")

        frames: list[tuple[float, bytes]] = []
        cdp = None
        if not args.no_video:
            cdp = await ctx.new_cdp_session(page)

            async def on_frame(ev: dict) -> None:
                frames.append((ev["metadata"]["timestamp"], base64.b64decode(ev["data"])))
                await cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})

            cdp.on("Page.screencastFrame", lambda ev: asyncio.ensure_future(on_frame(ev)))
            await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920,
                                                    "maxHeight": 1080, "everyNthFrame": 1})
            await page.wait_for_timeout(600)

        ok = await page.evaluate(
            "AutoDemo.start({mode: 'play', exitAtEnd: true, shot: (n) => window.__demoShot(n)})")
        if cdp:
            await page.wait_for_timeout(300)
            await cdp.send("Page.stopScreencast")
        await browser.close()

    print("auto demo finished:", "OK" if ok else "FAILED")
    if errors:
        print("console errors:\n  " + "\n  ".join(errors))
    if not ok:
        raise SystemExit(1)
    if not args.no_video:
        encode(frames, args.out)


def encode(frames: list[tuple[float, bytes]], out: Path, fps: int = 30) -> None:
    """Constant-rate video from timestamped frames: each frame is held until the next one arrives."""
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg not found")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lines = []
        for k, (t, data) in enumerate(frames):
            f = Path(tmp) / f"{k:06d}.jpg"
            f.write_bytes(data)
            dur = (frames[k + 1][0] - t) if k + 1 < len(frames) else 1.0
            lines += [f"file '{f}'", f"duration {max(dur, 0.001):.4f}"]
        lines.append(f"file '{Path(tmp) / f'{len(frames) - 1:06d}.jpg'}'")
        listing = Path(tmp) / "frames.txt"
        listing.write_text("\n".join(lines))
        common = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                  "-vf", f"fps={fps},scale=1920:1080:flags=lanczos,format=yuv420p"]
        subprocess.run(common + ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "30", "-row-mt", "1", "-deadline", "good",
                                 "-cpu-used", "4", f"{out}.webm"], check=True)
        subprocess.run(common + ["-c:v", "libx264", "-crf", "20", "-preset", "medium", "-movflags", "+faststart",
                                 f"{out}.mp4"], check=True)
        # Poster: the first frame of the walkthrough proper (a frame from ~1.5 s in).
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.5", "-i", f"{out}.mp4", "-frames:v", "1",
                        f"{out}.png"], check=True)
    secs = frames[-1][0] - frames[0][0] if frames else 0
    print(f"wrote {out}.webm, {out}.mp4, {out}.png ({len(frames)} frames, {secs:.1f} s)")


if __name__ == "__main__":
    asyncio.run(main())
