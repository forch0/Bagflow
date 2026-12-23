"""Cursor pagination (doc 09 §1): `?cursor=` + `?limit=` (50/200),
opaque base64 `(sort_key, id)` composite."""

import base64
import json
import uuid as _uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa

from bagflow.shared.errors import bad_request

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def clamp_limit(limit: int | None) -> int:
    if limit is None or limit <= 0:
        return DEFAULT_LIMIT
    return min(limit, MAX_LIMIT)


def encode_cursor(sort_key: Any, row_id: Any) -> str:
    sk = sort_key.isoformat() if isinstance(sort_key, datetime) else sort_key
    raw = json.dumps([sk, str(row_id)])
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[Any, str]:
    try:
        sk, rid = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return sk, rid
    except Exception:
        raise bad_request("BAD_CURSOR", "invalid cursor") from None


def apply_cursor(q, sort_col, id_col, cursor: str | None, *, desc: bool = False):
    """Keyset predicate `(sort, id) > (sk, rid)` written as a portable OR —
    datetime sort keys pass through ISO-format comparison; id values are
    bound as UUIDs (uuid7 ordering preserved on CHAR(32) storage)."""
    if cursor:
        sk, rid = decode_cursor(cursor)
        if isinstance(sk, str):
            try:
                sk = datetime.fromisoformat(sk)
            except ValueError:
                pass  # non-timestamp sort key stays a string
        try:
            rid = _uuid.UUID(rid)
        except ValueError:
            raise bad_request("BAD_CURSOR", "invalid cursor") from None
        ahead = sort_col > sk
        tied = sa.and_(sort_col == sk, id_col > rid)
        if desc:
            ahead = sort_col < sk
            tied = sa.and_(sort_col == sk, id_col < rid)
        q = q.where(sa.or_(ahead, tied))
    order = [sort_col.desc() if desc else sort_col.asc(), id_col]
    if desc:
        order = [sort_col.desc(), id_col.desc()]
    return q.order_by(*order)


def encode_offset(offset: int) -> str:
    return base64.urlsafe_b64encode(json.dumps(["off", offset]).encode()).decode()


def cursor_offset(cursor: str | None) -> int:
    """Offset cursor for computed-sort lists (queue views)."""
    if not cursor:
        return 0
    sk, rid = decode_cursor(cursor)
    if sk == "off":
        return int(rid)
    return 0


def page_envelope(
    rows: list, limit: int, item_view, *, sort_key
) -> dict:
    """Fetch limit+1 rows upstream; slice and emit next_cursor."""
    out: dict[str, Any] = {"items": [item_view(r) for r in rows[:limit]]}
    if len(rows) > limit:
        last = rows[limit - 1]
        out["next_cursor"] = encode_cursor(sort_key(last), last.id)
    return out
