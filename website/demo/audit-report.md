# ChargeSift Telecom Audit Report

Compared billing periods: **2026-01** and **2026-02**.

## Deterministic summary

| Billing period | Invoice total | Matched numbers | Unmatched numbers |
|---|---:|---:|---:|
| 2026-01 | EUR 60.58 | 7 | 0 |
| 2026-02 | EUR 112.22 | 6 | 1 |

## Cost-centre summary

| Period | Cost centre | Name | Total |
|---|---|---|---:|
| 2026-01 | BG00000100 | Finance | EUR 23.26 |
| 2026-01 | BG00000200 | Information Technology | EUR 13.81 |
| 2026-01 | BG00000300 | Operations | EUR 10.22 |
| 2026-01 | BG00000400 | Human Resources | EUR 6.13 |
| 2026-01 | BG00000500 | Sales | EUR 7.16 |
| 2026-02 | Unassigned | Unassigned | EUR 10.23 |
| 2026-02 | BG00000100 | Finance | EUR 29.65 |
| 2026-02 | BG00000200 | Information Technology | EUR 15.09 |
| 2026-02 | BG00000300 | Operations | EUR 53.68 |
| 2026-02 | BG00000400 | Human Resources | EUR 3.57 |

## Executive narrative

The refined review queue now focuses on assignment governance, a retained duplicate, threshold-based charge review, one provider refund or correction, and period-to-period number changes. Contractual discount lines remain in the financial totals but no longer require manual anomaly review. The unknown current-period number and missing cost-centre allocation should be resolved first, with all actions subject to human verification.

## Prioritized manual review

### 1. anomaly-0006: UNKNOWN_MSISDN (high)

- Mobile number: 359880000108
- Billing period: 2026-02
- Evidence: No assignment at billing month-end
- Explanation: Mobile Number 359880000108 had no assignment at the February billing month-end reference date.
- Suggested manual action: Ask the telecom and HR asset owners to locate and verify the effective-dated assignment for this number before allocating its charges.

### 2. anomaly-0007: MISSING_COST_CENTER (high)

- Mobile number: 359880000108
- Billing period: 2026-02
- Evidence: No cost centre available without an assignment
- Explanation: Mobile Number 359880000108 has no February cost-centre allocation because no assignment was available at billing month-end.
- Suggested manual action: Confirm the assignment first, then have the responsible finance owner verify the appropriate cost centre without changing the source invoice.

### 3. anomaly-0004: INACTIVE_ASSIGNMENT (high)

- Mobile number: 359880000106
- Billing period: 2026-02
- Evidence: Invoice matched an inactive assignment
- Explanation: The February invoice for Mobile Number 359880000106 matched an assignment recorded as inactive at billing month-end.
- Suggested manual action: Ask the assignment owner to verify whether February charges were expected for this inactive assignment before taking any financial action.

### 4. anomaly-0001: INACTIVE_ASSIGNMENT (high)

- Mobile number: 359880000106
- Billing period: 2026-01
- Evidence: Invoice matched an inactive assignment
- Explanation: The January invoice for Mobile Number 359880000106 matched an assignment recorded as inactive at billing month-end.
- Suggested manual action: Ask the assignment owner to verify whether January charges were expected for this inactive assignment before taking any financial action.

### 5. anomaly-0003: DUPLICATE_INVOICE_ROW (high)

- Mobile number: 359880000105
- Billing period: 2026-02
- Evidence: Identical row occurs 2 times and is retained; Source: invoice_a_2026-02.csv, row 15
- Explanation: The February invoice contains an identical row twice for Mobile Number 359880000105; both occurrences were retained, with evidence beginning at row 15.
- Suggested manual action: Compare the repeated entries with the provider invoice detail and contract records to determine whether both occurrences are supported.

### 6. anomaly-0002: HIGH_VALUE_LINE (high)

- Mobile number: 359880000103
- Billing period: 2026-02
- Evidence: Invoice line meets the high-value threshold; Amount: EUR 43.46; Source: invoice_a_2026-02.csv, row 10
- Explanation: The EUR 43.46 line for Mobile Number 359880000103 at invoice_a_2026-02.csv row 10 met the deterministic high-value-line threshold.
- Suggested manual action: Request supporting usage or roaming detail for row 10 and have the responsible owner verify it before deciding whether follow-up is needed.

### 7. anomaly-0008: SIGNIFICANT_MONTHLY_INCREASE (high)

- Mobile number: 359880000103
- Billing period: 2026-02
- Evidence: Monthly increase meets both thresholds; Amount: EUR 43.46
- Explanation: The February amount for Mobile Number 359880000103 increased by the recorded EUR 43.46 and met both deterministic monthly-increase thresholds.
- Suggested manual action: Review the current-period supporting invoice evidence and obtain business-owner confirmation for the increase before any financial decision.

### 8. anomaly-0010: NEW_NUMBER (high)

- Mobile number: 359880000108
- Billing period: 2026-02
- Evidence: Number is new in the current month
- Explanation: Mobile Number 359880000108 appears as a new number in the February invoice comparison.
- Suggested manual action: Verify the number's onboarding and effective assignment records before accepting its current-period allocation.

### 9. anomaly-0005: NEGATIVE_ADJUSTMENT (medium)

- Mobile number: 359880000106
- Billing period: 2026-02
- Evidence: Negative refund or correction line retained; Amount: EUR -2.56; Source: invoice_a_2026-02.csv, row 19
- Explanation: The February record for Mobile Number 359880000106 contains a retained refund or correction of EUR -2.56 at invoice_a_2026-02.csv row 19.
- Suggested manual action: Verify row 19 against the provider's supporting refund or correction detail before accepting its treatment.

### 10. anomaly-0009: DISAPPEARED_NUMBER (medium)

- Mobile number: 359880000107
- Billing period: 2026-02
- Evidence: Number is absent from the current month
- Explanation: Mobile Number 359880000107 was present in January and is absent from the February invoice period.
- Suggested manual action: Verify with the assignment and telecom owners whether the absence is expected and whether later provider activity needs monitoring.

## Methodology and auditability

ChargeSift validated the source CSV files, matched assignments by Mobile Number at each invoice month-end, and treated ICCID only as a secondary check. Duplicate and negative lines remain in deterministic totals.

Python calculated every monetary value, count, assignment, comparison, threshold result, anomaly, and evidence item. GPT generated only narrative explanations, prioritization, and suggested non-destructive manual review actions.
