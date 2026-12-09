"""Payload regional: reproducción temporal, límites y separación estricta de radio."""
from dataclasses import asdict, fields, replace
from datetime import datetime, timedelta, timezone
import csv
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock
import tkinter as tk

import numpy as np
import pytest
import yaml
from matplotlib.figure import Figure
from matplotlib import dates

from telemetry.soil_telemetry import (
    DEFAULT_CONFIG, SOURCE, SoilTelemetryConfig, MoistureConfig, TemperatureConfig,
    load_soil_config, soil_reading, with_soil_telemetry, QUITO_TIME,
)
from gui import simulation_service as service
from gui.synthetic_telemetry import plot_telemetry
from telemetry.mqtt_publisher import MQTTPublisher, serialize_packet, build_topic
from telemetry.mqtt_subscriber import MQTTSubscriber, decode_payload
from telemetry.database import TelemetryDatabase
from tests.test_mqtt_publisher import make_client


@pytest.fixture(scope='module')
def config():
    return load_soil_config()


@pytest.fixture(scope='module')
def inputs():
    return service.RunInputs(datetime(2026, 10, 18), 'NODE-SOIL-TEST', 42)


@pytest.fixture(scope='module')
def original(inputs):
    return service.run_ideal(inputs), service.run_nominal(inputs)


@pytest.fixture(scope='module')
def regional(original, config):
    return tuple(service.with_synthetic_telemetry(r, config) for r in original)


def test_configuration_has_explicit_provenance_and_requested_values(config):
    assert config.source_type == SOURCE
    assert config.location_reference == 'Quito-Pichincha'
    assert config.measured_on_parcel is False
    assert config.moisture == MoistureConfig(32, 27, 38, 20, 42, 1, 6)
    assert config.temperature == TemperatureConfig(13, 11, 15, 9, 17, 1.5, .2, 15, 1)


@pytest.mark.parametrize('seed', [0, 1, 42, 100, 999])
def test_bounds_smoothness_and_repeatability(config, seed):
    timestamps = [datetime(2026, 10, 18) + timedelta(minutes=15*i) for i in range(576)]
    readings = [soil_reading(t, config, seed=seed) for t in timestamps]
    assert readings == [soil_reading(t, config, seed=seed) for t in timestamps]
    moisture = np.array([r.soil_moisture_percent for r in readings])
    temperature = np.array([r.soil_temperature_c for r in readings])
    assert np.all((20 <= moisture) & (moisture <= 42))
    assert np.mean((27 <= moisture) & (moisture <= 38)) == 1
    assert np.all((9 <= temperature) & (temperature <= 17))
    assert np.mean((11 <= temperature) & (temperature <= 15)) == 1
    assert np.max(abs(np.diff(moisture))) < .4  # puntos porcentuales / 15 min
    assert np.max(abs(np.diff(temperature))) < .8  # °C / 15 min
    assert np.ptp(moisture) > 0 and np.ptp(temperature) > 1


def test_temperature_daily_cycle_uses_timestamp_and_config(config):
    quiet = replace(config, temperature=replace(config.temperature, noise_std_c=0))
    dawn = soil_reading(datetime(2026, 10, 18, 3), quiet, seed=42)
    afternoon = soil_reading(datetime(2026, 10, 18, 15), quiet, seed=42)
    assert dawn.soil_temperature_c == pytest.approx(11.5)
    assert afternoon.soil_temperature_c == pytest.approx(14.5)
    assert soil_reading(datetime(2026, 10, 19, 15), quiet, seed=42).soil_temperature_c == 14.5


def test_equivalent_local_and_zoned_timestamps(config):
    local = datetime(2026, 10, 18, 15)
    assert soil_reading(local, config, seed=42) == soil_reading(
        local.replace(tzinfo=QUITO_TIME).astimezone(timezone.utc), config, seed=42)


def test_smoothness_across_midnight_and_knot_boundaries(config):
    for hour in (0, 6, 12, 18):
        t = datetime(2026, 10, 19, hour)
        left = soil_reading(t-timedelta(microseconds=1), config, seed=42)
        right = soil_reading(t+timedelta(microseconds=1), config, seed=42)
        assert left.soil_moisture_percent == pytest.approx(right.soil_moisture_percent, abs=1e-6)
        assert left.soil_temperature_c == pytest.approx(right.soil_temperature_c, abs=1e-6)


def test_changed_seed_and_fallback_are_independent(config):
    t = datetime(2026, 10, 18)
    assert soil_reading(t, config, seed=42) != soil_reading(t, config, seed=43)
    assert soil_reading(t, config, seed=None) == soil_reading(t, config, seed=42)


def test_global_numpy_rng_not_used(config):
    before = np.random.get_state()
    soil_reading(datetime(2026, 10, 18), config, seed=42)
    after = np.random.get_state()
    assert before[0] == after[0] and before[2:] == after[2:]
    np.testing.assert_array_equal(before[1], after[1])


@pytest.mark.parametrize('index', [0, 1])
def test_packet_payload_and_all_radio_fields_remain_independent(original, regional, index):
    a, b = original[index], regional[index]
    assert len(b.packets) == len(b.telemetry) == 576
    assert b.summary is a.summary
    for old, packet, sample in zip(a.packets, b.packets, b.telemetry):
        for field in fields(old):
            if field.name not in ('soil_moisture_percent', 'soil_temperature_c'):
                assert getattr(old, field.name) == getattr(packet, field.name)
        assert packet.soil_moisture_percent == sample.soil_moisture_percent
        assert packet.soil_temperature_c == sample.soil_temperature_c
        assert sample.telemetry_source == SOURCE


@pytest.mark.parametrize('scenario,index', [('ideal', 0), ('realistic_nominal', 1)])
def test_changing_soil_profile_cannot_change_radio(inputs, original, config, scenario, index):
    other = replace(config, moisture=replace(config.moisture, nominal_percent=34),
                    temperature=replace(config.temperature, nominal_c=14))
    a = service.run_scenario_with_telemetry(inputs, scenario, config)
    b = service.run_scenario_with_telemetry(inputs, scenario, other)
    assert a.telemetry != b.telemetry
    assert a.summary == b.summary == original[index].summary
    for p, q in zip(a.packets, b.packets):
        assert (p.rssi_dbm, p.snr_db, p.received) == (q.rssi_dbm, q.snr_db, q.received)


def test_source_is_same_in_both_scenarios_and_independent_of_batch(original, regional, config):
    assert regional[0].telemetry == regional[1].telemetry
    packets = original[0].packets
    assert with_soil_telemetry(packets[40:80], config, seed=42) == regional[0].packets[40:80]
    assert with_soil_telemetry(reversed(packets), config, seed=42) == tuple(reversed(regional[0].packets))


@pytest.mark.parametrize('index', [0, 1])
def test_csv_contains_payload_and_source_and_is_reproducible(regional, index, tmp_path):
    a, b = tmp_path / 'a.csv', tmp_path / 'b.csv'
    result = regional[index]
    assert service.export_scenario(result, a) == 576
    service.export_scenario(result, b)
    assert a.read_bytes() == b.read_bytes()
    with a.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row, p in zip(rows, result.packets):
        assert row['telemetry_source'] == SOURCE
        assert float(row['soil_moisture_percent']) == p.soil_moisture_percent
        assert float(row['soil_temperature_c']) == p.soil_temperature_c
        assert float(row['rssi_dbm']) == p.rssi_dbm
        assert float(row['snr_db']) == p.snr_db
        assert row['timestamp'] == p.timestamp.isoformat()
        assert row['received'] == str(p.received)


@pytest.mark.parametrize('index', [0, 1])
@pytest.mark.parametrize('received', [True, False])
def test_mqtt_subscriber_sqlite_roundtrip(regional, index, received, tmp_path):
    packet = replace(regional[index].packets[0], received=received)
    client = make_client()
    with MQTTPublisher(client=client) as publisher:
        publisher.publish_packet(packet)
    payload = client.publish.call_args.kwargs['payload']
    assert client.publish.call_args.args[0] == build_topic()
    callback = Mock()
    with TelemetryDatabase(tmp_path / 'soil.db') as db:
        subscriber = MQTTSubscriber(callback, client=make_client(), database=db)
        subscriber._on_message(None, None, SimpleNamespace(topic=build_topic(), payload=payload))
        callback.assert_called_once()
        assert subscriber.processed_count == 1
        row = db.get_last_record()
        assert row['received'] == int(received)
        assert row['soil_moisture_percent'] == packet.soil_moisture_percent
        assert row['soil_temperature_c'] == packet.soil_temperature_c
        assert row['rssi_dbm'] == packet.rssi_dbm
        assert row['snr_db'] == packet.snr_db


def test_mqtt_cli_automatically_generates_soil_without_manual_ranges(monkeypatch):
    from telemetry import mqtt_publisher
    publisher = MagicMock()
    publisher.__enter__.return_value = publisher
    publisher.publish_packets.side_effect = lambda packets, delay_seconds: len(packets)
    monkeypatch.setattr(mqtt_publisher, 'MQTTPublisher', Mock(return_value=publisher))
    mqtt_publisher.main([
        '--start-time', '2026-10-18T00:00:00', '--seed', '42',
        '--sigma-db', '0', '--noise-figure-db', '6', '--tx-gain-dbi', '0',
        '--rx-gain-dbi', '3', '--extra-loss-db', '0',
        '--receiver-sensitivity-dbm=-125', '--snr-threshold-db=-7.5'])
    packets = publisher.publish_packets.call_args.args[0]
    assert len(packets) == 576
    assert all(27 <= p.soil_moisture_percent <= 38 for p in packets)
    assert all(11 <= p.soil_temperature_c <= 15 for p in packets)


def test_regional_plots_use_simulated_timestamps(regional):
    result = regional[1]
    figure = Figure()
    axes = figure.subplots(1, 2)
    plot_telemetry(axes, result.packets, result.telemetry)
    expected = [dates.date2num(p.timestamp.replace(tzinfo=QUITO_TIME)) for p in result.packets]
    for ax in axes:
        np.testing.assert_array_equal(ax.lines[0].get_xdata(), expected)
        assert 'Tiempo simulado' in ax.get_xlabel()


def test_gui_needs_no_manual_sensor_entries(config):
    from gui.config_view import ConfigView
    window = tk.Tk()
    window.withdraw()
    try:
        view = ConfigView(window, lambda: None)
        assert view.telemetry_config() == config
        # Solo start-time, node-id y seed; ningún campo editable de suelo.
        assert len(view.entries) == 3
        result = service.run_scenario_with_telemetry(view.inputs(), 'ideal', view.telemetry_config())
        assert len(result.packets) == 576
    finally:
        window.destroy()


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf'), True, '13', None])
@pytest.mark.parametrize('section,field', [('moisture','nominal_percent'), ('temperature','noise_std_c')])
def test_invalid_numeric_configuration(config, section, field, value):
    with pytest.raises((TypeError, ValueError)):
        replace(getattr(config, section), **{field: value})


@pytest.mark.parametrize('section,changes', [
    ('moisture', dict(absolute_min_percent=-1)),
    ('moisture', dict(normal_min_percent=39)),
    ('moisture', dict(normal_max_percent=43)),
    ('moisture', dict(variation_std_percent=-1)),
    ('moisture', dict(knot_interval_hours=0)),
    ('temperature', dict(nominal_c=18)),
    ('temperature', dict(noise_std_c=-1)),
    ('temperature', dict(daily_amplitude_c=-1)),
    ('temperature', dict(peak_hour_local=24)),
    ('temperature', dict(noise_knot_interval_hours=0)),
])
def test_invalid_ranges(config, section, changes):
    with pytest.raises(ValueError):
        replace(getattr(config, section), **changes)


@pytest.mark.parametrize('seed', [-1, True, 1.5, '42', float('nan'), float('inf')])
def test_invalid_seed(config, seed):
    with pytest.raises((ValueError, TypeError)):
        soil_reading(datetime(2026,10,18), config, seed=seed)


@pytest.mark.parametrize('changes', [dict(measured_on_parcel=True), dict(source_type='measured')])
def test_synthetic_config_cannot_claim_measured(config, changes):
    with pytest.raises(ValueError):
        replace(config, **changes)


def test_bad_yaml_and_inputs_fail_without_fallback(tmp_path, config):
    path = tmp_path / 'invalid.yaml'
    path.write_text('soil_telemetry: null', encoding='utf-8')
    with pytest.raises(ValueError):
        load_soil_config(path)
    with pytest.raises(TypeError):
        soil_reading('2026-10-18', config, seed=42)
    with pytest.raises(TypeError):
        soil_reading(datetime(2026,10,18), {}, seed=42)
    with pytest.raises(TypeError):
        with_soil_telemetry([object()], config, seed=42)


def test_existing_profiles_and_historical_data_not_written(inputs, config):
    root = Path(__file__).resolve().parents[1]
    protected = [*root.glob('config/simulation*.yaml'), *root.glob('data/*.csv'), *root.glob('data/*.db')]
    before = {p: p.read_bytes() for p in protected}
    service.run_scenario_with_telemetry(inputs, 'ideal', config)
    service.run_scenario_with_telemetry(inputs, 'realistic_nominal', config)
    assert before == {p: p.read_bytes() for p in protected}
