/**
 * Which AI reads the user's text, said where the AI is used (the CV upload, the assistant): "AI: Claude Haiku"
 * or "AI: offline demo". It comes from GET /v1/auth/config `ai` (backend ai.llm.describe_ai), the provider the
 * server really runs, so a missing key that fell back to the fake says "offline demo", not the configured model.
 */
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { AiInfo } from "../api/types";

/** The server's AI, or null while loading or on an older server without the field. */
export function useAiInfo(): AiInfo | null {
  const config = useQuery({ queryKey: ["auth-config"], queryFn: api.authConfig, staleTime: Infinity });
  return config.data?.ai ?? null;
}

/** "Sent to Claude Haiku: the cleaned text only", or what stays here. One line, said once per upload. */
export function sentLine(ai: AiInfo | null): string {
  if (!ai) return "Only the cleaned text is sent to the AI";
  if (ai.sends_out) return `Sent to ${ai.label}: the cleaned text only`;
  if (ai.provider === "fake") return "Nothing is sent to an outside AI (offline demo)";
  return `Read here by ${ai.label}: nothing is sent to an outside AI`;
}

/** "with Claude Haiku" for the progress line; empty for the offline demo, which is not a model. */
export function withModel(ai: AiInfo | null): string {
  return ai && ai.provider !== "fake" ? ` with ${ai.label}` : "";
}
