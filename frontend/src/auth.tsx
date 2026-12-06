/**
 * Auth state: the JWT lives in localStorage (see api/client.ts). `useAuth()` gives the current user,
 * `login(token)` and `logout()`. `error`/`retry` cover a failed session check. A 401 from any call fires the "calibrada:logout" event.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, tokenStore } from "./api/client";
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
    qc.clear();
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

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
