"""Focused tests for classification, deterministic metrics, and the CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sortledger.classifier import classify_item
from sortledger.cli import main
from sortledger.ledger import append_batch, read_ledger, summarize


def test_classification_rules_and_epr_material_check() -> None:
    assert classify_item(
        {"item": "clear bottle", "material": "PET", "epr_code": "EPR-PET-001"}
    )["category"] == "recyclable"
    assert classify_item(
        {"item": "returnable jar", "material": "glass", "epr_code": "EPR-GLASS-001"}
    )["category"] == "reuse"
    assert classify_item(
        {"item": "lithium-ion battery", "material": "lithium-ion"}
    )["category"] == "e_waste"
    assert classify_item(
        {"item": "paint can", "material": "steel", "epr_code": "EPR-STEEL-001"}
    )["category"] == "hazardous"
    mismatched = classify_item(
        {"item": "plastic bottle", "material": "PET", "epr_code": "EPR-GLASS-001"}
    )
    assert mismatched["epr_code_status"] == "mismatch"
    assert mismatched["contamination_risk"] > 10


def test_ambiguous_and_missing_code_rows_are_flagged() -> None:
    ambiguous = classify_item({"item": "mixed packaging", "material": "mixed"})
    assert ambiguous["category"] == "unknown"
    assert ambiguous["material_status"] == "recognized"
    assert ambiguous["epr_code_status"] == "missing"
    assert ambiguous["contamination_risk"] == 85
    assert classify_item({"item": "carpet scraps"})["category"] == "unknown"

    missing_code = classify_item({"item": "bottle", "material": "PET"})
    assert missing_code["category"] == "recyclable"
    assert missing_code["epr_code_status"] == "missing"


def test_ledger_metrics_and_batch_identifiers_are_deterministic(tmp_path: Path) -> None:
    items = [
        classify_item({"item": "bottle", "material": "PET", "epr_code": "EPR-PET-001"}),
        classify_item({"item": "unclear packaging", "material": "mixed"}),
    ]
    ledger_path = tmp_path / "audit.jsonl"
    first_id = append_batch(ledger_path, items)
    second_id = append_batch(ledger_path, items)

    assert first_id == second_id
    stored = read_ledger(ledger_path)
    assert len(stored) == 4
    assert stored[0]["batch_id"] == stored[2]["batch_id"]
    assert summarize(stored[:2]) == summarize(items)
    assert summarize(items) == {
        "diversion_rate": 50.0,
        "contamination_rate": 47.5,
        "unknown_count": 1,
        "total_items": 2,
        "category_counts": {
            "recyclable": 1,
            "e_waste": 0,
            "compostable": 0,
            "reuse": 0,
            "hazardous": 0,
            "unknown": 1,
        },
    }


def test_cli_writes_json_markdown_and_summarizes_ledger(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    input_path = tmp_path / "items.json"
    input_path.write_text(
        json.dumps(
            {"items": [{"item": "PET bottle", "material": "PET", "epr_code": "EPR-PET-001"}]}
        ),
        encoding="utf-8",
    )
    ledger_path = tmp_path / "items.jsonl"
    json_report = tmp_path / "report.json"
    assert main(
        ["audit", str(input_path), "--ledger", str(ledger_path), "--report", str(json_report)]
    ) == 0
    audit_output = json.loads(capsys.readouterr().out)
    report = json.loads(json_report.read_text(encoding="utf-8"))
    assert report["batch_id"] == audit_output["batch_id"]
    assert report["summary"]["total_items"] == 1
    assert report["items"][0]["category"] == "recyclable"

    markdown_report = tmp_path / "report.md"
    assert main(
        ["audit", str(input_path), "--ledger", str(ledger_path), "--report", str(markdown_report)]
    ) == 0
    markdown = markdown_report.read_text(encoding="utf-8")
    assert "# SortLedger audit" in markdown
    assert f"- Batch ID: `{audit_output['batch_id']}`" in markdown
    assert "| PET bottle | PET | recyclable | valid |" in markdown

    capsys.readouterr()
    assert main(["summary", "--ledger", str(ledger_path)]) == 0
    summary_output = json.loads(capsys.readouterr().out)
    assert summary_output["total_items"] == 2


def test_cli_reports_missing_files_and_malformed_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(
        [
            "audit",
            str(tmp_path / "missing.csv"),
            "--ledger",
            str(tmp_path / "ledger.jsonl"),
            "--report",
            str(tmp_path / "report.json"),
        ]
    ) == 2
    assert "error:" in capsys.readouterr().err

    malformed = tmp_path / "malformed.csv"
    malformed.write_text("item,material\nbottle,PET,extra\n", encoding="utf-8")
    assert main(
        [
            "audit",
            str(malformed),
            "--ledger",
            str(tmp_path / "ledger.jsonl"),
            "--report",
            str(tmp_path / "report.json"),
        ]
    ) == 2
    assert "more CSV values than headers" in capsys.readouterr().err

    assert main(["summary", "--ledger", str(tmp_path / "missing.jsonl")]) == 2
    assert "error:" in capsys.readouterr().err
