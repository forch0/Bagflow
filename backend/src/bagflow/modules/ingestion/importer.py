"""File-import parsing for `POST /integrations/import` (doc 04 §1).

Accepts JSON (event object / array / {"events": [...]}) or CSV and yields
envelope-shaped dicts. Imported rows are catch-up data: each gets
`attributes.replay = True` so delayed-delivery flags don't fire, and a
deterministic `source.event_id` (content hash) when the file doesn't carry
one — re-importing the same file dedups instead of duplicating.
"""

import csv
import hashlib
import io
import json
from typing import Any

_CSV_ENVELOPE_FIELDS = {
    "event_id",
    "event_type",
    "schema_version",
    "bag_reference",
    "journey_reference",
    "flight_reference",
    "station",
    "event_time",
    "location_reference",
    "confidence",
    "correlation_id",
}


def _content_id(row: dict[str, Any]) -> str:
    digest = hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode())
    return f"import-{digest.hexdigest()[:16]}"


def _row_to_envelope(row: dict[str, Any], source_name: str) -> dict[str, Any]:
    row = {k: v for k, v in row.items() if v not in (None, "")}
    env: dict[str, Any] = {k: v for k, v in row.items() if k in _CSV_ENVELOPE_FIELDS}
    env.setdefault("schema_version", "1.0")
    attributes = dict(row.get("attributes") or {})
    for key, value in row.items():
        if key.startswith("attr_"):
            attributes[key[5:]] = value
    attributes["replay"] = True
    env["attributes"] = attributes
    env.setdefault("confidence", "SOURCE_CONFIRMED")
    source_event_id = row.get("source_event_id") or _content_id(env)
    env["source"] = {"system": source_name, "event_id": source_event_id}
    env.setdefault("event_id", f"evt-{source_event_id}")
    return env


def parse_import_file(
    filename: str, content: bytes, *, source_name: str
) -> list[dict[str, Any]]:
    """Parse an upload into envelope dicts. Raises ValueError on bad input."""
    is_csv = filename.lower().endswith(".csv")
    if not is_csv:
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(f"file is not valid JSON or CSV: {e}") from e
        if isinstance(parsed, dict):
            items = parsed.get("events", [parsed])
        else:
            items = parsed
        if not isinstance(items, list):
            raise ValueError("JSON import must be an array or {\"events\": [...]}")
        return [_row_to_envelope(i if isinstance(i, dict) else {}, source_name) for i in items]

    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    if not reader.fieldnames or "event_type" not in reader.fieldnames:
        raise ValueError("CSV import requires an 'event_type' column")
    return [_row_to_envelope(row, source_name) for row in reader]
