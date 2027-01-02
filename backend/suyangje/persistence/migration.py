"""Schema upgrade: verified backup first, then one transaction. Existing rows are never altered."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 2
# Version 2 widened a CHECK here. SQLite cannot alter one, so these tables are copied into new ones.
REBUILT = ("scenario_items", "agent_tasks")


class MigrationError(RuntimeError):
    """The database was left as it was."""


def _tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def contents(conn: sqlite3.Connection, tables: list[str]) -> dict[str, list]:
    return {t: conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}


def _objects(conn: sqlite3.Connection) -> dict[tuple[str, str], str]:
    """Every table, index and trigger with its definition, ignoring spacing and quoting."""
    rows = conn.execute("SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL")
    return {(kind, name): " ".join(sql.replace('"', "").split()) for kind, name, sql in rows}


def _definitions(schema: str) -> dict[str, str]:
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(schema)
        return dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall())
    finally:
        conn.close()


def _rebuild(conn: sqlite3.Connection, table: str, definition: str) -> None:
    """Copy one table into its new definition, with the same rows, row order, indexes and triggers."""
    attached = [r[0] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL", (table,))]
    columns = ",".join(f'"{r[1]}"' for r in conn.execute(f'PRAGMA table_info("{table}")'))
    conn.execute(definition.replace(table, f"{table}_new", 1))
    conn.execute(f'INSERT INTO "{table}_new" (rowid,{columns}) SELECT rowid,{columns} FROM "{table}" ORDER BY rowid')
    conn.execute(f'DROP TABLE "{table}"')
    conn.execute(f'ALTER TABLE "{table}_new" RENAME TO "{table}"')
    for sql in attached:
        conn.execute(sql)


def _backup(conn: sqlite3.Connection, path: Path, version: int, before: dict[str, list]) -> Path:
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{path.stem}-schema{version}-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.sqlite3"
    copy = sqlite3.connect(target)
    try:
        conn.backup(copy)
        ok = copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and contents(copy, list(before)) == before
    finally:
        copy.close()
    if not ok:
        raise MigrationError("백업이 원본과 일치하지 않아 데이터베이스를 변경하지 않았습니다.")
    return target


def _verify(conn: sqlite3.Connection, before: dict[str, list], objects: dict[tuple[str, str], str], definitions: dict[str, str]) -> None:
    if contents(conn, list(before)) != before:
        raise MigrationError("기존 기록이 달라져 변경을 취소했습니다.")
    now = _objects(conn)
    kept = {key: sql for key, sql in objects.items() if key not in {("table", t) for t in REBUILT}}
    if any(now.get(key) != sql for key, sql in kept.items()) or any(now.get(("table", t)) != " ".join(definitions[t].split()) for t in REBUILT):
        raise MigrationError("기존 색인, 보호 장치 또는 새 제약이 예상과 달라 변경을 취소했습니다.")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise MigrationError("기록 사이의 참조가 맞지 않아 변경을 취소했습니다.")


def upgrade(path: Path, schema: str) -> Path | None:
    """Bring the database to SCHEMA_VERSION. Returns the backup made of an older database, if any."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        version, tables = conn.execute("PRAGMA user_version").fetchone()[0], _tables(conn)
        if version == SCHEMA_VERSION:
            return None
        if version > SCHEMA_VERSION:
            raise MigrationError(f"데이터베이스 형식({version})이 이 프로그램({SCHEMA_VERSION})보다 새롭습니다. 데이터베이스를 변경하지 않았습니다.")
        definitions = _definitions(schema)
        before, objects = contents(conn, tables), _objects(conn)
        backup = _backup(conn, path, version, before) if tables else None
        conn.execute("PRAGMA foreign_keys = OFF")  # other tables refer to the ones being rebuilt; all references are checked below
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{schema}")
            for table in REBUILT:
                if table in tables:
                    _rebuild(conn, table, definitions[table])
            _verify(conn, before, objects, definitions)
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
