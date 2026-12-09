"""Publica Packet existentes como JSON UTF-8, sin recalcular resultados de radio.

Se publican también los registros received=False para observar las pérdidas
simuladas. QoS MQTT no representa PDR LoRaWAN. No hay espera basada en timestamp.
El modo CLI delega al motor existente y añade payload edáfico automático después.
Los rangos explícitos antiguos permanecen como modo de pruebas de compatibilidad.
"""

import argparse
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
import json
from math import isfinite
from time import sleep

import paho.mqtt.client as mqtt

from simulator.lora_phy import LoRaConfig
from simulator.reception import ReceptionThresholds
from simulator.simulation import Packet, SyntheticSensorConfig
from simulator.realistic_simulation import RealisticPacket
# Adaptador de payload; conserva el punto de inyección run_simulation de la CLI.
from telemetry.soil_telemetry import run_simulation_with_soil_telemetry as run_simulation
from telemetry import _MQTTConnection, validate_seconds, validate_text, validate_topic


def build_topic(device_id: str = "0000000000000001") -> str:
    """Construye application/simulation/device/{device_id}/event/up."""
    validate_text("device_id", device_id)
    if any(character in device_id for character in "/+#"):
        raise ValueError("device_id debe ocupar un nivel del topic, sin comodines.")
    topic = f"application/simulation/device/{device_id}/event/up"
    validate_topic(topic)
    return topic


def serialize_packet(packet: Packet | RealisticPacket) -> bytes:
    """Serializa todos los campos de Packet en JSON estricto UTF-8.

    timestamp usa ISO 8601, preservando la zona si existe. Los sensores ausentes
    se expresan como null. Rechaza NaN, infinito y objetos no serializables.
    """
    if not isinstance(packet, (Packet, RealisticPacket)):
        raise TypeError("packet debe ser un objeto Packet o RealisticPacket.")
    if not isinstance(packet.timestamp, datetime):
        raise TypeError("timestamp debe ser datetime.")
    if not isinstance(packet.received, bool):
        raise TypeError("received debe ser booleano.")
    data = asdict(packet)
    data["timestamp"] = packet.timestamp.isoformat()
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


class MQTTPublisher(_MQTTConnection):
    def __init__(
        self, *, host="127.0.0.1", port=1883, device_id="0000000000000001",
        topic=None, qos=0, timeout_seconds=10.0, client=None,
    ):
        self.topic = build_topic(device_id) if topic is None else topic
        validate_topic(self.topic)
        super().__init__(
            host=host, port=port, qos=qos, timeout_seconds=timeout_seconds, client=client
        )

    def publish_packet(self, packet: Packet | RealisticPacket) -> int:
        """Publica sin retain y espera el envío; devuelve el ID de mensaje MQTT.

        Con QoS 0, completar el envío no confirma recepción por el subscriber.
        Un error MQTT se propaga y nunca cambia Packet.received.
        """
        payload = serialize_packet(packet)
        if not self._connected:
            raise ConnectionError("El publisher no está conectado.")
        info = self.client.publish(self.topic, payload=payload, qos=self.qos, retain=False)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"Publicación MQTT rechazada: {info.rc}")
        info.wait_for_publish(timeout=self.timeout_seconds)
        if not info.is_published():
            raise TimeoutError("Tiempo agotado esperando el envío MQTT.")
        return info.mid

    def publish_packets(self, packets: Iterable[Packet | RealisticPacket], *, delay_seconds=0) -> int:
        """Publica en orden y devuelve el número de envíos completados.

        delay_seconds solo separa publicaciones reales; por defecto no espera.
        Ante un error se detiene y lo propaga; los envíos previos ya realizados
        no se revierten ni se oculta el fallo como una pérdida de radio.
        """
        validate_seconds("delay_seconds", delay_seconds, allow_zero=True)
        count = 0
        for packet in packets:
            if count and delay_seconds:
                sleep(delay_seconds)
            self.publish_packet(packet)
            count += 1
        return count


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Publica los 576 Packet de run_simulation. Parámetros de radio explícitos."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--qos", type=int, default=0)
    parser.add_argument("--device-id", default="0000000000000001")
    parser.add_argument("--node-id", default=None)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--delay-seconds", type=float, default=0)
    parser.add_argument("--timeout-seconds", type=float, default=10)
    parser.add_argument("--start-time", type=datetime.fromisoformat, required=True)
    parser.add_argument("--seed", type=int)
    defaults = LoRaConfig()
    parser.add_argument("--sf", type=int, default=defaults.spreading_factor)
    parser.add_argument("--tx-power-dbm", type=float, default=defaults.tx_power_dbm)
    parser.add_argument("--bandwidth-hz", type=float, default=defaults.bandwidth_hz)
    parser.add_argument("--frequency-mhz", type=float, default=917.5)
    parser.add_argument(
        "--path-loss-model", choices=("fspl", "log_distance"), default="fspl",
        help="Modelo de propagación; fspl conserva la referencia ideal por defecto.",
    )
    parser.add_argument(
        "--reference-distance-m", type=float, default=1.0,
        help="Distancia de referencia en metros, finita y > 0 (defecto: 1.0).",
    )
    parser.add_argument(
        "--path-loss-exponent", type=float, default=3.5,
        help="Exponente adimensional, finito y > 0 (defecto: 3.5; no calibrado en sitio).",
    )
    for name in (
        "sigma-db", "noise-figure-db", "tx-gain-dbi", "rx-gain-dbi",
        "extra-loss-db", "receiver-sensitivity-dbm", "snr-threshold-db",
    ):
        parser.add_argument(f"--{name}", type=float, required=True)
    parser.add_argument("--moisture-range", type=float, nargs=2, metavar=("MIN", "MAX"))
    parser.add_argument("--temperature-range", type=float, nargs=2, metavar=("MIN", "MAX"))
    args = parser.parse_args(argv)
    for name in ("reference_distance_m", "path_loss_exponent"):
        value = getattr(args, name)
        if not isfinite(value) or value <= 0:
            parser.error(f"--{name.replace('_', '-')} debe ser finito y mayor que cero.")
    if (args.moisture_range is None) != (args.temperature_range is None):
        parser.error("Los dos rangos de sensores sintéticos deben suministrarse juntos.")
    sensors = None
    if args.moisture_range is not None:
        sensors = SyntheticSensorConfig(tuple(args.moisture_range), tuple(args.temperature_range))
    packets = run_simulation(
        start_time=args.start_time, node_id=args.node_id or args.device_id,
        thresholds_by_sf={
            args.sf: ReceptionThresholds(args.receiver_sensitivity_dbm, args.snr_threshold_db)
        },
        sigma_db=args.sigma_db, noise_figure_db=args.noise_figure_db,
        tx_gain_dbi=args.tx_gain_dbi, rx_gain_dbi=args.rx_gain_dbi,
        extra_loss_db=args.extra_loss_db, frequency_mhz=args.frequency_mhz,
        path_loss_model=args.path_loss_model,
        reference_distance_m=args.reference_distance_m,
        path_loss_exponent=args.path_loss_exponent,
        lora_config=LoRaConfig(
            spreading_factor=args.sf, tx_power_dbm=args.tx_power_dbm,
            bandwidth_hz=args.bandwidth_hz,
        ),
        seed=args.seed, sensor_config=sensors,
    )
    with MQTTPublisher(
        host=args.host, port=args.port, qos=args.qos, device_id=args.device_id,
        topic=args.topic, timeout_seconds=args.timeout_seconds,
    ) as publisher:
        count = publisher.publish_packets(packets, delay_seconds=args.delay_seconds)
    print(f"Publicados {count} registros MQTT; el campo received conserva el resultado de radio.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

