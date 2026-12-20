# SortLedger

SortLedger is a deterministic Python CLI for classifying packaging and e-waste, auditing sorting batches, and keeping an append-only JSON Lines ledger. It uses only the Python standard library at runtime.

## Install and run

Requires Python 3.12 or newer. In PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
sortledger audit fixtures/sample_items.csv --ledger sample-ledger.jsonl --report sample-report.json
sortledger summary --ledger sample-ledger.jsonl
python -m pytest
```

Audit reports use JSON by default; use a `.md` or `.markdown` report path for Markdown. Input JSON may be an array of item objects or an object with an `items` array. Every item has a required `item` label and optional string `material` and `epr_code` fields. EPR codes use the documented family-and-identifier form, for example `EPR-PET-001`; status reports whether the code is valid for the supplied material. Batch IDs are stable hashes of normalized, ordered rows.

Example audit output:

```text
{"batch_id": "c6353f4dcd7fd09f", "category_counts": {"compostable": 1, "e_waste": 2, "hazardous": 1, "recyclable": 3, "reuse": 1, "unknown": 2}, "contamination_rate": 33.5, "diversion_rate": 80.0, "total_items": 10, "unknown_count": 2}
```

## Arbiter Hacks V1 Theme Track: Rethinking Waste

Misclassified packaging and e-waste can enter municipal streams, where contamination lowers recovery and batteries or cables may be handled like ordinary refuse. SortLedger measures progress with diversion rate (the share assigned to a managed recycling, e-waste, composting, reuse, or hazardous stream), contamination risk (the mean per-item risk score, 0–100), and batch audit latency (the time from receiving a batch to producing its report, measured operationally by the user).
