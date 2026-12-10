"""Turn (profile, postings) into MatchResults: gates, every scorer, active fit, label, reasons, explanations."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

from backend.app.config import get_settings
from ml import direction
from ml.contracts import Explanation, Gate, MatchResult, PostingView, ProfileView, Reason, ScorerOutput
from ml.features import FEATURE_NAMES, PLAIN, feature_dict, to_row
from ml.gates import eligibility, evaluate_gates, is_degree_stretch, is_soft_miss
from ml.scorers import (
    OR_SPLIT,
    WEIGHTS,
    WeightedScorer,
    build_scorers,
    must_coverage,
    must_weights,
    nice_coverage,
    phrase_words,
    preference_breakdown,
)
from ml.taxonomy import canonical_set, canonicalize, with_implied

DEFAULT_THRESHOLDS = {"strong": 0.70, "possible": 0.45}
# A label also needs this much skill coverage. Strong was 0.50 until feat/ml-strong-calibration: with three
# must-haves, 2 of 3 was strong. 0.70 means a strong match has every must-have when a job lists three or fewer
# (docs/EXPERIMENTS.md, "Threshold sweep").
# No hard skill listed at all (no must-haves and no nice-to-haves, or only soft skills): the fit only averages
# location, degree, years and pay, so it is capped below "strong". In a run of 173 real postings 64 had no
# must-haves (59 of them an extraction miss: a stronger model found some), 37 of those showed fit >= 0.70.
NO_SKILL_EVIDENCE_FIT_CAP = 0.60
NO_MUST_HAVES_REASON = "No required skills were found in this posting; read it to check the fit."
SKILL_FLOOR = {"strong": 0.70, "possible": 0.25}
# Strong also needs this many must-have skills the user actually has: "1 of 1: python" is 100% coverage on one
# word, not proof (a "Forward Deployed Engineer" was Strong on that alone). Fewer is Possible at most.
MIN_MATCHED_MUSTS_FOR_STRONG = 2
LEARNED_FILE = "learned_v1.joblib"
# Bumped whenever the label rules change, so stored matches are recomputed (it is part of the profile hash).
LABEL_RULES_VERSION = "2026-12-10-thin-evidence-level"


# ------------------------------------------------------------------ learned artifact
def artifact_path() -> Path:
    s = get_settings()
    return s.path(s.ML_ARTIFACT_DIR) / LEARNED_FILE


@lru_cache(maxsize=4)
def _load_artifact(path: str, mtime: float) -> dict:
    return joblib.load(path)


def load_learned() -> dict | None:
    path = artifact_path()
    if not path.exists():
        return None
    return _load_artifact(str(path), path.stat().st_mtime)


def active_scorer_name() -> str:
    """ACTIVE_SCORER from config; "auto" = learned if its artifact exists, else weighted."""
    configured = get_settings().ACTIVE_SCORER
    if configured != "auto":
        return configured
    return "learned" if artifact_path().exists() else "weighted"


class LearnedScorer:
    """Logistic regression over the other scorers + gate flags (trained by ml/train.py)."""

    name = "learned"

    def __init__(self, artifact: dict):
        self.artifact = artifact
        self.model = artifact["model"]

    def predict(self, feats: dict[str, float]) -> float:
        return float(self.model.predict_proba(np.array([to_row(feats)]))[0, 1])

    def explain(self, feats: dict[str, float]) -> list[Explanation]:
        """Contribution = coefficient x standardized feature value (exact for a linear model)."""
        scaler, clf = self.model.named_steps["scale"], self.model.named_steps["clf"]
        z = scaler.transform(np.array([to_row(feats)]))[0]
        contribs = clf.coef_[0] * z
        order = np.argsort(-np.abs(contribs))[:3]
        return [Explanation(feature=FEATURE_NAMES[i], contribution=round(float(contribs[i]), 4),
                            plain=f"{PLAIN[FEATURE_NAMES[i]].capitalize()} "
                                  f"{'raised' if contribs[i] > 0 else 'lowered'} the score")
                for i in order]


# ------------------------------------------------------------------ labels, reasons, explanations
def fit_label(fit: float, cov: float | None, thresholds: dict[str, float], elig: str = "PASS",
              skill_floor: dict[str, float] | None = None, nice: float | None = None,
              n_have: int | None = None) -> str:
    """Threshold on fit, plus a skill floor so other professions never look strong.

    Strong needs proof on skills: `cov` (must-have coverage) must reach the strong floor. When the job lists no
    hard must-haves, `nice` (nice-to-have coverage) stands in; when it lists no hard skills at all, the label is
    possible at most. Without this a job from another field reached strong on location, degree and pay alone,
    because the fit only averages the categories it knows (the mechanical engineer shown a Junior Data Analyst
    job as strong, tests/unit/test_strong_calibration.py).
    With open questions (UNKNOWN gates) and little skill overlap, "possible" needs half the must-haves.
    `n_have` (must-haves the user has) below MIN_MATCHED_MUSTS_FOR_STRONG rules Strong out.
    `skill_floor` replaces SKILL_FLOOR (the threshold sweep, evals/threshold_sweep.py, passes its grid here).
    """
    floors = skill_floor or SKILL_FLOOR

    def floor_ok(level: str) -> bool:
        if level == "strong":
            if cov is not None and n_have is not None and n_have < MIN_MATCHED_MUSTS_FOR_STRONG:
                return False
            evidence = cov if cov is not None else nice
            return evidence is not None and evidence >= floors["strong"]
        if cov is None:
            return True
        floor = floors[level] if elig == "PASS" else 0.5
        return cov >= floor

    if fit >= thresholds["strong"] and floor_ok("strong"):
        return "strong"
    if fit >= thresholds["possible"] and floor_ok("possible"):
        return "possible"
    return "weak"


def cap_label(label: str, gates: list[Gate]) -> str:
    """An open years-of-experience question (experience gate UNKNOWN) caps the label at "possible":
    we can't call a role that needs years "strong" when we couldn't find the user's years.
    A degree stretch (aim_high: a master's job, a bachelor's held) is also "possible" at most."""
    if label == "strong" and (any(g.name == "experience" and g.status == "UNKNOWN" for g in gates)
                              or is_degree_stretch(gates)):
        return "possible"
    return label


def _short(text: str, limit: int = 90) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def gate_reason_kind(gate: Gate) -> str:
    """The kind of a reason taken from a gate: FAIL blocks, UNKNOWN is an open question, a soft miss ranks lower."""
    if gate.status == "FAIL":
        return "blocked"
    if gate.status == "UNKNOWN":
        return "open"
    return "lower" if is_soft_miss(gate) else "ok"


def cv_evidence(profile: ProfileView, skills: list[str]) -> str | None:
    """The CV line that shows one of `skills` (matched must-haves, in the order the reason names them): the
    evidence quote of a skill fact for it (an "X or Y" must-have counts either one), else of a skill, experience
    or domain fact sharing a content word with it. None when no fact for them has a quote."""
    quoted = [f for f in profile.facts if f.evidence_quote]
    for skill in skills:
        wanted = {skill} | {canonicalize(p) for p in OR_SPLIT.split(skill) if p.strip()}
        for f in quoted:
            if f.kind == "skill" and wanted & with_implied(canonical_set([f.value])):
                return f.evidence_quote
    for skill in skills:
        for f in quoted:
            if f.kind in ("skill", "experience", "domain") and phrase_words(skill) & phrase_words(f.value):
                return f.evidence_quote
    return None


def build_reasons(profile: ProfileView, posting: PostingView, gates: list[Gate]) -> list[Reason]:
    """Exactly three plain-language reasons when available: skills, a gate, location/preferences.
    Each reason carries its `kind` (ok / lower / open / blocked) so the UI never guesses it from the words."""
    reasons: list[Reason] = []
    weights = must_weights(profile, posting)  # soft skills are shown in the posting, not counted
    must = list(weights)
    if must:
        matched = [s for s in must if weights[s] > 0]
        text = (f"You have {len(matched)} of {len(must)} must-have skills" +
                (f": {', '.join(matched[:3])}" if matched else ""))
        # The quote must come from the source it is labelled with: the CV's own line for a skill it shows, else
        # the posting's must-have line labelled "posting" (final walk 2026-12-08: "Your CV" next to posting text).
        cv_quote = cv_evidence(profile, matched)
        reasons.append(Reason(text=_short(text), source="cv" if cv_quote else "posting", kind="ok",
                              quote=cv_quote or posting.requirements.evidence.get("must_skills")))
    blocking = [g for g in gates if g.status != "PASS"]
    for g in blocking[:2]:
        reasons.append(Reason(text=_short(g.reason), source="posting", quote=g.posting_quote,
                              kind=gate_reason_kind(g)))
    by_name = {g.name: g for g in gates}
    for name in ("location", "education", "language", "work_mode"):
        g = by_name[name]
        if len(reasons) >= 3:
            break
        if g.status == "PASS" and all(r.text != g.reason for r in reasons):
            src = "preference" if name in ("location", "work_mode") else "posting"
            reasons.append(Reason(text=_short(g.reason), source=src, quote=g.posting_quote,
                                  kind=gate_reason_kind(g)))
    if len(reasons) < 3 and posting.requirements.languages_preferred:
        langs = ", ".join(x.capitalize() for x in posting.requirements.languages_preferred)
        reasons.append(Reason(text=f"{langs} is a plus here, not a requirement.", source="posting", kind="ok",
                              quote=posting.requirements.evidence.get("languages_preferred")))
    return reasons[:3]


def weighted_explanations(cats: dict[str, float | None], preference_note: str = "",
                          direction_part: tuple[float, float, str] | None = None) -> list[Explanation]:
    """Top 3 weighted categories by contribution. `preference_note` (from preference_breakdown) is added to the
    preferences line so it says what matched, e.g. "title close to your target 'ML Engineer'".
    `direction_part` is (direction value, its share 1 - w, plain words) when the user has target titles: the
    categories then count w of the fit and direction the rest (ml/direction.py)."""
    known = {k: v for k, v in cats.items() if v is not None}
    total = sum(WEIGHTS[k] for k in known) or 1
    skill_share = 1.0 - direction_part[1] if direction_part else 1.0
    items = [(k, skill_share * WEIGHTS[k] * v / total) for k, v in known.items()]
    if direction_part:
        items.append(("direction", direction_part[1] * direction_part[0]))
    items.sort(key=lambda kv: -kv[1])
    plain = {"skills": "Skills and duties", "experience": "Years of experience", "location": "Location and work mode",
             "education": "Education", "domain": "Industry background", "preferences": "Salary and title",
             "direction": "Direction (target titles and level)"}
    def line(k: str, c: float) -> str:
        note = f" ({preference_note})" if k == "preferences" and preference_note else ""
        if k == "direction":
            note = f" ({direction_part[2]})"
        return f"{plain[k]} added {c:.2f} to the fit{note}"

    out = [Explanation(feature=k, contribution=round(c, 4), plain=line(k, c)) for k, c in items[:3]]
    unknown = [k for k, v in cats.items() if v is None]
    if unknown and len(out) == 3:
        out[-1] = Explanation(feature="unknown", contribution=0.0,
                              plain=f"Not counted (unknown): {', '.join(plain[k].lower() for k in unknown)}")
    return out


# ------------------------------------------------------------------ main entry points
def score_many(profile: ProfileView, postings: list[PostingView], now: datetime | None = None,
               active: str | None = None, order: list[int] | None = None, on_batch=None,
               batch_size: int = 100) -> list[MatchResult]:
    """Score every posting for one profile. Corpus scorers are fitted on `postings` as the candidate set.

    `order` (posting ids) and `on_batch` serve the background ranking job: scorers are still fitted on the whole
    candidate set, so every posting gets exactly the score it gets without them; only the visiting order differs
    (the results come back in that order) and `on_batch(results)` is called after every `batch_size` results."""
    now = now or datetime.now(UTC)
    active = active or active_scorer_name()
    artifact = load_learned()
    learned = LearnedScorer(artifact) if artifact else None
    if active == "learned" and learned is None:
        active = "weighted"
    scorers = build_scorers(profile, postings, now)
    weighted: WeightedScorer = next(s for s in scorers if s.name == "weighted")
    results = []
    by_id = {p.id: p for p in postings}
    for posting in [by_id[i] for i in order] if order else postings:
        gates = evaluate_gates(profile, posting, now)
        values: dict[str, float] = {}
        for s in scorers:
            if s.name == "weighted":
                value, coverage, cats = weighted.breakdown(profile, posting, gates)
                values["weighted"] = value
            else:
                values[s.name] = s.score(profile, posting)
        feats = feature_dict(values, gates, coverage, posting)
        if learned is not None:
            values["learned"] = learned.predict(feats)
        fit = values.get(active, values["weighted"])
        if active == "learned":
            thresholds = artifact["thresholds"]
            explanations = learned.explain(feats)
            version = artifact["version"]
        else:
            thresholds = DEFAULT_THRESHOLDS
            found = direction.direction_fit(profile, posting)
            direction_part = (found[0], 1 - direction.skill_weight(profile), found[1]) if found else None
            explanations = weighted_explanations(cats, preference_breakdown(profile, posting)[1], direction_part)
            version = f"{active}-v1"
        cov = must_coverage(profile, posting)
        nice = nice_coverage(profile, posting) if cov is None else None  # only used when no must-haves
        has_evidence = not (cov is None and nice is None)
        if not has_evidence:  # nothing to check on skills: the number must not look like proof
            fit = min(fit, NO_SKILL_EVIDENCE_FIT_CAP)
        mw = must_weights(profile, posting)
        missing = [s for s, w in mw.items() if w == 0]
        label = cap_label(fit_label(fit, cov, thresholds, eligibility(gates), nice=nice,
                                    n_have=len(mw) - len(missing)), gates)
        reasons = build_reasons(profile, posting, gates)
        if cov is None:  # no hard must-haves: say so first, instead of three reasons that read like a match
            reasons = [Reason(text=NO_MUST_HAVES_REASON, source="posting", kind="open"), *reasons[:2]]
        direction_cap = direction.strong_cap_reason(profile, posting)  # #39: wrong level or off-target title
        if direction_cap:
            label = "possible" if label == "strong" else label
            reasons = [*reasons[:2], Reason(text=direction_cap, source="preference", kind="lower")]
        results.append(MatchResult(
            posting_id=posting.id, eligibility=eligibility(gates), gates=gates, fit=round(fit, 4),
            fit_label=label, active_scorer=active,
            scorers=[ScorerOutput(name=k, value=round(v, 4)) for k, v in values.items()],
            coverage=round(coverage, 4), reasons=reasons, missing_skills=missing,
            skill_evidence=has_evidence,
            above_target_level=direction.above_target_level(profile, posting),
            explanations=explanations, scorer_version=version))
        if on_batch and len(results) % batch_size == 0:
            on_batch(results[-batch_size:])
    if on_batch and len(results) % batch_size:
        on_batch(results[-(len(results) % batch_size):])
    return results


def score(profile: ProfileView, posting: PostingView, context: list[PostingView] | None = None,
          now: datetime | None = None) -> MatchResult:
    """Score one posting. Pass `context` (other candidates) so corpus scorers have a reference set."""
    candidates = [p for p in (context or []) if p.id != posting.id] + [posting]
    return score_many(profile, candidates, now)[-1]
