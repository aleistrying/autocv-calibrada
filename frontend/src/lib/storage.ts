/**
 * One-bit flags in localStorage ("this user has seen X"), shared by the onboarding gate and the tour.
 * Storage can be blocked (private mode, a strict browser): reading then says "seen", so nothing loops
 * on every visit, and writing does nothing, because the server keeps the real per-user flag.
 */
export function readFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === "1";
  } catch {
    return true;
  }
}

export function writeFlag(key: string): void {
  try {
    localStorage.setItem(key, "1");
  } catch {
    /* storage blocked: the server flag still holds */
  }
}
