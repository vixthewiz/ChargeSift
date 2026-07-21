import csv
import hashlib
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from chargesift.reconcile import ReconciliationBlocked, ServiceLineType, Thresholds, classify_service_line, reconcile_data_dir


DEMO = Path(__file__).parents[1] / "data" / "demo"
EXPECTED_OUTPUTS = {
    "reconciliation.json",
    "monthly_number_summary.csv",
    "cost_center_summary.csv",
    "month_over_month.csv",
    "review_required.csv",
}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    target = tmp_path / "demo"
    shutil.copytree(DEMO, target)
    return target


def read_rows(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def write_rows(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, lineterminator="\n").writerows(rows)


def number(result, period: str, mobile: str):
    return next(item for item in result.number_results if item.billing_period == period and item.mobile_number == mobile)


def comparison(result, mobile: str):
    return next(item for item in result.month_over_month_results if item.mobile_number == mobile)


def anomaly_codes(result, mobile: str | None = None) -> set[str]:
    return {item.code for item in result.anomalies if mobile is None or item.mobile_number == mobile}


def test_successful_demo_reconciliation_and_totals() -> None:
    result = reconcile_data_dir(DEMO)
    assert result.billing_periods == ["2026-01", "2026-02"]
    assert result.overall_totals == {"2026-01": Decimal("60.58"), "2026-02": Decimal("112.22")}
    assert number(result, "2026-02", "359880000108").assigned is False


def test_correct_cost_centre_totals() -> None:
    result = reconcile_data_dir(DEMO)
    totals = {(item.billing_period, item.cost_centre_code): item.monthly_amount_total for item in result.cost_centre_results}
    assert totals[("2026-01", "BG00000100")] == Decimal("23.26")
    assert totals[("2026-02", "BG00000300")] == Decimal("53.68")
    assert totals[("2026-02", "")] == Decimal("10.23")


def test_employee_totals_are_aggregated() -> None:
    result = reconcile_data_dir(DEMO)
    finance_employee = next(item for item in result.employee_results if item.billing_period == "2026-02" and item.employee_id == "E005")
    assert finance_employee.monthly_amount_total == Decimal("20.45")
    assert finance_employee.invoice_row_count == 4


def test_month_end_assignment_and_cost_centre_transfer(data_dir: Path) -> None:
    path = data_dir / "sim_assignments.csv"
    rows = read_rows(path)
    rows[4][8] = "2026-01-31"
    rows[5][7] = "2026-02-01"
    write_rows(path, rows)
    result = reconcile_data_dir(data_dir)
    assert number(result, "2026-01", "359880000104").cost_centre_code == "BG00000300"
    assert number(result, "2026-02", "359880000104").cost_centre_code == "BG00000200"
    assert comparison(result, "359880000104").cost_centre_changed
    assert "COST_CENTER_CHANGE" in anomaly_codes(result, "359880000104")


def test_iccid_replacement_preserves_identity(data_dir: Path) -> None:
    assignments = data_dir / "sim_assignments.csv"
    rows = read_rows(assignments)
    rows[1][8] = "2026-01-31"
    replacement = rows[1].copy()
    replacement[1] = "8940000000000009999"
    replacement[7] = "2026-02-01"
    replacement[8] = ""
    rows.insert(2, replacement)
    write_rows(assignments, rows)
    invoices = data_dir / "invoice_a_2026-02.csv"
    invoice_rows = read_rows(invoices)
    for row in invoice_rows[1:]:
        if row[1] == "359880000101":
            row[0] = replacement[1]
    write_rows(invoices, invoice_rows)
    result = reconcile_data_dir(data_dir)
    item = comparison(result, "359880000101")
    assert item.iccid_changed and not item.assignment_changed
    assert "UNKNOWN_MSISDN" not in anomaly_codes(result, "359880000101")


def test_unknown_number_and_missing_cost_centre() -> None:
    result = reconcile_data_dir(DEMO)
    assert {"UNKNOWN_MSISDN", "MISSING_COST_CENTER"} <= anomaly_codes(result, "359880000108")


def test_inactive_assignment() -> None:
    result = reconcile_data_dir(DEMO)
    assert "INACTIVE_ASSIGNMENT" in anomaly_codes(result, "359880000106")


def test_duplicate_and_negative_rows_retained() -> None:
    result = reconcile_data_dir(DEMO)
    item = number(result, "2026-02", "359880000105")
    assert item.invoice_row_count == 4
    assert item.monthly_amount_total == Decimal("20.45")
    assert "DUPLICATE_INVOICE_ROW" in item.anomaly_codes
    assert number(result, "2026-02", "359880000106").monthly_amount_total == Decimal("3.57")
    assert "NEGATIVE_ADJUSTMENT" in anomaly_codes(result, "359880000106")


def test_known_service_line_classifications() -> None:
    assert classify_service_line("Monthly fee") is ServiceLineType.MONTHLY_FEE
    assert classify_service_line("40% discount on monthly fee for 24 months") is ServiceLineType.DISCOUNT
    assert classify_service_line("Mobile Internet (MB)") is ServiceLineType.USAGE
    assert classify_service_line("Daily fee - Business Roaming Revolution, Zone 2") is ServiceLineType.ROAMING
    assert classify_service_line("Device lease instalment") is ServiceLineType.DEVICE_INSTALMENT
    assert classify_service_line("Refund of fees from previous invoice") is ServiceLineType.REFUND_OR_CORRECTION
    assert classify_service_line("Unmapped provider service") is ServiceLineType.OTHER


def test_discounts_remain_in_totals_without_review_anomalies() -> None:
    result = reconcile_data_dir(DEMO)
    assert number(result, "2026-01", "359880000101").monthly_amount_total == Decimal("9.20")
    assert number(result, "2026-01", "359880000101").service_line_classification_counts["DISCOUNT"] == 1
    assert all(not (item.code == "NEGATIVE_ADJUSTMENT" and item.source_file == "invoice_a_2026-01.csv" and item.source_row == 3) for item in result.anomalies)


def test_refund_remains_negative_adjustment() -> None:
    result = reconcile_data_dir(DEMO)
    adjustments = [item for item in result.anomalies if item.code == "NEGATIVE_ADJUSTMENT"]
    assert len(adjustments) == 1
    assert adjustments[0].mobile_number == "359880000106"
    assert adjustments[0].amount == Decimal("-2.56")
    assert adjustments[0].source_file == "invoice_a_2026-02.csv"
    assert adjustments[0].source_row == 19


def test_unrecognized_negative_line_uses_safe_review_fallback(data_dir: Path) -> None:
    path = data_dir / "invoice_a_2026-02.csv"
    rows = read_rows(path)
    rows[18][3] = "Unmapped provider rebate"
    write_rows(path, rows)
    adjustments = [item for item in reconcile_data_dir(data_dir).anomalies if item.code == "NEGATIVE_ADJUSTMENT"]
    assert any(item.source_row == 19 and item.message == "Negative unrecognized line retained" for item in adjustments)


def test_high_value_anomalies() -> None:
    result = reconcile_data_dir(DEMO, thresholds=Thresholds(high_value_number_total=Decimal("50")))
    assert "HIGH_VALUE_LINE" in anomaly_codes(result, "359880000103")
    assert "HIGH_VALUE_NUMBER_TOTAL" in anomaly_codes(result, "359880000103")


def test_new_and_disappeared_numbers() -> None:
    result = reconcile_data_dir(DEMO)
    assert comparison(result, "359880000108").new_in_current_month
    assert "NEW_NUMBER" in anomaly_codes(result, "359880000108")
    assert comparison(result, "359880000107").absent_from_current_month
    assert "DISAPPEARED_NUMBER" in anomaly_codes(result, "359880000107")


def test_significant_monthly_increase() -> None:
    result = reconcile_data_dir(DEMO)
    item = comparison(result, "359880000103")
    assert item.absolute_difference == Decimal("43.46")
    assert item.percentage_difference >= Decimal("50")
    assert "SIGNIFICANT_MONTHLY_INCREASE" in item.anomaly_codes


def test_percentage_is_none_when_previous_is_zero(data_dir: Path) -> None:
    path = data_dir / "invoice_a_2026-01.csv"
    rows = read_rows(path)
    for row in rows[1:]:
        if row[1] == "359880000101":
            row[5] = "0.00"
    write_rows(path, rows)
    assert comparison(reconcile_data_dir(data_dir), "359880000101").percentage_difference is None


def test_source_csv_files_remain_unchanged(tmp_path: Path) -> None:
    before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in DEMO.glob("*.csv")}
    reconcile_data_dir(DEMO, tmp_path / "output")
    after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in DEMO.glob("*.csv")}
    assert after == before


def test_reconciliation_blocked_on_validation_error(data_dir: Path) -> None:
    path = data_dir / "invoice_a_2026-01.csv"
    rows = read_rows(path)
    rows[1][1] = ""
    write_rows(path, rows)
    with pytest.raises(ReconciliationBlocked):
        reconcile_data_dir(data_dir)


def test_all_expected_outputs_created(tmp_path: Path) -> None:
    output = tmp_path / "output"
    result = reconcile_data_dir(DEMO, output)
    assert {path.name for path in result.output_files} == EXPECTED_OUTPUTS
    assert {path.name for path in output.iterdir()} == EXPECTED_OUTPUTS
