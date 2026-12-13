from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Iterator, Optional

import psycopg
from psycopg_pool import ConnectionPool
from pgvector.psycopg import register_vector


SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def _configure_connection(conn: psycopg.Connection) -> None:
    register_vector(conn)


class Database:

    def __init__(
        self,
        dsn: str,
        min_size: int = 1,
        max_size: int = 5,
    ):
        self.dsn = dsn
        self._pool: Optional[ConnectionPool] = None
        self._lock = Lock()
        self._min_size = min_size
        self._max_size = max_size


    def _bootstrap_extension(self) -> None:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.commit()

    def connect(self) -> None:
        if self._pool is not None:
            return
        with self._lock:
            if self._pool is not None:
                return

            self._bootstrap_extension()

            self._pool = ConnectionPool(
                conninfo=self.dsn,
                min_size=self._min_size,
                max_size=self._max_size,
                configure=_configure_connection,
                open=True,
            )

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None


    def ensure_schema(self) -> None:
        self.connect()
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self.cursor() as cur:
            cur.execute(sql)


    @contextmanager
    def cursor(self) -> Iterator[psycopg.Cursor]:
        self.connect()
        assert self._pool is not None
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                yield cur
            conn.commit()

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        self.connect()
        assert self._pool is not None
        with self._pool.connection() as conn:
            yield conn


_GLOBAL_DB: Optional[Database] = None
_GLOBAL_LOCK = Lock()


def _build_dsn(cfg: dict) -> str:
    if "dsn" in cfg and cfg["dsn"]:
        return cfg["dsn"]

    host = cfg.get("host", "localhost")
    port = cfg.get("port", 5433)
    name = cfg.get("name", "tcc")
    user = cfg.get("user", "tcc")
    password = cfg.get("password", "tcc")
    return f"postgresql://{user}:{password}@{host}:{port}/{name}"


def get_database(config: dict) -> Database:
    global _GLOBAL_DB
    if _GLOBAL_DB is not None:
        return _GLOBAL_DB

    with _GLOBAL_LOCK:
        if _GLOBAL_DB is not None:
            return _GLOBAL_DB

        db_cfg = config.get("database", {}) or {}
        dsn = _build_dsn(db_cfg)
        _GLOBAL_DB = Database(
            dsn=dsn,
            min_size=int(db_cfg.get("pool_min", 1)),
            max_size=int(db_cfg.get("pool_max", 5)),
        )
        _GLOBAL_DB.connect()
        return _GLOBAL_DB


__all__ = ["Database", "get_database"]
