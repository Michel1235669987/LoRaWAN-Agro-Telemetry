"""Pruebas MQTT sin broker, sockets ni esperas reales entre publicaciones."""

from dataclasses import replace
from datetime import datetime, timezone
import json
from unittest.mock import MagicMock, Mock, call

import paho.mqtt.client as mqtt
import pytest

from simulator.reception import ReceptionThresholds
from simulator.simulation import run_simulation
from telemetry import mqtt_publisher as module
from telemetry.mqtt_publisher import MQTTPublisher, build_topic, serialize_packet


def make_client():
    client = Mock(spec=mqtt.Client)
    client.connect.return_value = mqtt.MQTT_ERR_SUCCESS
    client.disconnect.return_value = mqtt.MQTT_ERR_SUCCESS
    client.loop_stop.return_value = mqtt.MQTT_ERR_SUCCESS

    def start():
        client.on_connect(client, None, {}, 0, None)
        return mqtt.MQTT_ERR_SUCCESS

    client.loop_start.side_effect = start
    info = Mock(spec=mqtt.MQTTMessageInfo)
    info.rc, info.mid = mqtt.MQTT_ERR_SUCCESS, 17
    info.wait_for_publish.return_value = None
    info.is_published.return_value = True
    client.publish.return_value = info
    return client


@pytest.fixture(scope="module")
def packets():
    return run_simulation(
        start_time=datetime(2030, 1, 1, 8, 30, tzinfo=timezone.utc),
        node_id="nodo-á", thresholds_by_sf={7: ReceptionThresholds(-66.1, 56.9)},
        sigma_db=0, noise_figure_db=0, tx_gain_dbi=0, rx_gain_dbi=0, extra_loss_db=0,
        seed=42,
    )


def test_default_and_configurable_topic():
    assert build_topic() == "application/simulation/device/0000000000000001/event/up"
    assert build_topic("test-device") == "application/simulation/device/test-device/event/up"


@pytest.mark.parametrize("device", ["", " ", "a/b", "+", "#", "a\x00b", None])
def test_invalid_device_id(device):
    with pytest.raises((TypeError, ValueError)):
        build_topic(device)


def test_packet_serialization_utf8_iso_and_all_fields(packets):
    packet = packets[0]
    payload = serialize_packet(packet)
    assert isinstance(payload, bytes)
    assert "nodo-á".encode("utf-8") in payload
    data = json.loads(payload.decode("utf-8"))
    assert data["timestamp"] == "2030-01-01T08:30:00+00:00"
    for field in packet.__dataclass_fields__:
        if field != "timestamp":
            assert data[field] == getattr(packet, field)


def test_naive_timestamp_preserved(packets):
    packet = replace(packets[0], timestamp=datetime(2031, 2, 3, 4, 5))
    assert json.loads(serialize_packet(packet))["timestamp"] == "2031-02-03T04:05:00"


@pytest.mark.parametrize("received", [True, False])
def test_radio_rssi_snr_and_received_preserved(packets, received):
    packet = replace(packets[0], rssi_dbm=-110.123, snr_db=-5.75, received=received)
    data = json.loads(serialize_packet(packet))
    assert data["rssi_dbm"] == -110.123
    assert data["snr_db"] == -5.75
    assert data["received"] is received


def test_synthetic_sensor_serialization(packets):
    packet = replace(packets[0], soil_moisture_percent=32.5, soil_temperature_c=24.25)
    data = json.loads(serialize_packet(packet))
    assert data["soil_moisture_percent"] == 32.5
    assert data["soil_temperature_c"] == 24.25
    assert json.loads(serialize_packet(packets[0]))["soil_moisture_percent"] is None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_packet_cannot_be_serialized(packets, value):
    with pytest.raises(ValueError):
        serialize_packet(replace(packets[0], rssi_dbm=value))


def test_nonserializable_packet_rejected(packets):
    with pytest.raises(TypeError):
        serialize_packet(replace(packets[0], soil_temperature_c=object()))
    with pytest.raises(TypeError, match="Packet"):
        serialize_packet({})
    with pytest.raises(TypeError, match="timestamp"):
        serialize_packet(replace(packets[0], timestamp="2030-01-01"))
    with pytest.raises(TypeError, match="received"):
        serialize_packet(replace(packets[0], received="False"))


def test_publisher_context_connect_publish_and_clean_disconnect(packets):
    client = make_client()
    with MQTTPublisher(client=client) as publisher:
        assert publisher.publish_packet(packets[0]) == 17
        client.connect.assert_called_once_with("127.0.0.1", 1883, keepalive=60)
        client.publish.assert_called_once_with(
            build_topic(), payload=serialize_packet(packets[0]), qos=0, retain=False
        )
        client.publish.return_value.wait_for_publish.assert_called_once_with(timeout=10.0)
        client.disconnect.assert_not_called()
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()
    publisher.disconnect()  # Cierre idempotente.
    client.disconnect.assert_called_once()


def test_all_576_are_published_without_timestamp_waiting_or_radio_filter(packets, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(module, "sleep", sleep)
    client = make_client()
    with MQTTPublisher(client=client) as publisher:
        assert publisher.publish_packets(iter(packets)) == 576
    data = [json.loads(c.kwargs["payload"]) for c in client.publish.call_args_list]
    assert [d["sequence"] for d in data] == list(range(1, 577))
    assert [d["received"] for d in data] == [p.received for p in packets]
    assert any(not d["received"] for d in data)
    assert client.publish.return_value.wait_for_publish.call_count == 576
    sleep.assert_not_called()


def test_optional_delay_is_only_between_publications(packets, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(module, "sleep", sleep)
    with MQTTPublisher(client=make_client()) as publisher:
        assert publisher.publish_packets(packets[:3], delay_seconds=0.01) == 3
        assert publisher.publish_packets([]) == 0
    assert sleep.call_args_list == [call(0.01), call(0.01)]


@pytest.mark.parametrize("qos", [0, 1, 2])
def test_configurable_host_port_topic_and_qos(packets, qos):
    client = make_client()
    with MQTTPublisher(host="localhost", port=1884, topic="custom/up", qos=qos, client=client) as p:
        p.publish_packet(packets[0])
    client.connect.assert_called_once_with("localhost", 1884, keepalive=60)
    assert client.publish.call_args.args == ("custom/up",)
    assert client.publish.call_args.kwargs["qos"] == qos


@pytest.mark.parametrize(
    "field,value",
    [("host", ""), ("host", "  "), ("host", None),
     ("port", 0), ("port", 65536), ("port", True), ("port", "1883"),
     ("qos", -1), ("qos", 3), ("qos", True), ("qos", 1.0),
     ("topic", ""), ("topic", "a/+"), ("topic", "a/#"), ("topic", "a\x00b"),
     ("timeout_seconds", 0), ("timeout_seconds", float("inf"))],
)
def test_invalid_publisher_configuration(field, value):
    with pytest.raises((ValueError, TypeError)):
        MQTTPublisher(**{field: value}, client=make_client())


@pytest.mark.parametrize("delay", [-1, float("nan"), float("inf"), True, "0"])
def test_invalid_delay(delay):
    publisher = MQTTPublisher(client=make_client())
    with pytest.raises((ValueError, TypeError), match="delay_seconds"):
        publisher.publish_packets([], delay_seconds=delay)


def test_disconnected_publisher_cannot_publish(packets):
    client = make_client()
    with pytest.raises(ConnectionError):
        MQTTPublisher(client=client).publish_packet(packets[0])
    client.publish.assert_not_called()


def test_connect_refusal_cleans_up():
    client = make_client()
    client.loop_start.side_effect = lambda: (
        client.on_connect(client, None, {}, 128, None) or 0
    )
    with pytest.raises(ConnectionError):
        MQTTPublisher(client=client).connect()
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


def test_connect_timeout_and_loop_error_cleanup():
    client = make_client()
    client.loop_start.side_effect = None
    client.loop_start.return_value = 0
    with pytest.raises(TimeoutError):
        MQTTPublisher(client=client, timeout_seconds=0.001).connect()
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()
    client = make_client()
    client.loop_start.side_effect = None
    client.loop_start.return_value = 3
    with pytest.raises(ConnectionError):
        MQTTPublisher(client=client).connect()
    client.loop_stop.assert_called_once()


def test_socket_failure_cleanup():
    client = make_client()
    client.connect.side_effect = OSError("unreachable")
    with pytest.raises(OSError):
        MQTTPublisher(client=client).connect()
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


def test_unexpected_disconnect_prevents_publish(packets):
    client = make_client()
    with MQTTPublisher(client=client) as publisher:
        client.on_disconnect(client, None, {}, 128, None)
        with pytest.raises(ConnectionError):
            publisher.publish_packet(packets[0])


@pytest.mark.parametrize("mode", ["rc", "timeout", "exception"])
def test_publish_failure_not_reported_as_radio_loss(packets, mode):
    client = make_client()
    info = client.publish.return_value
    if mode == "rc":
        info.rc = mqtt.MQTT_ERR_NO_CONN
    elif mode == "timeout":
        info.is_published.return_value = False
    else:
        info.wait_for_publish.side_effect = RuntimeError("send failed")
    packet = packets[0]
    with pytest.raises((RuntimeError, TimeoutError)):
        with MQTTPublisher(client=client) as publisher:
            publisher.publish_packet(packet)
    assert packet == packets[0]
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


def test_default_client_uses_paho_callback_api_v2():
    publisher = MQTTPublisher()
    assert publisher.client.callback_api_version == mqtt.CallbackAPIVersion.VERSION2


def test_cli_reuses_simulation_and_publishes_full_collection(monkeypatch, capsys):
    publisher = MagicMock()
    publisher.__enter__.return_value = publisher
    publisher.publish_packets.side_effect = lambda packets, delay_seconds: len(packets)
    monkeypatch.setattr(module, "MQTTPublisher", Mock(return_value=publisher))
    assert module.main([
        "--start-time", "2030-01-01T00:00:00", "--sigma-db", "0",
        "--noise-figure-db", "0", "--tx-gain-dbi", "0", "--rx-gain-dbi", "0",
        "--extra-loss-db", "0", "--receiver-sensitivity-dbm=-66.1",
        "--snr-threshold-db", "56.9", "--seed", "42",
    ]) == 0
    args = publisher.publish_packets.call_args
    assert len(args.args[0]) == 576
    assert args.kwargs["delay_seconds"] == 0
    assert "576" in capsys.readouterr().out
    publisher.__exit__.assert_called_once()


@pytest.fixture
def propagation_cli_args():
    return [
        "--start-time", "2030-01-01T00:00:00", "--sigma-db", "0",
        "--noise-figure-db", "0", "--tx-gain-dbi", "0", "--rx-gain-dbi", "0",
        "--extra-loss-db", "0", "--receiver-sensitivity-dbm=-125",
        "--snr-threshold-db=-7.5", "--seed", "42",
    ]


@pytest.mark.parametrize("options, expected", [
    ([], ("fspl", 1.0, 3.5)),
    (["--path-loss-model=fspl"], ("fspl", 1.0, 3.5)),
    (["--path-loss-model=log_distance"], ("log_distance", 1.0, 3.5)),
    (["--path-loss-model=log_distance", "--reference-distance-m=10",
      "--path-loss-exponent=2.7"], ("log_distance", 10.0, 2.7)),
])
def test_cli_forwards_propagation_parameters(
    monkeypatch, propagation_cli_args, options, expected,
):
    generated = [object()]
    simulation = Mock(return_value=generated)
    publisher = MagicMock()
    publisher.__enter__.return_value = publisher
    publisher.publish_packets.return_value = len(generated)
    monkeypatch.setattr(module, "run_simulation", simulation)
    monkeypatch.setattr(module, "MQTTPublisher", Mock(return_value=publisher))

    assert module.main(propagation_cli_args + options) == 0

    simulation.assert_called_once()
    kwargs = simulation.call_args.kwargs
    assert (kwargs["path_loss_model"], kwargs["reference_distance_m"],
            kwargs["path_loss_exponent"]) == expected
    publisher.publish_packets.assert_called_once_with(generated, delay_seconds=0)


@pytest.mark.parametrize("model, reference, exponent", [
    ("fspl", 1.0, 3.5),
    ("log_distance", 1.0, 3.5),
    ("log_distance", 10.0, 3.5),
    ("log_distance", 1.0, 2.7),
])
def test_cli_propagation_reaches_real_simulated_packets(
    monkeypatch, propagation_cli_args, model, reference, exponent,
):
    from simulator.propagation import fspl, log_distance_path_loss

    publisher = MagicMock()
    publisher.__enter__.return_value = publisher
    publisher.publish_packets.side_effect = lambda packets, delay_seconds: len(packets)
    monkeypatch.setattr(module, "MQTTPublisher", Mock(return_value=publisher))

    assert module.main(propagation_cli_args + [
        f"--path-loss-model={model}", f"--reference-distance-m={reference}",
        f"--path-loss-exponent={exponent}",
    ]) == 0

    packets = publisher.publish_packets.call_args.args[0]
    assert len(packets) == 576
    assert {packet.position for packet in packets} == {f"P{i}" for i in range(1, 7)}
    for packet in packets:
        ideal_loss = fspl(packet.distance_m, 917.5)
        expected_loss = ideal_loss if model == "fspl" else log_distance_path_loss(
            packet.distance_m, 917.5, reference_distance_m=reference,
            path_loss_exponent=exponent,
        )
        assert packet.path_loss_model == model
        assert packet.fspl_db == pytest.approx(ideal_loss)
        assert packet.path_loss_db == pytest.approx(expected_loss)
        # Sin shadowing ni ganancias: verifica el uso del modelo en la potencia.
        assert packet.rssi_dbm == pytest.approx(14.0 - expected_loss)


@pytest.mark.parametrize("model", ["fspl", "log_distance"])
@pytest.mark.parametrize("option", ["--reference-distance-m", "--path-loss-exponent"])
@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "-inf", "texto"])
def test_cli_rejects_invalid_propagation_numbers(
    monkeypatch, propagation_cli_args, model, option, value, capsys,
):
    simulation = Mock()
    publisher = Mock()
    monkeypatch.setattr(module, "run_simulation", simulation)
    monkeypatch.setattr(module, "MQTTPublisher", publisher)
    with pytest.raises(SystemExit) as exc:
        module.main(propagation_cli_args + [f"--path-loss-model={model}", f"{option}={value}"])
    assert exc.value.code == 2
    assert option in capsys.readouterr().err
    simulation.assert_not_called()
    publisher.assert_not_called()


def test_cli_rejects_unknown_path_loss_model(monkeypatch, propagation_cli_args, capsys):
    simulation = Mock()
    publisher = Mock()
    monkeypatch.setattr(module, "run_simulation", simulation)
    monkeypatch.setattr(module, "MQTTPublisher", publisher)
    with pytest.raises(SystemExit) as exc:
        module.main(propagation_cli_args + ["--path-loss-model=unknown"])
    assert exc.value.code == 2
    assert "--path-loss-model" in capsys.readouterr().err
    simulation.assert_not_called()
    publisher.assert_not_called()
