/**
 * App shell for signed-in pages: a header with the logo, navigation, the Ask button and sign out.
 * On phones the navigation moves to a bottom tab bar (thumb reach) and the header keeps Ask (and, in dev mode,
 * the Lab button).
 * The job drawer provider wraps every page so any component can open a job. The tour provider adds the
 * first-run spotlight tour; the "?" button in the header replays it.
 */
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth";
import { AssistantSheet } from "./AssistantSheet";
import { DevBadge, useDevMode } from "./DevMode";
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

export function Logo() {
  return (
    <span className="flex items-center gap-2 font-bold tracking-tight">
      <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-acc text-acc-ink">
        <Icon name="radar" size={20} />
      </span>
      <span className="text-[1.0625rem]">AutoCV</span>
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

/**
 * The Lab is a developer console, not a place users go, so it is a dashed button next to Ask instead of a nav
 * item, and only in dev mode (DEV_MODE). Phones get the icon alone; wider screens add "Lab" and the Dev badge.
 */
function LabButton() {
  return (
    <NavLink
      to="/lab"
      aria-label="Lab"
      title="Lab (developer console)"
      data-testid="lab-open"
      className={({ isActive }) =>
        `inline-flex h-10 min-w-10 items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-dashed border-line-strong px-2 text-[0.9375rem] transition-colors duration-[var(--dur-1)] sm:px-3 ${
          isActive ? "bg-sunken font-semibold text-ink" : "font-medium text-ink-muted hover:bg-sunken hover:text-ink"
        }`
      }
    >
      <Icon name="flask" size={18} />
      <span className="hidden sm:inline">Lab</span>
      {/* DevBadge sets its own display, so a wrapper does the hiding on phones. */}
      <span className="hidden sm:inline-flex">
        <DevBadge />
      </span>
    </NavLink>
  );
}

/** Replays the spotlight tour (components/Tour.tsx). Icon-only, so it carries a label and a tooltip. */
function TourButton() {
  const { start } = useTour();
  return (
    <Button variant="ghost" size="icon" onClick={start} aria-label="Take the tour" title="Take the tour" data-testid="tour-open">
      <Icon name="help" size={18} />
    </Button>
  );
}

function Shell() {
  const { user, logout } = useAuth();
  const [assistantOpen, setAssistantOpen] = useState(false);
  const toast = useToast();
  const { devMode } = useDevMode();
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
            <Logo />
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
            {devMode && <LabButton />}
            <Button onClick={() => setAssistantOpen(true)} aria-haspopup="dialog" data-testid="ask-open">
              <Icon name="sparkles" size={18} />
              Ask
            </Button>
            <TourButton />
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
