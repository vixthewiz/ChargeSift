import csv
import shutil
from pathlib import Path

import pytest

from chargesift.validator import validate_data_dir


DEMO = Path(__file__).parents[1] / "data" / "demo"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    target = tmp_path / "demo"
    shutil.copytree(DEMO, target)
    return target


def rewrite(path: Path, transform) -> None:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    transform(rows)
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle, lineterminator="\n").writerows(rows)


def codes(result) -> set[str]:
    return {issue.code for issue in result.issues}


def test_valid_demo_data() -> None:
    result = validate_data_dir(DEMO)
    assert result.valid
    assert codes(result) == {"duplicate_invoice_row"}


def test_wrong_invoice_column_order(data_dir: Path) -> None:
    rewrite(data_dir / "invoice_a_2026-01.csv", lambda rows: rows[0].reverse())
    assert "invalid_columns" in codes(validate_data_dir(data_dir))


@pytest.mark.parametrize(
    ("column", "value", "expected"),
    [(1, "", "missing_mobile_number"), (5, "EUR 1.00", "invalid_amount_eur"), (4, "one", "invalid_quantity")],
)
def test_invalid_invoice_values(data_dir: Path, column: int, value: str, expected: str) -> None:
    rewrite(data_dir / "invoice_a_2026-01.csv", lambda rows: rows[1].__setitem__(column, value))
    assert expected in codes(validate_data_dir(data_dir))


def test_missing_cost_centre_reference(data_dir: Path) -> None:
    rewrite(data_dir / "sim_assignments.csv", lambda rows: rows[1].__setitem__(5, "UNKNOWN"))
    assert "missing_cost_centre_reference" in codes(validate_data_dir(data_dir))


def test_overlapping_assignments(data_dir: Path) -> None:
    def overlap(rows):
        rows[4][9] = "first"
        rows[5][7] = "2025-11-30"
    rewrite(data_dir / "sim_assignments.csv", overlap)
    assert "overlapping_assignments" in codes(validate_data_dir(data_dir))


def test_multiple_open_assignments(data_dir: Path) -> None:
    rewrite(data_dir / "sim_assignments.csv", lambda rows: rows[4].__setitem__(8, ""))
    assert "multiple_open_assignments" in codes(validate_data_dir(data_dir))


def test_iccid_change_with_same_mobile_is_valid(data_dir: Path) -> None:
    rewrite(data_dir / "sim_assignments.csv", lambda rows: rows[5].__setitem__(1, "8940000000000099999"))
    assert validate_data_dir(data_dir).valid


def test_duplicate_invoice_row_is_warning(data_dir: Path) -> None:
    result = validate_data_dir(data_dir)
    duplicates = [issue for issue in result.warnings if issue.code == "duplicate_invoice_row"]
    assert result.valid and len(duplicates) == 1


def test_non_consecutive_invoice_months(data_dir: Path) -> None:
    old = data_dir / "invoice_a_2026-02.csv"
    new = data_dir / "invoice_a_2026-03.csv"
    old.rename(new)
    assert "non_consecutive_invoice_months" in codes(validate_data_dir(data_dir))
