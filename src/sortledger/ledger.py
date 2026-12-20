"""Append-only JSON Lines ledger and deterministic batch metrics."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Iterable

from sortledger.classifier import Classification, is_diverted

CATEGORIES = ("recyclable", "e_waste", "compostable", "reuse", "hazardous", "unknown")


class LedgerError(ValueError):
    """Raised when a ledger contains a malformed or invalid record."""


def batch_identifier(items: Iterable[Classification]) -> str:
    """Create a stable identifier from the ordered, normalized batch contents."""
    payload = json.dumps(
        list(items), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def summarize(items: Iterable[dict[str, object]]) -> dict[str, object]:
    """Compute deterministic diversion, contamination, and count metrics."""
    records = list(items)
    total = len(records)
    counts = Counter(str(record["category"]) for record in records)
    diverted = sum(1 for record in records if is_diverted(str(record["category"])))
    risk_total = sum(int(record["contamination_risk"]) for record in records)
    return {
        "diversion_rate": round(diverted * 100 / total, 2) if total else 0.0,
        "contamination_rate": round(risk_total / total, 2) if total else 0.0,
        "unknown_count": counts.get("unknown", 0),
        "total_items": total,
        "category_counts": {category: counts.get(category, 0) for category in CATEGORIES},
    }


def append_batch(path: str | Path, items: Iterable[Classification]) -> str:
    """Append one classified batch to a JSONL ledger and return its stable ID."""
    records = list(items)
    if not records:
        raise ValueError("cannot append an empty batch")
    batch_id = batch_identifier(records)
    lines = []
    for index, record in enumerate(records, start=1):
        ledger_record = {**record, "batch_id": batch_id, "item_index": index}
        lines.append(
            json.dumps(ledger_record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        )
    with Path(path).open("a", encoding="utf-8", newline="\n") as ledger_file:
        ledger_file.write("\n".join(lines) + "\n")
    return batch_id


def read_ledger(path: str | Path) -> list[dict[str, object]]:
    """Read and validate all JSONL records from an existing ledger."""
    records: list[dict[str, object]] = []
    with Path(path).open("r", encoding="utf-8") as ledger_file:
        for line_number, line in enumerate(ledger_file, start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise LedgerError(f"invalid JSON on ledger line {line_number}: {error.msg}") from error
            if not isinstance(record, dict):
                raise LedgerError(f"ledger line {line_number} must contain a JSON object")
            category = record.get("category")
            risk = record.get("contamination_risk")
            if category not in CATEGORIES:
                raise LedgerError(f"ledger line {line_number} has an invalid category")
            if not isinstance(risk, int) or isinstance(risk, bool) or not 0 <= risk <= 100:
                raise LedgerError(f"ledger line {line_number} has an invalid contamination_risk")
            records.append(record)
    return records
