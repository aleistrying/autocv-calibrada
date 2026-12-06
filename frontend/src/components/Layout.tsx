/**
 * App shell for signed-in pages: header with navigation, the Ask button and sign out.
 * The job drawer provider wraps every page so any component can open a job.
 */
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth";
import { AssistantSheet } from "./AssistantSheet";
import { JobDrawerProvider } from "./JobDrawer";
import { useToast } from "./toast";
import { Button } from "./ui";

const NAV = [
  { to: "/", label: "Radar" },
  { to: "/check", label: "Check a job" },
  { to: "/applications", label: "Applications" },
  { to: "/profile", label: "Profile" },
  { to: "/lab", label: "Lab" },
];

export function Layout() {
  const { user, logout } = useAuth();
  const [assistantOpen, setAssistantOpen] = useState(false);
  const toast = useToast();
  const signOut = () => {
    logout();
    toast("Signed out");
  };
  return (
    <JobDrawerProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-2 px-4 py-2">
          <span className="mr-2 font-semibold">AutoCV Calibrada</span>
          <nav aria-label="Main" className="order-3 flex w-full flex-wrap gap-1 sm:order-none sm:w-auto">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/"}
                className={({ isActive }) =>
                  `whitespace-nowrap rounded-lg px-2 py-2 text-sm sm:px-3 ${isActive ? "bg-bg font-semibold underline underline-offset-4" : "hover:bg-bg"}`
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="secondary" onClick={() => setAssistantOpen(true)} aria-haspopup="dialog">
              <span aria-hidden>💬</span> Ask
            </Button>
            <span className="hidden text-sm text-ink-muted md:inline">{user?.display_name}</span>
            <Button variant="ghost" onClick={signOut}>
              Sign out
            </Button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-5xl px-4 py-6">
        <Outlet />
      </main>
      <AssistantSheet open={assistantOpen} onOpenChange={setAssistantOpen} />
    </JobDrawerProvider>
  );
}
