# ruff: noqa: E501  (PowerPoint timing XML templates are kept on one line each)
"""Export docs/slides/deck.html to a PowerPoint with the same motion, plus a static PDF.

    python3 docs/slides/demo/export_pptx_video.py [--theme light] [--fps 24] [--only 8,9] [--per-step]

PowerPoint (default): one pptx slide per deck slide, 12 in all, built so that Next always works: every press of
Next, the right arrow, Space or a clicker goes to the next slide. There are no click animations. Each slide has the
still of its final state as its picture, and on top of it exactly one full-slide MP4: all the slide's build steps
joined in order (a short pause between steps; a build longer than 20 s is sped up to 14 s). The video starts by
itself when the slide opens, plays once and stays on its last frame, which is the final state; its poster is that
same still, so software that does not play video (Google Slides, Keynote, a PDF viewer) still shows the whole slide.
A transparent rectangle over the video takes mouse clicks, so a click advances instead of pausing the video.
The live-demo slide's video is its still (the four things to watch) for a few seconds, then the backup recording
(media/demo-ana.mp4) at its real speed; the live app is not embedded. Speaker notes (with the per-step cues) go to
every slide. The Team slide keeps its LinkedIn and pull-request links as clickable areas.

--per-step: the older layout, one pptx slide per deck step whose clip starts by itself, saved as <out>_steps.pptx.
--reuse --work DIR: skip the rendering and rebuild the files from the frames and clips of an earlier run in DIR.

PDF: the final state (a section with data-pdf-beat=N stops at its beat N, so an aside after it is not the still) of every deck slide, one page each, with the same links on the Team page.

Frames are rendered deterministically: scene slides call the scene's renderAt(ms) frame by frame; plain slides pause
their CSS animations and step currentTime (count-ups run on Playwright's fake clock). Clips are H.264 MP4.

Needs: playwright (chromium), python-pptx, lxml, reportlab, ffmpeg. Output: docs/slides/AutoCV_final_deck.pptx (or
AutoCV_final_deck_steps.pptx) and docs/slides/AutoCV_final_deck.pdf. Frames and clips go to a temporary folder
(--work), not to the repo.
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import tempfile

from lxml import etree
from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

SLIDES = pathlib.Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--theme", default="light")
ap.add_argument("--fps", type=int, default=24)
ap.add_argument("--work", default=None, help="folder for frames and clips (default: a new temporary folder)")
ap.add_argument("--only", default="", help="comma-separated slide numbers to render (default: all)")
ap.add_argument("--out", default=str(SLIDES / "AutoCV_final_deck"), help="output path without extension")
ap.add_argument("--per-step", action="store_true",
                help="one pptx slide per deck step (the older layout), saved as <out>_steps.pptx")
ap.add_argument("--reuse", action="store_true", help="skip rendering; build from the frames and clips already in --work")
a = ap.parse_args()
if a.reuse and not a.work:
    ap.error("--reuse needs --work")
WORK = pathlib.Path(a.work) if a.work else pathlib.Path(tempfile.mkdtemp(prefix="autocv-pptx-"))
WORK.mkdir(parents=True, exist_ok=True)
FPS = a.fps
DT = 1000 / FPS
ONLY = {int(x) for x in a.only.split(",") if x}
CLIP = {"x": 0, "y": 0, "width": 1280, "height": 720}
DEMO_MP4 = SLIDES / "media" / "demo-ana.mp4"
DEMO_PNG = SLIDES / "media" / "demo-ana.png"

NOTES_JS = """s => {
  const t = e => (e ? e.textContent.replace(/\\s+/g, ' ').trim() : '');
  const out = [];
  const say = s.querySelector('aside.n .say'); if (say) out.push('Say: ' + t(say));
  s.querySelectorAll('aside.n li').forEach(li => out.push('Step ' + (li.dataset.beat || '') + ': ' + t(li)));
  const ask = s.querySelector('aside.n .ask'); if (ask) out.push(t(ask));
  return out.join('\\n');
}"""


def encode(frames_dir, mp4):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", str(frames_dir / "f%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
                    "-vf", "scale=1920:1080", "-movflags", "+faststart", str(mp4)], check=True)


def hold_end(d, n):
    for _ in range(int(FPS * .3)):  # hold the end a moment so the slide never ends on a cut
        shutil.copy(d / f"f{n - 1:04d}.png", d / f"f{n:04d}.png")
        n += 1
    return n


steps = []   # dicts: slide, title, notes, kind ('still'|'video'), png, mp4, last, links
final = {}   # slide number -> picture of its final state
links = {}   # slide number -> [{x, y, w, h, href}]
n_slides = 0
MANIFEST = WORK / "steps.json"
if a.reuse:
    saved = json.loads(MANIFEST.read_text())
    steps, n_slides = saved["steps"], saved["n_slides"]
    final = {int(k): v for k, v in saved["final"].items()}
    links = {int(k): v for k, v in saved["links"].items()}
else:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 750}, device_scale_factor=1.5, color_scheme=a.theme)
        pg = ctx.new_page()
        pg.clock.install()
        pg.goto((SLIDES / "deck.html").as_uri() + "?mute#1")
        pg.clock.run_for(1500)
        pg.wait_for_timeout(800)
        pg.add_style_tag(content="#bar,#count,#help{display:none!important} .slide.on{animation:none!important}")
        meta = pg.evaluate("""n => [...document.querySelectorAll('.slide')].map(s => ({title: s.dataset.title,
            demo: s.classList.contains('demo-live'), scene: !!s.querySelector('iframe.frame'), pdfbeat: +(s.dataset.pdfBeat || 0),
            src: s.querySelector('iframe.frame') ? s.querySelector('iframe.frame').getAttribute('src') : null,
            nsteps: Math.max(0, ...[...s.querySelectorAll('[data-step]')].map(e => +e.dataset.step))}))""", 0)
        notes_by_slide = pg.evaluate("[...document.querySelectorAll('.slide')].map(s => (" + NOTES_JS + ")(s))")
        n_slides = len(meta)
        for k, m in enumerate(meta, 1):
            m["notes"] = notes_by_slide[k - 1]
            if ONLY and k not in ONLY:
                continue
            base = WORK / f"s{k:02d}"
            if m["demo"]:
                # The live app is not embedded. Step 0 is the slide itself (title, the four things to watch, the app frame),
                # a still, so the four cards are not lost; the next pptx slide plays the recorded demo, and its last frame is
                # the picture underneath so the slide never snaps back to the poster when the video ends.
                pg.evaluate(f"location.hash = '#{k}'")
                pg.clock.run_for(600)
                pg.wait_for_timeout(500)
                png0 = base.with_name(base.name + "-0.png")
                base.parent.mkdir(parents=True, exist_ok=True)
                pg.screenshot(path=str(png0), clip=CLIP, animations="allow")
                demo_last = WORK / "demo-last.png"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-sseof", "-0.1", "-i", str(DEMO_MP4), "-update", "1",
                                "-frames:v", "1", str(demo_last)], check=True)
                steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="still", png=png0))
                steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="demo", mp4=DEMO_MP4, png=DEMO_PNG,
                                  last=demo_last))
                final[k] = png0
                print(f"slide {k}: demo video", flush=True)
                continue
            pg.evaluate(f"location.hash = '#{k}'")
            pg.clock.run_for(600)
            pg.wait_for_timeout(500)

            def shot(path):
                pg.screenshot(path=str(path), clip=CLIP, animations="allow")
            if m["scene"]:
                fr = next(f for f in pg.frames if f.url.split("?")[0].endswith(m["src"]))
                fr.evaluate("window.renderAt(0)")
                pg.wait_for_timeout(100)
                png0 = base.with_name(base.name + "-0.png")
                shot(png0)
                steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="still", png=png0))
                beats = [0] + fr.evaluate("window.BEATS")
                if m["pdfbeat"]:   # data-pdf-beat on the section: the static view and the clip end at that beat (not on a later aside)
                    beats = beats[:m["pdfbeat"] + 1]
                for j in range(1, len(beats)):
                    d = WORK / f"s{k:02d}-{j}"
                    shutil.rmtree(d, ignore_errors=True)
                    d.mkdir()
                    t, n = beats[j - 1], 0
                    while True:
                        fr.evaluate(f"window.renderAt({min(t, beats[j])})")
                        shot(d / f"f{n:04d}.png")
                        n += 1
                        if t >= beats[j]:
                            break
                        t += DT
                    n = hold_end(d, n)
                    mp4 = WORK / f"s{k:02d}-{j}.mp4"
                    encode(d, mp4)
                    steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="video", mp4=mp4,
                                      png=d / "f0000.png", last=d / f"f{n - 1:04d}.png", frames=n))
                final[k] = steps[-1].get("last", png0)
            else:
                pg.evaluate("document.getAnimations().forEach(x => x.finish())")
                pg.wait_for_timeout(100)
                png0 = base.with_name(base.name + "-0.png")
                shot(png0)
                steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="still", png=png0))
                final[k] = png0
                for j in range(1, m["nsteps"] + 1):
                    pg.evaluate("document.getAnimations().forEach(x => x.finish()); window.__old = new Set(document.getAnimations())")
                    pg.keyboard.press("ArrowRight")
                    pg.evaluate("window.__new = () => document.getAnimations().filter(x => !window.__old.has(x));"
                                " window.__new().forEach(x => x.pause())")
                    d = WORK / f"s{k:02d}-{j}"
                    shutil.rmtree(d, ignore_errors=True)
                    d.mkdir()
                    dur, n, t = 1000, 0, 0
                    while t <= dur:
                        pg.evaluate(f"window.__new().forEach(x => {{ x.currentTime = {t}; }})")
                        shot(d / f"f{n:04d}.png")
                        n += 1
                        pg.clock.run_for(int(DT))
                        t += DT
                    pg.clock.run_for(400)
                    pg.evaluate("document.getAnimations().forEach(x => x.finish())")
                    shot(d / f"f{n:04d}.png")
                    n += 1
                    n = hold_end(d, n)
                    mp4 = WORK / f"s{k:02d}-{j}.mp4"
                    encode(d, mp4)
                    steps.append(dict(slide=k, title=m["title"], notes=m["notes"], kind="video", mp4=mp4,
                                      png=d / "f0000.png", last=d / f"f{n - 1:04d}.png", frames=n))
                    final[k] = steps[-1]["last"]
            # Clickable areas (LinkedIn and pull requests on the Team slide), in slide pixels.
            links[k] = pg.evaluate("""() => [...document.querySelectorAll('.slide.on a[href]')].map(a => {
                const r = a.getBoundingClientRect();
                return {x: r.left, y: r.top, w: r.width, h: r.height, href: a.href}; }).filter(l => l.w > 4 && l.h > 4
                  && l.x >= 0 && l.y >= 0 && l.x + l.w <= 1280 && l.y + l.h <= 720 && /^https?:/.test(l.href))""")
            print(f"slide {k}: {sum(1 for s in steps if s['slide'] == k)} pptx slides, {len(links[k])} links", flush=True)
        b.close()
    MANIFEST.write_text(json.dumps({"steps": steps, "final": final, "links": links, "n_slides": n_slides},
                                   default=str, indent=1))

# ------------------------------------------------------------------ PowerPoint
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PAUSE_S = 0.6        # still time between two joined steps, so each step reads before the next starts
TITLE_HOLD_S = 3.0   # slide 1: hold the title card (names, course, date) before the funnel plays
DEMO_LEAD_S = 4.0    # live-demo slide: the four things to watch, before the recording starts
MAX_S, FIT_S = 20.0, 14.0   # a joined build longer than MAX_S is sped up to FIT_S


def duration_s(mp4):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(mp4)],
                         check=True, capture_output=True, text=True).stdout
    return float(json.loads(out)["format"]["duration"])


def join_build(k, group):
    """One MP4 with every build step of deck slide k, in order: what plays by itself when the pptx slide opens."""
    out = WORK / f"s{k:02d}-build.mp4"
    norm = f"fps={FPS},scale=1920:1080,setsar=1,format=yuv420p"
    inputs, parts, holds = [], [], []
    if group[-1]["kind"] == "demo":
        # The slide itself for a moment, then the recording at its real speed (never sped up: it is narrated live).
        inputs = ["-loop", "1", "-framerate", str(FPS), "-t", str(DEMO_LEAD_S), "-i", str(group[0]["png"]),
                  "-i", str(group[-1]["mp4"])]
        parts, speed = [f"[0:v]{norm}[v0]", f"[1:v]{norm}[v1]"], 1.0
    else:
        clips = [st["mp4"] for st in group if st["kind"] == "video"]
        for i, mp4 in enumerate(clips):
            inputs += ["-i", str(mp4)]
            hold = 0.0 if i == len(clips) - 1 else (TITLE_HOLD_S if k == 1 and i == 0 else PAUSE_S)
            holds.append(hold)
            parts.append(f"[{i}:v]{norm},tpad=stop_mode=clone:stop_duration={hold}[v{i}]")
        total = sum(duration_s(c) for c in clips) + sum(holds)
        speed = FIT_S / total if total > MAX_S else 1.0
    n = len(parts)
    graph = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[c];"
    graph += f"[c]setpts=PTS*{speed:.4f},fps={FPS}[o]" if speed < 1 else "[c]null[o]"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[o]", "-an",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
                    "-movflags", "+faststart", str(out)], check=True)
    return out, speed


def autoplay_timing(spid, dur_ms):
    """The timing PowerPoint writes for a video set to Start: Automatically, and nothing else: tmRoot > mainSeq >
    one par that begins with the slide (onBegin of the main sequence) > Play from 0 as an afterEffect, then the
    video's media node (muted, holds its last frame). No click effects, so every Next goes to the next slide."""
    return etree.fromstring(
        f'<p:timing xmlns:p="{P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
        '<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>'
        '<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>'
        '<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
        '<p:par><p:cTn id="5" presetID="1" presetClass="mediacall" presetSubtype="0" fill="hold" nodeType="afterEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
        f'<p:cmd type="call" cmd="playFrom(0.0)"><p:cBhvr><p:cTn id="6" dur="{dur_ms}" fill="hold"/><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:cmd>'
        '</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>'
        '</p:childTnLst></p:cTn>'
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>'
        f'<p:video><p:cMediaNode vol="0" mute="1"><p:cTn id="7" fill="hold" display="0"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst></p:cTn>'
        f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cMediaNode></p:video>'
        '</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')


def set_timing(slide, timing):
    old = slide._element.find(f"{{{P}}}timing")
    if old is not None:
        slide._element.remove(old)
    ext = slide._element.find(f"{{{P}}}extLst")  # CT_Slide order: cSld, clrMapOvr, transition, timing, extLst
    if ext is not None:
        ext.addprevious(timing)
    else:
        slide._element.append(timing)


def duration_ms(mp4):
    return int(duration_s(mp4) * 1000)


def click_catcher(s):
    """A transparent full-slide rectangle above the video: a mouse click on it advances the slide (a click on the
    video itself would pause it)."""
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    r.line.fill.background()
    r.fill.solid()
    r.fill.fore_color.rgb = RGBColor(255, 255, 255)
    etree.SubElement(r._element.spPr.find(f"{{{A}}}solidFill")[0], f"{{{A}}}alpha").set("val", "0")
    r.name = "Click to advance"


def add_links(s, k):
    """Transparent clickable rectangles over the LinkedIn and pull-request links; returns their shape ids."""
    ids = []
    for ln in links.get(k, []):
        r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(ln["x"] / 1280 * W)), Emu(int(ln["y"] / 720 * H)),
                               Emu(int(ln["w"] / 1280 * W)), Emu(int(ln["h"] / 720 * H)))
        r.line.fill.background()
        r.click_action.hyperlink.address = ln["href"]
        r.fill.solid()
        r.fill.fore_color.rgb = RGBColor(255, 255, 255)
        # fully transparent fill: the picture stays visible, the area stays clickable
        etree.SubElement(r._element.spPr.find(f"{{{A}}}solidFill")[0], f"{{{A}}}alpha").set("val", "0")
        ids.append(r.shape_id)
    return ids


def notes(s, st):
    s.notes_slide.notes_text_frame.text = f"{st['slide']}. {st['title']}\n{st['notes'].strip()}"


prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
W, H = prs.slide_width, prs.slide_height
n_videos = 0
if a.per_step:
    # One pptx slide per deck step; each clip starts with its slide, over a still of its end state.
    for st in steps:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if st["kind"] == "still":
            s.shapes.add_picture(str(st["png"]), 0, 0, W, H)
        else:
            s.shapes.add_picture(str(st["last"]), 0, 0, W, H)           # end state underneath
            mv = s.shapes.add_movie(str(st["mp4"]), 0, 0, W, H, poster_frame_image=str(st["png"]), mime_type="video/mp4")
            set_timing(s, autoplay_timing(mv.shape_id, duration_ms(st["mp4"])))
            click_catcher(s)
            n_videos += 1
        if st["kind"] != "demo" and st is [x for x in steps if x["slide"] == st["slide"]][-1]:
            add_links(s, st["slide"])
        notes(s, st)
    pptx_path = pathlib.Path(a.out + "_steps.pptx")
else:
    # One pptx slide per deck slide: the final-state still, one autoplaying video of the whole build on top (poster:
    # the same still), a transparent click catcher, then the links. No click animations.
    for k in sorted({st["slide"] for st in steps}):
        group = [st for st in steps if st["slide"] == k]
        s = prs.slides.add_slide(prs.slide_layouts[6])
        end_png = poster = str(final.get(k) or group[-1].get("last") or group[0]["png"])
        if group[-1]["kind"] == "demo":
            end_png = str(group[-1]["last"])  # the recording's last frame: the slide never snaps back when it ends
        s.shapes.add_picture(end_png, 0, 0, W, H)
        if any(st["kind"] in ("video", "demo") for st in group):
            build, speed = join_build(k, group)
            mv = s.shapes.add_movie(str(build), 0, 0, W, H, poster_frame_image=poster, mime_type="video/mp4")
            set_timing(s, autoplay_timing(mv.shape_id, duration_ms(build)))
            n_videos += 1
            print(f"slide {k}: {duration_s(build):.1f} s build" + (f" (sped up x{1 / speed:.2f})" if speed < 1 else ""),
                  flush=True)
        click_catcher(s)
        if group[-1]["kind"] != "demo":
            add_links(s, k)
        notes(s, group[0])
    pptx_path = pathlib.Path(a.out + ".pptx")
prs.save(pptx_path)
print("saved", pptx_path, len(prs.slides), "pptx slides,", n_videos, "videos,",
      round(pptx_path.stat().st_size / 1e6, 1), "MB", flush=True)

# ------------------------------------------------------------------ PDF
pdf_path = pathlib.Path(a.out + ".pdf")
c = canvas.Canvas(str(pdf_path), pagesize=(1280, 720))
c.setTitle("AutoCV: final presentation")
for k in sorted(final):
    c.drawImage(ImageReader(str(final[k])), 0, 0, 1280, 720)
    for ln in links.get(k, []):
        c.linkURL(ln["href"], (ln["x"], 720 - ln["y"] - ln["h"], ln["x"] + ln["w"], 720 - ln["y"]), relative=0)
    c.showPage()
c.save()
print("saved", pdf_path, len(final), "pages,", round(pdf_path.stat().st_size / 1e6, 1), "MB", flush=True)
