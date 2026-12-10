/**
 * Typed API client. One `request` helper adds the JWT, parses `{code, message, trace_id}` errors
 * into ApiError, and clears the session on 401. Every endpoint in docs/CONTRACTS.md §5 has a
 * function in `api` below.
 */
import type * as T from "./types";

const TOKEN_KEY = "calibrada.token";

/** The JWT in localStorage; request() reads it for the Authorization header, auth.tsx sets and clears it. */
export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  code: string;
  traceId?: string;
  constructor(status: number, code: string, message: string, traceId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.traceId = traceId;
  }
}

const OFFLINE = "Can't reach AutoCV right now. Check your connection, then try again.";

async function request<R>(method: string, path: string, body?: unknown): Promise<R> {
  const headers: Record<string, string> = {};
  const token = tokenStore.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: payload });
  } catch {
    // The browser's own text here is "Failed to fetch", which tells a user nothing.
    throw new ApiError(0, "network", OFFLINE);
  }
  if (res.status === 401 && token) {
    tokenStore.clear();
    window.dispatchEvent(new Event("calibrada:logout"));
  }
  if (!res.ok) {
    let err: Partial<T.ApiErrorBody> = {};
    try {
      err = await res.json();
    } catch {
      /* non-JSON error body */
    }
    // No JSON body on a 502/503/504 means the proxy (Vite or Caddy) could not reach the API: say so in
    // plain words instead of showing "Bad Gateway".
    const unreachable = !err.message && [502, 503, 504].includes(res.status);
    const message = unreachable ? OFFLINE : (err.message ?? res.statusText);
    throw new ApiError(res.status, err.code ?? "http_error", message, err.trace_id);
  }
  if (res.status === 204) return undefined as R;
  return (await res.json()) as R;
}

function query(params: object): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** POST one file as multipart form data (field "file"), the shape every upload endpoint takes. */
function upload<R>(path: string, file: File): Promise<R> {
  const form = new FormData();
  form.append("file", file);
  return request<R>("POST", path, form);
}

export const api = {
  health: () => request<T.Health>("GET", "/health"),
  authConfig: () => request<T.AuthConfig>("GET", "/v1/auth/config"),
  loginGoogle: (id_token: string) => request<T.TokenOut>("POST", "/v1/auth/google", { id_token }),
  /** "new" creates a fresh synthetic account with no CV (to show the first-run path); Ana and Ben are seeded. */
  loginDemo: (user: T.DemoUser) => request<T.TokenOut>("POST", "/v1/auth/demo", { user }),
  loginPassword: (email: string, password: string) =>
    request<T.TokenOut>("POST", "/v1/auth/login", { email, password }),
  register: (email: string, password: string, display_name: string) =>
    request<T.TokenOut>("POST", "/v1/auth/register", { email, password, display_name }),
  me: () => request<T.User>("GET", "/v1/me"),
  /** Delete everything the user uploaded; the account and its sign-in stay. */
  deleteMyData: () => request<void>("DELETE", "/v1/me/data", { confirm: "DELETE" }),
  /** Delete the data and the account itself. */
  deleteMyAccount: () => request<void>("DELETE", "/v1/me", { confirm: "DELETE" }),

  profile: () => request<T.Profile>("GET", "/v1/profile"),
  updateProfile: (body: T.ProfilePut) => request<T.Profile>("PUT", "/v1/profile", body),
  uploadCv: (file: File) => upload<T.CVUploadOut>("/v1/profile/cv", file),
  patchFact: (id: number, body: T.FactPatch) => request<T.Fact>("PATCH", `/v1/profile/facts/${id}`, body),
  deleteFact: (id: number) => request<void>("DELETE", `/v1/profile/facts/${id}`),
  suggestPreferences: () => request<T.PreferencesSuggest>("GET", "/v1/preferences/suggest"),
  markOnboarded: () => request<void>("POST", "/v1/preferences/onboarded"),
  markTourSeen: () => request<void>("POST", "/v1/preferences/tour-seen"),
  suggestedRoles: () => request<T.SuggestedRoles>("GET", "/v1/preferences/roles"),
  /** Counts as one AI request for the usage limits; 409 when the server has AI role suggestions off. */
  refreshSuggestedRoles: () => request<T.SuggestedRoles>("POST", "/v1/preferences/roles/refresh"),
  decideSuggestedRole: (id: number, action: "accept" | "dismiss") =>
    request<T.SuggestedRole>("POST", `/v1/preferences/roles/${id}/${action}`),
  /** Read-only: redacts a CV file and returns the text, nothing is stored and no model is called. */
  redactPreview: (file: File) => upload<T.RedactPreview>("/v1/cv/redact-preview", file),
  /** True when the server has /v1/cv/redact-preview: an empty form gets a 4xx other than 404, and does nothing. */
  // GET is the endpoint's capability flag ({available: true}): a probe that succeeds, so loading Profile leaves no
  // failed request in the console. An older server without it answers 404/405 and the link stays hidden.
  hasRedactPreview: () =>
    request<{ available: boolean }>("GET", "/v1/cv/redact-preview").then(
      (r) => r.available === true,
      () => false,
    ),

  rankingStatus: () => request<T.RankingStatus>("GET", "/v1/jobs/ranking-status"),
  feed: (params: T.FeedParams) => request<T.Feed>("GET", `/v1/jobs/feed${query(params)}`),
  job: (id: number) => request<T.JobDetail>("GET", `/v1/jobs/${id}`),
  analyze: (text: string, title?: string, company?: string) =>
    request<T.AnalyzeOut>("POST", "/v1/analyze", { text, title: title || null, company: company || null }),
  // Check a job's smart input: pasted text/Markdown, a link, or a file, sent as one multipart form.
  analyzeSource: (input: T.AnalyzeSourceIn) => {
    const form = new FormData();
    if ("file" in input) form.append("file", input.file);
    else if ("url" in input) form.append("url", input.url);
    else form.append("text", input.text);
    return request<T.AnalyzeSourceOut>("POST", "/v1/analyze/source", form);
  },
  // Fix the title/company the intake guessed for one of your own checked jobs (it is rescored).
  relabelCheckedJob: (postingId: number, body: T.AnalyzeLabelsIn) =>
    request<T.AnalyzeOut>("PATCH", `/v1/analyze/${postingId}`, body),
  skillGaps: (postingIds?: number[]) =>
    request<T.SkillGaps>("GET", `/v1/skills/gaps${query({ posting_ids: postingIds?.join(",") })}`),

  applications: () => request<T.Application[]>("GET", "/v1/applications"),
  createApplication: (posting_id: number, status: T.AppStatus = "saved") =>
    request<T.Application>("POST", "/v1/applications", { posting_id, status }),
  patchApplication: (id: number, body: { status?: T.AppStatus; notes?: string; deadline?: string }) =>
    request<T.Application>("PATCH", `/v1/applications/${id}`, body),

  ask: (question: string) => request<T.AgentAnswer>("POST", "/v1/agent/ask", { question }),
  approve: (run_id: number) => request<T.AgentApproveOut>("POST", "/v1/agent/approve", { run_id }),
  feedback: (target_type: "match" | "agent_answer", target_id: number, value: 1 | -1) =>
    request<{ id: number }>("POST", "/v1/feedback", { target_type, target_id, value }),

  runIngest: () => request<T.IngestStartOut>("POST", "/v1/admin/ingest/run"),
  sendDigest: () => request<T.DigestSendOut>("POST", "/v1/admin/digest/send"),
  ingestRuns: () => request<T.IngestRun[]>("GET", "/v1/admin/runs"),
  llmStats: () => request<T.LLMStats>("GET", "/v1/admin/llm-stats"),
  metrics: () => request<T.Metrics>("GET", "/v1/admin/metrics"),

  evalRuns: (suite?: string) => request<T.EvalRun[]>("GET", `/v1/evals/runs${query({ suite })}`),
};
