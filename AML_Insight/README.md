# AML Insight — AI-Powered Anti-Money Laundering & Financial Crime Detection
A complete local portfolio application that scores **synthetic accounts**, visualizes counterparty networks, simulates transfer activity, and tracks investigation cases. It is an educational AML-risk demonstration—not a production financial compliance or crime-detection system.

## Run in Windows VS Code

Requirements: Python 3.11 or 3.12 and VS Code. Extract the entire ZIP, then open the `AML_Insight` folder (the folder containing requirements.txt) in VS Code. Open Terminal → New Terminal (PowerShell).

### Recommended: execute these commands individually

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m ensurepip --upgrade
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import fastapi, uvicorn, sklearn, numpy, scipy; print('Installation successful')"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

If `python` is unavailable, install Python or use `py -3.12 -m venv .venv`. Use the virtual environment's Python for every install and run command; this avoids installing FastAPI/Uvicorn into another Python installation. Activation is not required; no PowerShell policy change is required. The terminal should display `Application startup complete`. Keep it open.

- Dashboard: http://127.0.0.1:8000
- API documentation: http://127.0.0.1:8000/docs
- Server health: http://127.0.0.1:8000/api/health

**Alternative:** double-click setup.bat one time, followed by start.bat. The setup verifies imports. No Node.js, npm, external database, account, paid API key or bank credentials are needed.

For macOS/Linux, run from project root:
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## Dashboard workflows

1. The first launch creates 120 synthetic customer accounts and 814 synthetic transfers across a 29-day history. It trains models before the server startup completes.
2. Overview shows account counts, flagged accounts, active investigations, transfer volume, activity chart and risk distribution. Generate 5 or start the live simulator (one fictional transfer every five seconds). Stop the simulator with Pause stream.
3. Account monitoring lists current combined, anomaly, classification and graph risk estimates. Click Inspect to view synthetic KYC status, related transfers, classifier feature-driver analysis, and a downloadable evidence summary.
4. Network explorer draws the focused account and up to 12 of its largest observed counterparties; arrows show transfer direction and line width represents transfer count. The table below the graph shows observed connections.
5. Transactions shows immutable risk snapshots from scoring time. New transfer lets you select two existing synthetic accounts, an amount, and a channel.
6. Case queue automatically opens one investigation case per account when first flagged. Analysts can mark Open, Investigating, Escalated or Closed and attach a note. The history is persisted. A closed case is not automatically reopened; use the workflow manually. A review is not a confirmation of crime.
7. Model evaluation shows held-out accuracy, balanced accuracy, precision, recall, F1, average precision (PR-AUC), ROC-AUC and confusion matrices.
8. Export buttons download account scores, case metadata or transfers as CSV for Excel or Power BI. The deterministic evidence report downloads as text.

The dashboard refreshes every eight seconds and after simulated transfers. Model scores are recalculated on startup and on new transfers/batches using the last 30 days of records. The age and KYC values are fictional account attributes; no real verification is performed. Seed transfers have the initial account scoring snapshot, not a historical backtest. New transfer snapshots use the account risk after the submitted batch is stored.

## Architecture

```
Browser dashboard (HTML/CSS/JavaScript + Canvas)
             | REST JSON / polling
        FastAPI + Pydantic
             | feature extraction
        SciPy sparse account graph / NumPy
             |
        Random Forest (or optional XGBoost) ──┐
        Trainable two-layer graph CNN ────────┴─ Combined AML risk score
        Isolation Forest ────────────────────── Separate anomaly indicator
             |
        SQLite ledger, scored account records, case history
```

### Models and data

- **Random Forest:** supervised tabular account risk model, class-weighted on synthetic labels.
- **Graph Neural Network (GNN):** real trainable two-layer graph convolutional network with sparse symmetric normalized adjacency, self-loops, ReLU, sigmoid output, Adam and weighted binary cross-entropy. Implemented with NumPy and SciPy, not a graph visualization masquerading as a trained GNN.
- **Isolation Forest:** separate relative anomaly score trained on artificial negative-label accounts.
- **Combined AML risk:** a fixed 65% classifier / 35% GNN blend, selected before holdout evaluation. The scores are uncalibrated illustrative model outputs, not probabilities that crime occurred. The prototype uses a fixed alert policy for simulated investigations; not a regulatory threshold.
- **ML evaluation:** 600 independent training accounts with 4,080 transactions and 250 separate held-out accounts with 1,649 transactions. No shared IDs or edges between the two networks; scaling and weights are fitted on training data only.
- **Feature engineering:** activity aggregates, counterparty and graph measures, and synthetic profile attributes. Labels are never model input features.
- **Explainability:** reference-feature replacement estimates classifier score changes. This is not SHAP and is not a causal explanation.
- **Reporting:** structured deterministic evidence summary from stored and computed values. It is not a generative LLM or agentic AI workflow.
- **Data:** all CSVs are programmatically generated. No real account numbers, personal data, payment credentials, AML reporting or sanctions lists.
- **Limitations:** synthetic label noise means model performance is imperfect. The standard combined model captured 23 out of 55 positive-label test accounts, missing 32. This is a deliberate honest evaluation, not a deployed risk system. Graph similarity and anomaly are not proof of money laundering.

## Optional XGBoost mode

The standard stack works without XGBoost. To try the optional classifier, stop the server (Ctrl+C) and run:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-advanced.txt
$env:AML_ADVANCED="1"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
This replaces the tabular component of the fixed ensemble with XGBoost and still evaluates Random Forest separately. The advanced dependency was not installed in the development environment, so that path was not executed here. To switch back, stop server and run `Remove-Item Env:AML_ADVANCED`, then rerun the start command.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | /api/health | Readiness |
| GET | /api/summary | Overview stats and trends |
| GET | /api/models | Holdout metrics |
| GET | /api/accounts | Filtered/paginated risk register |
| GET | /api/accounts/{account_id} | Risk evidence and recent transfers |
| GET | /api/network?account_id=DEMO-0001 | Counterparty graph |
| GET | /api/transfers | Transaction ledger |
| POST | /api/transfers | Add fictional transfer and rescore |
| POST | /api/simulate | Generate 1–30 fictional transfers |
| GET | /api/cases | Case queue |
| GET | /api/cases/{case_id} | Current case and audit history |
| PATCH | /api/cases/{case_id} | Record review and note |
| GET | /api/report/{account_id} | Deterministic investigation summary |
| GET | /api/export?kind=accounts | Export accounts, cases or transfers |

The complete interactive OpenAPI interface is available locally at /docs.

## Run tests / standalone model evaluation

In a second VS Code terminal:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m backend.train
```
To regenerate the independent training/test CSVs:
```powershell
.\.venv\Scripts\python.exe -m backend.synthetic
```
Tests use temporary databases, never the user's application ledger.

## Local Docker (optional)
With Docker Desktop installed and running: `docker compose up --build`; open http://127.0.0.1:8000. Database changes persist in a Docker named volume. The Docker path was not executed here.

## Troubleshooting

- **ModuleNotFoundError** for uvicorn/fastapi: use the exact virtual environment Python command in setup, not bare pip. Verify imports before starting.
- **Connection refused**: keep the terminal open and wait for successful application startup. Check terminal errors first.
- **Port already in use**: use `--port 8001` in the server command and open http://127.0.0.1:8001.
- **No module named backend**: terminal must be in the AML_Insight root folder, not inside backend or frontend.
- **Reset synthetic ledger**: stop server, make a backup, rename data/aml_insight.db and any matching .db-wal/.db-shm files together. Restart creates a fresh seed database. Review history will not carry over into the new database.
- **Python activation policy**: activation is not needed; direct .venv Python works.

## Security and scope

This is a single-user, localhost-only educational application. No authentication, authorization, encryption at rest, true KYC, live payment network, regulatory reporting, or production compliance controls are included. Do not use real financial or personal information. Do not expose it publicly. The project cannot establish whether money laundering occurred. An actual AML deployment would require human review, validated models, qualified compliance oversight and extensive security controls.

## Project folders

- backend/ — FastAPI application, generator, features, graph neural network, model training
- frontend/ — dashboard HTML, CSS, JavaScript, Canvas graph
- data/ — four synthetic training/test CSV files; local SQLite database created at runtime
- tests/ — eight integration and model/data tests
- .vscode/ — local debugger configuration
- requirements.txt / requirements-advanced.txt — dependency lists
- setup.bat / start.bat — Windows launchers
- Dockerfile / compose.yaml — optional Docker local development
- TEST_REPORT.md — verified test record

## Suggested resume description (after running and understanding this project)

**AI-Powered AML Risk Detection & Network Investigation System — Python, FastAPI, NumPy, SciPy, Scikit-learn, SQLite**
- Implemented a synthetic AML account-risk pipeline combining Random Forest, a custom trainable graph convolutional network and a separate isolation-based anomaly score.
- Developed an investigation dashboard for synthetic payment monitoring, counterparty networks, case review history and exportable evidence reports.
- Evaluated models using separate synthetic training/test graphs, confusion matrices, precision, recall and PR-AUC.

Only claim XGBoost after executing the optional mode; do not claim real banking integrations, production AML accuracy, or agentic/LLM reports.
