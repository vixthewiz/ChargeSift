import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from chargesift.reconcile import reconcile_data_dir
from chargesift.report import FindingsValidationError, render_reports, validate_findings


DEMO = Path(__file__).parents[1] / "data" / "demo"


@pytest.fixture
def report_data(tmp_path: Path):
    reconciliation_dir = tmp_path / "reconciliation"
    reconcile_data_dir(DEMO, reconciliation_dir)
    reconciliation_path = reconciliation_dir / "reconciliation.json"
    reconciliation = json.loads(reconciliation_path.read_text(encoding="utf-8"))
    explanations = [
        {
            "anomaly_id": anomaly["anomaly_id"],
            "explanation": f"Review the recorded {anomaly['code']} evidence for {anomaly['mobile_number'] or 'the unassigned record'} in {anomaly['billing_period']}.",
            "priority": "medium",
            "suggested_action": "Verify the source invoice line and assignment record with the responsible owner before taking action.",
        }
        for anomaly in reconciliation["anomalies"]
    ]
    findings = {
        "executive_summary": "The deterministic review queue contains assignment, billing, and period-change items requiring human verification.",
        "anomaly_explanations": explanations,
        "review_order": [item["anomaly_id"] for item in explanations],
    }
    findings_path = tmp_path / "ai_findings.json"
    findings_path.write_text(json.dumps(findings), encoding="utf-8")
    return reconciliation, findings, reconciliation_path, findings_path


def test_valid_findings_accepted(report_data) -> None:
    reconciliation, findings, *_ = report_data
    validate_findings(reconciliation, findings)


def test_unknown_anomaly_id_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["anomaly_explanations"][0]["anomaly_id"] = "unknown"
    with pytest.raises(FindingsValidationError, match="Unknown anomaly ID"):
        validate_findings(reconciliation, findings)


def test_missing_anomaly_explanation_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["anomaly_explanations"].pop()
    with pytest.raises(FindingsValidationError, match="Missing anomaly explanation"):
        validate_findings(reconciliation, findings)


def test_duplicate_anomaly_explanation_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["anomaly_explanations"][1]["anomaly_id"] = findings["anomaly_explanations"][0]["anomaly_id"]
    with pytest.raises(FindingsValidationError, match="Duplicate anomaly explanation"):
        validate_findings(reconciliation, findings)


def test_invalid_priority_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["anomaly_explanations"][0]["priority"] = "urgent"
    with pytest.raises(FindingsValidationError, match="Invalid priority"):
        validate_findings(reconciliation, findings)


def test_incomplete_review_order_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["review_order"].pop()
    with pytest.raises(FindingsValidationError, match="every anomaly ID"):
        validate_findings(reconciliation, findings)


def test_duplicate_review_order_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["review_order"][1] = findings["review_order"][0]
    with pytest.raises(FindingsValidationError, match="duplicate anomaly IDs"):
        validate_findings(reconciliation, findings)


def test_unsupported_top_level_field_rejected(report_data) -> None:
    reconciliation, findings, *_ = report_data
    findings["invented"] = "no"
    with pytest.raises(FindingsValidationError, match="unsupported fields"):
        validate_findings(reconciliation, findings)


def test_reports_generated_with_deterministic_totals(report_data, tmp_path: Path) -> None:
    _, _, reconciliation_path, findings_path = report_data
    markdown, dashboard = render_reports(reconciliation_path, findings_path, tmp_path / "reports")
    assert markdown.exists() and dashboard.exists()
    assert "EUR 60.58" in markdown.read_text(encoding="utf-8")
    dashboard_content = dashboard.read_text(encoding="utf-8")
    assert "EUR 112.22" in dashboard_content
    assert '<span>Review items</span><strong>10</strong>' in dashboard_content


def test_narrative_is_safely_escaped_in_html(report_data, tmp_path: Path) -> None:
    _, findings, reconciliation_path, findings_path = report_data
    findings["executive_summary"] = '<script>alert("unsafe")</script>'
    findings_path.write_text(json.dumps(findings), encoding="utf-8")
    _, dashboard = render_reports(reconciliation_path, findings_path, tmp_path / "reports")
    content = dashboard.read_text(encoding="utf-8")
    assert "&lt;script&gt;" in content
    assert '<script>alert("unsafe")</script>' not in content


def test_source_csvs_unchanged_and_html_has_no_network_dependency(report_data, tmp_path: Path) -> None:
    before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in DEMO.glob("*.csv")}
    _, _, reconciliation_path, findings_path = report_data
    _, dashboard = render_reports(reconciliation_path, findings_path, tmp_path / "reports")
    after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in DEMO.glob("*.csv")}
    content = dashboard.read_text(encoding="utf-8").lower()
    assert before == after
    assert "http://" not in content and "https://" not in content
    assert "<script" not in content and "<link" not in content
