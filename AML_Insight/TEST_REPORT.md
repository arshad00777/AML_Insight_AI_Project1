# Development verification

Standard mode, Python 3.12.
- 8 automated integration tests: passed.
- JavaScript syntax: passed (node --check).
- Live Uvicorn HTTP smoke test: passed; dashboard/assets/docs, 120-account seed, 814 initial transfers, simulated new transfers, case review, reports and export.
- Verified account graph construction, independent data cohorts, account risk/drivers, report generation, model metrics, simulated/manual transfers, case history, filtering, CSV output, HTML/static assets and OpenAPI.
- Optional XGBoost: not executed because package unavailable.
- Interactive browser rendering: not verified in this environment; HTTP/static asset delivery and JavaScript syntax were verified.
- Windows and Docker execution: not directly tested; instructions and launch scripts are included.

## Combined model on 250 independent synthetic test accounts
| Metric | Result |
|---|---:|
| Accuracy | 84.40% |
| Balanced accuracy | 69.11% |
| Precision | 76.67% |
| Recall | 41.82% |
| F1 | 54.12% |
| Average precision | 54.11% |
| ROC-AUC | 71.01% |

Confusion matrix: TN 188, FP 7, FN 32, TP 23. The combined model misses a substantial portion of positive synthetic labels. These values demonstrate evaluation on the generated dataset only, not real-world AML detection performance.
