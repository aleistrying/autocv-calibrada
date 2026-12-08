/**
 * Login page: two columns on wide screens (product on the left, sign-in on the right), one column on phones.
 *
 * Sign-in methods, each shown only as far as the server allows (GET /v1/auth/config):
 * - Email + password (PASSWORD_LOGIN): sign in or create an account. When the server has it off, the form is
 *   still shown, greyed out, with the reason, so nobody wonders where the real login went.
 * - Google (GOOGLE_CLIENT_ID): Google Identity Services renders its button and returns an ID token that the
 *   backend verifies (no client secret). Hidden when not configured: it would load a script from google.com.
 * - Try the demo (DEMO_LOGIN): Ana and Ben (seeded, Radar ready) and "New user", a fresh synthetic account with
 *   no CV that shows the first-run path (empty Radar, CV upload, onboarding, tour).
 * Copy lives in pages/login/copy.ts.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { DemoUser, TokenOut } from "../api/types";
import { useAuth } from "../auth";
import { Icon } from "../components/Icon";
import { Logo } from "../components/Layout";
import { useToast } from "../components/toast";
import { Button, ErrorBox, Loading, Pill, inputClass } from "../components/ui";
import { DEMO_USERS, LOGIN } from "./login/copy";
import "./login/login.css";
import { ProductPreview } from "./login/ProductPreview";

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

const GSI_SRC = "https://accounts.google.com/gsi/client";
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/; // same shape check as the API (schemas.EMAIL_PATTERN)
const MIN_PASSWORD = 10; // same rule as the API (PasswordRegisterIn)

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

type Mode = "signin" | "create";

/** The sign-in greeting says nothing to act on, so it goes sooner than a confirmation toast (4 s). */
const WELCOME_MS = 2500;

export function Login() {
  const { user, login } = useAuth();
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig });
  const toast = useToast();
  const signedIn = (t: TokenOut) => {
    login(t);
    toast(`Welcome ${t.user.display_name}`, { ms: WELCOME_MS });
  };

  if (user) return <Navigate to="/" replace />;

  return (
    <main className="grid min-h-screen lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <BrandPanel />
      <section className="flex justify-center px-4 pb-8 pt-2 sm:px-8 lg:items-center lg:py-6">
        <div className="anim-rise flex w-full max-w-[25rem] flex-col gap-5">
          {config.isPending && <Loading label={LOGIN.checking} />}
          <ErrorBox error={config.error} onRetry={() => void config.refetch()} />
          <PasswordCard
            enabled={!!config.data?.password_login}
            known={!!config.data}
            googleClientId={config.data?.google_client_id ?? ""}
            onSignedIn={signedIn}
          />
          {config.data && <DemoSection enabled={config.data.demo_login} onSignedIn={signedIn} />}
          <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-muted">
            <Link
              to="/about"
              className="inline-flex min-h-11 items-center gap-1.5 font-medium text-ink underline underline-offset-4 hover:no-underline"
              data-testid="login-about"
            >
              <Icon name="info" size={16} />
              {LOGIN.about}
            </Link>
            <span>{LOGIN.course}</span>
          </footer>
        </div>
      </section>
    </main>
  );
}

/** Left column: brand, one-line value, a live match card. On phones: brand and headline only. */
function BrandPanel() {
  return (
    <section className="flex flex-col gap-4 px-4 pb-4 pt-6 sm:px-8 lg:justify-between lg:gap-8 lg:border-r lg:border-line lg:bg-sunken lg:px-12 lg:py-8">
      <Logo />
      <div className="flex max-w-[28rem] flex-col gap-3 lg:gap-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-[1.625rem] font-bold leading-tight tracking-tight lg:text-[2.25rem]">{LOGIN.headline}</h1>
          <p className="hidden text-[1.0625rem] leading-relaxed text-ink-muted sm:block">{LOGIN.valueProp}</p>
        </div>
        <div className="hidden lg:block">
          <ProductPreview />
        </div>
      </div>
      <p className="hidden items-center gap-2 text-sm text-ink-muted lg:flex">
        <Icon name="shield" size={16} />
        {LOGIN.trust}
      </p>
    </section>
  );
}

function PasswordCard({
  enabled,
  known,
  googleClientId,
  onSignedIn,
}: {
  enabled: boolean;
  known: boolean;
  googleClientId: string;
  onSignedIn: (t: TokenOut) => void;
}) {
  const [mode, setMode] = useState<Mode>("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [touched, setTouched] = useState({ email: false, password: false });
  const reasonId = useId();
  const create = mode === "create";

  const submit = useMutation({
    mutationFn: () =>
      create ? api.register(email.trim(), password, name.trim()) : api.loginPassword(email.trim(), password),
    onSuccess: onSignedIn,
  });

  const emailError = EMAIL_RE.test(email.trim()) ? "" : LOGIN.emailInvalid;
  let passwordError = "";
  if (create && password.length < MIN_PASSWORD) passwordError = LOGIN.passwordShort;
  if (!create && !password) passwordError = LOGIN.passwordEmpty;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    setTouched({ email: true, password: true });
    if (emailError || passwordError || !enabled || submit.isPending) return;
    submit.mutate();
  };
  const switchMode = () => {
    setMode(create ? "signin" : "create");
    setTouched({ email: false, password: false });
    submit.reset();
  };
  const taken = submit.error instanceof ApiError && submit.error.code === "email_taken";
  const off = known && !enabled;

  return (
    <div className="flex flex-col gap-4" data-testid="password-card">
      <header className="flex flex-col gap-1">
        <h2 className="text-[1.5rem] font-bold leading-tight tracking-tight">{create ? LOGIN.createTitle : LOGIN.signInTitle}</h2>
        {create && <p className="text-ink-muted">{LOGIN.createSub}</p>}
      </header>

      {googleClientId && <GoogleButton clientId={googleClientId} onSignedIn={onSignedIn} />}

      {off && (
        <p id={reasonId} className="flex items-start gap-2 rounded-lg bg-sunken p-3 text-sm" data-testid="password-disabled">
          <Icon name="lock" size={16} className="mt-0.5 text-ink-muted" />
          {LOGIN.disabledReason}
        </p>
      )}

      <form noValidate onSubmit={onSubmit} aria-describedby={off ? reasonId : undefined}>
        <fieldset disabled={!enabled} className={`flex flex-col gap-4 ${enabled ? "" : "opacity-60"}`}>
          {create && (
            <TextField label={LOGIN.name} error="">
              {(props) => (
                <input
                  {...props}
                  className={`${inputClass} min-h-12 w-full`}
                  autoComplete="name"
                  placeholder={LOGIN.namePlaceholder}
                  value={name}
                  maxLength={200}
                  onChange={(e) => setName(e.target.value)}
                  data-testid="login-name"
                />
              )}
            </TextField>
          )}
          <TextField label={LOGIN.email} error={touched.email ? emailError : ""}>
            {(props) => (
              <input
                {...props}
                type="email"
                inputMode="email"
                autoComplete={create ? "email" : "username"}
                className={`${inputClass} min-h-12 w-full`}
                placeholder={LOGIN.emailPlaceholder}
                value={email}
                maxLength={320}
                onChange={(e) => setEmail(e.target.value)}
                onBlur={() => setTouched((t) => ({ ...t, email: true }))}
                data-testid="login-email"
              />
            )}
          </TextField>
          <TextField
            label={LOGIN.password}
            hint={create ? LOGIN.passwordHint : ""}
            error={touched.password ? passwordError : ""}
          >
            {(props) => (
              <div className="relative">
                <input
                  {...props}
                  type={show ? "text" : "password"}
                  autoComplete={create ? "new-password" : "current-password"}
                  className={`${inputClass} min-h-12 w-full pr-12`}
                  value={password}
                  maxLength={128}
                  onChange={(e) => setPassword(e.target.value)}
                  onBlur={() => setTouched((t) => ({ ...t, password: true }))}
                  data-testid="login-password"
                />
                <button
                  type="button"
                  onClick={() => setShow((s) => !s)}
                  aria-label={show ? LOGIN.hidePassword : LOGIN.showPassword}
                  aria-pressed={show}
                  title={show ? LOGIN.hidePassword : LOGIN.showPassword}
                  className="absolute right-1 top-1/2 inline-flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-md text-ink-muted hover:bg-sunken hover:text-ink"
                >
                  <Icon name={show ? "eyeOff" : "eye"} size={18} />
                </button>
              </div>
            )}
          </TextField>

          {submit.error && (
            <div
              role="alert"
              className="login-shake flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-bad-bg p-3 text-sm text-bad"
              data-testid="login-error"
            >
              <Icon name="alert" size={18} />
              <span className="min-w-0 flex-1">{submit.error.message}</span>
              {taken && (
                <Button size="sm" type="button" onClick={switchMode}>
                  {LOGIN.takenFix}
                </Button>
              )}
            </div>
          )}

          <Button variant="primary" size="lg" type="submit" className="w-full" data-testid="login-submit">
            {submit.isPending && <Icon name="loader" size={18} className="animate-spin" />}
            {submitLabel(create, submit.isPending)}
          </Button>
        </fieldset>
      </form>

      <p className={`flex flex-wrap items-center gap-x-1 text-[0.9375rem] text-ink-muted ${off ? "hidden" : ""}`}>
        {create ? LOGIN.haveAccount : LOGIN.noAccount}
        <button
          type="button"
          onClick={switchMode}
          className="inline-flex min-h-11 items-center font-semibold text-ink underline underline-offset-4 hover:no-underline"
          data-testid="login-switch"
        >
          {create ? LOGIN.toSignIn : LOGIN.toCreate}
        </button>
      </p>
    </div>
  );
}

function submitLabel(create: boolean, pending: boolean): string {
  if (create) return pending ? LOGIN.creating : LOGIN.create;
  return pending ? LOGIN.signingIn : LOGIN.signIn;
}

/** A labelled input with an optional hint and an inline error, wired with aria-invalid/aria-describedby. */
function TextField({
  label,
  hint = "",
  error,
  children,
}: {
  label: string;
  hint?: string;
  error: string;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  const noteId = `${id}-note`;
  const note = error || hint;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      {children({ id, "aria-invalid": !!error, "aria-describedby": note ? noteId : undefined })}
      {note && (
        <p id={noteId} className={`flex items-center gap-1.5 text-sm ${error ? "text-bad" : "text-ink-muted"}`}>
          {error && <Icon name="alert" size={14} />}
          {note}
        </p>
      )}
    </div>
  );
}

/** True while the OS asks for dark mode; the app's theme follows the same media query (index.css). */
function usePrefersDark(): boolean {
  const query = "(prefers-color-scheme: dark)";
  const [dark, setDark] = useState(() => typeof window !== "undefined" && window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const on = (e: MediaQueryListEvent) => setDark(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return Boolean(dark);
}

function GoogleButton({ clientId, onSignedIn }: { clientId: string; onSignedIn: (t: TokenOut) => void }) {
  const google = useMutation({ mutationFn: api.loginGoogle, onSuccess: onSignedIn });
  const [gsiError, setGsiError] = useState<unknown>(null);
  const ref = useRef<HTMLDivElement>(null);
  const googleMutate = google.mutate;
  const dark = usePrefersDark();

  useEffect(() => {
    if (!ref.current) return;
    let cancelled = false;
    loadGsi()
      .then(() => {
        if (cancelled || !window.google || !ref.current) return;
        window.google.accounts.id.initialize({ client_id: clientId, callback: (r) => googleMutate(r.credential) });
        ref.current.replaceChildren();
        // Google caps the button at 400 px; match the form column below it, and its theme to ours.
        const width = Math.min(400, Math.max(200, ref.current.clientWidth));
        window.google.accounts.id.renderButton(ref.current, {
          theme: dark ? "filled_black" : "outline",
          size: "large",
          shape: "rectangular",
          width,
        });
      })
      .catch((e: unknown) => setGsiError(e));
    return () => {
      cancelled = true;
    };
  }, [clientId, googleMutate, dark]);

  return (
    <div className="flex flex-col gap-3">
      {/* color-scheme: light on the wrapper keeps the browser from painting a white box behind
          Google's iframe in dark mode (an iframe gets an opaque backdrop when its scheme differs). */}
      <div ref={ref} aria-label="Sign in with Google" className="flex min-h-11 justify-center [color-scheme:light]" />
      {google.isPending && <Loading label={LOGIN.signingIn} />}
      <ErrorBox error={gsiError ?? google.error} />
      <div className="flex items-center gap-3 text-sm text-ink-muted" aria-hidden="true">
        <span className="h-px flex-1 bg-line" />
        {LOGIN.or}
        <span className="h-px flex-1 bg-line" />
      </div>
    </div>
  );
}

function DemoSection({ enabled, onSignedIn }: { enabled: boolean; onSignedIn: (t: TokenOut) => void }) {
  const demo = useMutation({ mutationFn: api.loginDemo, onSuccess: onSignedIn });
  const pending: DemoUser | undefined = demo.isPending ? demo.variables : undefined;
  return (
    <section aria-labelledby="demo-title" className="flex flex-col gap-2.5 border-t border-line pt-4" data-testid="demo-section">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="demo-title" className="text-lg font-semibold">
          {LOGIN.demoTitle}
        </h2>
        <Pill tone="neutral" icon="shield">
          {LOGIN.demoBadge}
        </Pill>
      </div>
      {enabled ? (
        <>
          <ul className="flex flex-col gap-2">
            {DEMO_USERS.map((u) => (
              <li key={u.key}>
                <button
                  type="button"
                  onClick={() => demo.mutate(u.key)}
                  disabled={demo.isPending}
                  data-testid={`login-${u.key}`}
                  className="flex min-h-[3.25rem] w-full items-center gap-3 rounded-lg border border-line bg-card px-3 py-2 text-left transition-[background-color,transform] duration-[var(--dur-1)] hover:bg-sunken active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <span
                    className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full font-semibold ${
                      u.icon ? "border border-dashed border-line-strong text-ink" : "bg-sunken text-ink"
                    }`}
                    aria-hidden="true"
                  >
                    {u.icon ? <Icon name={u.icon} size={18} /> : u.initial}
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="font-semibold">{u.label}</span>
                    <span className="text-sm text-ink-muted">{u.sub}</span>
                  </span>
                  <Icon
                    name={pending === u.key ? "loader" : "chevronRight"}
                    size={18}
                    className={`text-ink-muted ${pending === u.key ? "animate-spin" : ""}`}
                  />
                </button>
              </li>
            ))}
          </ul>
          {demo.isPending && (
            <span className="sr-only" role="status">
              {LOGIN.signingIn}
            </span>
          )}
          <ErrorBox error={demo.error} />
          <p className="text-sm text-ink-muted">{LOGIN.demoNote}</p>
        </>
      ) : (
        <p className="flex items-center gap-2 text-sm text-ink-muted" data-testid="demo-disabled">
          <Icon name="lock" size={16} />
          {LOGIN.demoOff}
        </p>
      )}
    </section>
  );
}
