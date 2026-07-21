---
name: charge-sift
description: Deterministically validate and reconcile telecom invoice CSV files against effective-dated phone assignments and cost centres, compare the latest two billing periods, explain Python-detected anomalies, and create a Markdown/HTML audit package. Use for requests such as "Reconcile these telecom invoices with ChargeSift", "Run ChargeSift against data/demo", "Compare the latest two invoice periods and create an audit package", or "Explain which telecom charges need manual review".
---

# ChargeSift

Create an auditable telecom reconciliation package without modifying source CSV files.

## Guardrails

- Treat Python output as the sole source of truth for amounts, counts, assignments, allocations, comparisons, thresholds, anomaly types, and evidence.
- Match and track identity exclusively by Mobile Number. Use ICCID only as a secondary check; never treat a SIM replacement as a new phone identity.
- Use GPT only to explain detected anomalies, prioritize review, suggest non-destructive manual checks, and write an executive narrative.
- Never invent anomalies or monetary values, recalculate totals in prose, or alter deterministic results.
- Never recommend deletion, reallocation, or dispute of a charge without human verification.
- Do not use an OpenAI API, API key, database, Lambda, web server, AWS service, or external network request.

## Workflow

1. Locate the requested data directory. Default to `data/demo` only when the user explicitly requests the demo or provides no other directory.
2. State that all source CSV files will remain unchanged. Optionally hash them before and after the workflow when verification is requested.
3. Run `python -m chargesift.validator --data-dir <data-dir>`.
4. Stop when validation reports errors or exits non-zero. Report the errors without running reconciliation.
5. Continue when validation has warnings only and preserve those warnings in the audit trail.
6. Run `python -m chargesift.reconcile --data-dir <data-dir> --output-dir <output-dir>`, adding user-supplied threshold arguments when requested.
7. Read `<output-dir>/reconciliation.json`. Do not infer facts from source CSVs once this artifact exists.
8. Create `<output-dir>/ai_findings.json` with the contract below, using only anomaly evidence in `reconciliation.json`.
9. Validate findings by running the report command. If validation fails, correct only the narrative findings; never edit reconciliation output to make findings pass.
10. Generate reports with `python -m chargesift.report --reconciliation <output-dir>/reconciliation.json --findings <output-dir>/ai_findings.json --output-dir <output-dir>`.
11. Run `python -m pytest -v` and verify source CSVs remain unchanged.
12. Present invoice periods, deterministic totals, validation status, anomaly counts, test status, and clickable output paths concisely.

## AI findings contract

Write exactly these top-level fields:

```json
{
  "executive_summary": "Interpretation without calculated or invented values.",
  "anomaly_explanations": [
    {
      "anomaly_id": "anomaly-0001",
      "explanation": "Explanation citing evidence in that anomaly record.",
      "priority": "high",
      "suggested_action": "A non-destructive manual verification step."
    }
  ],
  "review_order": ["anomaly-0001"]
}
```

- Explain every deterministic anomaly exactly once.
- Use only anomaly IDs already present in `reconciliation.json`.
- Set priority to `high`, `medium`, or `low`.
- Include every anomaly ID exactly once in `review_order`.
- Cite the anomaly's existing period, mobile number, message, amount, source file, or source row as applicable.
- Do not create new totals, differences, anomaly types, severities, or evidence.

## Expected outputs

Preserve reconciliation outputs and add:

- `ai_findings.json`
- `audit-report.md`
- `dashboard.html`

Treat all generated reports as private unless the user explicitly confirms otherwise. Do not commit source invoices or generated private reports.
