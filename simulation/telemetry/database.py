"""Persistencia SQLite de eventos de simulación, usando solo biblioteca estándar.

Se conservan tanto received=True como received=False. En una red LoRaWAN
física, un paquete perdido por radio no llega a ChirpStack/MQTT; su pérdida
deberá inferirse posteriormente mediante los números de secuencia.

No se borran registros ni tablas existentes. La identidad de un evento es
(node_id, sequence, timestamp); una repetición no sobrescribe el original.
"""

from datetime import datetime, timezone
from math import isfinite
from numbers import Real
from pathlib import Path
import sqlite3
from threading import RLock

DEFAULT_DATABASE_PATH = Path("data/telemetry.db")
REAL_FIELDS = (
    "distance_m", "tx_power_dbm", "rssi_dbm", "snr_db", "frequency_mhz",
    "fspl_db", "deterministic_power_dbm", "shadowing_db", "noise_dbm",
    "receiver_sensitivity_dbm", "snr_threshold_db", "rssi_margin_db",
    "snr_margin_db", "soil_moisture_percent", "soil_temperature_c",
)
COLUMNS = (
    "node_id", "position", "sequence", "position_sequence", "timestamp",
    "distance_m", "spreading_factor", "tx_power_dbm", "rssi_dbm", "snr_db",
    "received", "frequency_mhz", "fspl_db", "deterministic_power_dbm",
    "shadowing_db", "noise_dbm", "receiver_sensitivity_dbm", "snr_threshold_db",
    "rssi_margin_db", "snr_margin_db", "soil_moisture_percent",
    "soil_temperature_c", "mqtt_topic", "received_at",
)
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id TEXT NOT NULL,
    position TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    position_sequence INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    distance_m REAL,
    spreading_factor INTEGER,
    tx_power_dbm REAL,
    rssi_dbm REAL,
    snr_db REAL,
    received INTEGER NOT NULL CHECK (received IN (0, 1)),
    frequency_mhz REAL,
    fspl_db REAL,
    deterministic_power_dbm REAL,
    shadowing_db REAL,
    noise_dbm REAL,
    receiver_sensitivity_dbm REAL,
    snr_threshold_db REAL,
    rssi_margin_db REAL,
    snr_margin_db REAL,
    soil_moisture_percent REAL,
    soil_temperature_c REAL,
    mqtt_topic TEXT,
    received_at TEXT
)
"""
INSERT_SQL = """
INSERT INTO telemetry (
    node_id, position, sequence, position_sequence, timestamp,
    distance_m, spreading_factor, tx_power_dbm, rssi_dbm, snr_db,
    received, frequency_mhz, fspl_db, deterministic_power_dbm,
    shadowing_db, noise_dbm, receiver_sensitivity_dbm, snr_threshold_db,
    rssi_margin_db, snr_margin_db, soil_moisture_percent,
    soil_temperature_c, mqtt_topic, received_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(node_id, sequence, timestamp) DO NOTHING
"""


def _text(name, value):
    if not isinstance(value, str):
        raise TypeError(f"{name} debe ser texto.")
    if not value.strip() or "\x00" in value:
        raise ValueError(f"{name} no puede estar vacío ni contener NUL.")


def validate_message(message: dict) -> dict:
    """Valida los campos conocidos y devuelve una copia lista para SQLite.

    Exige los seis campos NOT NULL. Los campos numéricos opcionales ausentes
    se convierten a NULL. Campos adicionales del JSON se ignoran.
    timestamp conserva exactamente su texto ISO 8601 para deduplicación.
    """
    if not isinstance(message, dict):
        raise TypeError("message debe ser un diccionario.")
    required = ("node_id", "position", "sequence", "position_sequence", "timestamp", "received")
    missing = [field for field in required if field not in message]
    if missing:
        raise ValueError(f"Faltan campos obligatorios: {', '.join(missing)}.")
    data = {field: message.get(field) for field in COLUMNS}
    for field in ("node_id", "position", "timestamp"):
        _text(field, data[field])
    try:
        if "T" not in data["timestamp"]:
            raise ValueError("Se requiere fecha y hora separadas por T.")
        datetime.fromisoformat(data["timestamp"])
    except ValueError as exc:
        raise ValueError("timestamp debe ser una fecha y hora ISO 8601 válida.") from exc
    for field in ("sequence", "position_sequence"):
        value = data[field]
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{field} debe ser entero.")
        if not 1 <= value <= 2**63 - 1:
            raise ValueError(f"{field} debe ser positivo y caber en INTEGER de SQLite.")
    received = data["received"]
    if not isinstance(received, (bool, int)) or received not in (0, 1):
        raise ValueError("received debe ser booleano o entero 0/1.")
    data["received"] = int(received)
    sf = data["spreading_factor"]
    if sf is not None:
        if isinstance(sf, bool) or not isinstance(sf, int):
            raise TypeError("spreading_factor debe ser entero.")
        if not 7 <= sf <= 12:
            raise ValueError("spreading_factor debe estar entre 7 y 12.")
    for field in REAL_FIELDS:
        value = data[field]
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise TypeError(f"{field} debe ser un número real o None.")
            try:
                finite = isfinite(value)
            except OverflowError:
                finite = False
            if not finite:
                raise ValueError(f"{field} debe ser finito.")
            data[field] = float(value)
    for field in ("distance_m", "frequency_mhz"):
        if data[field] is not None and data[field] <= 0:
            raise ValueError(f"{field} debe ser positivo.")
    moisture = data["soil_moisture_percent"]
    if moisture is not None and not 0 <= moisture <= 100:
        raise ValueError("soil_moisture_percent debe estar entre 0 y 100.")
    return data


class TelemetryDatabase:
    """Conexión inicializada automáticamente y utilizable como context manager.

    La ruta por defecto es data/telemetry.db, relativa al directorio de ejecución.
    Un bloqueo serializa TODO acceso a la conexión compartida con el hilo MQTT.
    Cada inserción se confirma en su propia transacción antes de devolver éxito.
    """

    def __init__(self, path=DEFAULT_DATABASE_PATH):
        if not isinstance(path, (str, Path)):
            raise TypeError("path debe ser una ruta str o Path.")
        if isinstance(path, str) and not path.strip():
            raise ValueError("path no puede estar vacío.")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._closed = False
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        try:
            self.create_table()
        except BaseException:
            self.close()
            raise

    def _ensure_open(self):
        if self._closed:
            raise RuntimeError("La conexión SQLite está cerrada.")

    def create_table(self) -> None:
        """Añade únicamente telemetry y su índice; nunca reconstruye otras tablas.

        Si una tabla telemetry preexistente tiene esquema incompatible o
        duplicados históricos, falla sin borrarlos ni migrarlos automáticamente.
        """
        with self._lock:
            self._ensure_open()
            with self._connection:
                self._connection.execute("BEGIN IMMEDIATE")
                self._connection.execute(CREATE_TABLE_SQL)
                columns = {row["name"] for row in self._connection.execute("PRAGMA table_info(telemetry)")}
                if not set(("id", *COLUMNS)).issubset(columns):
                    raise ValueError("La tabla telemetry existente tiene un esquema incompatible.")
                self._connection.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS ux_telemetry_packet
                    ON telemetry(node_id, sequence, timestamp)
                """)
                indexes = self._connection.execute("PRAGMA index_list(telemetry)").fetchall()
                index_columns = [
                    row["name"] for row in self._connection.execute("PRAGMA index_info(ux_telemetry_packet)")
                ]
                if not any(row["name"] == "ux_telemetry_packet" and row["unique"] for row in indexes):
                    raise ValueError("El índice ux_telemetry_packet existente es incompatible.")
                if index_columns != ["node_id", "sequence", "timestamp"]:
                    raise ValueError("El índice ux_telemetry_packet existente es incompatible.")

    def insert_message(self, message: dict, *, mqtt_topic=None, received_at=None) -> bool:
        """Inserta y confirma; True indica fila nueva, False indica duplicado.

        received_at corresponde al procesamiento, no al timestamp simulado.
        Por defecto se genera en UTC. El caller puede suministrar un datetime.
        El topic y received_at del JSON no sustituyen estos metadatos locales.
        """
        data = validate_message(message)
        if mqtt_topic is not None:
            _text("mqtt_topic", mqtt_topic)
        if received_at is None:
            received_at = datetime.now(timezone.utc)
        if not isinstance(received_at, datetime):
            raise TypeError("received_at debe ser datetime.")
        data["mqtt_topic"] = mqtt_topic
        data["received_at"] = received_at.isoformat()
        with self._lock:
            self._ensure_open()
            with self._connection:
                cursor = self._connection.execute(INSERT_SQL, tuple(data[field] for field in COLUMNS))
                inserted = cursor.rowcount == 1
            return inserted

    def count_records(self) -> int:
        with self._lock:
            self._ensure_open()
            return self._connection.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]

    def get_records_by_position(self, position: str) -> list[dict]:
        _text("position", position)
        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(
                "SELECT * FROM telemetry WHERE position = ? ORDER BY id", (position,)
            ).fetchall()
            return [dict(row) for row in rows]

    def get_last_record(self) -> dict | None:
        """Devuelve la última fila insertada (por id), no por fecha simulada."""
        with self._lock:
            self._ensure_open()
            row = self._connection.execute("SELECT * FROM telemetry ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row is not None else None

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self):
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

