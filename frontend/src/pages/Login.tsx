/**
 * Login page. Google sign-in uses Google Identity Services: the button returns an ID token that the
 * backend verifies (no client secret). The button only appears when the backend reports a
 * GOOGLE_CLIENT_ID. Demo buttons appear when DEMO_LOGIN=true.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Navigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth";
import { Icon, type IconName } from "../components/Icon";
import { Logo } from "../components/Layout";
import { useToast } from "../components/toast";
import { Button, Card, ErrorBox, Loading } from "../components/ui";
import type { TokenOut } from "../api/types";

// Minimal typing for the Google Identity Services global we use.
interface GoogleId {
  accounts: {
    id: {
      initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void;
      renderButton: (el: HTMLElement, o: Record<string, unknown>) => void;
    };
  };
}
declare global {
  interface Window {
    google?: GoogleId;
  }
}

/** The three promises, one line each. */
const POINTS: { icon: IconName; text: string }[] = [
  { icon: "radar", text: "A short daily feed for Canada" },
  { icon: "check", text: "Three reasons for every match" },
  { icon: "shield", text: "Nothing changes without your OK" },
];

const GSI_SRC = "https://accounts.google.com/gsi/client";

function loadGsi(): Promise<void> {
  if (window.google?.accounts) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = GSI_SRC;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Could not load Google sign-in"));
    document.head.appendChild(s);
  });
}

export function Login() {
  const { user, login } = useAuth();
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig });
  const toast = useToast();
  const signedIn = (t: TokenOut) => {
    login(t);
    toast(`Welcome ${t.user.display_name}`);
  };
  const demo = useMutation({ mutationFn: api.loginDemo, onSuccess: signedIn });
  const google = useMutation({ mutationFn: api.loginGoogle, onSuccess: signedIn });
  const [gsiError, setGsiError] = useState<unknown>(null);
  const googleBtn = useRef<HTMLDivElement>(null);
  const clientId = config.data?.google_client_id ?? "";
  const googleMutate = google.mutate;

  useEffect(() => {
    if (!clientId || !googleBtn.current) return;
    let cancelled = false;
    loadGsi()
      .then(() => {
        if (cancelled || !window.google || !googleBtn.current) return;
        window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => googleMutate(r.credential) });
        window.google.accounts.id.renderButton(googleBtn.current, { theme: "outline", size: "large", width: 280 });
      })
      .catch((e: unknown) => setGsiError(e));
    return () => {
      cancelled = true;
    };
  }, [clientId, googleMutate]);

  if (user) return <Navigate to="/" replace />;

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-8">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <div className="flex flex-col gap-3">
          <Logo />
          <h1 className="text-[1.75rem] font-bold leading-tight tracking-tight">Fewer jobs. Better fits.</h1>
          <ul className="flex flex-col gap-2 text-[0.9375rem]">
            {POINTS.map((p) => (
              <li key={p.text} className="flex items-center gap-2">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-ok-bg text-ok">
                  <Icon name={p.icon} size={16} />
                </span>
                {p.text}
              </li>
            ))}
          </ul>
        </div>
        <Card className="flex flex-col gap-3 p-5">
          {config.isPending && <Loading />}
          <ErrorBox error={config.error} onRetry={() => void config.refetch()} />
          {clientId && <div ref={googleBtn} aria-label="Sign in with Google" />}
          <ErrorBox error={gsiError} />
          {config.data?.demo_login && (
            <>
              <Button
                variant="primary"
                size="lg"
                onClick={() => demo.mutate("ana")}
                disabled={demo.isPending}
                data-testid="login-ana"
              >
                Continue as Ana (demo)
              </Button>
              <Button size="lg" onClick={() => demo.mutate("ben")} disabled={demo.isPending} data-testid="login-ben">
                Continue as Ben (demo)
              </Button>
            </>
          )}
          {config.data && !clientId && !config.data.demo_login && (
            <p className="text-sm">No sign-in method is configured. Set GOOGLE_CLIENT_ID or DEMO_LOGIN=true.</p>
          )}
          {(demo.isPending || google.isPending) && <Loading label="Signing in…" />}
          <ErrorBox error={demo.error ?? google.error} />
        </Card>
        <p className="flex items-center gap-2 text-sm text-ink-muted">
          <Icon name="shield" size={16} />
          Demo users are synthetic.
        </p>
      </div>
    </main>
  );
}
