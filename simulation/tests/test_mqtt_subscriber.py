"""Pruebas del subscriber con mensajes y cliente MQTT inyectados, sin Mosquitto."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode
import pytest

from telemetry import mqtt_subscriber as module
from telemetry.mqtt_subscriber import DEFAULT_TOPIC, MQTTSubscriber, decode_payload


def make_client():
    client = Mock(spec=mqtt.Client)
    client.connect.return_value = 0
    client.disconnect.return_value = 0
    client.loop_stop.return_value = 0

    def subscribe(topic, qos):
        client.on_subscribe(
            client, None, 1, [ReasonCode(PacketTypes.SUBACK, identifier=qos)], None
        )
        return (0, 1)

    def start():
        client.on_connect(client, None, {}, 0, None)
        return 0

    client.subscribe.side_effect = subscribe
    client.loop_start.side_effect = start
    return client


def test_decode_json_utf8_dictionary():
    expected = {"node_id": "nodo-á", "received": False, "rssi_dbm": -110.1, "snr_db": -5.5}
    payload = json.dumps(expected, ensure_ascii=False).encode("utf-8")
    assert decode_payload(payload) == expected
    assert decode_payload(bytearray(payload)) == expected


@pytest.mark.parametrize(
    "payload",
    [b"", b" ", b"{bad", b'{"x":1,}', b'{"x":1} trailing', b"[]",
     b"null", b"42", b"true", b'"text"', b"\xff", b'{"x":NaN}',
     b'{"x":Infinity}', b'{"x":-Infinity}', b'{"x":1e999}',
     b'{"x":[{"y":NaN}]}', b'{"received":true,"received":false}',
     b'{"x":"\\ud800"}'],
)
def test_invalid_payload_rejected(payload):
    with pytest.raises(ValueError, match="Payload"):
        decode_payload(payload)


@pytest.mark.parametrize("payload", [None, "{}", {}, 123])
def test_invalid_payload_types(payload):
    with pytest.raises(TypeError, match="payload"):
        decode_payload(payload)


def test_connect_subscribe_receive_and_disconnect():
    client, callback = make_client(), Mock()
    with MQTTSubscriber(callback, client=client) as subscriber:
        client.connect.assert_called_once_with("127.0.0.1", 1883, keepalive=60)
        client.subscribe.assert_called_once_with("application/+/device/+/event/up", qos=0)
        client.on_message(client, None, SimpleNamespace(payload=b'{"received":false}'))
        callback.assert_called_once_with({"received": False})
        assert subscriber.last_error is None
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


def test_public_processor_delivers_dictionary_and_propagates_errors():
    callback = Mock()
    subscriber = MQTTSubscriber(callback, client=make_client())
    assert subscriber.process_payload(b'{"position":"P1"}') == {"position": "P1"}
    callback.assert_called_once_with({"position": "P1"})
    with pytest.raises(ValueError):
        subscriber.process_payload(b"{")
    assert callback.call_count == 1


def test_invalid_network_message_does_not_stop_later_messages(caplog):
    client, callback = make_client(), Mock()
    with MQTTSubscriber(callback, client=client) as subscriber:
        client.on_message(client, None, SimpleNamespace(payload=b"{"))
        assert isinstance(subscriber.last_error, ValueError)
        callback.assert_not_called()
        client.on_message(client, None, SimpleNamespace(payload=b'{"sequence":2}'))
        callback.assert_called_once_with({"sequence": 2})
    assert "rechazado" in caplog.text


def test_callback_error_is_visible_without_escaping_network_loop(caplog):
    client, callback = make_client(), Mock(side_effect=RuntimeError("callback failed"))
    with MQTTSubscriber(callback, client=client) as subscriber:
        client.on_message(client, None, SimpleNamespace(payload=b"{}"))
        assert isinstance(subscriber.last_error, RuntimeError)
    assert "callback failed" in caplog.text


def test_resubscribes_on_reconnect():
    client = make_client()
    with MQTTSubscriber(Mock(), client=client):
        client.on_disconnect(client, None, {}, 128, None)
        client.on_connect(client, None, {}, 0, None)
    assert client.subscribe.call_count == 2


@pytest.mark.parametrize("qos", [0, 1, 2])
def test_configurable_broker_filter_and_qos(qos):
    client = make_client()
    with MQTTSubscriber(Mock(), host="localhost", port=1884, topic="custom/#", qos=qos, client=client):
        client.subscribe.assert_called_once_with("custom/#", qos=qos)
    client.connect.assert_called_once_with("localhost", 1884, keepalive=60)


@pytest.mark.parametrize(
    "field,value",
    [("host", ""), ("host", " "), ("host", None),
     ("port", 0), ("port", -1), ("port", 65536), ("port", True), ("port", "1883"),
     ("qos", -1), ("qos", 3), ("qos", False), ("qos", "0"),
     ("topic", ""), ("topic", " "), ("topic", None), ("topic", "a+"),
     ("topic", "a/#/b"), ("topic", "a/##"), ("topic", "a\x00b")],
)
def test_invalid_subscriber_configuration(field, value):
    with pytest.raises((ValueError, TypeError)):
        MQTTSubscriber(Mock(), **{field: value}, client=make_client())


def test_callback_must_be_callable():
    with pytest.raises(TypeError, match="callback"):
        MQTTSubscriber(None, client=make_client())


def test_suback_rejection_is_not_reported_as_ready():
    client = make_client()

    def reject(topic, qos):
        client.on_subscribe(client, None, 1, [ReasonCode(PacketTypes.SUBACK, identifier=128)], None)
        return (0, 1)

    client.subscribe.side_effect = reject
    with pytest.raises(ConnectionError, match="rechazó"):
        MQTTSubscriber(Mock(), client=client).connect()
    client.disconnect.assert_called_once()
    client.loop_stop.assert_called_once()


def test_failed_subscription_request_cleans_up():
    client = make_client()
    client.subscribe.side_effect = None
    client.subscribe.return_value = (mqtt.MQTT_ERR_NO_CONN, None)
    with pytest.raises(ConnectionError, match="suscripción"):
        MQTTSubscriber(Mock(), client=client).connect()
    client.disconnect.assert_called_once()


def test_connection_waits_for_suback_not_only_connack():
    client = make_client()
    client.subscribe.side_effect = None
    client.subscribe.return_value = (0, 1)
    with pytest.raises(TimeoutError):
        MQTTSubscriber(Mock(), client=client, timeout_seconds=0.001).connect()
    client.loop_stop.assert_called_once()


def test_cli_prints_and_closes_on_ctrl_c(monkeypatch, capsys):
    subscriber = MagicMock()
    factory = Mock(return_value=subscriber)
    monkeypatch.setattr(module, "MQTTSubscriber", factory)
    monkeypatch.setattr(module, "sleep", Mock(side_effect=KeyboardInterrupt))
    assert module.main([]) == 0
    callback = factory.call_args.args[0]
    callback({"received": False})
    output = capsys.readouterr().out
    assert DEFAULT_TOPIC in output
    assert '"received": false' in output
    assert "desconectado" in output
    subscriber.__exit__.assert_called_once()

