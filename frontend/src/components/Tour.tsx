/**
 * First-run spotlight tour (docs/UI_PRINCIPLES.md rule 7 and G8): four short steps that outline the
 * REAL elements on the Radar, never slides. Each step dims the page, draws a ring around one element
 * and shows a small card with Skip and Next.
 *
 * When it shows:
 * - Automatically once per account, the first time the Radar has at least one job card (before that the
 *   steps would have nothing to point at). "Seen" is kept on the server (preferences.tour_seen_at, set by
 *   POST /v1/preferences/tour-seen), so a second browser does not start it again; this browser also keeps it in
 *   localStorage per user id, so it knows at once without waiting for the profile.
 * - Never automatically for the seeded demo accounts (Ana and Ben, `isSeededDemo`): the presentation's
 *   auto-demo and the recorded video sign in as Ana and must not find a tour in the way. They can still replay
 *   it. "New user (demo)" guests get it, like a real new user.
 * - Any time from "Take the tour" in the header's help menu (`useTour().start()`).
 *
 * Accessibility: the card is a modal dialog, focus starts on Next, Tab stays inside, Escape skips.
 * Motion: the ring glides between steps with the motion tokens; the global reduced-motion rule in
 * index.css turns that (and the card's rise-in) into an instant change.
 */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { isSeededDemo, useAuth } from "../auth";
import { Button } from "./ui";
import { onboardingSeen } from "../lib/onboardingSeen";
import { readFlag, writeFlag } from "../lib/storage";

interface Step {
  /** CSS selectors tried in order; the first visible match is outlined. No match: the step is skipped. */
  targets: string[];
  title: string;
  body: string;
}

const STEPS: Step[] = [
  {
    targets: ['[data-testid="job-card"]'],
    title: "Your matches",
    body: "A short list each day, best fit first. Open a card to see the details.",
  },
  {
    targets: ['[data-testid="job-card"] [aria-label="Why it fits"]'],
    title: "Why it fits",
    body: "Each check mark is one reason, taken from your CV, your preferences or the posting.",
  },
  {
    // Outline a real unknown chip when there is one; otherwise the first card, with the same words.
    targets: ['[data-testid="unknown-chip"]', '[data-testid="job-card"]'],
    title: "Needs your answer",
    body: "A yellow chip means we could not check something. Tap it to answer. Unknown never hides a job.",
  },
  {
    targets: ['[data-testid="ask-open"]'],
    title: "Ask the assistant",
    body: "Ask about your jobs. Answers show their sources, and changes wait for your OK.",
  },
];

const seenKey = (userId: number) => `autocv.tourSeen.${userId}`;

// Blocked storage reads as seen: better no tour than one on every visit.
const seenHere = (userId: number) => readFlag(seenKey(userId));
const rememberHere = (userId: number) => writeFlag(seenKey(userId));

const PAD = 6; // space between the element and the ring, in px

function findTarget(step: Step): HTMLElement | null {
  for (const sel of step.targets) {
    const el = [...document.querySelectorAll<HTMLElement>(sel)].find((e) => e.getClientRects().length > 0);
    if (el) return el;
  }
  return null;
}

const TourContext = createContext<{ start: () => void } | null>(null);

/** Returns `{ start }` to (re)play the tour, e.g. from the header help menu; throws outside <TourProvider>. */
export function useTour() {
  const ctx = useContext(TourContext);
  if (!ctx) throw new Error("useTour must be used inside <TourProvider>");
  return ctx;
}

export function TourProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const [index, setIndex] = useState<number | null>(null);
  const [replay, setReplay] = useState(false);
  // A real user who has not seen it in this browser: ask the server (same query key as the Profile page).
  const mayAuto = !!user && !isSeededDemo(user) && !seenHere(user.id);
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile, enabled: mayAuto });
  const seenElsewhere = !!profile.data?.preferences.tour_seen_at;
  // Only after the onboarding is done (or skipped): the first-run user sees /welcome first, never the tour.
  const onboarded = !!user && (onboardingSeen(user.id) || !!profile.data?.preferences.onboarded_at);
  const auto = mayAuto && !!profile.data && !seenElsewhere && onboarded;

  // Seen in another browser: remember it here too, so this browser stops asking.
  useEffect(() => {
    if (mayAuto && seenElsewhere && user) rememberHere(user.id);
  }, [mayAuto, seenElsewhere, user]);

  const begin = useCallback(() => {
    // "Once" means once, even if it is closed mid-way: remembered here and, for the account, on the server.
    if (user && !seenHere(user.id)) {
      rememberHere(user.id);
      if (!isSeededDemo(user)) api.markTourSeen().catch(() => {}); // fire and forget: worst case, once more elsewhere
    }
    setIndex(0);
  }, [user]);

  // Replay from the header: go to the Radar first, then start once a card is on screen.
  const start = useCallback(() => {
    setReplay(true);
    if (pathname !== "/") navigate("/");
  }, [pathname, navigate]);

  // Wait (cheaply) for the first job card on the Radar, then start: automatically for a new real
  // user, or because the user asked for a replay.
  useEffect(() => {
    if (!user || pathname !== "/" || index !== null) return;
    if (!auto && !replay) return;
    const timer = window.setInterval(() => {
      if (!document.querySelector('[data-testid="job-card"]')) return;
      window.clearInterval(timer);
      setReplay(false);
      begin();
    }, 250);
    return () => window.clearInterval(timer);
  }, [user, pathname, index, replay, auto, begin]);

  // Leaving the Radar ends the tour (its targets are gone).
  useEffect(() => {
    if (pathname !== "/") setIndex(null);
  }, [pathname]);

  return (
    <TourContext.Provider value={{ start }}>
      {children}
      {index !== null && <TourOverlay index={index} setIndex={setIndex} />}
    </TourContext.Provider>
  );
}

function TourOverlay({ index, setIndex }: { index: number; setIndex: (i: number | null) => void }) {
  const [rect, setRect] = useState<DOMRect | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const [cardH, setCardH] = useState(0);
  const step = STEPS[index];
  const last = index === STEPS.length - 1;
  const close = useCallback(() => setIndex(null), [setIndex]);

  // Find the step's element; skip the step if it is not on screen.
  useLayoutEffect(() => {
    const el = findTarget(step);
    if (!el) {
      setIndex(last ? null : index + 1);
      return;
    }
    // Instant scroll: the ring's own glide already shows where the next element is, and a smooth
    // scroll under a moving ring made it trail behind its element on phones.
    el.scrollIntoView({ block: "center" });
    const measure = () => setRect(el.getBoundingClientRect());
    measure();
    // Follow the element while the page scrolls (smooth scroll, phone toolbars) or resizes.
    window.addEventListener("scroll", measure, true);
    window.addEventListener("resize", measure);
    return () => {
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("resize", measure);
    };
  }, [index, step, last, setIndex]);

  // Focus Next once per step, as soon as the card exists (not on every re-measure, so Tab to Skip sticks).
  const focusedStep = useRef<number | null>(null);
  const shown = rect !== null;
  useEffect(() => {
    if (!shown || focusedStep.current === index) return;
    focusedStep.current = index;
    cardRef.current?.querySelector<HTMLButtonElement>('[data-testid="tour-next"]')?.focus();
  }, [index, shown]);

  useLayoutEffect(() => {
    if (cardRef.current) setCardH(cardRef.current.offsetHeight);
  }, [index, rect]);

  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
    // Keep Tab inside the card: it only has Skip and Next.
    if (e.key === "Tab" && cardRef.current) {
      const buttons = [...cardRef.current.querySelectorAll<HTMLButtonElement>("button")];
      const i = buttons.indexOf(document.activeElement as HTMLButtonElement);
      e.preventDefault();
      buttons[(i + (e.shiftKey ? -1 : 1) + buttons.length) % buttons.length]?.focus();
    }
  };

  if (!rect) return null;
  // The card goes below the element when it fits, otherwise above; it never leaves the viewport.
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cardW = Math.min(360, vw - 32);
  const below = rect.bottom + PAD + 12;
  const top = below + cardH <= vh - 8 ? below : Math.max(8, rect.top - PAD - 12 - cardH);
  const left = Math.min(Math.max(16, rect.left), vw - cardW - 16);

  return createPortal(
    <div className="fixed inset-0 z-[45]" data-testid="tour" onKeyDown={onKey}>
      {/* Clicks on the dimmed page do nothing while the tour is open (Skip closes it). */}
      <div className="absolute inset-0" aria-hidden="true" />
      <div
        className="pointer-events-none fixed rounded-xl outline-3 outline-focus transition-[top,left,width,height] duration-[var(--dur-3)] ease-[var(--ease-out)]"
        style={{
          top: rect.top - PAD,
          left: rect.left - PAD,
          width: rect.width + PAD * 2,
          height: rect.height + PAD * 2,
          boxShadow: "0 0 0 9999px var(--scrim)", // the dim layer with a hole where the element is
        }}
        data-testid="tour-highlight"
      />
      <div
        ref={cardRef}
        key={index}
        role="dialog"
        aria-modal="true"
        aria-labelledby="tour-title"
        aria-describedby="tour-body"
        className="anim-rise fixed flex flex-col gap-2 rounded-xl border border-line bg-card p-4 text-ink shadow-xl"
        style={{ top, left, width: cardW }}
      >
        <p className="text-xs font-semibold text-ink-muted" data-testid="tour-step">
          Step {index + 1} of {STEPS.length}
        </p>
        <h2 id="tour-title" className="text-lg font-bold leading-tight">
          {step.title}
        </h2>
        <p id="tour-body" className="text-[0.9375rem]">
          {step.body}
        </p>
        <div className="mt-1 flex items-center justify-end gap-2">
          {!last && (
            <Button variant="ghost" onClick={close} data-testid="tour-skip">
              Skip
            </Button>
          )}
          <Button variant="primary" onClick={() => setIndex(last ? null : index + 1)} data-testid="tour-next">
            {last ? "Done" : "Next"}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
