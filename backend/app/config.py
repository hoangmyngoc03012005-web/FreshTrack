from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "database" / "freshtrack.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FRESHTRACK_",
        # mqtt/credentials.env is written by scripts/setup-mqtt.ps1.
        env_file=(PROJECT_ROOT / ".env", PROJECT_ROOT / "mqtt" / "credentials.env"),
        extra="ignore",
    )

    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    jwt_secret: str = ""
    session_hours: int = 8
    cookie_secure: bool = False  # Turned on with HTTPS in Step 10.
    solver_time_limit_seconds: int = 10  # NFR01: must stay at or below 30 seconds.

    # Temperature intake (FR09). The HTTP route authenticates devices with this key; when empty,
    # a random key is generated once in database/.device_key.
    device_api_key: str = ""
    telemetry_log_path: str = str(PROJECT_ROOT / "logs" / "telemetry_rejected.jsonl")
    mqtt_enabled: bool = False
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1884
    mqtt_username: str = ""
    mqtt_password: str = ""
    # FR12 Phase 2 (M1, M3). The real database listens on the real topic with its own client id;
    # scripts\dev-lib.ps1 sets the demo topic and demo client id when the backend runs on the demo
    # copy, so a persistent session of one can never receive (or queue) messages of the other.
    mqtt_topic_prefix: str = "freshtrack/temperature/"
    mqtt_client_id: str = "freshtrack-backend-real"
    mqtt_persistent_session: bool = True  # QoS 1 messages wait in the broker while the backend is away
    mqtt_reconnect_max_seconds: int = 10

    # BRULE08 escalation check (FR13). Runs in the backend process; the tests turn it off and call
    # the check directly with a fixed clock.
    alert_escalation_enabled: bool = True
    alert_escalation_interval_seconds: int = 15

    # FR12 No Data timer (P4.3, BRULE06): runs in the backend process every 15 s; the first check
    # waits about one sampling cycle after startup. The tests call the check directly with a fixed clock.
    no_data_check_enabled: bool = True
    no_data_check_interval_seconds: int = 15
    no_data_startup_grace_seconds: int = 60


settings = Settings()
