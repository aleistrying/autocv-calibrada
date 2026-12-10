/**
 * Routes. Every page except Login and About requires a signed-in user. The admin pages (Lab, Monitoring) are lazy
 * loaded so their code and the chart library are not in the main bundle, and only admins reach them.
 */
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { Layout } from "./components/Layout";
import { ErrorBox, Loading } from "./components/ui";
import { About } from "./pages/About";
import { Applications } from "./pages/Applications";
import { CheckJob } from "./pages/CheckJob";
import { Login } from "./pages/Login";
import { Onboarding } from "./pages/onboarding/Onboarding";
import { OnboardingGate } from "./pages/onboarding/OnboardingGate";
import { Profile } from "./pages/Profile";
import { Radar } from "./pages/Radar";

const Lab = lazy(() => import("./pages/Lab").then((m) => ({ default: m.Lab })));
const Monitoring = lazy(() => import("./pages/Monitoring").then((m) => ({ default: m.Monitoring })));

/** Admin pages: the server decides `is_admin` (ADMIN_EMAILS) and its endpoints answer 404 to anyone else, who is
 * sent to the Radar. Inside RequireAuth, so the user is already loaded. */
function AdminOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  if (!user?.is_admin) return <Navigate to="/" replace />;
  return <Suspense fallback={<Loading />}>{children}</Suspense>;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading, error, retry } = useAuth();
  if (loading) return <Loading label="Signing in…" />;
  // The server is unreachable or failing: keep the session and offer a retry (a 401 logs out instead).
  if (!user && error)
    return (
      <main className="mx-auto max-w-md px-4 py-6">
        <ErrorBox error={error} onRetry={retry} />
      </main>
    );
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      {/* Public: linked from the login footer and, signed in, from the header's help menu. */}
      <Route path="/about" element={<About />} />
      {/* Preferences onboarding: full screen, outside the nav (pages/onboarding/Onboarding.tsx). */}
      <Route
        path="/welcome"
        element={
          <RequireAuth>
            <Onboarding />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <OnboardingGate>
              <Layout />
            </OnboardingGate>
          </RequireAuth>
        }
      >
        <Route index element={<Radar />} />
        <Route path="check" element={<CheckJob />} />
        <Route path="applications" element={<Applications />} />
        <Route path="profile" element={<Profile />} />
        <Route
          path="lab"
          element={
            <AdminOnly>
              <Lab />
            </AdminOnly>
          }
        />
        <Route
          path="monitoring"
          element={
            <AdminOnly>
              <Monitoring />
            </AdminOnly>
          }
        />

      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
