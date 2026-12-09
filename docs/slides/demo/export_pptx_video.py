# ruff: noqa: E501  (PowerPoint timing XML templates are kept on one line each)
"""Export docs/slides/deck.html to a PowerPoint with the same motion, plus a static PDF.

    python3 docs/slides/demo/export_pptx_video.py [--theme light] [--fps 24] [--only 8,9]

PowerPoint: one pptx slide per deck step. Each step slide holds a short MP4 of that step's animation that starts
automatically, so pressing the right arrow in PowerPoint looks like pressing it in the HTML deck. Step 0 of every
slide (the title) is a still picture, and each step's first frame is the previous step's last frame.
The live-demo slide is one pptx slide that plays the backup recording (media/demo-ana.mp4); the live app is not
embedded. Speaker notes go to every pptx slide. The Team slide keeps its LinkedIn and pull-request links as
clickable areas over the picture.

PDF: the final state of every deck slide, one page each, with the same links on the Team page.

Frames are rendered deterministically: scene slides call the scene's renderAt(ms) frame by frame; plain slides pause
their CSS animations and step currentTime (count-ups run on Playwright's fake clock). Clips are H.264 MP4.

Needs: playwright (chromium), python-pptx, lxml, reportlab, ffmpeg. Output: docs/slides/AutoCV_final_deck.pptx and
docs/slides/AutoCV_final_deck.pdf. Frames and clips go to a temporary folder (--work), not to the repo.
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
a = ap.parse_args()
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
        demo: s.classList.contains('demo-live'), scene: !!s.querySelector('iframe.frame'),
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

# ------------------------------------------------------------------ PowerPoint
P = "http://schemas.openxmlformats.org/presentationml/2006/main"


def autoplay_timing(spid, dur_ms):
    return etree.fromstring(f'''<p:timing xmlns:p="{P}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>
<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>
<p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:par><p:cTn id="5" presetID="1" presetClass="mediacall" presetSubtype="0" fill="hold" nodeType="afterEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>
<p:cmd type="call" cmd="playFrom(0.0)"><p:cBhvr><p:cTn id="6" dur="{dur_ms}" fill="hold"/><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cBhvr></p:cmd>
</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>
</p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>
<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>
<p:video><p:cMediaNode vol="0" mute="1"><p:cTn id="7" fill="hold" display="1"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst></p:cTn><p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl></p:cMediaNode></p:video>
</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>''')


def duration_ms(mp4):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(mp4)],
                         check=True, capture_output=True, text=True).stdout
    return int(float(json.loads(out)["format"]["duration"]) * 1000)


prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
W, H = prs.slide_width, prs.slide_height
for st in steps:
    s = prs.slides.add_slide(prs.slide_layouts[6])
    if st["kind"] == "still":
        s.shapes.add_picture(str(st["png"]), 0, 0, W, H)
    else:
        if st["kind"] in ("video", "demo"):
            s.shapes.add_picture(str(st["last"]), 0, 0, W, H)           # end state underneath
        mv = s.shapes.add_movie(str(st["mp4"]), 0, 0, W, H, poster_frame_image=str(st["png"]), mime_type="video/mp4")
        old = s._element.find(f"{{{P}}}timing")
        if old is not None:
            s._element.remove(old)
        s._element.append(autoplay_timing(mv.shape_id, duration_ms(st["mp4"])))
    # clickable areas over the picture, on the last pptx slide of a deck slide that has links
    if st["kind"] != "demo" and links.get(st["slide"]) and st is [x for x in steps if x["slide"] == st["slide"]][-1]:
        for ln in links[st["slide"]]:
            r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(ln["x"] / 1280 * W)), Emu(int(ln["y"] / 720 * H)),
                                   Emu(int(ln["w"] / 1280 * W)), Emu(int(ln["h"] / 720 * H)))
            r.fill.background()
            r.line.fill.background()
            r.click_action.hyperlink.address = ln["href"]
            r.fill.solid()
            r.fill.fore_color.rgb = RGBColor(255, 255, 255)
            # fully transparent fill: the picture stays visible, the area stays clickable
            sp = r._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill")
            clr = sp[0]
            etree.SubElement(clr, "{http://schemas.openxmlformats.org/drawingml/2006/main}alpha").set("val", "0")
    s.notes_slide.notes_text_frame.text = f"{st['slide']}. {st['title']}\n{st['notes'].strip()}"
pptx_path = pathlib.Path(a.out + ".pptx")
prs.save(pptx_path)
print("saved", pptx_path, len(steps), "pptx slides,", sum(1 for s in steps if s["kind"] != "still"), "videos,",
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
