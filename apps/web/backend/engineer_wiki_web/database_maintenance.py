"""Offline, explicit Run Store journal policy and verified backups."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .run_store import (
    RunStoreError,
    _workspace_store_path,
    require_safe_wal_runtime,
    wal_runtime_supported,
)
from .settings import Settings


def _open_existing(database: Path) -> sqlite3.Connection:
    if database.is_symlink() or not database.is_file():
        raise RunStoreError("Run Store 数据库不存在或不是普通文件")
    require_safe_wal_runtime(database)
    # Never create a database at a mistyped source path or run schema migrations.
    return sqlite3.connect(database.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)


def database_status(database: Path) -> dict:
    with closing(_open_existing(database)) as connection:
        return {
            "sqlite_version": sqlite3.sqlite_version,
            "wal_runtime_supported": wal_runtime_supported(),
            "journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
            "schema_version": connection.execute("PRAGMA user_version").fetchone()[0],
        }


def set_journal_mode(database: Path, mode: str) -> str:
    if mode not in {"delete", "wal"}:
        raise ValueError("journal mode 必须为 delete 或 wal")
    if mode == "wal" and not wal_runtime_supported():
        raise RunStoreError("当前 SQLite 运行库未确认修复 WAL-reset 问题，拒绝启用 WAL")
    with closing(_open_existing(database)) as connection:
        # SQLite persists WAL mode in the database; no per-process override.
        result = connection.execute(f"PRAGMA journal_mode={mode}").fetchone()[0]
        if result != mode:
            raise RunStoreError(f"无法切换 journal mode 到 {mode}，当前为 {result}")
        return result


def backup_database(database: Path, destination: Path) -> dict:
    """Write a new standalone, integrity-checked SQLite backup; never overwrite."""
    with closing(_open_existing(database)) as source:
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(destination, timeout=5)) as target:
                source.backup(target)
                if target.execute("PRAGMA journal_mode=delete").fetchone()[0] != "delete":
                    raise RunStoreError("无法生成独立的 rollback-journal 备份")
                if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise RunStoreError("备份完整性校验失败")
                if target.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise RunStoreError("备份外键校验失败")
                version = target.execute("PRAGMA user_version").fetchone()[0]
            return {"path": str(destination), "schema_version": version, "integrity": "ok"}
        except BaseException:
            # The destination was exclusively created by this call; never leave
            # a partial backup looking like a successful maintenance artifact.
            destination.unlink(missing_ok=True)
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Engineer Wiki Run Store offline maintenance")
    parser.add_argument("--workspace-root", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    backup = sub.add_parser("backup")
    backup.add_argument("destination", type=Path)
    backup.add_argument("--offline-confirmed", action="store_true", required=True)
    journal = sub.add_parser("journal-mode")
    journal.add_argument("mode", choices=["delete", "wal"])
    journal.add_argument("--offline-confirmed", action="store_true", required=True)
    journal.add_argument("--local-filesystem-confirmed", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "journal-mode" and args.mode == "wal" and not args.local_filesystem_confirmed:
        parser.error("WAL 仅用于同机、本地文件系统；请确认 --local-filesystem-confirmed")

    root = args.workspace_root or Settings.from_project().workspace_root
    try:
        database = _workspace_store_path(root)
        if args.command == "status":
            result = database_status(database)
        elif args.command == "backup":
            result = backup_database(database, args.destination)
        else:
            result = {"journal_mode": set_journal_mode(database, args.mode)}
    except (OSError, sqlite3.Error, RunStoreError, ValueError) as error:
        parser.exit(1, f"Run Store 维护失败：{error}\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
