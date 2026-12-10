/**
 * App shell for signed-in pages: a header with the logo, navigation, the Ask button and sign out.
 * On phones the navigation moves to a bottom tab bar (thumb reach) and the header keeps Ask (and, for admins,
 * the Lab and Monitoring buttons).
 * The job drawer provider wraps every page so any component can open a job. The tour provider adds the
 * first-run spotlight tour; the "?" help menu in the header replays it and links to the About page.
 */
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth";
import { AssistantSheet } from "./AssistantSheet";
import { DevBadge } from "./DevMode";
import { Icon, type IconName } from "./Icon";
import { JobDrawerProvider } from "./JobDrawer";
import { TourProvider, useTour } from "./Tour";
import { useToast } from "./toast";
import { Button } from "./ui";

const NAV: { to: string; label: string; short: string; icon: IconName }[] = [
  { to: "/", label: "Radar", short: "Radar", icon: "radar" },
  { to: "/check", label: "Check a job", short: "Check", icon: "search" },
  { to: "/applications", label: "Applications", short: "Applications", icon: "briefcase" },
  { to: "/profile", label: "Profile", short: "Profile", icon: "user" },
];

/** `compact`: the word goes on phones (an admin's header has two more buttons to fit in 360 px). */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2 font-bold tracking-tight">
      <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-acc text-acc-ink">
        <Icon name="radar" size={20} />
      </span>
      <span className={`text-[1.0625rem] ${compact ? "sr-only sm:not-sr-only" : ""}`}>AutoCV</span>

    </span>
  );
}

export function Layout() {
  return (
    <TourProvider>
      <Shell />
    </TourProvider>
  );
}

const ADMIN_LINKS: { to: string; label: string; title: string; icon: IconName; testId: string; dev: boolean }[] = [
  { to: "/monitoring", label: "Monitor", title: "Monitoring (admins only)", icon: "activity", testId: "monitoring-open", dev: false },
  { to: "/lab", label: "Lab", title: "Lab (developer console)", icon: "flask", testId: "lab-open", dev: true },
];

/**
 * Admin pages are consoles, not places users go, so they are dashed buttons next to Ask instead of nav items, and
 * only for admins (`user.is_admin`, from ADMIN_EMAILS on the server). Phones get the icon alone; wider screens add
 * the word, and the Lab its Dev badge.
 */
function AdminButton({ to, label, title, icon, testId, dev }: (typeof ADMIN_LINKS)[number]) {
  return (
    <NavLink
      to={to}
      aria-label={label}
      title={title}
      data-testid={testId}
      className={({ isActive }) =>
        `inline-flex h-10 min-w-10 items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-dashed border-line-strong px-2 text-[0.9375rem] transition-colors duration-[var(--dur-1)] sm:px-3 ${
          isActive ? "bg-sunken font-semibold text-ink" : "font-medium text-ink-muted hover:bg-sunken hover:text-ink"
        }`
      }
    >
      <Icon name={icon} size={18} />
      <span className="hidden sm:inline">{label}</span>
      {/* DevBadge sets its own display, so a wrapper does the hiding on phones. */}
      {dev && (
        <span className="hidden sm:inline-flex">
          <DevBadge />
        </span>
      )}

    </NavLink>
  );
}

const menuItem =
  "flex min-h-11 w-full items-center gap-2 rounded-md px-3 text-left text-[0.9375rem] font-medium hover:bg-sunken focus-visible:bg-sunken";

/**
 * The "?" help menu: replay the spotlight tour (components/Tour.tsx) or open About. Icon-only, so the button
 * carries a label and a tooltip. Escape or a click outside closes it and focus goes back to the button.
 */
function HelpMenu() {
  const { start } = useTour();
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    first.current?.focus();
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== "Escape") return;
        setOpen(false);
        wrap.current?.querySelector<HTMLButtonElement>("[data-testid=help-menu]")?.focus();
      } else if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div ref={wrap} className="relative">
      <Button
        variant="ghost"
        size="icon"
        onClick={() => setOpen((o) => !o)}
        aria-label="Help"
        title="Help"
        aria-haspopup="menu"
        aria-expanded={open}
        data-testid="help-menu"
      >
        <Icon name="help" size={18} />
      </Button>
      {open && (
        <div
          role="menu"
          aria-label="Help"
          className="anim-rise absolute right-0 top-full z-30 mt-1 w-52 rounded-lg border border-line bg-card p-1 shadow-card"
        >
          <button
            ref={first}
            type="button"
            role="menuitem"
            className={menuItem}
            onClick={() => {
              setOpen(false);
              start();
            }}
            data-testid="tour-open"
          >
            <Icon name="radar" size={18} />
            Take the tour
          </button>
          <Link to="/about" role="menuitem" className={menuItem} onClick={() => setOpen(false)} data-testid="about-open">
            <Icon name="info" size={18} />
            About AutoCV
          </Link>
        </div>
      )}
    </div>
  );
}

function Shell() {
  const { user, logout } = useAuth();
  const [assistantOpen, setAssistantOpen] = useState(false);
  const toast = useToast();
  const signOut = () => {
    logout();
    toast("Signed out");
  };
  return (
    <JobDrawerProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-card focus:p-2">
        Skip to content
      </a>
      <header className="sticky top-0 z-20 border-b border-line bg-card">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4">
          <span className="mr-1 sm:mr-3">
            <Logo compact={user?.is_admin} />
          </span>
          <nav aria-label="Main" className="hidden items-center gap-1 sm:flex">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/"}
                aria-label={n.label}
                title={n.label}
                className={({ isActive }) =>
                  `flex min-h-10 min-w-10 justify-center items-center gap-2 whitespace-nowrap rounded-lg px-3 text-[0.9375rem] transition-colors duration-[var(--dur-1)] ${
                    isActive ? "bg-sunken font-semibold text-ink" : "font-medium text-ink-muted hover:bg-sunken hover:text-ink"
                  }`
                }
              >
                <Icon name={n.icon} size={18} />
                <span className="hidden lg:inline">{n.label}</span>
              </NavLink>
            ))}
          </nav>
          {/* Tighter gaps on phones: with the tour button the header must still fit a 360 px screen. */}
          <div className="ml-auto flex items-center gap-1 sm:gap-2">
            {user?.is_admin && ADMIN_LINKS.map((l) => <AdminButton key={l.to} {...l} />)}

            <Button onClick={() => setAssistantOpen(true)} aria-haspopup="dialog" data-testid="ask-open">
              <Icon name="sparkles" size={18} />
              Ask
            </Button>
            <HelpMenu />
            <span
              className="hidden items-center gap-2 text-sm text-ink-muted md:flex"
              data-testid="current-user"
              title={user?.email}
            >
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-sunken font-semibold text-ink">
                {user?.display_name.charAt(0)}
              </span>
              <span className="hidden xl:inline">{user?.display_name}</span>
            </span>
            <Button variant="ghost" size="icon" onClick={signOut} aria-label="Sign out" title="Sign out">
              <Icon name="logOut" size={18} />
            </Button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-6xl px-4 pb-24 pt-5 sm:pb-8">
        <Outlet />
      </main>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-4 border-t border-line bg-card sm:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      >
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === "/"}
            aria-label={n.label}
            className={({ isActive }) =>
              `flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs ${
                isActive ? "font-semibold text-ink" : "text-ink-muted"
              }`
            }
          >
            {({ isActive }) => (
              <>
                <span className={`rounded-full px-3 py-0.5 ${isActive ? "bg-acc text-acc-ink" : ""}`}>
                  <Icon name={n.icon} size={20} />
                </span>
                {n.short}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <AssistantSheet open={assistantOpen} onOpenChange={setAssistantOpen} />
    </JobDrawerProvider>
  );
}
