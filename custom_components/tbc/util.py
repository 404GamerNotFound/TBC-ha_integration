"""Small shared helpers."""
from __future__ import annotations

from datetime import datetime, timezone


def parse_tbc_timestamp(value: str | None) -> datetime | None:
    """Parse a TBC timestamp string into an aware UTC datetime.

    TBC stores timestamps as naive UTC strings (SQLite CURRENT_TIMESTAMP,
    "YYYY-MM-DD HH:MM:SS", or an explicit ISO string with a "T" separator).
    Neither form carries a timezone offset, so this assumes UTC - matching
    how TBC itself generates these values.
    """
    if not value:
        return None
    normalized = value.strip().replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed
