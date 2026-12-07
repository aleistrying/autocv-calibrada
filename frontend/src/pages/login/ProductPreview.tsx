/**
 * The login page's product visual: a small, live-rendered match card with synthetic data, built from the app's
 * own badges (FitBadge, EligibilityChip), so it always looks like the real Radar in both themes. Decorative for
 * screen readers apart from its caption; nothing in it is clickable.
 */
import { EligibilityChip, FitBadge } from "../../components/StatusBadges";
import { Icon } from "../../components/Icon";
import { LOGIN, PREVIEW } from "./copy";

export function ProductPreview() {
  return (
    <figure className="m-0 flex flex-col gap-2" data-testid="login-preview">
      <div className="rounded-xl border border-line bg-card p-4 shadow-card" aria-hidden="true">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[1.0625rem] font-semibold leading-tight">{PREVIEW.title}</p>
            <p className="mt-0.5 flex items-center gap-1 text-sm text-ink-muted">
              <Icon name="building" size={14} />
              {PREVIEW.company}
            </p>
            <p className="flex items-center gap-1 text-sm text-ink-muted">
              <Icon name="mapPin" size={14} />
              {PREVIEW.place}
            </p>
          </div>
          <FitBadge label="strong" />
        </div>
        <ul className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
          {PREVIEW.reasons.map((r) => (
            <li key={r.text} className="flex items-start gap-2 text-sm">
              <span
                className={`mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full ${
                  r.ok ? "bg-ok-bg text-ok" : "bg-warn-bg text-warn"
                }`}
              >
                <Icon name={r.ok ? "check" : "help"} size={13} />
              </span>
              <span className="min-w-0">
                <span className="font-medium">{r.text}</span>
                <span className="block text-ink-muted">{r.quote}</span>
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-3">
          <EligibilityChip status="UNKNOWN" />
        </div>
      </div>
      <figcaption className="text-sm text-ink-muted">{LOGIN.previewCaption}</figcaption>
    </figure>
  );
}
