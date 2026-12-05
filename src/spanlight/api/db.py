"""Thin ClickHouse wrapper."""

from __future__ import annotations

import logging
import time
from typing import Any

import clickhouse_connect

from spanlight.common.config import Settings

log = logging.getLogger(__name__)


class Db:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    @property
    def client(self):
        if self._client is None:
            s = self.settings
            self._client = clickhouse_connect.get_client(
                host=s.clickhouse_host,
                port=s.clickhouse_port,
                username=s.clickhouse_user,
                password=s.clickhouse_password,
                database=s.clickhouse_database,
                autogenerate_session_id=False,
                connect_timeout=5,
                send_receive_timeout=30,
            )
        return self._client

    def rows(self, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        result = self.client.query(sql, parameters=params or {})
        return list(result.named_results())

    def one(self, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        rows = self.rows(sql, params)
        return rows[0] if rows else {}

    def command(self, sql: str) -> None:
        self.client.command(sql)

    def insert(self, table: str, rows: list[list[Any]], columns: list[str]) -> None:
        self.client.insert(table, rows, column_names=columns)

    def has_table(self, name: str) -> bool:
        return bool(
            self.one(
                "SELECT count() AS n FROM system.tables WHERE database = {db:String} AND name = {t:String}",
                {"db": self.settings.clickhouse_database, "t": name},
            )["n"]
        )

    def ensure_schema(self, retries: int = 30) -> None:
        """Create Spanlight's own tables. Waits for ClickHouse to come up."""
        for attempt in range(retries):
            try:
                for stmt in EVAL_SQL:
                    self.command(stmt)
                return
            except Exception as e:  # noqa: BLE001
                log.warning("ClickHouse not ready (%s), retry %d", e, attempt + 1)
                self._client = None
                time.sleep(2)
        raise RuntimeError("ClickHouse unavailable")


# Kept inline (not read from deploy/) so the installed package has no file dependency.
EVAL_SQL = [
    "CREATE DATABASE IF NOT EXISTS otel",
    """
    CREATE TABLE IF NOT EXISTS otel.spanlight_evaluations
    (
        TraceId String, ServiceName LowCardinality(String), RequestTime DateTime64(9),
        EvaluatedAt DateTime64(3), JudgeModel LowCardinality(String),
        Relevance UInt8, Groundedness UInt8, Completeness UInt8, Safety UInt8,
        Overall Float32, Passed UInt8, Reasoning String, Question String, Answer String
    )
    ENGINE = ReplacingMergeTree(EvaluatedAt)
    PARTITION BY toDate(RequestTime)
    ORDER BY (ServiceName, TraceId)
    TTL toDateTime(RequestTime) + INTERVAL 30 DAY
    """,
]
