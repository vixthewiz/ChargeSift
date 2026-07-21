"""Validate narrative findings and render deterministic ChargeSift reports."""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Sequence


TOP_LEVEL_FIELDS = {"executive_summary", "anomaly_explanations", "review_order"}
EXPLANATION_FIELDS = {"anomaly_id", "explanation", "priority", "suggested_action"}
PRIORITIES = {"high", "medium", "low"}


class FindingsValidationError(ValueError):
    """Raised when AI findings do not exactly cover deterministic anomalies."""


def _load_json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FindingsValidationError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FindingsValidationError(f"{path} must contain a JSON object")
    return value


def validate_findings(reconciliation: dict[str, object], findings: dict[str, object]) -> None:
    if set(findings) != TOP_LEVEL_FIELDS:
        missing = TOP_LEVEL_FIELDS - set(findings)
        extra = set(findings) - TOP_LEVEL_FIELDS
        details = []
        if missing:
            details.append(f"missing fields: {', '.join(sorted(missing))}")
        if extra:
            details.append(f"unsupported fields: {', '.join(sorted(extra))}")
        raise FindingsValidationError("Invalid findings object (" + "; ".join(details) + ")")
    if not isinstance(findings["executive_summary"], str) or not findings["executive_summary"].strip():
        raise FindingsValidationError("executive_summary must be a non-blank string")
    anomalies = reconciliation.get("anomalies")
    if not isinstance(anomalies, list):
        raise FindingsValidationError("reconciliation anomalies must be a list")
    anomaly_ids = []
    for anomaly in anomalies:
        if not isinstance(anomaly, dict) or not isinstance(anomaly.get("anomaly_id"), str) or not anomaly["anomaly_id"]:
            raise FindingsValidationError("Every reconciliation anomaly must have an anomaly_id")
        anomaly_ids.append(anomaly["anomaly_id"])
    if len(anomaly_ids) != len(set(anomaly_ids)):
        raise FindingsValidationError("Reconciliation anomaly IDs must be unique")
    explanations = findings["anomaly_explanations"]
    if not isinstance(explanations, list):
        raise FindingsValidationError("anomaly_explanations must be a list")
    explained_ids = []
    for explanation in explanations:
        if not isinstance(explanation, dict) or set(explanation) != EXPLANATION_FIELDS:
            raise FindingsValidationError("Each anomaly explanation must contain exactly the supported fields")
        for field in EXPLANATION_FIELDS:
            if not isinstance(explanation[field], str) or not explanation[field].strip():
                raise FindingsValidationError(f"Explanation field {field} must be a non-blank string")
        if explanation["priority"] not in PRIORITIES:
            raise FindingsValidationError(f"Invalid priority: {explanation['priority']}")
        explained_ids.append(explanation["anomaly_id"])
    duplicates = [item for item, count in Counter(explained_ids).items() if count > 1]
    if duplicates:
        raise FindingsValidationError(f"Duplicate anomaly explanation: {', '.join(sorted(duplicates))}")
    unknown = set(explained_ids) - set(anomaly_ids)
    if unknown:
        raise FindingsValidationError(f"Unknown anomaly ID: {', '.join(sorted(unknown))}")
    missing = set(anomaly_ids) - set(explained_ids)
    if missing:
        raise FindingsValidationError(f"Missing anomaly explanation: {', '.join(sorted(missing))}")
    review_order = findings["review_order"]
    if not isinstance(review_order, list) or any(not isinstance(item, str) for item in review_order):
        raise FindingsValidationError("review_order must be a list of anomaly IDs")
    if len(review_order) != len(set(review_order)):
        raise FindingsValidationError("review_order contains duplicate anomaly IDs")
    if set(review_order) != set(anomaly_ids) or len(review_order) != len(anomaly_ids):
        raise FindingsValidationError("review_order must contain every anomaly ID exactly once")


def _money(value: object) -> str:
    try:
        return f"EUR {Decimal(str(value)):,.2f}"
    except (InvalidOperation, ValueError):
        raise FindingsValidationError(f"Invalid deterministic monetary value: {value}") from None


def _percentage(value: object) -> str:
    if value is None or value == "":
        return "N/A"
    return f"{Decimal(str(value)):.1f}%"


def _matched_counts(reconciliation: dict[str, object], period: str) -> tuple[int, int]:
    rows = [row for row in reconciliation["number_level_results"] if row["billing_period"] == period]
    matched = sum(bool(row["assigned"]) for row in rows)
    return matched, len(rows) - matched


def _evidence(anomaly: dict[str, object]) -> str:
    parts = [str(anomaly.get("message", ""))]
    if anomaly.get("amount") is not None:
        parts.append(f"Amount: {_money(anomaly['amount'])}")
    if anomaly.get("source_file"):
        source = str(anomaly["source_file"])
        if anomaly.get("source_row"):
            source += f", row {anomaly['source_row']}"
        parts.append(f"Source: {source}")
    return "; ".join(parts)


def _markdown(reconciliation: dict[str, object], findings: dict[str, object]) -> str:
    periods = reconciliation["billing_periods"]
    totals = reconciliation["overall_totals"]
    explanation_by_id = {item["anomaly_id"]: item for item in findings["anomaly_explanations"]}
    anomaly_by_id = {item["anomaly_id"]: item for item in reconciliation["anomalies"]}
    lines = [
        "# ChargeSift Telecom Audit Report",
        "",
        f"Compared billing periods: **{periods[-2]}** and **{periods[-1]}**.",
        "",
        "## Deterministic summary",
        "",
        "| Billing period | Invoice total | Matched numbers | Unmatched numbers |",
        "|---|---:|---:|---:|",
    ]
    for period in periods:
        matched, unmatched = _matched_counts(reconciliation, period)
        lines.append(f"| {period} | {_money(totals[period])} | {matched} | {unmatched} |")
    lines.extend(["", "## Cost-centre summary", "", "| Period | Cost centre | Name | Total |", "|---|---|---|---:|"])
    for row in reconciliation["cost_centre_results"]:
        lines.append(f"| {row['billing_period']} | {row['cost_centre_code'] or 'Unassigned'} | {row['cost_centre_name']} | {_money(row['monthly_amount_total'])} |")
    lines.extend(["", "## Executive narrative", "", findings["executive_summary"].strip(), "", "## Prioritized manual review", ""])
    for index, anomaly_id in enumerate(findings["review_order"], start=1):
        anomaly = anomaly_by_id[anomaly_id]
        explanation = explanation_by_id[anomaly_id]
        lines.extend([
            f"### {index}. {anomaly_id}: {anomaly['code']} ({explanation['priority']})",
            "",
            f"- Mobile number: {anomaly['mobile_number'] or 'N/A'}",
            f"- Billing period: {anomaly['billing_period']}",
            f"- Evidence: {_evidence(anomaly)}",
            f"- Explanation: {explanation['explanation']}",
            f"- Suggested manual action: {explanation['suggested_action']}",
            "",
        ])
    lines.extend([
        "## Methodology and auditability",
        "",
        "ChargeSift validated the source CSV files, matched assignments by Mobile Number at each invoice month-end, and treated ICCID only as a secondary check. Duplicate and negative lines remain in deterministic totals.",
        "",
        "Python calculated every monetary value, count, assignment, comparison, threshold result, anomaly, and evidence item. GPT generated only narrative explanations, prioritization, and suggested non-destructive manual review actions.",
        "",
    ])
    return "\n".join(lines)


def _html(reconciliation: dict[str, object], findings: dict[str, object]) -> str:
    esc = lambda value: html.escape(str(value), quote=True)
    periods = reconciliation["billing_periods"]
    latest = periods[-1]
    totals = reconciliation["overall_totals"]
    matched, unmatched = _matched_counts(reconciliation, latest)
    explanation_by_id = {item["anomaly_id"]: item for item in findings["anomaly_explanations"]}
    anomaly_by_id = {item["anomaly_id"]: item for item in reconciliation["anomalies"]}
    monthly_rows = "".join(f"<tr><th scope='row'>{esc(period)}</th><td>{esc(_money(totals[period]))}</td><td>{_matched_counts(reconciliation, period)[0]}</td><td>{_matched_counts(reconciliation, period)[1]}</td></tr>" for period in periods)
    cost_rows = "".join(f"<tr><td>{esc(row['billing_period'])}</td><td>{esc(row['cost_centre_code'] or 'Unassigned')}</td><td>{esc(row['cost_centre_name'])}</td><td>{esc(_money(row['monthly_amount_total']))}</td></tr>" for row in reconciliation["cost_centre_results"])
    cost_change_rows = "".join(f"<tr><th scope='row'>{esc(row['cost_centre_code'] or 'Unassigned')} — {esc(row['cost_centre_name'])}</th><td>{esc(_money(row['previous_total']))}</td><td>{esc(_money(row['current_total']))}</td><td>{esc(_money(row['absolute_difference']))}</td><td>{esc(_percentage(row['percentage_difference']))}</td></tr>" for row in reconciliation["cost_centre_comparisons"])
    number_rows = "".join(f"<tr><th scope='row'>{esc(row['mobile_number'])}</th><td>{esc(_money(row['previous_total']))}</td><td>{esc(_money(row['current_total']))}</td><td>{esc(_money(row['absolute_difference']))}</td><td>{esc(_percentage(row['percentage_difference']))}</td><td>{esc(', '.join(row['anomaly_codes']) or 'None')}</td></tr>" for row in reconciliation["month_over_month_results"])
    review_cards = []
    anomaly_rows = []
    for anomaly_id in findings["review_order"]:
        anomaly = anomaly_by_id[anomaly_id]
        explanation = explanation_by_id[anomaly_id]
        evidence = _evidence(anomaly)
        review_cards.append(f"<details class='review {esc(explanation['priority'])}'><summary><span class='badge'>{esc(explanation['priority'].upper())}</span> {esc(anomaly_id)} · {esc(anomaly['code'])} · {esc(anomaly['mobile_number'] or 'N/A')}</summary><div class='detail'><p><strong>Evidence:</strong> {esc(evidence)}</p><p><strong>Explanation:</strong> {esc(explanation['explanation'])}</p><p><strong>Manual action:</strong> {esc(explanation['suggested_action'])}</p></div></details>")
        anomaly_rows.append(f"<tr><th scope='row'>{esc(anomaly_id)}</th><td>{esc(anomaly['code'])}</td><td>{esc(anomaly['billing_period'])}</td><td>{esc(anomaly['mobile_number'] or 'N/A')}</td><td>{esc(evidence)}</td></tr>")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ChargeSift Telecom Audit Report</title>
<style>
:root{{--ink:#17212b;--muted:#5c6975;--line:#d9e0e6;--paper:#fff;--wash:#f4f7f9;--navy:#173b57;--teal:#167a78;--high:#a83b36;--medium:#9a6415;--low:#42705a}}*{{box-sizing:border-box}}body{{margin:0;background:var(--wash);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}header{{background:linear-gradient(120deg,var(--navy),#245b74);color:white;padding:3rem max(5vw,1rem)}}header p{{max-width:760px;color:#dce9ef}}main{{max-width:1200px;margin:auto;padding:2rem max(3vw,1rem)}}h1,h2{{letter-spacing:-.02em}}h2{{margin-top:2.4rem}}.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem}}.card,.panel,details{{background:var(--paper);border:1px solid var(--line);border-radius:10px;box-shadow:0 2px 8px #17212b0a}}.card{{padding:1.15rem}}.card span{{display:block;color:var(--muted);font-size:.82rem;text-transform:uppercase;letter-spacing:.06em}}.card strong{{font-size:1.55rem}}.panel{{padding:1rem;overflow:auto;margin:1rem 0}}table{{border-collapse:collapse;width:100%}}th,td{{padding:.7rem;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}}thead th{{color:var(--muted);font-size:.8rem;text-transform:uppercase}}td:nth-last-child(-n+3){{font-variant-numeric:tabular-nums}}.narrative{{border-left:4px solid var(--teal);padding:1rem 1.2rem;background:#eef8f7}}details{{margin:.7rem 0}}summary{{cursor:pointer;padding:1rem;font-weight:650}}.detail{{padding:0 1rem 1rem}}.badge{{display:inline-block;padding:.15rem .45rem;border-radius:4px;color:white;font-size:.72rem}}.high .badge{{background:var(--high)}}.medium .badge{{background:var(--medium)}}.low .badge{{background:var(--low)}}footer{{color:var(--muted);padding:2rem 0}}@media(max-width:760px){{.cards{{grid-template-columns:1fr 1fr}}header{{padding-top:2rem}}}}@media(max-width:440px){{.cards{{grid-template-columns:1fr}}th,td{{padding:.55rem}}}}
</style></head><body>
<header><h1>ChargeSift</h1><p>Deterministic telecom invoice reconciliation and audit review for finance and IT teams.</p><p>Compared {esc(periods[-2])} with {esc(periods[-1])}</p></header><main>
<section aria-labelledby="summary"><h2 id="summary">Billing-period comparison</h2><div class="cards"><div class="card"><span>Latest total</span><strong>{esc(_money(totals[latest]))}</strong></div><div class="card"><span>Matched numbers</span><strong>{matched}</strong></div><div class="card"><span>Unmatched numbers</span><strong>{unmatched}</strong></div><div class="card"><span>Review items</span><strong>{len(reconciliation['anomalies'])}</strong></div></div><div class="panel"><table><caption>Monthly totals and assignment coverage</caption><thead><tr><th scope="col">Period</th><th scope="col">Total</th><th scope="col">Matched</th><th scope="col">Unmatched</th></tr></thead><tbody>{monthly_rows}</tbody></table></div></section>
<section aria-labelledby="narrative"><h2 id="narrative">Executive narrative</h2><p class="narrative">{esc(findings['executive_summary'])}</p></section>
<section aria-labelledby="costs"><h2 id="costs">Cost-centre totals</h2><div class="panel"><table><thead><tr><th scope="col">Period</th><th scope="col">Code</th><th scope="col">Name</th><th scope="col">Total</th></tr></thead><tbody>{cost_rows}</tbody></table></div><h3>Cost-centre changes</h3><div class="panel"><table><thead><tr><th scope="col">Cost centre</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Difference</th><th scope="col">Change</th></tr></thead><tbody>{cost_change_rows}</tbody></table></div></section>
<section aria-labelledby="numbers"><h2 id="numbers">Number-level changes</h2><div class="panel"><table><thead><tr><th scope="col">Mobile number</th><th scope="col">Previous</th><th scope="col">Current</th><th scope="col">Difference</th><th scope="col">Change</th><th scope="col">Anomalies</th></tr></thead><tbody>{number_rows}</tbody></table></div></section>
<section aria-labelledby="review"><h2 id="review">Prioritized manual review</h2>{''.join(review_cards)}</section>
<section aria-labelledby="anomalies"><h2 id="anomalies">Anomaly evidence</h2><div class="panel"><table><thead><tr><th scope="col">ID</th><th scope="col">Type</th><th scope="col">Period</th><th scope="col">Mobile number</th><th scope="col">Evidence</th></tr></thead><tbody>{''.join(anomaly_rows)}</tbody></table></div></section>
<section aria-labelledby="method"><h2 id="method">Methodology and auditability</h2><p>ChargeSift validates source CSV files, matches assignments exclusively by Mobile Number at invoice month-end, and uses ICCID only as a secondary check. Duplicate and negative lines remain in the calculated totals.</p><p><strong>Python calculated all monetary values, counts, assignments, comparisons, thresholds, anomalies, and evidence. GPT generated only narrative explanations, prioritization, and non-destructive manual review suggestions.</strong></p></section>
<footer>Static audit artifact. No network requests, runtime API, or editable controls.</footer></main></body></html>"""


def render_reports(reconciliation_path: Path | str, findings_path: Path | str, output_dir: Path | str) -> tuple[Path, Path]:
    reconciliation = _load_json(Path(reconciliation_path))
    findings = _load_json(Path(findings_path))
    validate_findings(reconciliation, findings)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = output_dir / "audit-report.md"
    html_path = output_dir / "dashboard.html"
    markdown_path.write_text(_markdown(reconciliation, findings), encoding="utf-8")
    html_path.write_text(_html(reconciliation, findings), encoding="utf-8")
    return markdown_path, html_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render ChargeSift Markdown and HTML audit reports")
    parser.add_argument("--reconciliation", required=True, type=Path)
    parser.add_argument("--findings", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        outputs = render_reports(args.reconciliation, args.findings, args.output_dir)
    except FindingsValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for path in outputs:
        print(f"Output: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
