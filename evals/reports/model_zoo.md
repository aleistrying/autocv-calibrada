# Model zoo: does a different ML model change the results?

Model zoo on `labels_sample.csv`: 64 labelled pairs, 13 features, 5-fold stratified CV x seeds [0, 1, 2, 3, 4] (mean ± std over seeds). Embeddings: fake.

| model | ndcg_at_10 | precision_at_5 | precision_at_10 | mrr | pr_auc | spearman | label_accuracy | label_macro_f1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| weighted (no training) | 0.905 | 1.000 | 0.600 | 1.000 | 0.948 | 0.620 | 0.875 | 0.703 |
| logistic (live learned) | 0.898 ± 0.003 | 0.900 | 0.600 | 1.000 | 0.941 ± 0.013 | 0.610 ± 0.007 | 0.891 ± 0.022 | 0.846 ± 0.027 |
| random forest | 0.903 ± 0.003 | 0.980 ± 0.040 | 0.600 | 1.000 | 0.955 ± 0.017 | 0.617 ± 0.009 | 0.916 ± 0.008 | 0.873 ± 0.015 |
| hist gradient boosting | 0.846 ± 0.024 | 1.000 | 0.600 | 1.000 | 0.902 ± 0.046 | 0.616 ± 0.007 | 0.934 ± 0.012 | 0.905 ± 0.018 |
| linear SVM (calibrated) | 0.896 ± 0.011 | 0.900 | 0.590 ± 0.020 | 1.000 | 0.942 ± 0.017 | 0.613 ± 0.011 | 0.841 ± 0.006 | 0.645 ± 0.023 |
| kNN (k=5) | 0.892 ± 0.011 | 0.900 | 0.590 ± 0.020 | 1.000 | 0.920 ± 0.025 | 0.629 ± 0.013 | 0.891 ± 0.010 | 0.822 ± 0.010 |
