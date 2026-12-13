from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator, List, Optional

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .connection import Database

logger = logging.getLogger(__name__)


_TRUNCATE_FIELDS = {
    "message",
    "query",
    "plan_text",
    "ficha_text",
    "content",
    "error",
}

_MAX_FIELD_CHARS = 500


def _redact_payload(payload: Optional[dict]) -> dict:
    if not payload:
        return {}

    def _clip(value: Any) -> Any:
        if isinstance(value, str) and len(value) > _MAX_FIELD_CHARS:
            return value[:_MAX_FIELD_CHARS] + f"…[+{len(value) - _MAX_FIELD_CHARS} chars]"
        if isinstance(value, dict):
            return {k: _clip(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_clip(v) for v in value]
        return value

    redacted: dict = {}
    for key, value in payload.items():
        if key in _TRUNCATE_FIELDS and isinstance(value, str):
            redacted[key] = _clip(value)
        else:
            redacted[key] = _clip(value)
    return redacted


class ActivityLog:

    def __init__(self, db: Database):
        self.db = db


    def log(
        self,
        event_type: str,
        *,
        actor: Optional[str] = None,
        status: str = "ok",
        duration_ms: Optional[int] = None,
        payload: Optional[dict] = None,
    ) -> None:
        try:
            with self.db.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO activity_log
                        (event_type, actor, status, duration_ms, payload)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        event_type,
                        actor,
                        status,
                        duration_ms,
                        Jsonb(_redact_payload(payload)),
                    ),
                )
        except Exception:

            logger.exception("Falha ao gravar activity_log (%s)", event_type)

    @contextmanager
    def track(
        self,
        event_type: str,
        *,
        actor: Optional[str] = None,
        payload: Optional[dict] = None,
    ) -> Iterator[dict]:
        ctx: dict[str, Any] = {
            "payload": dict(payload or {}),
            "actor": actor,
        }
        start = time.perf_counter()
        try:
            yield ctx
        except Exception as e:
            duration_ms = int((time.perf_counter() - start) * 1000)
            err_payload = dict(ctx.get("payload") or {})
            err_payload["error"] = str(e)
            self.log(
                event_type,
                actor=ctx.get("actor"),
                status="error",
                duration_ms=duration_ms,
                payload=err_payload,
            )
            raise
        duration_ms = int((time.perf_counter() - start) * 1000)
        self.log(
            event_type,
            actor=ctx.get("actor"),
            status="ok",
            duration_ms=duration_ms,
            payload=ctx.get("payload"),
        )


    def list_events(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        event_type: Optional[str] = None,
        status: Optional[str] = None,
        since_minutes: Optional[int] = None,
    ) -> List[dict]:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))

        where: list[str] = []
        params: list[Any] = []
        if event_type:
            where.append("event_type = %s")
            params.append(event_type)
        if status:
            where.append("status = %s")
            params.append(status)
        if since_minutes and since_minutes > 0:
            where.append("ts >= NOW() - (%s || ' minutes')::interval")
            params.append(str(int(since_minutes)))

        sql = "SELECT id, ts, event_type, actor, status, duration_ms, payload FROM activity_log"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY ts DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()]

        for r in rows:
            ts = r.get("ts")
            if ts is not None:
                r["ts"] = ts.isoformat()
        return rows

    def summary(self, since_minutes: int = 60) -> dict:
        with self.db.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*)                                              AS total,
                    COUNT(*) FILTER (WHERE status = 'error')              AS errors,
                    COALESCE(AVG(duration_ms) FILTER (WHERE duration_ms IS NOT NULL), 0)
                                                                          AS avg_duration_ms,
                    COALESCE(MAX(duration_ms), 0)                         AS max_duration_ms
                FROM activity_log
                WHERE ts >= NOW() - (%s || ' minutes')::interval
                """,
                (str(int(since_minutes)),),
            )
            row = cur.fetchone()
            if not row:
                return {"total": 0, "errors": 0, "avg_duration_ms": 0, "max_duration_ms": 0}
            return {
                "total": int(row[0] or 0),
                "errors": int(row[1] or 0),
                "avg_duration_ms": float(row[2] or 0),
                "max_duration_ms": int(row[3] or 0),
                "since_minutes": since_minutes,
            }

    def counts_by_type(self, since_minutes: int = 1440) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT event_type,
                       COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE status = 'error') AS errors
                FROM activity_log
                WHERE ts >= NOW() - (%s || ' minutes')::interval
                GROUP BY event_type
                ORDER BY total DESC
                """,
                (str(int(since_minutes)),),
            )
            return [dict(r) for r in cur.fetchall()]


__all__ = ["ActivityLog"]
