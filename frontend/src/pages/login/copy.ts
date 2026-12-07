/**
 * Every string on the login page, in one table (the app's i18n pattern: one copy table per feature, like
 * pages/onboarding/choices.ts). English only for now; a second language is a second table with the same keys.
 */
import type { IconName } from "../../components/Icon";
import type { DemoUser } from "../../api/types";

export const LOGIN = {
  headline: "Fewer jobs. Better fits.",
  valueProp: "AutoCV reads your CV, checks every job in Canada against it, and shows the few that fit, each with its reasons.",
  previewCaption: "What a match looks like (synthetic example)",
  trust: "Nothing is applied or sent without your OK.",
  signInTitle: "Sign in",
  createTitle: "Create your account",
  createSub: "Free for the class demo. No CV needed to start.",
  name: "Name",
  namePlaceholder: "What we call you",
  email: "Email",
  emailPlaceholder: "you@example.com",
  password: "Password",
  passwordHint: "At least 10 characters.",
  showPassword: "Show password",
  hidePassword: "Hide password",
  signIn: "Sign in",
  signingIn: "Signing in…",
  create: "Create account",
  creating: "Creating account…",
  noAccount: "New to AutoCV?",
  haveAccount: "Already have an account?",
  toCreate: "Create account",
  toSignIn: "Sign in",
  or: "or",
  emailInvalid: "Enter an email like name@example.com.",
  passwordShort: "Use at least 10 characters.",
  passwordEmpty: "Enter your password.",
  takenFix: "Sign in instead",
  disabledReason: "Email sign-in is off on this server. Use a demo account below.",
  checking: "Checking sign-in options…",
  demoTitle: "Try the demo",
  demoBadge: "Synthetic data",
  demoNote: "Made-up people. New users are deleted after 24 hours.",
  demoOff: "Demo accounts are off on this server.",
  about: "About AutoCV",
  course: "AML-3303 · Lambton College",
} as const;

/** The three demo choices. `label` stays "Continue as … (demo)": tests and the deck's auto-demo look for it. */
export const DEMO_USERS: { key: DemoUser; label: string; sub: string; initial: string; icon?: IconName }[] = [
  { key: "ana", label: "Continue as Ana (demo)", sub: "Data analyst · Radar ready", initial: "A" },
  { key: "ben", label: "Continue as Ben (demo)", sub: "Mechanical engineer · Radar ready", initial: "B" },
  { key: "new", label: "New user (demo)", sub: "Empty account · see the setup", initial: "", icon: "plus" },
];

/** The preview card on the left. Synthetic, in the app's own words (Strong fit, Needs your answer). */
export const PREVIEW = {
  title: "Data Analyst",
  company: "Northwind Health",
  place: "Ottawa, ON · Hybrid",
  reasons: [
    { ok: true, text: "SQL and Power BI", quote: "“Built Power BI dashboards from SQL Server data”" },
    { ok: true, text: "Bachelor's degree", quote: "“B.Sc. Statistics, 2024”" },
    { ok: false, text: "Driver's licence?", quote: "The posting asks; your CV doesn't say." },
  ],
} as const;
