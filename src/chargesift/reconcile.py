"""Deterministic invoice reconciliation and month-over-month comparison."""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Iterable, Sequence

from chargesift.validator import (
    ASSIGNMENT_FILE,
    COST_CENTRE_FILE,
    INVOICE_COLUMNS,
    INVOICE_MONTH_PATTERN,
    ValidationResult,
    validate_data_dir,
)


ZERO = Decimal("0")


class ServiceLineType(StrEnum):
    MONTHLY_FEE = "MONTHLY_FEE"
    DISCOUNT = "DISCOUNT"
    USAGE = "USAGE"
    ROAMING = "ROAMING"
    DEVICE_INSTALMENT = "DEVICE_INSTALMENT"
    REFUND_OR_CORRECTION = "REFUND_OR_CORRECTION"
    OTHER = "OTHER"


def classify_service_line(description: str) -> ServiceLineType:
    """Classify a provider service description using deterministic known terms."""
    normalized = " ".join(description.casefold().split())
    if "discount" in normalized:
        return ServiceLineType.DISCOUNT
    if any(term in normalized for term in ("refund", "returned fee", "credit", "correction", "adjustment")):
        return ServiceLineType.REFUND_OR_CORRECTION
    if "device" in normalized and any(term in normalized for term in ("instalment", "installment", "lease")):
        return ServiceLineType.DEVICE_INSTALMENT
    if "roaming" in normalized:
        return ServiceLineType.ROAMING
    if "monthly fee" in normalized:
        return ServiceLineType.MONTHLY_FEE
    if any(term in normalized for term in ("internet", "sms", "minute", "call", "data", "mb", "gb")):
        return ServiceLineType.USAGE
    return ServiceLineType.OTHER


@dataclass(frozen=True)
class Thresholds:
    high_value_line: Decimal = Decimal("40.00")
    high_value_number_total: Decimal = Decimal("60.00")
    increase_absolute: Decimal = Decimal("20.00")
    increase_percent: Decimal = Decimal("50")


@dataclass(frozen=True)
class Anomaly:
    code: str
    billing_period: str
    mobile_number: str
    message: str
    amount: Decimal | None = None
    source_file: str | None = None
    source_row: int | None = None
    anomaly_id: str = ""


@dataclass
class NumberResult:
    billing_period: str
    mobile_number: str
    invoice_iccid_values: list[str]
    employee_id: str = ""
    employee_name: str = ""
    device: str = ""
    cost_centre_code: str = ""
    cost_centre_name: str = ""
    assignment_status: str = ""
    invoice_row_count: int = 0
    monthly_amount_total: Decimal = ZERO
    assigned: bool = False
    anomaly_codes: list[str] = field(default_factory=list)
    service_line_classification_counts: dict[str, int] = field(default_factory=dict)


@dataclass
class CostCentreResult:
    billing_period: str
    cost_centre_code: str
    cost_centre_name: str
    number_count: int
    invoice_row_count: int
    monthly_amount_total: Decimal


@dataclass
class EmployeeResult:
    billing_period: str
    employee_id: str
    employee_name: str
    number_count: int
    invoice_row_count: int
    monthly_amount_total: Decimal


@dataclass
class MonthComparison:
    mobile_number: str
    previous_period: str
    current_period: str
    previous_total: Decimal
    current_total: Decimal
    absolute_difference: Decimal
    percentage_difference: Decimal | None
    new_in_current_month: bool
    absent_from_current_month: bool
    assignment_changed: bool
    cost_centre_changed: bool
    iccid_changed: bool
    anomaly_codes: list[str]


@dataclass
class CostCentreComparison:
    cost_centre_code: str
    cost_centre_name: str
    previous_total: Decimal
    current_total: Decimal
    absolute_difference: Decimal
    percentage_difference: Decimal | None


@dataclass
class ReconciliationResult:
    generated_timestamp: str
    source_files: list[str]
    validation_summary: dict[str, object]
    billing_periods: list[str]
    overall_totals: dict[str, Decimal]
    number_results: list[NumberResult]
    employee_results: list[EmployeeResult]
    cost_centre_results: list[CostCentreResult]
    month_over_month_results: list[MonthComparison]
    cost_centre_comparisons: list[CostCentreComparison]
    anomalies: list[Anomaly]
    thresholds: Thresholds
    output_files: list[Path] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return _json_ready({
            "generated_timestamp": self.generated_timestamp,
            "source_files": self.source_files,
            "validation_summary": self.validation_summary,
            "billing_periods": self.billing_periods,
            "overall_totals": self.overall_totals,
            "number_level_results": [asdict(item) for item in self.number_results],
            "employee_results": [asdict(item) for item in self.employee_results],
            "cost_centre_results": [asdict(item) for item in self.cost_centre_results],
            "month_over_month_results": [asdict(item) for item in self.month_over_month_results],
            "cost_centre_comparisons": [asdict(item) for item in self.cost_centre_comparisons],
            "anomalies": [asdict(item) for item in self.anomalies],
            "thresholds_used": asdict(self.thresholds),
        })


class ReconciliationBlocked(ValueError):
    """Raised when input validation errors prevent reconciliation."""

    def __init__(self, validation: ValidationResult):
        super().__init__(f"Reconciliation blocked by {len(validation.errors)} validation error(s)")
        self.validation = validation


def _json_ready(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


def _read_dicts(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [{key: value or "" for key, value in row.items()} for row in csv.DictReader(handle)]


def _period_and_reference(path: Path) -> tuple[str, date]:
    match = INVOICE_MONTH_PATTERN.fullmatch(path.name)
    if match is None:
        raise ValueError(f"Invalid invoice filename: {path.name}")
    year, month = map(int, match.groups())
    return f"{year:04d}-{month:02d}", date(year, month, calendar.monthrange(year, month)[1])


def _assignment_at(assignments: Iterable[dict[str, str]], mobile: str, reference: date) -> dict[str, str] | None:
    for assignment in assignments:
        if assignment["msisdn"] != mobile:
            continue
        start = date.fromisoformat(assignment["effective_from"])
        end = date.fromisoformat(assignment["effective_to"]) if assignment["effective_to"] else None
        if start <= reference and (end is None or end >= reference):
            return assignment
    return None


def _add_anomaly(anomalies: list[Anomaly], codes: set[str], anomaly: Anomaly) -> None:
    anomalies.append(anomaly)
    codes.add(anomaly.code)


def _reconcile_period(
    invoice_path: Path,
    assignments: list[dict[str, str]],
    cost_centres: dict[str, str],
    thresholds: Thresholds,
) -> tuple[list[NumberResult], list[Anomaly]]:
    period, reference = _period_and_reference(invoice_path)
    rows = _read_dicts(invoice_path)
    grouped: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
    for row_number, row in enumerate(rows, start=2):
        grouped[row["Mobile Number"]].append((row_number, row))
    results: list[NumberResult] = []
    anomalies: list[Anomaly] = []
    for mobile in sorted(grouped):
        mobile_rows = grouped[mobile]
        total = sum((Decimal(row["Amount EUR"]) for _, row in mobile_rows), ZERO)
        iccids = sorted({row["SIM Card ID (ICCID)"] for _, row in mobile_rows if row["SIM Card ID (ICCID)"]})
        assignment = _assignment_at(assignments, mobile, reference)
        codes: set[str] = set()
        item = NumberResult(period, mobile, iccids, invoice_row_count=len(mobile_rows), monthly_amount_total=total)
        item.service_line_classification_counts = dict(sorted(Counter(classify_service_line(row["Service Description"]).value for _, row in mobile_rows).items()))
        if assignment is None:
            _add_anomaly(anomalies, codes, Anomaly("UNKNOWN_MSISDN", period, mobile, "No assignment at billing month-end"))
            _add_anomaly(anomalies, codes, Anomaly("MISSING_COST_CENTER", period, mobile, "No cost centre available without an assignment"))
        else:
            item.assigned = True
            item.employee_id = assignment["employee_id"]
            item.employee_name = assignment["employee_name"]
            item.device = assignment["device"]
            item.cost_centre_code = assignment["cost_center_code"]
            item.cost_centre_name = cost_centres.get(item.cost_centre_code, "")
            item.assignment_status = assignment["status"]
            if not item.cost_centre_code or not item.cost_centre_name:
                _add_anomaly(anomalies, codes, Anomaly("MISSING_COST_CENTER", period, mobile, "Assignment has no valid cost centre"))
            if item.assignment_status == "inactive":
                _add_anomaly(anomalies, codes, Anomaly("INACTIVE_ASSIGNMENT", period, mobile, "Invoice matched an inactive assignment"))
            if assignment["iccid"] and any(iccid != assignment["iccid"] for iccid in iccids):
                _add_anomaly(anomalies, codes, Anomaly("ICCID_MISMATCH", period, mobile, "Invoice ICCID differs from the selected assignment ICCID"))
        duplicate_counts = Counter(tuple(row[column] for column in INVOICE_COLUMNS) for _, row in mobile_rows)
        for values, count in duplicate_counts.items():
            if count > 1:
                first_row = next(number for number, row in mobile_rows if tuple(row[column] for column in INVOICE_COLUMNS) == values)
                _add_anomaly(anomalies, codes, Anomaly("DUPLICATE_INVOICE_ROW", period, mobile, f"Identical row occurs {count} times and is retained", source_file=invoice_path.name, source_row=first_row))
        for row_number, row in mobile_rows:
            amount = Decimal(row["Amount EUR"])
            line_type = classify_service_line(row["Service Description"])
            if amount >= thresholds.high_value_line:
                _add_anomaly(anomalies, codes, Anomaly("HIGH_VALUE_LINE", period, mobile, "Invoice line meets the high-value threshold", amount, invoice_path.name, row_number))
            if amount < ZERO and line_type in {ServiceLineType.REFUND_OR_CORRECTION, ServiceLineType.OTHER}:
                label = "refund or correction" if line_type is ServiceLineType.REFUND_OR_CORRECTION else "unrecognized"
                _add_anomaly(anomalies, codes, Anomaly("NEGATIVE_ADJUSTMENT", period, mobile, f"Negative {label} line retained", amount, invoice_path.name, row_number))
        if total >= thresholds.high_value_number_total:
            _add_anomaly(anomalies, codes, Anomaly("HIGH_VALUE_NUMBER_TOTAL", period, mobile, "Monthly number total meets the high-value threshold", total))
        item.anomaly_codes = sorted(codes)
        results.append(item)
    return results, anomalies


def _cost_centre_results(numbers: list[NumberResult], cost_centres: dict[str, str]) -> list[CostCentreResult]:
    grouped: dict[tuple[str, str], list[NumberResult]] = defaultdict(list)
    for item in numbers:
        grouped[(item.billing_period, item.cost_centre_code)].append(item)
    return [
        CostCentreResult(
            period,
            code,
            cost_centres.get(code, "Unassigned" if not code else ""),
            len(items),
            sum(item.invoice_row_count for item in items),
            sum((item.monthly_amount_total for item in items), ZERO),
        )
        for (period, code), items in sorted(grouped.items())
    ]


def _employee_results(numbers: list[NumberResult]) -> list[EmployeeResult]:
    grouped: dict[tuple[str, str, str], list[NumberResult]] = defaultdict(list)
    for item in numbers:
        grouped[(item.billing_period, item.employee_id, item.employee_name)].append(item)
    return [
        EmployeeResult(
            period,
            employee_id,
            employee_name or ("Unassigned" if not employee_id else ""),
            len(items),
            sum(item.invoice_row_count for item in items),
            sum((item.monthly_amount_total for item in items), ZERO),
        )
        for (period, employee_id, employee_name), items in sorted(grouped.items())
    ]


def _percentage(previous: Decimal, difference: Decimal) -> Decimal | None:
    return None if previous == ZERO else difference / abs(previous) * Decimal("100")


def _compare_months(
    numbers: list[NumberResult],
    periods: list[str],
    anomalies: list[Anomaly],
    thresholds: Thresholds,
) -> list[MonthComparison]:
    previous_period, current_period = periods[-2:]
    previous = {item.mobile_number: item for item in numbers if item.billing_period == previous_period}
    current = {item.mobile_number: item for item in numbers if item.billing_period == current_period}
    comparisons: list[MonthComparison] = []
    for mobile in sorted(previous.keys() | current.keys()):
        old, new = previous.get(mobile), current.get(mobile)
        old_total = old.monthly_amount_total if old else ZERO
        new_total = new.monthly_amount_total if new else ZERO
        difference = new_total - old_total
        new_number = old is None
        disappeared = new is None
        assignment_changed = bool(old and new and (old.employee_id, old.employee_name, old.device) != (new.employee_id, new.employee_name, new.device))
        cost_centre_changed = bool(old and new and old.cost_centre_code != new.cost_centre_code)
        iccid_changed = bool(old and new and old.invoice_iccid_values != new.invoice_iccid_values)
        codes: set[str] = set()
        if new_number:
            _add_anomaly(anomalies, codes, Anomaly("NEW_NUMBER", current_period, mobile, "Number is new in the current month"))
        if disappeared:
            _add_anomaly(anomalies, codes, Anomaly("DISAPPEARED_NUMBER", current_period, mobile, "Number is absent from the current month"))
        if cost_centre_changed:
            _add_anomaly(anomalies, codes, Anomaly("COST_CENTER_CHANGE", current_period, mobile, "Assigned cost centre changed"))
        if assignment_changed:
            _add_anomaly(anomalies, codes, Anomaly("ASSIGNMENT_CHANGE", current_period, mobile, "Employee or device assignment changed"))
        percentage = _percentage(old_total, difference)
        if difference >= thresholds.increase_absolute and percentage is not None and percentage >= thresholds.increase_percent:
            _add_anomaly(anomalies, codes, Anomaly("SIGNIFICANT_MONTHLY_INCREASE", current_period, mobile, "Monthly increase meets both thresholds", difference))
        comparisons.append(MonthComparison(mobile, previous_period, current_period, old_total, new_total, difference, percentage, new_number, disappeared, assignment_changed, cost_centre_changed, iccid_changed, sorted(codes)))
    return comparisons


def _compare_cost_centres(results: list[CostCentreResult], periods: list[str]) -> list[CostCentreComparison]:
    previous_period, current_period = periods[-2:]
    old = {item.cost_centre_code: item for item in results if item.billing_period == previous_period}
    new = {item.cost_centre_code: item for item in results if item.billing_period == current_period}
    comparisons = []
    for code in sorted(old.keys() | new.keys()):
        previous_total = old[code].monthly_amount_total if code in old else ZERO
        current_total = new[code].monthly_amount_total if code in new else ZERO
        difference = current_total - previous_total
        name = (new.get(code) or old[code]).cost_centre_name
        comparisons.append(CostCentreComparison(code, name, previous_total, current_total, difference, _percentage(previous_total, difference)))
    return comparisons


def _write_csv(path: Path, headers: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(rows)


def _write_outputs(result: ReconciliationResult, output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "reconciliation.json"
    json_path.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
    number_path = output_dir / "monthly_number_summary.csv"
    _write_csv(number_path, ("Billing Period", "Mobile Number", "Invoice ICCID Values", "Employee ID", "Employee Name", "Device", "Cost Centre Code", "Cost Centre Name", "Assignment Status", "Invoice Row Count", "Monthly Amount Total EUR", "Assigned", "Service Line Classifications", "Anomaly Codes"), ((x.billing_period, x.mobile_number, ";".join(x.invoice_iccid_values), x.employee_id, x.employee_name, x.device, x.cost_centre_code, x.cost_centre_name, x.assignment_status, x.invoice_row_count, str(x.monthly_amount_total), x.assigned, ";".join(f"{key}={value}" for key, value in x.service_line_classification_counts.items()), ";".join(x.anomaly_codes)) for x in result.number_results))
    cost_path = output_dir / "cost_center_summary.csv"
    _write_csv(cost_path, ("Billing Period", "Cost Centre Code", "Cost Centre Name", "Number Count", "Invoice Row Count", "Monthly Amount Total EUR"), ((x.billing_period, x.cost_centre_code, x.cost_centre_name, x.number_count, x.invoice_row_count, str(x.monthly_amount_total)) for x in result.cost_centre_results))
    comparison_path = output_dir / "month_over_month.csv"
    _write_csv(comparison_path, ("Mobile Number", "Previous Period", "Current Period", "Previous Total EUR", "Current Total EUR", "Absolute Difference EUR", "Percentage Difference", "New In Current Month", "Absent From Current Month", "Assignment Changed", "Cost Centre Changed", "ICCID Changed", "Anomaly Codes"), ((x.mobile_number, x.previous_period, x.current_period, str(x.previous_total), str(x.current_total), str(x.absolute_difference), "" if x.percentage_difference is None else str(x.percentage_difference), x.new_in_current_month, x.absent_from_current_month, x.assignment_changed, x.cost_centre_changed, x.iccid_changed, ";".join(x.anomaly_codes)) for x in result.month_over_month_results))
    review_path = output_dir / "review_required.csv"
    _write_csv(review_path, ("Anomaly Code", "Billing Period", "Mobile Number", "Message", "Amount EUR", "Source File", "Source Row"), ((x.code, x.billing_period, x.mobile_number, x.message, "" if x.amount is None else str(x.amount), x.source_file or "", x.source_row or "") for x in result.anomalies))
    return [json_path, number_path, cost_path, comparison_path, review_path]


def reconcile_data_dir(data_dir: Path | str, output_dir: Path | str | None = None, thresholds: Thresholds | None = None) -> ReconciliationResult:
    data_dir = Path(data_dir)
    thresholds = thresholds or Thresholds()
    validation = validate_data_dir(data_dir)
    if not validation.valid:
        raise ReconciliationBlocked(validation)
    invoice_paths = sorted(data_dir.glob("invoice_a_*.csv"))
    assignments = _read_dicts(data_dir / ASSIGNMENT_FILE)
    cost_centres = {row["CC Code"]: row["Description (text)"] for row in _read_dicts(data_dir / COST_CENTRE_FILE)}
    numbers: list[NumberResult] = []
    anomalies: list[Anomaly] = []
    for invoice_path in invoice_paths:
        period_numbers, period_anomalies = _reconcile_period(invoice_path, assignments, cost_centres, thresholds)
        numbers.extend(period_numbers)
        anomalies.extend(period_anomalies)
    periods = [_period_and_reference(path)[0] for path in invoice_paths]
    employee_results = _employee_results(numbers)
    cost_results = _cost_centre_results(numbers, cost_centres)
    comparisons = _compare_months(numbers, periods, anomalies, thresholds)
    cost_comparisons = _compare_cost_centres(cost_results, periods)
    anomalies = [replace(anomaly, anomaly_id=f"anomaly-{index:04d}") for index, anomaly in enumerate(anomalies, start=1)]
    result = ReconciliationResult(
        datetime.now(timezone.utc).isoformat(),
        [path.name for path in invoice_paths] + [COST_CENTRE_FILE, ASSIGNMENT_FILE],
        validation.to_dict(),
        periods,
        {period: sum((x.monthly_amount_total for x in numbers if x.billing_period == period), ZERO) for period in periods},
        numbers,
        employee_results,
        cost_results,
        comparisons,
        cost_comparisons,
        anomalies,
        thresholds,
    )
    if output_dir is not None:
        result.output_files = _write_outputs(result, Path(output_dir))
    return result


def _decimal_argument(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except Exception as exc:
        raise argparse.ArgumentTypeError("must be a decimal value") from exc
    if parsed < ZERO:
        raise argparse.ArgumentTypeError("must not be negative")
    return parsed


def _print_summary(result: ReconciliationResult) -> None:
    print(f"Invoice periods: {', '.join(result.billing_periods)}")
    for period in result.billing_periods:
        period_numbers = [item for item in result.number_results if item.billing_period == period]
        print(f"{period}: EUR {result.overall_totals[period]} | matched {sum(x.assigned for x in period_numbers)} | unmatched {sum(not x.assigned for x in period_numbers)}")
    counts = Counter(item.code for item in result.anomalies)
    print("Anomalies: " + (", ".join(f"{code}={count}" for code, count in sorted(counts.items())) or "none"))
    for path in result.output_files:
        print(f"Output: {path}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reconcile ChargeSift invoice data")
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--high-value-line", type=_decimal_argument, default=Thresholds.high_value_line)
    parser.add_argument("--high-value-number-total", type=_decimal_argument, default=Thresholds.high_value_number_total)
    parser.add_argument("--increase-absolute", type=_decimal_argument, default=Thresholds.increase_absolute)
    parser.add_argument("--increase-percent", type=_decimal_argument, default=Thresholds.increase_percent)
    args = parser.parse_args(argv)
    thresholds = Thresholds(args.high_value_line, args.high_value_number_total, args.increase_absolute, args.increase_percent)
    try:
        result = reconcile_data_dir(args.data_dir, args.output_dir, thresholds)
    except ReconciliationBlocked as exc:
        print(str(exc), file=sys.stderr)
        for issue in exc.validation.errors:
            print(f"ERROR: {issue.file or 'input set'}: {issue.message} [{issue.code}]", file=sys.stderr)
        return 1
    _print_summary(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
