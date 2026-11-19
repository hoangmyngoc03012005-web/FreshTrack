"""Loads the simulated sample files through the same import used by the UI (AC 01-1)."""
from sqlalchemy import select

from app.config import PROJECT_ROOT
from app.db import SessionLocal
from app.distribution.csv_import import ImportKind, import_csv
from app.distribution.models import Store, Vehicle, Warehouse

SAMPLE_DIR = PROJECT_ROOT / "database" / "du_lieu_mau"
SAMPLE_FILES = [
    (ImportKind.LOCATIONS, "kho_cua_hang.csv"),
    (ImportKind.VEHICLES, "xe.csv"),
    (ImportKind.DEMANDS, "nhu_cau.csv"),
]


def seed_distribution() -> None:
    with SessionLocal() as db:
        if any(db.scalar(select(model).limit(1)) for model in (Warehouse, Store, Vehicle)):
            return
        for kind, name in SAMPLE_FILES:
            path = SAMPLE_DIR / name
            if not path.exists():
                continue
            result = import_csv(db, kind, path.read_bytes())
            if result.rejected:
                raise RuntimeError(f"Sample file {name} has invalid rows: {result.rejected}")
