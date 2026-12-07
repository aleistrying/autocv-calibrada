/**
 * Whether a user has been through the preferences onboarding, kept per user id in this browser
 * (like the spotlight tour's flag). Skip and Save both set it; Profile's "Edit preferences" ignores it.
 */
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
    /* storage blocked: nothing to remember */
  }
}
