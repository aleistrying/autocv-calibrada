/**
 * "Roles you might also fit": job titles next to the user's skills and past roles that they have not listed
 * (GET /v1/preferences/roles). Each open chip has two buttons, Add (the title joins matching and the daily search)
 * and Not for me (never suggested again). Added roles stay listed with a check and can be removed the same way.
 * "Ask AI for more" shows only when the server allows it; it counts as one AI request.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { SuggestedRole } from "../../api/types";
import { Icon } from "../../components/Icon";
import { useToast } from "../../components/toast";
import { Button, ErrorBox } from "../../components/ui";

const KEY = ["suggested-roles"];

export function SuggestedRoles() {
  const qc = useQueryClient();
  const toast = useToast();
  const roles = useQuery({ queryKey: KEY, queryFn: api.suggestedRoles });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: KEY });
    void qc.invalidateQueries({ queryKey: ["feed"] });
  };
  const decide = useMutation({
    mutationFn: ({ role, action }: { role: SuggestedRole; action: "accept" | "dismiss" }) =>
      api.decideSuggestedRole(role.id, action),
    onSuccess: (r) => {
      toast(r.status === "accepted" ? `Added ${r.title} to your searches` : `Removed ${r.title}`);
      refresh();
    },
  });
  const askAi = useMutation({
    mutationFn: api.refreshSuggestedRoles,
    onSuccess: (data) => qc.setQueryData(KEY, data),
  });

  const items = roles.data?.items ?? [];
  const open = items.filter((r) => r.status === "suggested");
  const added = items.filter((r) => r.status === "accepted");
  if (roles.isPending || (roles.data && items.length === 0 && !roles.data.llm_available)) return null;

  return (
    <section className="mt-3 flex flex-col gap-2 border-t border-line pt-3" aria-labelledby="roles-title" data-testid="suggested-roles">
      <h3 id="roles-title" className="text-sm font-semibold">
        Roles you might also fit
      </h3>
      <ErrorBox error={roles.error ?? decide.error ?? askAi.error} />
      {open.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Suggested roles">
          {open.map((r) => (
            <li
              key={r.id}
              className="inline-flex items-center gap-1 rounded border border-dashed border-line-strong bg-card py-0.5 pl-3 pr-0.5 text-sm"
              title={r.why}
              data-testid="role-chip"
              data-status={r.status}
            >
              <span className="font-semibold">{r.title}</span>
              {r.source === "llm" && <span className="sr-only"> (suggested by AI)</span>}
              <button
                type="button"
                onClick={() => decide.mutate({ role: r, action: "accept" })}
                disabled={decide.isPending}
                className="inline-flex h-8 w-8 items-center justify-center rounded text-ok hover:bg-ok-bg disabled:opacity-50"
                aria-label={`Add ${r.title} to my searches`}
                data-testid="role-accept"
              >
                <Icon name="plus" size={16} />
              </button>
              <button
                type="button"
                onClick={() => decide.mutate({ role: r, action: "dismiss" })}
                disabled={decide.isPending}
                className="inline-flex h-8 w-8 items-center justify-center rounded text-ink-muted hover:bg-sunken disabled:opacity-50"
                aria-label={`Not for me: ${r.title}`}
                data-testid="role-dismiss"
              >
                <Icon name="x" size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {open.length > 0 && <p className="text-sm text-ink-muted">{open[0].why} Add one to see its jobs on your Radar.</p>}
      {added.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Roles you added">
          {added.map((r) => (
            <li
              key={r.id}
              className="inline-flex items-center gap-1 rounded bg-ok-bg py-0.5 pl-2 pr-0.5 text-sm text-ok"
              data-testid="role-chip"
              data-status={r.status}
            >
              <Icon name="check" size={14} />
              <span className="font-semibold">{r.title}</span>
              <button
                type="button"
                onClick={() => decide.mutate({ role: r, action: "dismiss" })}
                disabled={decide.isPending}
                className="inline-flex h-8 w-8 items-center justify-center rounded hover:bg-card disabled:opacity-50"
                aria-label={`Remove ${r.title} from my searches`}
                data-testid="role-remove"
              >
                <Icon name="x" size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {roles.data?.llm_available && (
        <Button size="sm" variant="ghost" className="self-start" onClick={() => askAi.mutate()} disabled={askAi.isPending} data-testid="roles-ask-ai">
          <Icon name="sparkles" size={16} />
          {askAi.isPending ? "Asking AI…" : "Ask AI for more"}
        </Button>
      )}
    </section>
  );
}
