"""Deterministic validation for ChargeSift's file-based inputs."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Sequence


COST_CENTRE_FILE = "cost_centers_2025-11-01.csv"
ASSIGNMENT_FILE = "sim_assignments.csv"
INVOICE_COLUMNS = (
    "SIM Card ID (ICCID)",
    "Mobile Number",
    "Package Service ID",
    "Service Description",
    "Quantity",
    "Amount EUR",
)
COST_CENTRE_COLUMNS = ("CC Code", "Description (text)")
ASSIGNMENT_COLUMNS = (
    "msisdn",
    "iccid",
    "employee_id",
    "employee_name",
    "device",
    "cost_center_code",
    "status",
    "effective_from",
    "effective_to",
    "notes",
)
ALLOWED_STATUSES = frozenset({"active", "inactive"})
DECIMAL_PATTERN = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
INVOICE_MONTH_PATTERN = re.compile(r"^invoice_a_(\d{4})-(\d{2})\.csv$")
COST_DATE_PATTERN = re.compile(r"^cost_centers_(\d{4}-\d{2}-\d{2})\.csv$")


@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    message: str
    file: str | None = None
    row: int | None = None


@dataclass
class ValidationResult:
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    @property
    def valid(self) -> bool:
        return not self.errors

    def add(self, severity: str, code: str, message: str, path: Path | None = None, row: int | None = None) -> None:
        self.issues.append(Issue(severity, code, message, path.name if path else None, row))

    def to_dict(self) -> dict[str, object]:
        return {
            "valid": self.valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [asdict(issue) for issue in self.issues],
        }


def _read_csv(path: Path, expected: Sequence[str], result: ValidationResult) -> list[tuple[int, dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != list(expected):
                result.add("error", "invalid_columns", f"Expected columns in exact order: {', '.join(expected)}", path)
                return []
            rows: list[tuple[int, dict[str, str]]] = []
            for row_number, row in enumerate(reader, start=2):
                if None in row:
                    result.add("error", "malformed_row", "Row has more fields than the header", path, row_number)
                    continue
                rows.append((row_number, {key: value or "" for key, value in row.items()}))
            return rows
    except FileNotFoundError:
        result.add("error", "missing_file", "Required file is missing", path)
    except (OSError, UnicodeError, csv.Error) as exc:
        result.add("error", "unreadable_file", f"Could not read CSV: {exc}", path)
    return []


def _is_decimal(value: str) -> bool:
    if not DECIMAL_PATTERN.fullmatch(value):
        return False
    try:
        Decimal(value)
    except InvalidOperation:
        return False
    return True


def _validate_invoice(path: Path, result: ValidationResult) -> None:
    rows = _read_csv(path, INVOICE_COLUMNS, result)
    row_values: list[tuple[str, ...]] = []
    first_row: dict[tuple[str, ...], int] = {}
    for row_number, row in rows:
        values = tuple(row[column] for column in INVOICE_COLUMNS)
        row_values.append(values)
        first_row.setdefault(values, row_number)
        if not row["Mobile Number"].strip():
            result.add("error", "missing_mobile_number", "Mobile Number is required", path, row_number)
        quantity = row["Quantity"]
        if quantity != "-" and not _is_decimal(quantity):
            result.add("error", "invalid_quantity", "Quantity must be a decimal value or '-'", path, row_number)
        if not _is_decimal(row["Amount EUR"]):
            result.add("error", "invalid_amount_eur", "Amount EUR must be a signed decimal without a currency symbol", path, row_number)
    for values, count in Counter(row_values).items():
        if count > 1:
            result.add(
                "warning",
                "duplicate_invoice_row",
                f"Identical invoice row occurs {count} times",
                path,
                first_row[values],
            )


def _month_index(filename: str, result: ValidationResult) -> int | None:
    match = INVOICE_MONTH_PATTERN.fullmatch(filename)
    if not match:
        result.add("error", "invalid_invoice_filename", "Invoice filename must end in YYYY-MM.csv")
        return None
    year, month = map(int, match.groups())
    if month not in range(1, 13):
        result.add("error", "invalid_invoice_filename", f"Invalid invoice month in {filename}")
        return None
    return year * 12 + month - 1


def _validate_consecutive_months(paths: Sequence[Path], result: ValidationResult) -> None:
    months = [_month_index(path.name, result) for path in paths]
    if all(month is not None for month in months) and sorted(months) != list(range(min(months), min(months) + len(months))):
        result.add("error", "non_consecutive_invoice_months", "Invoice files must represent consecutive monthly periods")


def _parse_iso_date(value: str, result: ValidationResult, path: Path, row: int, field_name: str) -> date | None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        result.add("error", "invalid_date", f"{field_name} must use YYYY-MM-DD format", path, row)
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        result.add("error", "invalid_date", f"{field_name} is not a valid date", path, row)
        return None


def _validate_cost_centres(path: Path, result: ValidationResult) -> set[str]:
    match = COST_DATE_PATTERN.fullmatch(path.name)
    if not match:
        result.add("error", "invalid_cost_centre_filename", "Cost-centre filename must contain its YYYY-MM-DD snapshot date", path)
    else:
        _parse_iso_date(match.group(1), result, path, 1, "Snapshot date")
    rows = _read_csv(path, COST_CENTRE_COLUMNS, result)
    codes: set[str] = set()
    for row_number, row in rows:
        code = row["CC Code"].strip()
        if not code:
            result.add("error", "blank_cost_centre_code", "CC Code must not be blank", path, row_number)
        elif code in codes:
            result.add("error", "duplicate_cost_centre_code", f"Duplicate CC Code: {code}", path, row_number)
        else:
            codes.add(code)
    return codes


def _validate_assignments(path: Path, cost_centres: set[str], result: ValidationResult) -> None:
    rows = _read_csv(path, ASSIGNMENT_COLUMNS, result)
    periods: dict[str, list[tuple[date, date | None, int]]] = defaultdict(list)
    open_counts: Counter[str] = Counter()
    for row_number, row in rows:
        mobile = row["msisdn"].strip()
        if not mobile:
            result.add("error", "missing_mobile_number", "msisdn is required", path, row_number)
        if row["status"] not in ALLOWED_STATUSES:
            result.add("error", "invalid_status", f"status must be one of: {', '.join(sorted(ALLOWED_STATUSES))}", path, row_number)
        if row["cost_center_code"].strip() not in cost_centres:
            result.add("error", "missing_cost_centre_reference", f"Unknown Cost Centre Code: {row['cost_center_code']}", path, row_number)
        start = _parse_iso_date(row["effective_from"], result, path, row_number, "effective_from")
        end = None
        if row["effective_to"]:
            end = _parse_iso_date(row["effective_to"], result, path, row_number, "effective_to")
        elif mobile:
            open_counts[mobile] += 1
        if start and end and end < start:
            result.add("error", "invalid_assignment_period", "effective_to is earlier than effective_from", path, row_number)
        if mobile and start and (end is None or end >= start):
            periods[mobile].append((start, end, row_number))
    for mobile, count in open_counts.items():
        if count > 1:
            result.add("error", "multiple_open_assignments", f"Mobile Number {mobile} has {count} open assignments", path)
    for mobile, mobile_periods in periods.items():
        ordered = sorted(mobile_periods)
        for previous, current in zip(ordered, ordered[1:]):
            if previous[1] is None or current[0] <= previous[1]:
                result.add("error", "overlapping_assignments", f"Assignment periods overlap for Mobile Number {mobile}", path, current[2])


def validate_data_dir(data_dir: Path | str) -> ValidationResult:
    data_dir = Path(data_dir)
    result = ValidationResult()
    invoice_paths = sorted(data_dir.glob("invoice_a_*.csv")) if data_dir.is_dir() else []
    if len(invoice_paths) != 2:
        result.add(
            "error",
            "invalid_invoice_file_count",
            f"Expected exactly two invoice_a_YYYY-MM.csv files, found {len(invoice_paths)}",
        )
    for path in invoice_paths:
        _validate_invoice(path, result)
    if invoice_paths:
        _validate_consecutive_months(invoice_paths, result)
    cost_centres = _validate_cost_centres(data_dir / COST_CENTRE_FILE, result)
    _validate_assignments(data_dir / ASSIGNMENT_FILE, cost_centres, result)
    return result


def _print_report(result: ValidationResult) -> None:
    print(f"ChargeSift validation: {'VALID' if result.valid else 'INVALID'}")
    print(f"Errors: {len(result.errors)} | Warnings: {len(result.warnings)}")
    for issue in result.issues:
        location = issue.file or "input set"
        if issue.row is not None:
            location += f":{issue.row}"
        print(f"{issue.severity.upper()}: {location}: {issue.message} [{issue.code}]")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate ChargeSift input CSV files")
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory containing the four input CSV files")
    parser.add_argument("--json-output", type=Path, help="Optional path for a structured JSON report")
    args = parser.parse_args(argv)
    result = validate_data_dir(args.data_dir)
    _print_report(result)
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
    return 0 if result.valid else 1


if __name__ == "__main__":
    sys.exit(main())
