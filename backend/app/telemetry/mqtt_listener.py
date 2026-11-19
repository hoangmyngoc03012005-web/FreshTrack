"""MQTT transport for temperature records (FR09). Subscribes to <topic prefix><ma_xe>.

The broker requires a username and password (NFR03, TC38). Connection loss is handled by
paho's automatic reconnect; the current state is exposed for the monitoring page.

FR12 Phase 2: with a persistent session (clean_session=False and a fixed client id) the broker
keeps the subscription and queues QoS 1 messages while the backend is disconnected. paho sends
the PUBACK only after on_message returns, i.e. after ingest() has committed the reading, so a
message is redelivered if the backend stops before that; intake stores it once (duplicates are
recognised). Readings that hit a system error in ingest() are acknowledged without being stored
(kept in telemetry_errors.jsonl), so this is not a zero-loss guarantee.
"""
import json
import logging
from datetime import UTC, datetime

import paho.mqtt.client as mqtt

from app.db import SessionLocal
from app.telemetry.ingest import Outcome, Reason, Result, _system_error, ingest, reject

TOPIC_PREFIX = "freshtrack/temperature/"  # real data
DEMO_TOPIC_PREFIX = "freshtrack-demo/temperature/"  # demo copy (FR12 Phase 2, M1)
logger = logging.getLogger("freshtrack.mqtt")


class MqttListener:
    def __init__(
        self, host: str, port: int, username: str, password: str,
        client_id: str = "freshtrack-backend", topic_prefix: str = TOPIC_PREFIX,
        persistent_session: bool = False, reconnect_max_seconds: int = 30,
    ):
        self.host, self.port, self.topic_prefix = host, port, topic_prefix
        self.status = {"enabled": True, "connected": False, "last_error": None, "last_message_at": None, "accepted": 0, "rejected": 0,
                       "errors": 0, "last_system_error": None,
                       "topic_prefix": topic_prefix, "client_id": client_id, "persistent_session": persistent_session}
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, clean_session=not persistent_session)
        self._client.username_pw_set(username, password)
        self._client.reconnect_delay_set(min_delay=1, max_delay=reconnect_max_seconds)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = lambda _client, _userdata, message: self.handle(message.topic, message.payload)

    def start(self) -> None:
        self._client.connect_async(self.host, self.port, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def _on_connect(self, client, _userdata, _flags, reason, _properties) -> None:
        if reason.is_failure:
            self.status.update(connected=False, last_error=f"Broker từ chối kết nối: {reason}")
            return
        self.status.update(connected=True, last_error=None)
        client.subscribe(self.topic_prefix + "+", qos=1)

    def _on_disconnect(self, _client, _userdata, _flags, reason, _properties) -> None:
        self.status["connected"] = False
        if reason.is_failure:
            self.status["last_error"] = f"Mất kết nối broker: {reason}"
            logger.warning("MQTT disconnected: %s", reason)

    def handle(self, topic: str, raw: bytes) -> Outcome:
        """Never raises: an exception escaping a paho callback can stop the network loop thread."""
        try:
            outcome = self._handle(topic, raw)
        except Exception as error:  # noqa: BLE001 - e.g. the database cannot be opened at all
            logger.exception("Unexpected error while handling an MQTT message")
            outcome = _system_error(raw.decode("utf-8", errors="replace"), "mqtt", error)
        if outcome.result is Result.ERROR:
            self.status["errors"] += 1
            self.status["last_system_error"] = outcome.detail
        else:
            self.status["rejected" if outcome.result is Result.REJECTED else "accepted"] += 1
        return outcome

    def _handle(self, topic: str, raw: bytes) -> Outcome:
        self.status["last_message_at"] = datetime.now(UTC).isoformat()
        text = raw.decode("utf-8", errors="replace")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            outcome = reject(text, "mqtt", Reason.BAD_FORMAT, "Nội dung tin MQTT không phải JSON.")
        else:
            topic_vehicle = topic.removeprefix(self.topic_prefix)
            if isinstance(payload, dict) and payload.get("ma_xe") not in (None, topic_vehicle):
                outcome = reject(payload, "mqtt", Reason.BAD_FORMAT,
                                 f"Mã xe trong bản ghi ({payload.get('ma_xe')}) khác mã xe trên chủ đề ({topic_vehicle}).")
            else:
                with SessionLocal() as db:
                    outcome = ingest(db, payload, "mqtt")
        return outcome
