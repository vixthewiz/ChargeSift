# ChargeSift development instructions

- Treat Mobile Number as the primary reconciliation key.
- Treat ICCID as a secondary validation key only.
- Preserve the telecom provider's original invoice column order.
- Perform every monetary calculation in deterministic Python.
- Treat Python output as the sole source of truth for counts, assignments, comparisons, thresholds, anomaly types, and anomaly evidence.
- Limit GPT to narrative explanation, review prioritization, non-destructive manual review suggestions, and executive summaries based on deterministic results.
- Never require a runtime OpenAI API key or make runtime network requests.
- Never commit real company invoices, assignments, or generated private reports.
- Keep the MVP file-based: no database, authentication, Lambda, or runtime OpenAI API.
