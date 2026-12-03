"""The database and the connection must use utf8mb4, so accents, ñ and emoji are saved as they are written.

These tests read the files (no database needed): they only fail if someone removes the setting.
"""
import re
from pathlib import Path
from unittest.mock import patch

from app.db import database

ROOT = Path(__file__).resolve().parents[2]


def test_every_table_of_init_sql_is_utf8mb4():
    sql = (ROOT / "init.sql").read_text(encoding="utf-8")

    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql)
    utf8_tables = re.findall(r"\)\s*DEFAULT CHARSET=utf8mb4\s+COLLATE=utf8mb4_unicode_ci;", sql)

    assert tables, "init.sql has no tables: the regex is wrong"
    assert len(utf8_tables) == len(tables)


def test_the_connection_is_opened_with_utf8mb4(monkeypatch):
    monkeypatch.setenv("DB_NAME", "sentinel")

    with patch.object(database.pymysql, "connect") as connect:
        database.create_connection()

    assert connect.call_args.kwargs["charset"] == "utf8mb4"
