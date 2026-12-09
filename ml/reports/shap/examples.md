# Example TEST predictions in plain words

### Random forest: strong (user `legal_01`, posting `fx-025`, labelled strong, score 1.00)

overlap of skill lists = 0.75 (+0.17 probability); category score = 1.00 (+0.16 probability); no requirement failed (+0.09 probability); shared keywords = 0.43 (+0.09 probability).

![strong](random_forest_example_strong.png)

### Random forest: possible (user `mechanical_04`, posting `fx-018`, labelled possible, score 0.70)

category score = 0.69 (+0.12 probability); no requirement failed (+0.11 probability); shared keywords = 0.29 (+0.07 probability); overall similarity = 0.22 (+0.05 probability).

![possible](random_forest_example_possible.png)

### Random forest: not (user `accounting_02`, posting `fx-007`, labelled not, score 0.00)

category score = 0.12 (-0.06 probability); overlap of skill lists = 0.00 (-0.06 probability); a requirement failed (-0.03 probability); closest match per requirement = 0.03 (-0.02 probability).

![not](random_forest_example_not.png)

### Random forest: error (user `architecture_02`, posting `fx-013`, labelled possible, score 0.03)

category score = 0.21 (-0.07 probability); a requirement failed (-0.05 probability); overlap of skill lists = 0.12 (-0.04 probability); open questions = 1.00 (-0.02 probability).

![error](random_forest_example_error.png)

### Logistic regression: strong (user `legal_01`, posting `fx-025`, labelled strong, score 1.00)

overlap of skill lists = 0.75 (+2.10 log-odds); must-have skills you have = 1.00 (+1.90 log-odds); no requirement failed (+1.79 log-odds); overall similarity = 0.44 (-1.75 log-odds).

![strong](logistic_regression_example_strong.png)

### Logistic regression: possible (user `mechanical_04`, posting `fx-018`, labelled possible, score 0.76)

no requirement failed (+1.79 log-odds); category score = 0.69 (+0.95 log-odds); open questions = 0.00 (+0.87 log-odds); must-have skills you have = 0.50 (+0.74 log-odds).

![possible](logistic_regression_example_possible.png)

### Logistic regression: not (user `accounting_02`, posting `fx-007`, labelled not, score 0.00)

open questions = 2.00 (-2.63 log-odds); how much we know = 0.90 (-1.67 log-odds); a requirement failed (-1.10 log-odds); keyword relevance = 0.00 (-0.56 log-odds).

![not](logistic_regression_example_not.png)

### Logistic regression: error (user `architecture_02`, posting `fx-013`, labelled possible, score 0.00)

combined keyword and meaning rank = 0.00 (-1.90 log-odds); a requirement failed (-1.10 log-odds); open questions = 1.00 (-0.88 log-odds); overall similarity = 0.00 (+0.57 log-odds).

![error](logistic_regression_example_error.png)

### Weighted formula: strong (user `legal_01`, posting `fx-025`, labelled strong, score 1.00)

skills match = 1.00 (+0.33 fit); years of experience = 1.00 (+0.09 fit); title and salary preference = 1.00 (+0.08 fit); industry match = 1.00 (+0.07 fit).

![strong](weighted_formula_example_strong.png)

### Weighted formula: possible (user `mechanical_04`, posting `fx-018`, labelled possible, score 0.62)

skills match = 0.42 (+0.10 fit); title and salary preference = 1.00 (+0.08 fit); location and work mode = 1.00 (+0.06 fit); years of experience = 0.65 (+0.04 fit).

![possible](weighted_formula_example_possible.png)

### Weighted formula: not (user `accounting_02`, posting `fx-007`, labelled not, score 0.21)

skills match = 0.00 (-0.07 fit); location and work mode = 0.40 (-0.03 fit); industry match = 0.00 (-0.03 fit); title and salary preference = 0.00 (-0.02 fit).

![not](weighted_formula_example_not.png)

### Weighted formula: error (user `architecture_02`, posting `fx-013`, labelled possible, score 0.26)

education = 0.00 (-0.08 fit); location and work mode = 1.00 (+0.06 fit); years of experience = 0.16 (-0.04 fit); industry match = 0.00 (-0.03 fit).

![error](weighted_formula_example_error.png)
