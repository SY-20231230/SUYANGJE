"""Schema upgrade: verified backup first, then one transaction. Existing tables are never altered."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1


class MigrationError(RuntimeError):
    """The database was left as it was."""


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def contents(conn: sqlite3.Connection, tables: list[str]) -> dict[str, list]:
    return {t: conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}


def _backup(conn: sqlite3.Connection, path: Path, before: dict[str, list]) -> Path:
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{path.stem}-schema0-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.sqlite3"
    copy = sqlite3.connect(target)
    try:
        conn.backup(copy)
        ok = copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and contents(copy, list(before)) == before
    finally:
        copy.close()
    if not ok:
        raise MigrationError("백업이 원본과 일치하지 않아 데이터베이스를 변경하지 않았습니다.")
    return target


def upgrade(path: Path, schema: str) -> Path | None:
    """Bring the database to SCHEMA_VERSION. Returns the backup made of an older database, if any."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        version, tables = conn.execute("PRAGMA user_version").fetchone()[0], _tables(conn)
        if version == SCHEMA_VERSION:
            return None
        if version > SCHEMA_VERSION:
            raise MigrationError(f"데이터베이스 형식({version})이 이 프로그램({SCHEMA_VERSION})보다 새롭습니다. 데이터베이스를 변경하지 않았습니다.")
        before = contents(conn, tables)
        backup = _backup(conn, path, before) if tables else None
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{schema}")
            if contents(conn, tables) != before:
                raise MigrationError("기존 기록이 달라져 변경을 취소했습니다.")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return backup
    except (sqlite3.Error, OSError) as exc:
        raise MigrationError(f"데이터베이스를 준비하지 못했습니다. 기존 기록은 그대로입니다. ({type(exc).__name__})") from exc
    finally:
        conn.close()
