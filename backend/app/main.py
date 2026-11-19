import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.alerts import escalation
from app.alerts.router import router as alerts_router
from app.auth.router import router as auth_router
from app.auth.users_router import router as users_router
from app.dashboard.router import router as dashboard_router
from app.driver.router import router as driver_router
from app.history.router import router as history_router
from app.config import settings
from app.db import engine
from app.distribution.router import router as distribution_router
from app.evaluation.router import router as evaluation_router
from app.routing.router import router as routing_router
from app.routing.router import trips_router
from app.startup import init_database
from app.telemetry.device_auth import device_key
from app.telemetry import no_data
from app.telemetry.mqtt_listener import MqttListener
from app.telemetry.router import router as telemetry_router


@asynccontextmanager
async def lifespan(app_: FastAPI) -> AsyncIterator[None]:
    init_database()
    device_key()  # create database/.device_key now, so the simulator can read it before any request
    listener = None
    if settings.mqtt_enabled:
        listener = MqttListener(
            settings.mqtt_host, settings.mqtt_port, settings.mqtt_username, settings.mqtt_password,
            client_id=settings.mqtt_client_id, topic_prefix=settings.mqtt_topic_prefix,
            persistent_session=settings.mqtt_persistent_session, reconnect_max_seconds=settings.mqtt_reconnect_max_seconds,
        )
        listener.start()
    app_.state.mqtt = listener
    tasks = []
    if settings.alert_escalation_enabled:
        tasks.append(asyncio.create_task(escalation.run_forever(settings.alert_escalation_interval_seconds)))
    if settings.no_data_check_enabled:
        tasks.append(asyncio.create_task(no_data.run_forever(
            settings.no_data_check_interval_seconds, settings.no_data_startup_grace_seconds)))
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    if listener:
        listener.stop()


app = FastAPI(title="FreshTrack API", version="0.11.4", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(distribution_router)
app.include_router(routing_router)
app.include_router(trips_router)
app.include_router(evaluation_router)
app.include_router(telemetry_router)
app.include_router(alerts_router)
app.include_router(dashboard_router)
app.include_router(history_router)
app.include_router(driver_router)


@app.get("/api/health")
def health() -> dict:
    with engine.connect() as connection:
        foreign_keys = connection.exec_driver_sql("PRAGMA foreign_keys").scalar()
    return {"status": "ok", "database": "sqlite", "foreign_keys": bool(foreign_keys)}
