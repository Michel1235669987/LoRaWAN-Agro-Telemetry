"""Capa MQTT del simulador; conexión y validaciones compartidas.

Requiere paho-mqtt >= 2.0 (API de callbacks VERSION2).
MQTT transporta registros del experimento y no cambia la recepción de radio.
"""

from math import isfinite
from numbers import Real
from threading import Event

import paho.mqtt.client as mqtt


def validate_text(name: str, value: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} debe ser texto.")
    if not value.strip() or "\x00" in value:
        raise ValueError(f"{name} no puede estar vacío ni contener NUL.")
    value.encode("utf-8")  # Rechaza cadenas que no pueden codificarse como UTF-8.


def validate_seconds(name: str, value: float, *, allow_zero: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} debe ser numérico.")
    if not isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} debe ser finito y {'no negativo' if allow_zero else 'positivo'}.")


def validate_topic(topic: str, *, subscription: bool = False) -> None:
    validate_text("topic", topic)
    if len(topic.encode("utf-8")) > 65535:
        raise ValueError("topic excede 65535 bytes UTF-8.")
    if not subscription and ("+" in topic or "#" in topic):
        raise ValueError("topic de publicación no admite comodines.")
    if subscription:
        levels = topic.split("/")
        for index, level in enumerate(levels):
            if "+" in level and level != "+":
                raise ValueError("topic: + debe ocupar un nivel completo.")
            if "#" in level and (level != "#" or index != len(levels) - 1):
                raise ValueError("topic: # debe ocupar el último nivel completo.")


class _MQTTConnection:
    """Conexión con loop de Paho, confirmación del broker y cierre en contexto.

    El cliente puede inyectarse para pruebas sin sockets. Las instancias se
    controlan desde el hilo principal; los callbacks los ejecuta Paho.
    """

    def __init__(self, *, host, port, qos, timeout_seconds, client=None):
        validate_text("host", host)
        if isinstance(port, bool) or not isinstance(port, int):
            raise TypeError("port debe ser un entero.")
        if not 1 <= port <= 65535:
            raise ValueError("port debe estar entre 1 y 65535.")
        if isinstance(qos, bool) or not isinstance(qos, int):
            raise TypeError("qos debe ser un entero.")
        if qos not in (0, 1, 2):
            raise ValueError("qos debe ser 0, 1 o 2.")
        validate_seconds("timeout_seconds", timeout_seconds)
        self.host, self.port, self.qos = host, port, qos
        self.timeout_seconds = timeout_seconds
        self.client = client if client is not None else mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            protocol=mqtt.MQTTv311,
        )
        self.client.connect_timeout = timeout_seconds
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self._ready = Event()
        self._active = False
        self._connected = False
        self._connection_error = None

    def _fail_connection(self, error):
        self._connected = False
        self._connection_error = error
        self._ready.set()

    def _mark_ready(self):
        self._connected = True
        self._ready.set()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self._ready.clear()
        self._connection_error = None
        if reason_code != 0:
            self._fail_connection(ConnectionError(f"Broker rechazó conexión: {reason_code}"))
            return
        try:
            self._after_connect()
        except Exception as exc:
            self._fail_connection(exc)

    def _after_connect(self):
        self._mark_ready()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self._connected = False
        self._ready.clear()
        if self._active:
            self._fail_connection(ConnectionError(f"Conexión MQTT interrumpida: {reason_code}"))

    def connect(self):
        """Espera CONNACK; el subscriber espera también SUBACK."""
        if self._connected:
            return self
        if self._active:
            raise RuntimeError("Desconecte la sesión anterior antes de conectar.")
        self._ready.clear()
        self._connection_error = None
        self._active = True
        try:
            rc = self.client.connect(self.host, self.port, keepalive=60)
            if rc != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError(f"Error MQTT al conectar: {rc}")
            rc = self.client.loop_start()
            if rc != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError(f"Error al iniciar loop MQTT: {rc}")
            if not self._ready.wait(self.timeout_seconds):
                raise TimeoutError("Tiempo agotado esperando conexión/suscripción MQTT.")
            if self._connection_error is not None:
                raise self._connection_error
            return self
        except BaseException:
            self.disconnect()
            raise

    def disconnect(self):
        """Cierra la conexión y detiene el hilo de red, también tras un error."""
        if not self._active:
            return
        self._active = False
        try:
            self.client.disconnect()
        finally:
            try:
                self.client.loop_stop()
            finally:
                self._connected = False
                self._ready.clear()

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

