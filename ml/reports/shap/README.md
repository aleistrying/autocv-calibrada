# SHAP explainability

Regenerate: `pip install -r requirements-extras.txt && python scripts/dev.py shap` (code: `evals/explain_shap.py`).

## Method and data

- **Data.** The team's human labels (`data/labels/labels_human.csv`), split as `evals/calibrate_human.py` splits
  them (posting-disjoint). Models are fitted on **DEV only** (189 active pairs); every SHAP value and plot is
  computed on **TEST** (151 active pairs), which no model saw. Target: relevant = Strong or Possible.
- **Features.** The 13 the model zoo and the learned scorer use (`ml/features.py`): the base scorers, coverage,
  open-question count and the flags for a failed gate, no must-have skills and salary listed.
- **Random forest** (the trained model that tied the formula in the zoo): `shap.TreeExplainer`, interventional,
  all DEV rows as background; unit = change in P(relevant).
- **Logistic regression** (the learned scorer): `shap.LinearExplainer` on the standardized features, DEV
  background; unit = log-odds.
- **Weighted formula** (shipped, no training): a weighted sum of six category scores, so category i contributes
  exactly `w_i * (x_i - E[x_i])`, its SHAP value under feature independence. Unknown categories are filled with the
  DEV mean (the shipped formula drops them and renormalizes); direction blending and the freshness penalty are left
  out, so this is the additive core, not every line of the live score.

## Numbers (TEST, mean |SHAP|)

| Model | Top drivers | PR-AUC (TEST) | Additivity: max abs error |
|---|---|---|---|
| Random forest (prob.) | weighted score 0.082, skill-list overlap (Jaccard) 0.079, failed gate 0.052, open questions 0.034, closest match per requirement 0.029 | 0.784 | 9.8e-4 (TreeExplainer approximation) |
| Logistic regression (log-odds) | failed gate 1.36, open questions 1.01, BM25 0.74, must-have skills 0.57, hybrid rank 0.57 | 0.769 | 1.8e-15 |
| Weighted formula (fit) | skills 0.093, location 0.047, industry 0.036, experience 0.031, education 0.030, preferences 0.025 | 0.732 | 2.2e-16 |

**Additivity check for the formula.** Closed form `w_i * (x_i - mean_i)` vs `shap.KernelExplainer` on the wrapped
function (30-row background): max abs difference 2.2e-16, and base value + contributions = the function's output.
Full tables: `mean_abs_shap.csv`, `mean_abs_shap.json`, `summary.json`.

## Plots

Per model (`random_forest`, `logistic_regression`, `weighted_formula`): `<model>_importance.png` (mean |SHAP|
bar), `<model>_beeswarm.png`, and `<model>_example_{strong,possible,not,error}.png` waterfalls. The same four TEST
pairs are explained for every model; plain-words text for each is in [examples.md](examples.md). Chosen by rule, not
by hand: the most confident correct Strong and Not (random forest), a Possible near the middle of the Possible
scores, and the most confident wrong call at 0.5 (`legal_01/fx-025`, `mechanical_04/fx-018`,
`accounting_02/fx-007`, error `architecture_02/fx-013`, labelled Possible, forest score 0.03).

## Where SHAP can mislead

- **Correlated features.** Jaccard, skill coverage, TF-IDF, BM25, dense cosine, hybrid rank and the weighted score
  all measure related things. SHAP splits credit among them arbitrarily: in the logistic regression "overall
  similarity" can push a strong pair down (-1.75 log-odds) while skill-list overlap pushes it up. Read the group,
  not one bar. The forest's top feature, `weighted`, is the formula's own output, so part of what it "explains" is
  the formula.
- **Background choice.** Contributions are relative to the DEV average pair (base value 0.245 probability). Another
  background (for example only postings from one profession) gives other numbers.
- **It explains the model, not the world.** A feature that drives the prediction is not a cause of a recruiter's
  decision; the labels are the team's judgement on synthetic personas, and 151 TEST pairs are few.
- **Gates are rules outside the score.** `has_fail_gate` and `n_unknown_gates` are the top logistic drivers here
  because the learned scorer is given them as inputs. In the shipped formula a failed gate hides the job; it never
  moves the 0..1 fit, so the formula's SHAP has no gate bar.
- **Formula check is approximate to the live score.** Missing categories are imputed and direction/freshness are
  omitted (see Method).
