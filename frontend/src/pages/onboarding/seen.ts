/**
 * Whether a user has been through the preferences onboarding. The server keeps it per user
 * (preferences.onboarded_at, set by POST /v1/preferences/onboarded), so a second browser does not show it
 * again. This browser also remembers it per user id in localStorage, so the gate can skip the check at once
 * after Skip/Save, before the profile is fetched again. Profile's "Edit preferences" ignores both.
 */
import { api } from "../../api/client";

const key = (userId: number) => `autocv.onboardingSeen.${userId}`;

export function onboardingSeen(userId: number): boolean {
  try {
    return localStorage.getItem(key(userId)) === "1";
  } catch {
    return true; // storage blocked: never trap the user in a loop of onboarding screens
  }
}

export function markOnboardingSeen(userId: number): void {
  try {
    localStorage.setItem(key(userId), "1");
  } catch {
    /* storage blocked: the server flag below still holds */
  }
  // Fire and forget: if it fails, the worst case is the onboarding once more in another browser.
  api.markOnboarded().catch(() => {});
}
