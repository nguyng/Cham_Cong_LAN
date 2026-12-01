import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.database.sqlite import sqlite_database_path


def _backup_path() -> Path:
    directory = Path(get_settings().backup_directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    return directory / f"attendance_{stamp}.sqlite3"


def backup_database() -> Path:
    database_url = get_settings().database_url
    if database_url.startswith("postgresql"):
        from sqlalchemy import create_engine, select
        from app.database.session import Base
        from app.models import entities  # noqa: F401

        target = _backup_path()
        pg_engine = create_engine(database_url, pool_pre_ping=True)
        sqlite_engine = create_engine(f"sqlite:///{target.as_posix()}")
        completed = False
        try:
            Base.metadata.create_all(bind=sqlite_engine)
            with pg_engine.connect() as src_conn, sqlite_engine.begin() as dst_conn:
                for table in Base.metadata.sorted_tables:
                    rows = [dict(row._mapping) for row in src_conn.execute(select(table))]
                    if rows:
                        dst_conn.execute(table.insert(), rows)
            completed = True
        finally:
            sqlite_engine.dispose()
            pg_engine.dispose()
            if not completed:
                target.unlink(missing_ok=True)
        return target
    database_path = sqlite_database_path(database_url)
    if database_path == Path(":memory:"):
        raise ValueError("Không thể sao lưu database SQLite in-memory")
    if not database_path.is_file():
        raise ValueError("Không tìm thấy database SQLite cần sao lưu")
    target = _backup_path()
    source = sqlite3.connect(database_path, timeout=30)
    destination = sqlite3.connect(target, timeout=30)
    completed = False
    try:
        source.backup(destination)
        result = destination.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Bản sao lưu SQLite không toàn vẹn: {result}")
        completed = True
    finally:
        destination.close()
        source.close()
        if not completed:
            target.unlink(missing_ok=True)
    return target


def restore_database(backup_file: Path):
    settings = get_settings()
    allowed_dir = Path(settings.backup_directory).resolve()
    source = backup_file.resolve()
    if allowed_dir not in source.parents or not source.is_file():
        raise ValueError("Tệp khôi phục phải nằm trong thư mục backup đã cấu hình")
    if settings.database_url.startswith("postgresql"):
        from sqlalchemy import create_engine, select, text
        from app.database.session import Base
        from app.models import entities  # noqa: F401

        check_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
        try:
            integrity = check_conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise ValueError(f"Tệp backup SQLite không toàn vẹn: {integrity}")
        finally:
            check_conn.close()

        sqlite_engine = create_engine(f"sqlite:///{source.as_posix()}")
        pg_engine = create_engine(settings.database_url, pool_pre_ping=True)
        try:
            with sqlite_engine.connect() as src_conn, pg_engine.begin() as dst_conn:
                dst_conn.execute(text("SET CONSTRAINTS ALL DEFERRED"))
                # Tạm gỡ khóa ngoại vòng tròn departments.manager_employee_id trước khi xóa
                dst_conn.execute(text("UPDATE departments SET manager_employee_id = NULL"))
                for table in reversed(Base.metadata.sorted_tables):
                    dst_conn.execute(table.delete())
                for table in Base.metadata.sorted_tables:
                    rows = [dict(row._mapping) for row in src_conn.execute(select(table))]
                    if rows:
                        if table.name == "departments":
                            deferred_mgrs = [
                                (r["id"], r["manager_employee_id"])
                                for r in rows
                                if r.get("manager_employee_id") is not None
                            ]
                            clean_rows = [{**r, "manager_employee_id": None} for r in rows]
                            dst_conn.execute(table.insert(), clean_rows)
                        else:
                            dst_conn.execute(table.insert(), rows)
                # Khôi phục manager_employee_id sau khi employees đã được chèn
                dept_table = Base.metadata.tables.get("departments")
                if dept_table is not None:
                    dept_rows = [dict(r._mapping) for r in src_conn.execute(select(dept_table))]
                    for r in dept_rows:
                        if r.get("manager_employee_id") is not None:
                            dst_conn.execute(
                                dept_table.update()
                                .where(dept_table.c.id == r["id"])
                                .values(manager_employee_id=r["manager_employee_id"])
                            )
                # Đồng bộ lại bộ đếm tự tăng (SERIAL sequence) trên PostgreSQL
                for table in Base.metadata.sorted_tables:
                    if "id" in table.c and str(table.c.id.type).startswith("INTEGER"):
                        dst_conn.execute(
                            text(
                                f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                                f"COALESCE((SELECT MAX(id) FROM {table.name}), 1))"
                            )
                        )
        finally:
            pg_engine.dispose()
            sqlite_engine.dispose()
        return
    destination_path = sqlite_database_path(settings.database_url)
    if destination_path == Path(":memory:"):
        raise ValueError("Không thể khôi phục database SQLite in-memory")
    source_connection = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    destination_connection = sqlite3.connect(destination_path, timeout=30)
    try:
        integrity = source_connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError(f"Tệp backup SQLite không toàn vẹn: {integrity}")
        source_connection.backup(destination_connection)
        destination_connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        destination_connection.close()
        source_connection.close()
