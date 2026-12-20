"""The migration SQL (written from the design doc) and the ORM models (what the code uses) must name the same columns.
PostgreSQL is not available in CI-less local runs, so drift would otherwise only surface on first deploy."""

import re
from pathlib import Path

import app.db.models  # noqa: F401
from app.db.base import Base

SQL = Path(__file__).resolve().parents[2] / "app/db/migrations/versions/0001_initial.sql"
SQL_ONLY = {"chunks": {"tsv"}}  # generated tsvector column, not mapped
ADDED_LATER = {"pending_actions": {"claimed_at", "external_url", "recipients"}}  # migrations 0002, 0003, 0004


def sql_columns() -> dict[str, set[str]]:
    sql = re.sub(r"--[^\n]*", "", SQL.read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {}
    for m in re.finditer(r"CREATE TABLE (\w+) \(", sql):
        depth, j = 1, m.end()
        while depth:
            depth += (sql[j] == "(") - (sql[j] == ")")
            j += 1
        items, d, cur = [], 0, ""
        for c in sql[m.end() : j - 1]:
            d += (c == "(") - (c == ")")
            if c == "," and d == 0:
                items.append(cur)
                cur = ""
            else:
                cur += c
        items.append(cur)
        out[m.group(1)] = {
            w[0]
            for w in (i.split() for i in items)
            if w and w[0].upper() not in ("PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "CONSTRAINT")
        }
    return out


def test_models_and_migration_agree_table_by_table():
    cols = sql_columns()
    assert set(cols) == set(Base.metadata.tables)
    for table, sql_cols in cols.items():
        model_cols = {c.name for c in Base.metadata.tables[table].c} - ADDED_LATER.get(table, set())
        assert model_cols == sql_cols - SQL_ONLY.get(table, set()), table
