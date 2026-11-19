"""Background check for BRULE08 escalation (boundary timer of BPMN QT2, Data Dictionary 5.2.6).

Runs inside the backend process (no external scheduler or paid service). State lives only in D7,
so a restart loses nothing: the check runs once at startup and then every few seconds, and an
alert already reported is never reported again (escalated_at is written once).
"""
import asyncio
import logging

from app.alerts.service import escalate_overdue
from app.db import SessionLocal

logger = logging.getLogger("freshtrack.alerts")


def check_once() -> list[str]:
    with SessionLocal() as db:
        codes = escalate_overdue(db)
    for code in codes:
        logger.warning("Critical alert %s not acknowledged within 10 minutes: reported to the Operations manager", code)
    return codes


async def run_forever(interval_seconds: int) -> None:
    while True:
        try:
            await asyncio.to_thread(check_once)
        except Exception:  # noqa: BLE001 - keep checking; the error is in the backend log
            logger.exception("Escalation check failed")
        await asyncio.sleep(interval_seconds)
