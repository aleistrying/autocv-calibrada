/**
 * Sends a real user to the preferences onboarding (/welcome) once, at the right moment:
 * - at sign-in, for anyone who has not been through it, with or without a CV: the CV step of /welcome comes
 *   first (upload, review, confirm), then the preferences questions, built from the confirmed facts.
 * The rule: not seen before: not in this browser (seen.ts) and not on the server
 * (preferences.onboarded_at, set from any browser). A user with no CV used to be skipped here (the old rule
 * needed one confirmed fact), which dropped them on an empty Radar.
 *
 * Never for the seeded demo accounts (Ana and Ben, `isSeededDemo`): the presentation's auto-demo and the
 * recorded video sign in as Ana and must land on the Radar. For them the profile is not even fetched here.
 * "New user (demo)" guests do get it: they exist to show this path.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { isSeededDemo, useAuth } from "../../auth";
import { onboardingSeen } from "../../lib/onboardingSeen";

export function OnboardingGate({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const eligible = !!user && !isSeededDemo(user) && !onboardingSeen(user.id);
  // Same query key as the Profile page, so this shares its cache instead of a second request.
  const profile = useQuery({ queryKey: ["profile"], queryFn: api.profile, enabled: eligible });

  useEffect(() => {
    if (!eligible || !profile.data || profile.data.preferences.onboarded_at) return;
    navigate("/welcome", { state: { from: pathname } });
  }, [eligible, profile.data, navigate, pathname]);

  return <>{children}</>;
}
