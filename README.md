# ChargeSift

**Deterministic telecom invoice reconciliation, guided by Codex.**

ChargeSift is a repository-scoped Codex skill for reconciling monthly telecom invoices against effective-dated phone assignments and cost-centre structures.

It validates raw CSV inputs, matches charges by phone number, compares consecutive billing periods, identifies records requiring manual review, and produces an auditable report package.

[Live demo](https://main.d2xf75gszjlu6h.amplifyapp.com/) · [Interactive dashboard](https://main.d2xf75gszjlu6h.amplifyapp.com/demo/dashboard.html) · [Source repository](https://github.com/vixthewiz/ChargeSift)

> All public demonstration data is synthetic. ChargeSift is not affiliated with any telecom provider.

---

## Why ChargeSift exists

Telecom billing data and allocation data change on different schedules:

- invoice exports arrive every month;
- phone ownership and cost-centre assignments change only when employees move or devices are reassigned;
- cost-centre catalogues are updated irregularly;
- SIM cards can be replaced, damaged, reach end-of-life, or be converted to eSIMs.

For that reason, ChargeSift treats **Mobile Number** as the primary identity and continuity key. **ICCID** is retained only as a secondary validation field.

The goal is not to let an AI model perform accounting. The goal is to combine deterministic financial processing with clear, reviewable explanations.

---

## What it does

ChargeSift:

1. Validates two consecutive telecom invoice files.
2. Validates a dated cost-centre snapshot.
3. Validates an effective-dated phone assignment register.
4. Matches invoice rows to assignments by Mobile Number.
5. Aggregates charges by billing period, number, employee, and cost centre.
6. Compares the latest month with the previous month.
7. Detects deterministic anomalies.
8. Uses GPT-5.6 inside Codex to explain existing findings and prioritize manual review.
9. Generates structured CSV, JSON, Markdown, and HTML outputs.

The public demo uses January and February 2026 invoice periods and EUR amounts.

---

## Trust model

ChargeSift deliberately separates facts from narrative.

### Python is the source of truth

Deterministic Python owns:

- input validation;
- monetary calculations;
- row and phone counts;
- assignment matching;
- cost-centre allocation;
- billing-period comparisons;
- thresholds;
- anomaly types;
- anomaly evidence;
- generated CSV and JSON data.

### Codex and GPT-5.6 provide interpretation

GPT-5.6 inside Codex is limited to:

- explaining anomalies already detected by Python;
- prioritizing the review queue;
- generating an executive summary;
- suggesting non-destructive manual review actions.

GPT-5.6 may not:

- calculate or alter monetary values;
- create new anomalies;
- change deterministic severity or evidence;
- silently delete duplicate charges;
- perform automatic financial actions;
- require a runtime OpenAI API key.

The generated dashboard is static and performs no network requests.

---

## Architecture

```text
Monthly invoice CSVs
        +
Cost-centre snapshot
        +
Effective-dated phone assignments
        │
        ▼
Deterministic input validator
        │
        ▼
Python reconciliation engine
        │
        ├── Monthly number summaries
        ├── Cost-centre summaries
        ├── Month-over-month comparisons
        └── Deterministic anomaly evidence
        │
        ▼
GPT-5.6 inside Codex
        │
        ├── Executive narrative
        ├── Anomaly explanations
        ├── Review prioritization
        └── Suggested manual actions
        │
        ▼
Markdown audit report + static HTML dashboard
```

No database, backend server, authentication system, runtime OpenAI API, or AWS secret is required.

---

## Repository structure

```text
ChargeSift/
├── .agents/
│   └── skills/
│       └── charge-sift/
│           ├── SKILL.md
│           ├── scripts/
│           ├── references/
│           └── assets/
├── data/
│   ├── demo/
│   │   ├── invoice_a_2026-01.csv
│   │   ├── invoice_a_2026-02.csv
│   │   ├── cost_centers_2025-11-01.csv
│   │   └── sim_assignments.csv
│   ├── incoming/
│   └── private/
├── src/
│   └── chargesift/
│       ├── validator.py
│       ├── reconcile.py
│       └── report.py
├── tests/
├── output/
├── website/
│   ├── index.html
│   └── demo/
├── AGENTS.md
├── amplify.yml
├── pyproject.toml
├── requirements.txt
└── README.md
```

Only synthetic files under `data/demo/` are intended for public use.

---

## Requirements

- Python 3.11 or newer
- Git
- A Codex environment capable of reading repository-scoped skills
- Optional: VS Code with the official Codex extension

The deterministic validator, reconciliation engine, tests, and report renderer do not require an OpenAI API key.

---

## Installation

Clone the repository:

```bash
git clone https://github.com/vixthewiz/ChargeSift.git
cd ChargeSift
```

Create a virtual environment.

### Windows PowerShell

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the project and dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install -r requirements.txt
```

Run the test suite:

```bash
python -m pytest -v
```

---

## Quick start

### 1. Validate the demo inputs

```bash
python -m chargesift.validator --data-dir data/demo
```

Expected behavior:

- validation errors stop processing;
- warnings do not block processing;
- duplicate invoice rows are reported as warnings;
- source CSV files are never modified.

Optional JSON output:

```bash
python -m chargesift.validator \
  --data-dir data/demo \
  --json-output output/validation-report.json
```

### 2. Reconcile the two billing periods

```bash
python -m chargesift.reconcile \
  --data-dir data/demo \
  --output-dir output/demo
```

Optional threshold overrides:

```bash
python -m chargesift.reconcile \
  --data-dir data/demo \
  --output-dir output/demo \
  --high-value-line 40 \
  --high-value-number-total 60 \
  --increase-absolute 20 \
  --increase-percent 50
```

### 3. Run the ChargeSift skill in Codex

Open the repository in Codex and ask:

```text
Run ChargeSift against data/demo. Validate the inputs, reconcile the two
billing periods, explain the deterministic anomalies, and generate the full
audit package.
```

The repository-scoped skill is defined in:

```text
.agents/skills/charge-sift/SKILL.md
```

Codex reads `reconciliation.json`, generates explanations only for anomaly IDs already present in the deterministic output, and creates `ai_findings.json`.

### 4. Render the reports manually

```bash
python -m chargesift.report \
  --reconciliation output/demo/reconciliation.json \
  --findings output/demo/ai_findings.json \
  --output-dir output/demo
```

Open the generated dashboard:

### Windows

```powershell
Start-Process output\demo\dashboard.html
```

### macOS

```bash
open output/demo/dashboard.html
```

### Linux

```bash
xdg-open output/demo/dashboard.html
```

---

## Input files

### Invoice files

Naming convention:

```text
invoice_a_YYYY-MM.csv
```

Required column order:

| Position | Column |
|---:|---|
| 1 | `SIM Card ID (ICCID)` |
| 2 | `Mobile Number` |
| 3 | `Package Service ID` |
| 4 | `Service Description` |
| 5 | `Quantity` |
| 6 | `Amount EUR` |

Rules:

- the provider’s established column order is preserved;
- Mobile Number is the primary matching key regardless of its column position;
- ICCID is read as text and used only for secondary validation;
- Package Service ID may be blank;
- Quantity may be a decimal value or `-`;
- Amount EUR accepts positive, zero, and negative decimal values;
- duplicate rows remain in totals and are flagged for review.

### Cost-centre snapshot

Required columns:

```text
CC Code
Description (text)
```

The date in the filename represents the snapshot date:

```text
cost_centers_YYYY-MM-DD.csv
```

A snapshot may remain valid across later billing periods until a replacement structure is received.

### Phone assignment register

Required columns:

```text
Mobile Number
SIM Card ID (ICCID)
Employee ID
Employee Name
Device
Cost Centre Code
Status
Effective From
Effective To
Notes
```

Assignment rules:

- Mobile Number is the continuity key;
- ICCID may change without creating a new phone identity;
- Effective From and Effective To use `YYYY-MM-DD`;
- a blank Effective To means the assignment is current;
- assignment periods for the same number must not overlap;
- each cost-centre code must exist in the applicable snapshot.

---

## Deterministic anomaly types

ChargeSift currently supports:

- `UNKNOWN_MSISDN`
- `MISSING_COST_CENTER`
- `INACTIVE_ASSIGNMENT`
- `ICCID_MISMATCH`
- `DUPLICATE_INVOICE_ROW`
- `HIGH_VALUE_LINE`
- `HIGH_VALUE_NUMBER_TOTAL`
- `NEGATIVE_ADJUSTMENT`
- `NEW_NUMBER`
- `DISAPPEARED_NUMBER`
- `COST_CENTER_CHANGE`
- `ASSIGNMENT_CHANGE`
- `SIGNIFICANT_MONTHLY_INCREASE`

Known contractual discounts remain included in monetary totals but are not treated as negative-adjustment anomalies.

Unrecognized negative lines may still be flagged for human review.

---

## Generated outputs

A normal run creates:

```text
output/demo/
├── validation-report.json
├── reconciliation.json
├── ai_findings.json
├── monthly_number_summary.csv
├── cost_center_summary.csv
├── month_over_month.csv
├── review_required.csv
├── audit-report.md
└── dashboard.html
```

### `reconciliation.json`

Contains the complete deterministic result:

- source files;
- validation summary;
- billing periods;
- monthly totals;
- number-level summaries;
- cost-centre summaries;
- month-over-month comparisons;
- anomaly IDs, types, severity, and evidence;
- thresholds used.

### `ai_findings.json`

Contains GPT-generated narrative only:

- executive summary;
- one explanation per deterministic anomaly;
- manual review priority;
- non-destructive suggested action;
- review order containing every anomaly exactly once.

The report renderer rejects missing, duplicate, or unknown anomaly IDs.

---

## Testing

Run all tests:

```bash
python -m pytest -v
```

The test suite covers:

- valid demo data;
- required invoice column order;
- missing mobile numbers;
- invalid EUR values;
- invalid quantities;
- invalid cost-centre references;
- overlapping assignments;
- multiple current assignments;
- valid ICCID replacement;
- duplicate-row warnings;
- non-consecutive invoice periods;
- deterministic monthly totals;
- effective-dated assignment selection;
- cost-centre changes;
- unknown numbers;
- inactive assignments;
- negative adjustments;
- threshold anomalies;
- report contract validation;
- safe HTML escaping;
- absence of external network dependencies;
- source CSV immutability.

Before committing changes:

```bash
python -m pytest -v
git diff --check
git status --short
```

---

## Public showcase

The static showcase is hosted through AWS Amplify:

- Landing page: <https://main.d2xf75gszjlu6h.amplifyapp.com/>
- Interactive demo: <https://main.d2xf75gszjlu6h.amplifyapp.com/demo/dashboard.html>

Preview the website locally:

```bash
python -m http.server 8000 --directory website
```

Then open:

```text
http://localhost:8000/
```

The public dashboard:

- uses synthetic data;
- contains no local filesystem paths;
- makes no network requests;
- contains no editable controls;
- performs no runtime AI calls;
- requires no API key.

---

## How Codex was used

Codex was used throughout the project to:

- convert business requirements into acceptance criteria;
- implement the deterministic validator;
- implement the reconciliation and comparison engine;
- create and run edge-case tests;
- build the strict AI findings contract;
- generate the Markdown and HTML report renderer;
- package the workflow as a repository-scoped skill;
- create the public static showcase;
- review source-file immutability and repository safety.

Development was iterative. Human review corrected important product behavior, including:

- keeping the provider’s original invoice column order;
- using Mobile Number rather than ICCID as the continuity key;
- preserving duplicate invoice rows in totals;
- separating routine contractual discounts from genuine negative adjustments;
- preventing GPT from creating or modifying financial facts.

---

## How GPT-5.6 was used

GPT-5.6 operates inside Codex after deterministic reconciliation is complete.

It receives existing anomaly records and produces:

- concise explanations grounded in recorded evidence;
- review priorities;
- executive narrative;
- non-destructive suggestions for human follow-up.

It does not perform reconciliation, calculate money, create anomaly types, or make automated financial decisions.

No runtime OpenAI API integration is used.

---

## Key human decisions

The project’s central decisions were made deliberately:

- **Mobile Number is the primary identity key.** SIM cards may be reissued or converted to eSIMs.
- **ICCID is secondary validation evidence.** A changed ICCID does not imply a changed phone identity.
- **Duplicate rows stay in totals.** ChargeSift flags them instead of silently deleting provider data.
- **Assignments are effective-dated.** Historical invoices use the assignment valid at the end of the billing month.
- **Cost-centre files are snapshots.** A snapshot remains applicable until a new structure is supplied.
- **Discounts are not anomalies.** Expected contractual discounts remain in totals without inflating the review queue.
- **AI cannot alter financial facts.** GPT is limited to explanation and prioritization.

---

## Privacy and security

- All repository demonstration data is synthetic.
- Real company files belong only in ignored local folders such as `data/private/`.
- Raw input files are never modified.
- Generated private reports should remain outside the public repository.
- Identifiers are read as text to avoid spreadsheet scientific-notation corruption.
- No runtime API key is required.
- No backend service or database is required.
- The static dashboard makes no network requests.
- ChargeSift never performs automatic reallocations, disputes, deletions, or financial approvals.

---

## Limitations

The current MVP:

- supports the demonstrated invoice schema rather than arbitrary provider formats;
- compares two consecutive billing periods;
- relies on English service descriptions in the public templates;
- uses configurable deterministic rules rather than statistical forecasting;
- expects clean effective-dated assignment data;
- requires human verification before any operational or financial action.

---

## Future work

Potential extensions include:

- configurable mappings for additional telecom providers;
- longer historical trend analysis;
- user-defined anomaly rules;
- controlled export to finance systems;
- multilingual source-description normalization;
- approval workflows with an immutable audit trail;
- optional private deployment for sensitive enterprise data.

Any extension should preserve the same trust model: deterministic facts first, GPT interpretation second.

---

## Project provenance

ChargeSift was created during OpenAI Build Week.

The project draws on prior domain experience with telecom invoice reconciliation, but the submitted skill, input model, validation engine, comparison engine, anomaly logic, report contract, static dashboard, tests, and public demonstration are new work documented through the repository’s dated commit history.

---

## Built with

- Python
- pytest
- Codex
- GPT-5.6
- HTML
- CSS
- JavaScript
- GitHub
- AWS Amplify

---

## License

This project is licensed under the [MIT License](LICENSE).
