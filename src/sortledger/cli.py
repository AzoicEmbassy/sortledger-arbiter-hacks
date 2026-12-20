"""Command-line interface for SortLedger audits and ledger summaries."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sortledger.classifier import Classification, classify_item
from sortledger.ledger import LedgerError, append_batch, read_ledger, summarize


class InputError(ValueError):
    """Raised when an input file contains unsupported or malformed data."""


def _validate_row(row: Any, row_number: int) -> dict[str, str]:
    """Validate a parsed input row and normalize the supported text fields."""
    if not isinstance(row, dict):
        raise InputError(f"row {row_number} must be an object")
    item = row.get("item")
    if not isinstance(item, str) or not item.strip():
        raise InputError(f"row {row_number} must contain a non-empty item")
    normalized: dict[str, str] = {"item": item}
    for field in ("material", "epr_code"):
        value = row.get(field, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise InputError(f"row {row_number} field {field} must be a string")
        normalized[field] = value
    if None in row:
        raise InputError(f"row {row_number} contains more CSV values than headers")
    return normalized


def _read_csv(path: Path) -> list[dict[str, str]]:
    """Read supported item rows from a CSV file."""
    with path.open("r", encoding="utf-8-sig", newline="") as input_file:
        reader = csv.DictReader(input_file)
        if not reader.fieldnames or "item" not in reader.fieldnames:
            raise InputError("CSV header must include an 'item' column")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise InputError("CSV header contains duplicate column names")
        rows = []
        for line_number, row in enumerate(reader, start=2):
            rows.append(_validate_row(row, line_number))
    if not rows:
        raise InputError("input file contains no item rows")
    return rows


def _read_json(path: Path) -> list[dict[str, str]]:
    """Read an array of item objects (or an object containing an items array)."""
    with path.open("r", encoding="utf-8-sig") as input_file:
        payload = json.load(input_file)
    if isinstance(payload, dict):
        payload = payload.get("items")
    if not isinstance(payload, list):
        raise InputError("JSON input must be an array of items or an object with an 'items' array")
    if not payload:
        raise InputError("input file contains no item rows")
    return [_validate_row(row, index) for index, row in enumerate(payload, start=1)]


def read_items(path: str | Path) -> list[dict[str, str]]:
    """Read CSV or JSON item rows, rejecting unsupported formats."""
    source = Path(path)
    if source.suffix.casefold() == ".csv":
        return _read_csv(source)
    if source.suffix.casefold() == ".json":
        return _read_json(source)
    raise InputError("input file extension must be .csv or .json")


def _markdown_report(
    batch_id: str, summary: dict[str, object], items: list[dict[str, object]]
) -> str:
    """Render a compact, stable Markdown audit report."""
    lines = [
        "# SortLedger audit",
        "",
        f"- Batch ID: `{batch_id}`",
        f"- Diversion rate: {summary['diversion_rate']}%",
        f"- Contamination rate: {summary['contamination_rate']}%",
        f"- Unknown items: {summary['unknown_count']}",
        f"- Total items: {summary['total_items']}",
        "",
        "| Item | Material | Category | EPR check | Risk |",
        "| --- | --- | --- | --- | ---: |",
    ]
    for record in items:
        values = (
            record["item"],
            record["material"],
            record["category"],
            record["epr_code_status"],
            record["contamination_risk"],
        )
        escaped = [str(value).replace("|", "\\|").replace("\n", " ") for value in values]
        lines.append(f"| {' | '.join(escaped)} |")
    return "\n".join(lines) + "\n"


def _write_report(path: Path, batch_id: str, items: list[Classification]) -> dict[str, object]:
    """Write JSON or Markdown based on the report file's extension."""
    metrics = summarize(items)
    if path.suffix.casefold() in {".md", ".markdown"}:
        path.write_text(_markdown_report(batch_id, metrics, items), encoding="utf-8", newline="\n")
    else:
        report = {"batch_id": batch_id, "summary": metrics, "items": items}
        path.write_text(
            json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return metrics


def _parser() -> argparse.ArgumentParser:
    """Build the SortLedger command parser."""
    parser = argparse.ArgumentParser(prog="sortledger", description="Audit waste sorting batches.")
    commands = parser.add_subparsers(dest="command", required=True)
    audit_parser = commands.add_parser("audit", help="classify an input batch and append it to a ledger")
    audit_parser.add_argument("input", help="input .csv or .json file")
    audit_parser.add_argument("--ledger", required=True, help="append-only JSONL ledger path")
    audit_parser.add_argument("--report", required=True, help="output .json or .md report path")
    summary_parser = commands.add_parser("summary", help="summarize all records in a ledger")
    summary_parser.add_argument("--ledger", required=True, help="JSONL ledger path")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process-compatible exit status."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "audit":
            input_rows = read_items(args.input)
            classified = [classify_item(row) for row in input_rows]
            batch_id = append_batch(args.ledger, classified)
            metrics = _write_report(Path(args.report), batch_id, classified)
            print(json.dumps({"batch_id": batch_id, **metrics}, sort_keys=True))
            return 0

        records = read_ledger(args.ledger)
        print(json.dumps(summarize(records), sort_keys=True))
        return 0
    except (OSError, InputError, LedgerError, ValueError, json.JSONDecodeError) as error:
        print(f"sortledger: error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
