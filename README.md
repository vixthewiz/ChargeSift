# ChargeSift

ChargeSift is a repository-scoped Codex skill for deterministic telecom invoice validation, reconciliation, month-over-month comparison, and audit reporting. It matches invoice charges to effective-dated assignments by Mobile Number and uses ICCID only as a secondary check.

## How it works

The workflow has four stages:

1. Validate invoice, cost-centre, and assignment CSV files without modifying them.
2. Reconcile the latest two invoice periods at each calendar month-end.
3. Use Codex to explain and prioritize only the anomalies already detected by Python.
4. Validate those narrative findings and render static Markdown and HTML audit reports.

Python is the source of truth for monetary totals, counts, assignments, cost-centre allocation, comparisons, thresholds, anomaly types, and evidence. Codex/GPT may add interpretation, review priority, non-destructive manual actions, and an executive narrative. It must not invent values or anomalies.

## Skill invocation examples

- “Reconcile these telecom invoices with ChargeSift.”
- “Run ChargeSift against data/demo.”
- “Compare the latest two invoice periods and create an audit package.”
- “Explain which telecom charges need manual review.”

The repository skill is defined in `.agents/skills/charge-sift/SKILL.md`.

## Complete demo command sequence

```powershell
python -m chargesift.validator --data-dir data/demo
python -m chargesift.reconcile --data-dir data/demo --output-dir output/demo
# Codex reads reconciliation.json and creates output/demo/ai_findings.json.
python -m chargesift.report --reconciliation output/demo/reconciliation.json --findings output/demo/ai_findings.json --output-dir output/demo
python -m pytest -v
```

The reconciliation CLI also accepts `--high-value-line`, `--high-value-number-total`, `--increase-absolute`, and `--increase-percent` threshold overrides.

## Generated outputs

- `reconciliation.json`: complete deterministic audit data and anomaly evidence
- `monthly_number_summary.csv`: monthly totals by Mobile Number
- `cost_center_summary.csv`: monthly cost-centre allocation
- `month_over_month.csv`: latest-versus-previous number comparison
- `review_required.csv`: deterministic anomaly queue
- `ai_findings.json`: validated narrative explanations and review order
- `audit-report.md`: human-readable audit report
- `dashboard.html`: self-contained responsive audit dashboard

## Security and privacy

ChargeSift is file-based and local. It requires no runtime API key and makes no OpenAI API or other network calls. It has no database, authentication service, Lambda function, web server, or AWS Secrets Manager dependency. The HTML dashboard has no external CSS or JavaScript dependencies.

Real invoices, assignments, and generated private reports must not be committed. The files in `data/demo` are synthetic.

## Limitations

- Exactly two consecutive `invoice_a_YYYY-MM.csv` files are supported per run.
- Input schemas and assignment status values are fixed to the current supported formats.
- Assignment matching is exclusively by Mobile Number at invoice month-end.
- Findings are explanatory only; financial decisions require human verification.
- ChargeSift does not submit disputes, reallocate charges, modify source CSVs, or connect to provider systems.
