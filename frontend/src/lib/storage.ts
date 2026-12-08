/**
 * localStorage helpers. One-bit flags ("this user has seen X"), shared by the onboarding gate and the tour.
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

/** A JSON value saved under `key`, or null when it is missing, unreadable or storage is blocked. */
export function readJson(key: string): unknown {
  try {
    const raw = localStorage.getItem(key);
    return raw === null ? null : JSON.parse(raw);
  } catch {
    return null;
  }
}

/** Save `value` as JSON under `key`; does nothing when storage is blocked or full (a nice-to-have, not data). */
export function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage blocked: the value lives for this page load only */
  }
}
