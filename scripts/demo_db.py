"""Separate SQLite database for demos, so simulated Warning/Critical data never reaches the real one.

The copy is made with the SQLite backup API from the real database opened READ-ONLY (mode=ro), so the
source is never written and data still in its WAL file is included (no raw file copy).

Location: %LOCALAPPDATA%\\FreshTrack\\demo\\freshtrack-demo.db (outside the project folder).

Usage:  python scripts/demo_db.py prepare [--reset]   create the copy if missing (--reset: replace it)
        python scripts/demo_db.py path                  print the demo database path
        python scripts/demo_db.py is-demo PATH          exit 0 only if PATH is the demo database
"""
import argparse
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REAL_DB = ROOT / "database" / "freshtrack.db"


def demo_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "FreshTrack" / "demo" / "freshtrack-demo.db"


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def is_demo(path: Path) -> bool:
    return _same(path, demo_path()) and not _same(path, REAL_DB)


def prepare(reset: bool, source: Path = REAL_DB, target: Path | None = None) -> tuple[Path, str]:
    target = target or demo_path()
    if _same(source, target):
        raise SystemExit("Từ chối: CSDL demo trùng với CSDL thật.")
    if target.exists() and not reset:
        return target, "dùng lại CSDL demo đã có"
    if not source.exists():
        raise SystemExit(f"Không tìm thấy CSDL nguồn {source}.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(temporary)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if check != "ok":
        temporary.unlink(missing_ok=True)
        raise SystemExit(f"Bản sao không toàn vẹn ({check}); không dùng.")
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    os.replace(temporary, target)
    return target, f"tạo bản sao mới từ CSDL thật lúc {datetime.now():%H:%M:%S %d/%m/%Y}"


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--reset", action="store_true")
    sub.add_parser("path")
    c = sub.add_parser("is-demo")
    c.add_argument("path", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "path":
        print(demo_path())
        return 0
    if args.command == "is-demo":
        return 0 if is_demo(args.path) else 1
    path, action = prepare(args.reset)
    print(f"CSDL demo: {path} ({action})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
