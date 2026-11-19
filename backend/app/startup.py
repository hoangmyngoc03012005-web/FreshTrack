"""Creates missing tables and loads demo data. Existing rows are never overwritten."""
import logging

from app import migrations
from app.alerts import models as _alert_models  # noqa: F401
from app.alerts.service import escalate_overdue
from app.auth import models as _auth_models  # noqa: F401  (registers tables)
from app.auth.seed import seed_demo_users
from app.db import Base, SessionLocal, engine
from app.distribution import models as _distribution_models  # noqa: F401
from app.distribution.seed import seed_distribution
from app.evaluation import models as _evaluation_models  # noqa: F401
from app.routing import models as _routing_models  # noqa: F401
from app.telemetry import classification
from app.telemetry import models as _telemetry_models  # noqa: F401

logger = logging.getLogger("freshtrack.startup")


def init_database() -> None:
    Base.metadata.create_all(engine)
    for change in migrations.upgrade(engine):
        logger.warning("Database upgraded: %s", change)
    seed_demo_users()
    seed_distribution()
    with SessionLocal() as db:
        # D9 preload, then status for readings stored before FR10 (only the derived columns).
        if classification.seed_thresholds(db):
            logger.warning("Loaded BRULE05 temperature thresholds into D9")
        for trip, count in classification.backfill(db).items():
            logger.warning("Classified %d existing temperature readings of trip %s", count, trip)
        # BRULE08: alerts that became overdue while the backend was stopped are reported now, once.
        for code in escalate_overdue(db):
            logger.warning("Critical alert %s overdue at startup: reported to the Operations manager", code)
