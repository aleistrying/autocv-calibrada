/** Shared React Query hooks: one query key and one cache policy per server resource that several screens read. */
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";

/** Key of the server's public settings (dev mode, password login, AI ranking). auth.tsx keeps it on sign-out. */
export const AUTH_CONFIG_KEY = "auth-config";

/** The server's public settings. They only change on a redeploy, so they are read once per page load. */
export function useAuthConfig() {
  return useQuery({ queryKey: [AUTH_CONFIG_KEY], queryFn: api.authConfig, staleTime: Infinity });
}
