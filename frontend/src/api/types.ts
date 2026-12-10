/**
 * Hand-written API types that mirror backend/app/schemas.py, ml/contracts.py and ai/contracts.py.
 * `npm run gen:api` writes the generated equivalent to src/api/schema.d.ts; once the backend
 * stabilises, these can be replaced by aliases to the generated types.
 */
export type WorkMode = "onsite" | "hybrid" | "remote" | "unknown";
export type AppStatus = "saved" | "applied" | "interview" | "offer" | "rejected" | "withdrawn";
export type GateStatus = "PASS" | "FAIL" | "UNKNOWN";
export type FitLabel = "strong" | "possible" | "weak";
export type Education = "none" | "diploma" | "bachelor" | "master" | "phd";

export interface ApiErrorBody { code: string; message: string; trace_id: string }

/** dev_mode: the server runs with DEV_MODE (Lab, scorer numbers and raw posting text are served). */
export interface AuthConfig { google_client_id: string; demo_login: boolean; dev_mode: boolean }
/** is_admin: decided by the server on every request from ADMIN_EMAILS; true shows the Lab and Monitoring tabs. */
export interface User {
  id: number; email: string; display_name: string; auth_provider: string; is_demo: boolean; is_admin?: boolean;
}

export interface TokenOut { access_token: string; token_type: "bearer"; user: User }
export interface Health {
  status: "ok" | "degraded"; db: string; embedder: string; llm_provider: string; llm_model: string;
  scheduler: string; active_scorer: string;
}

export interface Preferences {
  target_titles: string[]; locations: string[]; work_modes: WorkMode[]; min_salary_cad: number | null;
  education_level: Education | null; hard_constraints: string[]; feed_cap: number; posted_within_days: number;
  /** The onboarding's "what should rank first?" choice; null = the default, "skills". */
  fit_focus?: FitFocus | null;
  /** Jobs that ask for a degree above the user's: "strict" hides them (blocked), "aim_high" shows them lower. */
  degree_strictness?: DegreeStrictness;
  /** Would move for a job. true with relocate_to empty = anywhere in Canada (other cities show lower). */
  open_to_relocate?: boolean;
  /** "Only to" these places: "City, PR", a province ("AB") or "Canada". A job there counts like one of `locations`. */
  relocate_to?: string[];
  updated_at?: string | null;
  /** When the user finished or skipped the onboarding (any browser); null = not yet. Read-only. */
  onboarded_at?: string | null;
  /** When the user first saw the Radar's spotlight tour (any browser); null = not yet. Read-only. */
  tour_seen_at?: string | null;
}
/** POST /v1/cv/redact-preview: the CV text exactly as a model would get it, and how many of each item were removed. */
/** One piece of the original CV text: `tag` null = kept as is, else the kind removed ("name", "email"...). */
export interface RedactSegment { text: string; tag: string | null }
export interface RedactPreview {
  text: string;
  counts: Record<string, number>;
  /** The original text in pieces, removed ones tagged; null when the server could not line them up. */
  segments?: RedactSegment[] | null;
}
export type FitFocus = "skills" | "mix" | "direction";
export type DegreeStrictness = "strict" | "aim_high";
/** GET /v1/preferences/suggest: a prefilled answer and a one-line "why" per onboarding step. */
export interface SuggestOption { value: string; why: string }
export interface ListSuggestion { value: string[]; why: string; options: SuggestOption[] }
export interface IntSuggestion { value: number | null; why: string; options: number[] }
export interface PreferencesSuggest {
  target_titles: ListSuggestion; fit_focus: { value: FitFocus; why: string }; locations: ListSuggestion;
  work_modes: ListSuggestion; hard_constraints: ListSuggestion; min_salary_cad: IntSuggestion; feed_cap: IntSuggestion;
}
export interface Fact {
  id: number; kind: string; value: string; level: number | null; years: number | null;
  evidence_quote: string | null; source: string; confirmed: boolean; valid_until: string | null; created_at: string;
  /** ISO dates (YYYY-MM-DD). A date on 1 January means "that year"; a start with no end means ongoing. */
  start_date?: string | null; end_date?: string | null;
  /** How many of the user's jobs ask for this fact (one input of the server's sort rule). */
  match_uses?: number;
}
export interface FactPatch {
  kind?: string; value?: string; level?: number | null; years?: number | null;
  evidence_quote?: string | null; confirmed?: boolean; valid_until?: string | null;
  start_date?: string | null; end_date?: string | null;
}
export interface FactCreate {
  kind: string; value: string; level?: number | null; years?: number | null;
  evidence_quote?: string | null; valid_until?: string | null;
}
export interface CVDocument { id: number; filename: string; mime: string; size_bytes: number; text_chars: number; uploaded_at: string }
export interface Profile { user: User; preferences: Preferences; facts: Fact[]; cv_documents: CVDocument[] }
export interface ProfilePut { preferences?: Omit<Preferences, "updated_at">; new_facts?: FactCreate[] }
export interface CVUploadOut { document: CVDocument; facts: Fact[]; redactions: Record<string, number> }

export interface Requirements {
  must_skills: string[]; nice_skills: string[]; education_min: Education | null;
  education_equivalent_experience: boolean | null; years_experience_min: number | null;
  languages_required: string[]; languages_preferred: string[]; licences_required: string[];
  work_authorization_text: string | null; domain: string[]; evidence: Record<string, string>;
}
export interface Posting {
  id: number; scope: string; source: string; url: string | null; title: string; company: string;
  location_text: string | null; city: string | null; province: string | null; work_mode: WorkMode;
  salary_min: number | null; salary_max: number | null; salary_currency: string | null; salary_unit: string;
  published_at: string | null; deadline: string | null; status: string; last_seen: string;
}
/** description (raw posting text) is only sent in dev mode. */
export interface PostingDetail extends Posting { description?: string; requirements: Requirements | null }

export interface Gate { name: string; status: GateStatus; reason: string; posting_quote: string | null }
/** `kind` is set by the matcher (ml/score.py build_reasons); rows stored before it existed have none. */
export type ReasonKind = "blocked" | "open" | "lower" | "ok";
export interface Reason {
  text: string; source: "cv" | "posting" | "preference"; quote: string | null; kind?: ReasonKind | null;
}
export interface Explanation { feature: string; contribution: number; plain: string }
export interface ScorerOutput { name: string; value: number }
/** The optional fields are scoring internals the API only sends in dev mode (MATCH_DEBUG_FIELDS in schemas.py). */
export interface MatchResult {
  posting_id: number; eligibility: GateStatus; gates: Gate[]; fit_label: FitLabel;
  reasons: Reason[]; missing_skills: string[]; skill_evidence?: boolean;
  fit?: number; active_scorer?: string; scorers?: ScorerOutput[]; coverage?: number;
  explanations?: Explanation[]; scorer_version?: string;
}
export interface FeedItem { posting: Posting; match: MatchResult; application_status: AppStatus | null }
export interface Feed {
  items: FeedItem[]; checked_count: number; last_checked_at: string | null;
  hidden_blocked: number; hidden_weak: number; active_scorer: string;
}
/** Background ranking, in words only: the server never says how many jobs it holds or has checked. */
export type RankingStage = "sorting" | "some" | "enough" | "many" | "done";
export interface RankingStatus { state: "idle" | "ranking" | "ready"; top_picks_ready: boolean; stage: RankingStage }
export interface FeedParams {
  posted_within_days?: number; city?: string; work_mode?: string; education?: string;
  sort?: "fit" | "date" | "salary"; include_blocked?: boolean;
}
export interface ApplicationEvent { from_status: string | null; to_status: string; at: string }
export interface Application {
  id: number; posting_id: number; status: AppStatus; notes: string; deadline: string | null;
  created_at: string; updated_at: string; posting: Posting; events: ApplicationEvent[];
}
export interface JobDetail { posting: PostingDetail; match: MatchResult | null; application: Application | null }
export interface AnalyzeOut { posting: PostingDetail; match: MatchResult }
/** How POST /v1/analyze/source read the input (Check a job's smart input). */
export type SourceKind = "text" | "markdown" | "url" | "pdf" | "docx" | "txt" | "md" | "html";
export interface AnalyzeSourceOut extends AnalyzeOut { source_kind: SourceKind; truncated: boolean; chars: number }
/** Exactly one of these goes to POST /v1/analyze/source. */
export type AnalyzeSourceIn = { text: string } | { url: string } | { file: File };
export interface AnalyzeLabelsIn { title?: string; company?: string }
export interface SkillGapItem { skill: string; job_count: number; required_count: number; nice_count: number; posting_ids: number[] }
export interface SkillGaps { items: SkillGapItem[]; posting_ids: number[] }

export interface Source { kind: "posting" | "fact"; id: number; title: string; quote: string }
export interface ToolCall { tool: string; args: Record<string, unknown>; why: string }
export interface ProposedAction {
  type: "update_application"; args: { posting_id: number; status: AppStatus; notes?: string };
  summary: string; run_id: number;
}
export interface AgentAnswer {
  answer: string; tools_used: ToolCall[]; sources: Source[]; no_match: boolean;
  confidence: "high" | "medium" | "low"; proposed_action: ProposedAction | null; run_id: number | null;
}
export interface AgentApproveOut { ok: boolean; message: string; application: Application }

export interface IngestRun {
  id: number; source: string; started_at: string; finished_at: string | null; status: string;
  counts: Record<string, number>; error: string | null;
}
export interface DigestSendOut { sent: boolean; jobs: number; preview: string }
export interface IngestStartOut { run_id: number; run_ids: number[] }
export interface LLMStatsRow {
  purpose: string; prompt_name: string; prompt_version: string; provider: string; model: string;
  calls: number; errors: number; cache_hits: number; p50_ms: number; p95_ms: number;
  input_tokens: number; output_tokens: number;
}
export interface LLMStats { total_calls: number; error_rate: number; cache_hit_rate: number; p50_ms: number; p95_ms: number; rows: LLMStatsRow[] }
export interface EvalRun {
  id: number; run_id: string; suite: string; variant: string; dataset: string; dataset_hash: string;
  git_sha: string | null; created_at: string; n: number; metrics: Record<string, number>; notes: string;
}

/*
 * AI re-rank (beta, opt-in). Added as interface merges at the end of the file, so the interfaces above stay as
 * they are: TypeScript joins these fields onto Preferences, AuthConfig, FeedItem and Feed.
 */
export type RankMode = "rules" | "ai";
/** The AI judge's line for one feed job: it only orders the feed; labels and gates stay the rules'. */
export interface AiRerank { score: number; reason: string; quote: string }
export interface Preferences {
  /** "rules" (default) or "ai": an AI model re-orders the top matches (only if the server allows it). */
  rank_mode?: RankMode;
}
export interface AuthConfig {
  /** LLM_RERANK_ENABLED on the server: the "AI re-rank" choice can be picked. */
  rerank_enabled?: boolean;
}
export interface FeedItem {
  ai_rerank?: AiRerank | null;
}
export interface Feed {
  /** The order actually used, and why AI order was not (or only partly) used. */
  rank_mode?: RankMode; rank_note?: string | null;
}

/*
 * Email + password sign-in and the "New user (demo)" guest. Interface merge, as above, so AuthConfig keeps its
 * original line.
 */
export type DemoUser = "ana" | "ben" | "new";
export interface AuthConfig {
  /** PASSWORD_LOGIN on the server: the login page's email + password form works. */
  password_login?: boolean;
}
/** The model that reads CVs and answers the assistant (GET /v1/auth/config `ai`). */
export interface AiInfo {
  provider: string;
  model: string;
  /** "Claude Haiku", "offline demo", "qwen3:4b (local)". */
  label: string;
  /** True when the cleaned text leaves this server for the model. */
  sends_out: boolean;
}
export interface AuthConfig {
  ai?: AiInfo | null;
}

/*
 * "Roles you might also fit" (GET /v1/preferences/roles) and the feed's matched_via tag. Interface merge, as
 * above, so FeedItem keeps its original line.
 */
export type SuggestedRoleStatus = "suggested" | "accepted" | "dismissed";
export interface SuggestedRole {
  id: number;
  title: string;
  /** "taxonomy" (offline role map) or "llm" (the AI refresh added it). */
  source: "taxonomy" | "llm";
  status: SuggestedRoleStatus;
  why: string;
}
export interface SuggestedRoles {
  items: SuggestedRole[];
  /** ROLE_SUGGEST_LLM on the server: the "Ask AI for more" button works. */
  llm_available: boolean;
}
/** Set when only an accepted suggested role matches the job's title (not one of the user's own titles). */
export interface MatchedVia { kind: "suggested_role"; title: string }
export interface FeedItem {
  matched_via?: MatchedVia | null;
}

/** GET /v1/admin/metrics (backend/app/schemas.py MetricsOut); how each number is measured: services/monitoring.py. */
export interface CountItem { name: string; count: number }
export interface DayCount { day: string; count: number; errors: number }
export interface RouteGroupStats {
  group: string; requests: number; errors_4xx: number; errors_5xx: number; p50_ms: number; p95_ms: number;
}
export interface ServiceMetrics {
  window_s: number; started_at: string; uptime_s: number; requests: number; requests_per_min: number;
  error_rate_4xx: number; error_rate_5xx: number; p50_ms: number; p95_ms: number; routes: RouteGroupStats[];
  per_minute: { minute: string; requests: number; errors: number }[]; health: "ok" | "degraded"; db: string;
  db_ms: number; scheduler: "running" | "disabled" | "stopped"; scheduler_next_run: string | null; ingest_cron: string;
}
export interface LLMUsageRow {
  provider: string; model: string; prompt_name: string; prompt_version: string; calls: number; errors: number;
  cache_hits: number; input_tokens: number; output_tokens: number; cost_usd: number; p95_ms: number;
}
export interface AIMetrics {
  window_days: number; calls: number; provider_calls: number; cache_hit_rate: number; failures: number;
  timeouts: number; retries: number; input_tokens: number; output_tokens: number; cost_usd: number; priced: boolean;
  rows: LLMUsageRow[]; per_day: DayCount[]; embed_provider: string; embed_batches: number; embed_texts: number;
  embed_computed: number; embed_cache_rows: number; kill_switch: boolean;
}
export interface GuardrailMetrics {
  hits: CountItem[]; rejected_uploads: CountItem[]; signups_used: number; signups_cap: number;
}
export interface IngestRunSummary {
  id: number; source: string; status: string; started_at: string; duration_s: number | null; fetched: number;
  new: number; errors: number; error: string | null;
}
export interface JobsMetrics {
  total: number; active: number; gone: number; new_per_day: DayCount[];
  sources: { source: string; total: number; active: number }[]; runs: IngestRunSummary[];
  with_requirements_rate: number; with_must_have_rate: number; no_skill_fit_cap: number;
}
export interface UserMatchStats {
  user: string; kind: string; matches: number; strong: number; possible: number; weak: number; blocked: number;
  unknown: number; saved: number; applied: number;
}
export interface EvalMetric { suite: string; variant: string; metric: string; value: number; n: number; created_at: string }
export interface Metrics {
  generated_at: string; db_measured_at: string; service: ServiceMetrics; ai: AIMetrics; guardrails: GuardrailMetrics;
  jobs: JobsMetrics;
  matching: {
    overall: UserMatchStats; users: UserMatchStats[]; evals: EvalMetric[]; strong_threshold: number;
    possible_threshold: number;
  };
}
