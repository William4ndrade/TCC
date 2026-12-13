from __future__ import annotations

import json
import logging
from threading import RLock
from typing import Any, Dict, Optional

from psycopg.types.json import Jsonb

from .connection import Database


logger = logging.getLogger(__name__)


_STATE_KEY = "agent"


class AgentState:

    def __init__(self, db: Database, defaults: Optional[Dict[str, Any]] = None):
        self.db = db
        self._defaults: Dict[str, Any] = dict(defaults or {})
        self._cache: Dict[str, Any] = dict(self._defaults)
        self._lock = RLock()
        self._loaded = False


    def load(self) -> Dict[str, Any]:
        with self._lock:
            with self.db.cursor() as cur:
                cur.execute(
                    "SELECT value FROM app_state WHERE key = %s",
                    (_STATE_KEY,),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        """
                        INSERT INTO app_state (key, value)
                        VALUES (%s, %s)
                        ON CONFLICT (key) DO NOTHING
                        """,
                        (_STATE_KEY, Jsonb(self._defaults)),
                    )
                    self._cache = dict(self._defaults)
                else:
                    stored = row[0]
                    if isinstance(stored, str):
                        stored = json.loads(stored)

                    merged = dict(self._defaults)
                    merged.update(stored or {})
                    self._cache = merged
            self._loaded = True
            return dict(self._cache)


    def get(self) -> Dict[str, Any]:
        with self._lock:
            if not self._loaded:

                return dict(self._defaults)
            return dict(self._cache)

    def __getitem__(self, key: str) -> Any:
        return self.get()[key]


    def update(self, **kwargs: Any) -> Dict[str, Any]:
        if not kwargs:
            return self.get()
        with self._lock:
            new = dict(self._cache)
            new.update(kwargs)
            with self.db.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO app_state (key, value, updated_at)
                    VALUES (%s, %s, NOW())
                    ON CONFLICT (key) DO UPDATE SET
                        value      = EXCLUDED.value,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (_STATE_KEY, Jsonb(new)),
                )
            self._cache = new
            return dict(new)


__all__ = ["AgentState"]
