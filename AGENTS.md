# ChargeSift development instructions

- Treat Mobile Number as the primary reconciliation key.
- Treat ICCID as a secondary validation key only.
- Preserve the telecom provider's original invoice column order.
- Perform every monetary calculation in deterministic Python.
- Never commit real company invoices, assignments, or generated private reports.
- Keep the MVP file-based: no database, authentication, Lambda, or runtime OpenAI API.
