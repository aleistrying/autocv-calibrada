/* Step player for an animated scene, like the build steps of a presentation slide.

   A scene defines:
     window.DURATION_MS          total length of its timeline
     window.renderAt(ms)         draws the scene at time ms (a pure function of time)
     window.BEATS = [t1, ..., tn]  where each step STOPS (ms, increasing, last = DURATION_MS).
                                 Without BEATS the whole timeline is one step.

   Step 0 is the frame at 0 ms: the scene's title, fully drawn, and nothing else. Arriving on a slide shows
   step 0 and waits, so the audience reads the title first; the first press plays step 1. Step k is the frame
   at BEATS[k-1]. "Next" plays the motion from the current stop to the next one, then waits; "back" jumps to
   the previous stop at once, like a slide.

   Keys when the scene is opened on its own: → / Space / PageDown / click = next, ← / PageUp = back,
   R = replay the current step, Home = start, End = last step.
   URL options: ?speed=0.7 slower, ?end opens on the last step, ?render keeps the player off (render.py).

   Inside the deck (an <iframe>) the deck sends postMessage({cmd}) with cmd = "enter" (show step 0, the
   title, and wait), "enterEnd" (show the last step, when coming back from the next slide), "next",
   "back", "replay". After every change the scene posts {type: "beat", beat, total, playing} to the
   parent, so the deck knows whether → still belongs to the animation or moves to the next slide.
   With reduced motion every step jumps straight to its stop. */
(function () {
  const q = new URLSearchParams(location.search);
  if (q.has("render")) return;
  const embedded = window.parent !== window;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let speed, stops, total, beat = 0, run = 0, playing = false;

  const timeOf = (k) => (k <= 0 ? 0 : stops[k - 1]);
  function report() {
    if (embedded) window.parent.postMessage({ type: "beat", beat, total, playing }, "*");
  }
  function show(k) {
    run++; playing = false; beat = Math.max(0, Math.min(total, k));
    window.renderAt(timeOf(beat)); report();
  }
  function playTo(k) {
    if (k < 1 || k > total) return false;
    const from = timeOf(k - 1), to = timeOf(k);
    if (reduce) { show(k); return true; }
    const id = ++run; let start = null; playing = true; beat = k; report();
    requestAnimationFrame(function frame(now) {
      if (id !== run) return;
      if (start === null) start = now;
      const t = Math.min(from + (now - start) * speed, to);
      window.renderAt(t);
      if (t < to) requestAnimationFrame(frame);
      else { playing = false; report(); }
    });
    return true;
  }
  /* "next" while a step is still moving finishes that step at once (a second press skips the motion). */
  const next = () => (playing ? (show(beat), true) : playTo(beat + 1));
  const back = () => (playing ? (show(beat - 1), true) : beat > 0 ? (show(beat - 1), true) : false);
  const replay = () => (beat > 0 ? playTo(beat) : playTo(1));
  const api = { next, back, replay, enter: () => show(0), enterEnd: () => show(total) };

  window.addEventListener("load", () => {
    speed = parseFloat(q.get("speed") || window.PLAY_SPEED || 1);
    stops = (window.BEATS && window.BEATS.length ? window.BEATS : [window.DURATION_MS]).slice();
    total = stops.length;
    if (q.has("end")) return show(total);
    show(0);   // the title only; the first press plays step 1 (on its own as well as inside the deck)
  });
  window.addEventListener("message", (e) => {
    const cmd = e.data && e.data.cmd;
    if (cmd && api[cmd]) api[cmd]();
  });
  /* Inside the deck: once a click puts focus in this frame, keys and clicks go back to the deck, so the
     arrows never get stuck here. A click on a link or button only does its own job (it never moves a step). */
  if (embedded) {
    addEventListener("keydown", (e) => {
      if (["ArrowRight", "ArrowLeft", " ", "PageDown", "PageUp", "Enter", "Backspace", "Home", "End"].includes(e.key)) e.preventDefault();
      window.parent.postMessage({ type: "key", key: e.key }, "*");
    });
    addEventListener("click", (e) => {
      if (e.target.closest && e.target.closest("a, button, input, select, textarea, video, label, [data-no-advance]")) { e.stopPropagation(); return; }
      window.parent.postMessage({ type: "click", fx: e.clientX / innerWidth }, "*");
    });
  }
  if (!embedded) {
    addEventListener("click", (e) => { if (!(e.target.closest && e.target.closest("a, button, input, select, textarea, video, label, [data-no-advance]"))) next(); });
    addEventListener("keydown", (e) => {
      const k = e.key;
      if (k === "ArrowRight" || k === " " || k === "PageDown" || k === "Enter") { e.preventDefault(); next(); }
      else if (k === "ArrowLeft" || k === "PageUp") { e.preventDefault(); back(); }
      else if (k === "r" || k === "R") replay();
      else if (k === "Home") { show(0); }
      else if (k === "End") show(total);
    });
  }
  window.player = api;
})();
