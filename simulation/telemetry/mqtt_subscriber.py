"""Subscriber MQTT con SQLite opcional y límite de mensajes procesados.

En simulación se guardan también received=False. En una red LoRaWAN física
un paquete perdido por radio no llega a ChirpStack/MQTT; su pérdida deberá
inferirse posteriormente a partir de números de secuencia.
"""

import argparse
from collections.abc import Callable
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import logging
from time import sleep
from threading import Event, Lock

import paho.mqtt.client as mqtt

from telemetry import _MQTTConnection, validate_topic
from telemetry.database import DEFAULT_DATABASE_PATH, TelemetryDatabase

LOGGER = logging.getLogger(__name__)
DEFAULT_TOPIC = "application/+/device/+/event/up"


def _reject_constant(value):
    raise ValueError(f"Constante JSON no válida: {value}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Clave JSON duplicada: {key}")
        result[key] = value
    return result


def decode_payload(payload: bytes) -> dict:
    """Exige UTF-8 válido y un objeto JSON, no listas ni valores escalares.

    Rechaza JSON corrupto, claves duplicadas y valores NaN/infinito incluso
    dentro de estructuras anidadas. No exige el esquema Packet para admitir
    otros objetos JSON compatibles con el topic de suscripción.
    """
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("payload debe contener bytes UTF-8.")
    try:
        data = json.loads(
            payload.decode("utf-8"), parse_constant=_reject_constant,
            object_pairs_hook=_unique_object,
        )
        if not isinstance(data, dict):
            raise ValueError("El payload JSON debe ser un objeto.")
        # También detecta desbordamientos como 1e999 que json.loads convierte a inf.
        json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
        return data
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"Payload MQTT inválido: {exc}") from exc


class MQTTSubscriber(_MQTTConnection):
    def __init__(
        self, callback: Callable[[dict], None], *, host="127.0.0.1", port=1883,
        topic=DEFAULT_TOPIC, qos=0, timeout_seconds=10.0, client=None,
        database: TelemetryDatabase | None = None, max_messages: int | None = None,
    ):
        if not callable(callback):
            raise TypeError("callback debe ser invocable.")
        validate_topic(topic, subscription=True)
        if database is not None and not isinstance(database, TelemetryDatabase):
            raise TypeError("database debe ser TelemetryDatabase o None.")
        if max_messages is not None:
            if isinstance(max_messages, bool) or not isinstance(max_messages, int):
                raise TypeError("max_messages debe ser entero.")
            if max_messages <= 0:
                raise ValueError("max_messages debe ser positivo.")
        # La conexión inyectada pertenece al caller; se cierra después del loop MQTT.
        self.database, self.max_messages = database, max_messages
        self.processed_count = 0
        self.completed = Event()
        self._processing_lock = Lock()
        self.topic, self.callback = topic, callback
        self.last_error = None
        super().__init__(
            host=host, port=port, qos=qos, timeout_seconds=timeout_seconds, client=client
        )
        self.client.on_subscribe = self._on_subscribe
        self.client.on_message = self._on_message

    def _after_connect(self):
        # Se repite al reconectar para recuperar la suscripción de la sesión.
        rc, _ = self.client.subscribe(self.topic, qos=self.qos)
        if rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"Error al solicitar suscripción MQTT: {rc}")

    def _on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if not reason_codes or any(code >= 128 for code in reason_codes):
            self._fail_connection(ConnectionError("El broker rechazó la suscripción MQTT."))
        else:
            self._mark_ready()

    def process_payload(self, payload: bytes, *, mqtt_topic=None) -> dict | None:
        """Decodifica, valida/guarda y confirma mediante callback(dict).

        Solo los mensajes procesados correctamente cuentan para el límite.
        Los duplicados válidos cuentan como procesados, aunque no añadan filas.
        Tras alcanzar el máximo se ignoran eventos adicionales. No es un ACK
        de radio. Sin SQLite se conserva el comportamiento JSON genérico.
        """
        with self._processing_lock:
            if self.completed.is_set():
                return None
            processed_at = datetime.now(timezone.utc)
            data = decode_payload(payload)
            if self.database is not None:
                self.database.insert_message(
                    data, mqtt_topic=mqtt_topic, received_at=processed_at
                )
            self.callback(data)  # Se confirma después de que la transacción termine.
            self.processed_count += 1
            if self.max_messages is not None and self.processed_count >= self.max_messages:
                self.completed.set()
            return data

    def _on_message(self, client, userdata, message):
        try:
            self.process_payload(message.payload, mqtt_topic=getattr(message, "topic", None))
        except Exception as exc:
            # Una entrada corrupta o un callback fallido no detienen el hilo de red.
            self.last_error = exc
            LOGGER.exception("Mensaje MQTT rechazado o callback fallido")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Muestra objetos JSON MQTT; Ctrl+C para salir.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--qos", type=int, default=0)
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument("--timeout-seconds", type=float, default=10)
    parser.add_argument(
        "--database", nargs="?", const=str(DEFAULT_DATABASE_PATH), default=None,
        metavar="PATH", help="Guardar en SQLite; por defecto data/telemetry.db al activar la opción.",
    )
    parser.add_argument(
        "--max-messages", type=int, default=None,
        help="Terminar tras N mensajes válidos procesados, incluidos duplicados.",
    )
    args = parser.parse_args(argv)
    if args.max_messages is not None and args.max_messages <= 0:
        parser.error("--max-messages debe ser positivo.")
    logging.basicConfig(level=logging.INFO)

    def show(data):
        print(json.dumps(data, ensure_ascii=False, allow_nan=False), flush=True)

    try:
        with ExitStack() as stack:
            database = (
                stack.enter_context(TelemetryDatabase(args.database))
                if args.database is not None else None
            )
            subscriber = stack.enter_context(MQTTSubscriber(
                show, host=args.host, port=args.port, qos=args.qos,
                topic=args.topic, timeout_seconds=args.timeout_seconds,
                database=database, max_messages=args.max_messages,
            ))
            print(f"Suscripción confirmada: {args.topic}. Ctrl+C para salir.", flush=True)
            while args.max_messages is None or not subscriber.completed.is_set():
                sleep(0.1)
            print(f"Procesados {subscriber.processed_count} mensajes.", flush=True)
            # ExitStack cierra primero MQTT (incluido el hilo) y luego SQLite.
    except KeyboardInterrupt:
        print("Subscriber desconectado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

