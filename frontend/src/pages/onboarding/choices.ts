/** Answer labels shared by the onboarding wizard and the Profile's preferences summary. */
import type { FitFocus, WorkMode } from "../../api/types";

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

export const money = (n: number) => `$${Math.round(n / 1000)}k`;
