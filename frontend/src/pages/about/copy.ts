/**
 * Every string on the About page, in one table (same i18n pattern as pages/login/copy.ts). Each claim here is
 * something the product does today: keep it true when the product changes.
 */
import type { IconName } from "../../components/Icon";

export const ABOUT = {
  title: "About AutoCV",
  lead: "A short, explained job feed for Canada, built from the facts in your CV.",
  backToApp: "Back to the app",
  backToSignIn: "Back to sign in",
  stepsTitle: "How it works",
  matchingTitle: "How matching works",
  privacyTitle: "Your privacy",
  teamTitle: "The team",
  beta: "Beta",
  course: "AML-3303 Software Tools and Emerging Technologies · Lambton College · Fall 2026",
  demoNote: "Demo accounts and demo jobs are synthetic.",
} as const;

export const STEPS: { icon: IconName; title: string; text: string }[] = [
  { icon: "upload", title: "Add your CV", text: "We pull out your facts. You confirm each one." },
  { icon: "radar", title: "Get a short feed", text: "Only the jobs that fit, a few a day." },
  { icon: "check", title: "See why", text: "Every match shows its reasons and what's missing." },
];

export const MATCHING: { icon: IconName; title: string; text: string; beta?: boolean }[] = [
  { icon: "shield", title: "Rules first", text: "Must-haves like permits, degree and location are checked by rules. Each job gets a clear label." },
  { icon: "sparkles", title: "Optional AI re-rank", text: "If you turn it on, an AI model re-orders your top matches. The labels still come from the rules.", beta: true },
  { icon: "fileText", title: "Evidence quotes", text: "A reason quotes the line it came from, in your CV or the posting." },
];

export const PRIVACY: { icon: IconName; title: string; text: string }[] = [
  { icon: "eyeOff", title: "Contact details removed", text: "Email, phone, address and links are stripped before any text reaches an AI model." },
  { icon: "lock", title: "Nothing without your OK", text: "AutoCV never applies or sends anything for you. Changes wait for your approval." },
];

/** First names only, with the area each person owns (docs/PLAN.md §3). */
export const TEAM: { name: string; role: string }[] = [
  { name: "Alejandro", role: "Lead, data and deployment" },
  { name: "David", role: "Frontend and UX" },
  { name: "Lili", role: "Matching and ML" },
  { name: "Carlos", role: "Backend and auth" },
  { name: "Brayan", role: "AI assistant and evaluation" },
];
