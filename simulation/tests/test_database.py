"""SQLite temporal y MQTT simulado; nunca se abre data/telemetry.db del proyecto."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import paho.mqtt.client as mqtt
import pytest

from telemetry.database import (
    COLUMNS, CREATE_TABLE_SQL, DEFAULT_DATABASE_PATH, REAL_FIELDS, TelemetryDatabase,
)
from telemetry import mqtt_subscriber as subscriber_module
from telemetry.mqtt_subscriber import MQTTSubscriber


TOPIC = "application/simulation/device/0000000000000001/event/up"


@pytest.fixture
def message():
    return {
        "node_id": "0000000000000001", "position": "P1", "sequence": 1,
        "position_sequence": 1, "timestamp": "2030-01-01T08:30:00-05:00",
        "distance_m": 257.1878, "spreading_factor": 7, "tx_power_dbm": 14.0,
        "rssi_dbm": -68.25, "snr_db": 54.78, "received": False,
        "frequency_mhz": 917.5, "fspl_db": 79.89713,
        "deterministic_power_dbm": -65.89713, "shadowing_db": -2.35287,
        "noise_dbm": -123.03, "receiver_sensitivity_dbm": -66.1,
        "snr_threshold_db": 56.9, "rssi_margin_db": -2.15, "snr_margin_db": -2.12,
        "soil_moisture_percent": None, "soil_temperature_c": None,
    }


@pytest.fixture
def database(tmp_path):
    with TelemetryDatabase(tmp_path / "telemetry.db") as db:
        yield db


def make_client():
    client = Mock(spec=mqtt.Client)
    client.connect.return_value = 0
    client.disconnect.return_value = 0
    client.loop_stop.return_value = 0

    def subscribe(topic, qos):
        client.on_subscribe(client, None, 1, [qos], None)
        return 0, 1

    def start():
        client.on_connect(client, None, {}, 0, None)
        return 0

    client.subscribe.side_effect = subscribe
    client.loop_start.side_effect = start
    return client


def test_table_schema_and_empty_queries(database):
    with sqlite3.connect(database.path) as connection:
        columns = {row[1]: row for row in connection.execute("PRAGMA table_info(telemetry)")}
        assert set(columns) == {"id", *COLUMNS}
        assert columns["id"][5] == 1
        for field in ("node_id", "position", "sequence", "position_sequence", "timestamp", "received"):
            assert columns[field][3] == 1
        sql = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = ? AND name = ?", ("table", "telemetry")
        ).fetchone()[0]
        assert "AUTOINCREMENT" in sql
    assert database.count_records() == 0
    assert database.get_records_by_position("P1") == []
    assert database.get_last_record() is None


def test_insert_read_all_fields_and_processing_metadata(database, message):
    processed = datetime(2031, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert database.insert_message(message, mqtt_topic=TOPIC, received_at=processed) is True
    row = database.get_last_record()
    assert row["id"] == 1
    for field, value in message.items():
        assert row[field] == (int(value) if field == "received" else value)
    assert row["received"] == 0 and type(row["received"]) is int
    assert row["mqtt_topic"] == TOPIC
    assert row["received_at"] == processed.isoformat()
    assert database.get_records_by_position("P1") == [row]


@pytest.mark.parametrize("received, expected", [(True, 1), (False, 0), (1, 1), (0, 0)])
def test_received_is_stored_as_integer(database, message, received, expected):
    database.insert_message({**message, "received": received})
    value = database.get_last_record()["received"]
    assert type(value) is int and value == expected


def test_missing_optional_values_become_null(database, message):
    required = {key: message[key] for key in (
        "node_id", "position", "sequence", "position_sequence", "timestamp", "received"
    )}
    database.insert_message(required)
    row = database.get_last_record()
    assert all(row[field] is None for field in REAL_FIELDS)
    assert row["spreading_factor"] is None
    assert row["mqtt_topic"] is None


def test_sensor_values_preserved(database, message):
    database.insert_message({**message, "soil_moisture_percent": 42.5, "soil_temperature_c": 24.0})
    row = database.get_last_record()
    assert row["soil_moisture_percent"] == 42.5
    assert row["soil_temperature_c"] == 24.0


def test_duplicate_keeps_original_row_and_metadata(database, message):
    database.insert_message(message, mqtt_topic=TOPIC)
    original = database.get_last_record()
    assert database.insert_message({**message, "rssi_dbm": -40}, mqtt_topic="other/topic") is False
    assert database.count_records() == 1
    assert database.get_last_record() == original


@pytest.mark.parametrize(
    "changes", [{"node_id": "another-node"}, {"sequence": 2}, {"timestamp": "2030-01-02T08:30:00-05:00"}]
)
def test_distinct_identity_can_be_stored(database, message, changes):
    database.insert_message(message)
    assert database.insert_message({**message, **changes}) is True
    assert database.count_records() == 2


def test_total_by_position_and_last_inserted(database, message):
    for sequence, position in [(1, "P1"), (2, "P2"), (3, "P1")]:
        database.insert_message({**message, "sequence": sequence, "position": position})
    assert database.count_records() == 3
    assert [row["sequence"] for row in database.get_records_by_position("P1")] == [1, 3]
    assert len(database.get_records_by_position("P2")) == 1
    assert database.get_last_record()["sequence"] == 3


def test_persistence_close_and_reopen(tmp_path, message):
    path = tmp_path / "nested" / "telemetry.db"
    db = TelemetryDatabase(path)
    db.insert_message(message)
    original = db.get_last_record()
    db.close()
    db.close()
    with pytest.raises(RuntimeError, match="cerrada"):
        db.count_records()
    with TelemetryDatabase(path) as reopened:
        assert reopened.count_records() == 1
        assert reopened.get_last_record() == original
        assert reopened.insert_message(message) is False
        reopened.create_table()  # Inicialización idempotente.


def test_default_path_only_under_temporary_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert str(DEFAULT_DATABASE_PATH).replace("\\", "/") == "data/telemetry.db"
    with TelemetryDatabase() as db:
        assert db.path.resolve() == tmp_path / "data" / "telemetry.db"


def test_existing_unrelated_table_and_rows_preserved(tmp_path, message):
    path = tmp_path / "existing.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE prueba (id INTEGER PRIMARY KEY, mensaje TEXT)")
        connection.execute("INSERT INTO prueba VALUES (?, ?)", (1, "conservar"))
    with TelemetryDatabase(path) as db:
        db.insert_message(message)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT * FROM prueba").fetchall() == [(1, "conservar")]


def test_incompatible_existing_telemetry_not_destroyed(tmp_path):
    path = tmp_path / "existing.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE telemetry (old_value TEXT)")
        connection.execute("INSERT INTO telemetry VALUES (?)", ("conservar",))
    with pytest.raises(ValueError, match="incompatible"):
        TelemetryDatabase(path)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT * FROM telemetry").fetchall() == [("conservar",)]


def test_historical_duplicates_are_not_deleted_automatically(tmp_path, message):
    path = tmp_path / "duplicates.db"
    with sqlite3.connect(path) as connection:
        connection.execute(CREATE_TABLE_SQL)
        for _ in range(2):
            connection.execute(
                """INSERT INTO telemetry
                (node_id, position, sequence, position_sequence, timestamp, received)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (message["node_id"], "P1", 1, 1, message["timestamp"], 0),
            )
    with pytest.raises(sqlite3.IntegrityError):
        TelemetryDatabase(path)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 2


@pytest.mark.parametrize("field", [
    "node_id", "position", "sequence", "position_sequence", "timestamp", "received"
])
def test_missing_required_fields_rejected(database, message, field):
    invalid = dict(message)
    del invalid[field]
    with pytest.raises(ValueError, match=field):
        database.insert_message(invalid)
    assert database.count_records() == 0


@pytest.mark.parametrize("field", REAL_FIELDS)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_numeric_payload_rejected(database, message, field, value):
    with pytest.raises(ValueError, match=field):
        database.insert_message({**message, field: value})
    assert database.count_records() == 0


@pytest.mark.parametrize(
    "field,value",
    [("node_id", ""), ("position", None), ("sequence", True), ("sequence", 0),
     ("sequence", 2**63), ("position_sequence", "1"), ("timestamp", "not-a-date"),
     ("timestamp", "2030-01-01"), ("timestamp", "2030-02-30T00:00:00"),
     ("received", "false"), ("received", 2), ("received", 1.0),
     ("spreading_factor", 13), ("spreading_factor", 7.0), ("rssi_dbm", "-110"),
     ("snr_db", True), ("distance_m", -1), ("frequency_mhz", 0),
     ("soil_moisture_percent", 101)],
)
def test_invalid_payload_field_rejected_without_writes(database, message, field, value):
    with pytest.raises((TypeError, ValueError)):
        database.insert_message({**message, field: value})
    assert database.count_records() == 0


@pytest.mark.parametrize("payload", [None, [], "{}", 1])
def test_payload_must_be_dictionary(database, payload):
    with pytest.raises(TypeError):
        database.insert_message(payload)


def test_metadata_is_local_not_taken_from_json(database, message):
    before = datetime.now(timezone.utc)
    database.insert_message(
        {**message, "received_at": "1900-01-01T00:00:00", "mqtt_topic": "spoofed"}, mqtt_topic=TOPIC
    )
    row = database.get_last_record()
    assert row["mqtt_topic"] == TOPIC
    assert before <= datetime.fromisoformat(row["received_at"]) <= datetime.now(timezone.utc)


def test_parameterized_queries_preserve_sql_looking_values(database, message):
    value = "x'); DROP TABLE telemetry; --"
    database.insert_message({**message, "node_id": value, "position": value}, mqtt_topic=value)
    row = database.get_records_by_position(value)[0]
    assert row["node_id"] == value and row["mqtt_topic"] == value
    assert database.count_records() == 1


def test_connection_safe_across_threads_and_duplicate_race(database, message):
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: database.insert_message(message), range(12)))
    assert sum(outcomes) == 1
    assert database.count_records() == 1


def test_callback_confirms_after_commit_and_keeps_actual_topic(database, message):
    def confirm(data):
        with sqlite3.connect(database.path) as reader:
            assert reader.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 1
        assert data == message

    callback = Mock(side_effect=confirm)
    subscriber = MQTTSubscriber(callback, database=database, client=make_client())
    before = datetime.now(timezone.utc)
    subscriber.process_payload(json.dumps(message).encode(), mqtt_topic=TOPIC)
    callback.assert_called_once_with(message)
    assert subscriber.processed_count == 1
    row = database.get_last_record()
    assert row["mqtt_topic"] == TOPIC
    assert before <= datetime.fromisoformat(row["received_at"]) <= datetime.now(timezone.utc)


def test_invalid_json_or_schema_does_not_count_and_next_message_works(database, message):
    client, callback = make_client(), Mock()
    subscriber = MQTTSubscriber(callback, database=database, client=client, max_messages=1)
    for payload in (b"{", b"{}", b'{"x":NaN}'):
        client.on_message(client, None, SimpleNamespace(payload=payload, topic=TOPIC))
        assert subscriber.processed_count == 0 and database.count_records() == 0
        assert not subscriber.completed.is_set()
    callback.assert_not_called()
    client.on_message(client, None, SimpleNamespace(payload=json.dumps(message).encode(), topic=TOPIC))
    assert subscriber.processed_count == 1 and subscriber.completed.is_set()
    assert database.count_records() == 1


def test_duplicate_messages_count_toward_limit_without_duplicate_rows(database, message):
    callback = Mock()
    subscriber = MQTTSubscriber(callback, database=database, client=make_client(), max_messages=2)
    payload = json.dumps(message).encode()
    subscriber.process_payload(payload, mqtt_topic=TOPIC)
    subscriber.process_payload(payload, mqtt_topic=TOPIC)
    assert database.count_records() == 1
    assert subscriber.processed_count == 2 and subscriber.completed.is_set()
    assert subscriber.process_payload(payload, mqtt_topic=TOPIC) is None
    assert callback.call_count == 2


def test_576_messages_are_persisted_and_limit_blocks_extra_event(database, message):
    subscriber = MQTTSubscriber(Mock(), database=database, client=make_client(), max_messages=576)
    for sequence in range(1, 578):
        data = {
            **message, "sequence": sequence, "position": f"P{(sequence - 1) // 96 + 1}",
            "position_sequence": (sequence - 1) % 96 + 1, "received": sequence % 2 == 0,
        }
        subscriber.process_payload(json.dumps(data).encode(), mqtt_topic=TOPIC)
    assert database.count_records() == 576
    assert subscriber.processed_count == 576 and subscriber.completed.is_set()
    for i in range(1, 7):
        rows = database.get_records_by_position(f"P{i}")
        assert len(rows) == 96
        assert sum(row["received"] for row in rows) == 48


def test_write_failure_is_not_confirmed(database, message):
    callback = Mock()
    subscriber = MQTTSubscriber(callback, database=database, client=make_client(), max_messages=1)
    database.close()
    with pytest.raises(RuntimeError, match="cerrada"):
        subscriber.process_payload(json.dumps(message).encode(), mqtt_topic=TOPIC)
    assert subscriber.processed_count == 0 and not subscriber.completed.is_set()
    callback.assert_not_called()


def test_callback_failure_can_retry_idempotently(database, message):
    callback = Mock(side_effect=[RuntimeError("failed"), None])
    subscriber = MQTTSubscriber(callback, database=database, client=make_client(), max_messages=1)
    payload = json.dumps(message).encode()
    with pytest.raises(RuntimeError):
        subscriber.process_payload(payload, mqtt_topic=TOPIC)
    assert subscriber.processed_count == 0 and database.count_records() == 1
    subscriber.process_payload(payload, mqtt_topic=TOPIC)
    assert subscriber.completed.is_set() and database.count_records() == 1


@pytest.mark.parametrize("value,error", [(0, ValueError), (-1, ValueError), (True, TypeError), (1.5, TypeError)])
def test_invalid_max_messages(value, error):
    with pytest.raises(error, match="max_messages"):
        MQTTSubscriber(Mock(), max_messages=value, client=make_client())


def test_cli_max_messages_commits_and_closes_mqtt_before_database(tmp_path, message, monkeypatch, capsys):
    path = tmp_path / "cli.db"
    client = make_client()
    captured = {}
    original_class = MQTTSubscriber

    def factory(callback, **kwargs):
        subscriber = original_class(callback, client=client, **kwargs)
        captured["subscriber"] = subscriber

        def start():
            client.on_connect(client, None, {}, 0, None)
            for sequence in range(1, 5):
                payload = json.dumps({**message, "sequence": sequence}).encode()
                client.on_message(client, None, SimpleNamespace(payload=payload, topic=TOPIC))
            return 0

        def stop():
            assert subscriber.database.count_records() == 2
            return 0

        client.loop_start.side_effect = start
        client.loop_stop.side_effect = stop
        return subscriber

    monkeypatch.setattr(subscriber_module, "MQTTSubscriber", factory)
    monkeypatch.setattr(subscriber_module, "sleep", Mock(side_effect=AssertionError("No espera")))
    assert subscriber_module.main(["--database", str(path), "--max-messages", "2"]) == 0
    assert "Procesados 2 mensajes" in capsys.readouterr().out
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()
    with pytest.raises(RuntimeError, match="cerrada"):
        captured["subscriber"].database.count_records()
    with TelemetryDatabase(path) as reopened:
        assert reopened.count_records() == 2
        assert reopened.get_last_record()["mqtt_topic"] == TOPIC


def test_cli_connect_error_closes_database(tmp_path, monkeypatch):
    path = tmp_path / "failed-cli.db"
    client = make_client()
    client.connect.side_effect = OSError("no broker")
    captured = {}

    def factory(callback, **kwargs):
        captured["database"] = kwargs["database"]
        return MQTTSubscriber(callback, client=client, **kwargs)

    monkeypatch.setattr(subscriber_module, "MQTTSubscriber", factory)
    with pytest.raises(OSError, match="broker"):
        subscriber_module.main(["--database", str(path)])
    with pytest.raises(RuntimeError, match="cerrada"):
        captured["database"].count_records()


def test_cli_invalid_limit_does_not_create_database(tmp_path):
    path = tmp_path / "must-not-exist.db"
    with pytest.raises(SystemExit):
        subscriber_module.main(["--database", str(path), "--max-messages", "0"])
    assert not path.exists()

