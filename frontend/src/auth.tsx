/**
 * Auth state: the JWT lives in localStorage (see api/client.ts). `useAuth()` gives the current user,
 * `login(token)` and `logout()`. `error`/`retry` cover a failed session check. A 401 from any call fires the "calibrada:logout" event.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, tokenStore } from "./api/client";
import { AUTH_CONFIG_KEY } from "./api/queries";
import type { TokenOut, User } from "./api/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  error: unknown;
  retry: () => void;
  login: (t: TokenOut) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [hasToken, setHasToken] = useState(() => !!tokenStore.get());
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, enabled: hasToken, retry: false });

  const logout = useCallback(() => {
    tokenStore.clear();
    setHasToken(false);
    // Drop every user's cached data, but keep the server's sign-in options ("auth-config"): they are the same for
    // everyone, and clearing them cancels the Login card's in-flight request, which then spins on "Loading..."
    // forever on a slow API (seen in the deck's auto demo).
    qc.cancelQueries({ predicate: (q) => q.queryKey[0] !== AUTH_CONFIG_KEY });
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== AUTH_CONFIG_KEY });
    qc.getMutationCache().clear();
  }, [qc]);

  const login = useCallback(
    (t: TokenOut) => {
      tokenStore.set(t.access_token);
      qc.setQueryData(["me"], t.user);
      setHasToken(true);
    },
    [qc],
  );

  useEffect(() => {
    window.addEventListener("calibrada:logout", logout);
    return () => window.removeEventListener("calibrada:logout", logout);
  }, [logout]);

  const value: AuthState = {
    user: hasToken ? (me.data ?? null) : null,
    loading: hasToken && me.isPending,
    error: hasToken ? me.error : null,
    retry: () => void me.refetch(),
    login,
    logout,
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/**
 * Ana and Ben, the seeded demo accounts: the presentation's auto-demo signs in as them and must land on the Radar,
 * so they never get the onboarding or the tour on their own. "New user (demo)" guests (auth_provider "guest") are
 * demo accounts too, but they exist to show that first-run path, so they get it like a real new user.
 */
export function isSeededDemo(user: User): boolean {
  return user.is_demo && user.auth_provider !== "guest";
}

/** Current auth state; throws outside <AuthProvider>. */
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
