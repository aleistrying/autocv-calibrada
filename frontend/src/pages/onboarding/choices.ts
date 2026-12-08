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

/** "Open to relocating?" (backend: preferences.open_to_relocate + relocate_to, ml/gates.py gate_location). */
export type Relocate = "no" | "anywhere" | "only";
export const RELOCATE_TITLE = "Open to relocating?";
export const RELOCATE: { value: Relocate; label: string }[] = [
  { value: "no", label: "No" },
  { value: "anywhere", label: "Anywhere in Canada" },
  { value: "only", label: "Only to…" },
];
/** The three answers from the two saved fields: a list means "only to", else the flag decides. */
export const relocateMode = (open: boolean | undefined, to: string[] | undefined): Relocate =>
  to?.length ? "only" : open ? "anywhere" : "no";
/** The Profile summary's value: "No", "Anywhere in Canada", "Only to Calgary, AB · BC". */
export const relocateText = (mode: Relocate, to: string[]) =>
  mode === "only" && to.length ? `Only to ${to.join(" · ")}` : mode === "anywhere" ? "Anywhere in Canada" : "No";
/** The wizard summary's extra line under "Where": "Would move anywhere in Canada", "Would move to Calgary, AB". */
export const relocateLine = (mode: Relocate, to: string[]) =>
  mode === "only" && to.length ? `Would move to ${to.join(" · ")}` : mode === "anywhere" ? "Would move anywhere in Canada" : undefined;

export { money } from "../../format"; // re-exported: the wizard and Profile import it from here
