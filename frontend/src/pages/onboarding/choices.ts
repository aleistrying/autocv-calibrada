/** Answer labels shared by the onboarding wizard and the Profile's preferences summary. */
import type { DegreeStrictness, FitFocus, WorkMode } from "../../api/types";

export const FOCUS: { value: FitFocus; label: string; sub: string }[] = [
  { value: "skills", label: "Jobs I'm good at", sub: "Your strongest skills lead." },
  { value: "mix", label: "A mix", sub: "Skills and where you want to go." },
  { value: "direction", label: "Where I want to go", sub: "For a career change." },
];
export const MODES: { value: WorkMode; label: string }[] = [
  { value: "onsite", label: "On-site" },
  { value: "hybrid", label: "Hybrid" },
  { value: "remote", label: "Remote" },
];

/** "Jobs that ask for a degree above mine" (backend: preferences.degree_strictness, docs/EDUCATION_RULES.md M rows). */
export const DEGREE_TITLE = "Jobs that ask for a degree above mine";
export const DEGREE: { value: DegreeStrictness; label: string; sub: string }[] = [
  { value: "strict", label: "Hide", sub: "Default. They stay blocked." },
  { value: "aim_high", label: "Show lower in the list", sub: "A master's job with your bachelor's: never Strong." },
];

export const money = (n: number) => `$${Math.round(n / 1000)}k`;
