"""Telemetría sintética GUI: fuente independiente, asociación, exportación y presentación.

Los rangos aquí son valores controlados de pruebas, no parámetros agronómicos.
No requiere broker ni interacción con una ventana.
"""
from collections import Counter
from copy import deepcopy
import csv
from dataclasses import FrozenInstanceError, asdict, replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from gui import simulation_service as service
from gui import synthetic_telemetry as telemetry
from gui.simulation_view import SimulationView
from simulator.simulation import SyntheticSensorConfig


@pytest.fixture(scope='module')
def inputs():
    return service.RunInputs.from_text('2026-10-18T00:00:00', 'NODE-SENSORS-TEST', '42')


@pytest.fixture(scope='module')
def pair(inputs):
    return service.run_ideal(inputs), service.run_nominal(inputs)


@pytest.fixture(scope='module')
def ranges():
    return SyntheticSensorConfig((20.0, 70.0), (-5.0, 30.0))


@pytest.fixture(scope='module')
def enriched(pair, ranges):
    return tuple(service.with_synthetic_telemetry(r, ranges) for r in pair)


@pytest.mark.parametrize('index', [0, 1])
def test_exact_count_positions_sequences_and_association(enriched, index):
    result = enriched[index]
    assert len(result.telemetry) == len(result.packets) == 576
    assert Counter(s.position for s in result.telemetry) == {f'P{i}': 96 for i in range(1, 7)}
    assert [s.sequence for s in result.telemetry] == list(range(1, 577))
    for packet, sample in zip(result.packets, result.telemetry):
        assert (sample.sequence, sample.position, sample.timestamp) == (
            packet.sequence, packet.position, packet.timestamp)
        assert 20 <= sample.soil_moisture_percent <= 70
        assert -5 <= sample.soil_temperature_c <= 30
    telemetry.validate_association(result.packets, result.telemetry)


def test_ideal_and_realistic_share_exact_same_source(enriched):
    assert enriched[0].telemetry == enriched[1].telemetry
    assert enriched[0].telemetry_seed == enriched[1].telemetry_seed == 42


def test_reproducibility_and_different_seed(pair, ranges):
    packets = pair[1].packets
    a = telemetry.generate_telemetry(packets, ranges, seed=42)
    assert a == telemetry.generate_telemetry(packets, ranges, seed=42)
    assert a != telemetry.generate_telemetry(packets, ranges, seed=43)


@pytest.mark.parametrize('index', [0, 1])
def test_attaching_keeps_original_radio_objects(pair, enriched, index):
    original, result = pair[index], enriched[index]
    assert result.packets is original.packets
    assert result.summary is original.summary
    assert original.telemetry == ()
    assert all(asdict(a) == asdict(b) for a, b in zip(original.packets, result.packets))
    # Incluye RSSI, SNR, received, canales, geometría, path loss y shadowing.


@pytest.mark.parametrize('scenario,index', [('ideal', 0), ('realistic_nominal', 1)])
def test_ranges_never_change_any_radio_result(inputs, pair, ranges, scenario, index):
    first = service.run_scenario_with_telemetry(inputs, scenario, ranges)
    other = service.run_scenario_with_telemetry(
        inputs, scenario, SyntheticSensorConfig((0, 1), (100, 120)))
    assert first.packets == other.packets == pair[index].packets
    assert first.summary == other.summary == pair[index].summary
    assert first.telemetry != other.telemetry


def test_radio_generator_gets_no_sensor_options(inputs, pair, ranges, monkeypatch):
    run = Mock(return_value=pair[1])
    monkeypatch.setattr(service, 'run_scenario', run)
    result = service.run_scenario_with_telemetry(inputs, 'realistic_nominal', ranges)
    run.assert_called_once_with(inputs, 'realistic_nominal')
    assert len(result.telemetry) == 576


def test_invalid_config_does_not_start_radio(inputs, monkeypatch):
    run = Mock()
    monkeypatch.setattr(service, 'run_scenario', run)
    with pytest.raises(TypeError):
        service.run_scenario_with_telemetry(inputs, 'ideal', None)
    run.assert_not_called()


def test_empty_run_seed_uses_independent_documented_seed(pair, ranges):
    result = replace(pair[1], inputs=replace(pair[1].inputs, seed=None))
    first = service.with_synthetic_telemetry(result, ranges)
    assert first.telemetry_seed == 42
    assert first.telemetry == service.with_synthetic_telemetry(result, ranges).telemetry
    assert first.inputs.seed is None
    assert first.packets is result.packets


def test_generator_does_not_touch_global_numpy_rng(pair, ranges):
    state = np.random.get_state()
    telemetry.generate_telemetry(pair[0].packets, ranges, seed=42)
    after = np.random.get_state()
    assert state[0] == after[0]
    np.testing.assert_array_equal(state[1], after[1])
    assert state[2:] == after[2:]


def test_equal_bounds_and_extreme_finite_temperature(pair):
    constant = telemetry.generate_telemetry(
        pair[0].packets, SyntheticSensorConfig((0, 0), (-12, -12)), seed=1)
    assert all(s.soil_moisture_percent == 0 and s.soil_temperature_c == -12 for s in constant)
    wide = telemetry.generate_telemetry(
        pair[0].packets, SyntheticSensorConfig((100, 100), (-1e308, 1e308)), seed=1)
    assert all(s.soil_moisture_percent == 100 and np.isfinite(s.soil_temperature_c) for s in wide)


@pytest.mark.parametrize('values', [
    ('', '', '', ''), ('20', '', '5', '10'), ('text', '50', '1', '2'),
    ('-1', '50', '1', '2'), ('20', '101', '1', '2'),
    ('60', '40', '1', '2'), ('20', '50', '3', '2'),
    ('nan', '50', '1', '2'), ('20', 'inf', '1', '2'),
    ('20', '50', '-inf', '2'), ('20', '50', '1', 'nan'),
    (None, '50', '1', '2'), (True, '50', '1', '2'),
])
def test_invalid_form_ranges(values):
    with pytest.raises((ValueError, TypeError)):
        telemetry.parse_sensor_ranges(*values)


def test_parser_reuses_existing_validation():
    assert telemetry.parse_sensor_ranges(' 0 ', '100', '-5.2', '6') == (
        SyntheticSensorConfig((0, 100), (-5.2, 6)))


@pytest.mark.parametrize('value', [-1, True, '42', 2.5, float('nan'), float('inf')])
def test_invalid_seed_rejected(value):
    with pytest.raises((ValueError, TypeError)):
        telemetry.telemetry_seed(value)


@pytest.mark.parametrize('index', [0, 1])
def test_export_preserves_radio_and_exact_synthetic_values(enriched, index, tmp_path):
    result = enriched[index]
    before = deepcopy(result)
    path = tmp_path / (result.scenario + '.csv')
    assert service.export_scenario(result, path) == 576
    with path.open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        assert len(reader.fieldnames) == len(set(reader.fieldnames))
    originals = (service.realistic_runner.packets_to_records(result.packets) if index
                 else [dict(scenario='ideal', **{**asdict(p), 'timestamp': p.timestamp.isoformat()})
                       for p in result.packets])
    for row, sample, original in zip(rows, result.telemetry, originals):
        assert row['telemetry_type'] == 'synthetic'
        assert float(row['soil_moisture_percent']) == sample.soil_moisture_percent
        assert float(row['soil_temperature_c']) == sample.soil_temperature_c
        for key, value in original.items():
            if key not in ('soil_moisture_percent', 'soil_temperature_c'):
                assert row[key] == ('' if value is None else str(value))
    assert result == before


def test_same_run_produces_same_csv(enriched, tmp_path):
    a, b = tmp_path / 'a.csv', tmp_path / 'b.csv'
    service.export_scenario(enriched[1], a)
    service.export_scenario(enriched[1], b)
    assert a.read_bytes() == b.read_bytes()


def test_export_cannot_overwrite_existing_csv(enriched, tmp_path):
    path = tmp_path / 'realistic_nominal.csv'
    path.write_bytes(b'historical')
    with pytest.raises(FileExistsError):
        service.export_scenario(enriched[1], path)
    assert path.read_bytes() == b'historical'


@pytest.mark.parametrize('bad', ['truncated', 'sequence', 'position', 'timestamp'])
def test_misaligned_export_fails_before_writing(enriched, tmp_path, bad):
    result = enriched[1]
    samples = result.telemetry
    if bad == 'truncated':
        samples = samples[:-1]
    else:
        values = dict(sequence=2, position='P2', timestamp=samples[0].timestamp+timedelta(seconds=1))
        samples = (replace(samples[0], **{bad: values[bad]}), *samples[1:])
    with pytest.raises(ValueError):
        service.export_scenario(replace(result, telemetry=samples), tmp_path / 'bad.csv')
    assert list(tmp_path.iterdir()) == []


def test_frozen_sample(enriched):
    with pytest.raises(FrozenInstanceError):
        enriched[0].telemetry[0].soil_moisture_percent = 0


def test_lost_packet_keeps_generated_values(enriched, tmp_path):
    # Estado controlado de prueba de presentación; no altera el modelo de radio.
    result = enriched[1]
    lost = replace(result.packets[0], received=False)
    values = telemetry.display_values(lost, result.telemetry[0])
    assert values['received'] == 'NO RECIBIDO'
    assert values['moisture'] != '—' and values['temperature'] != '—'
    updated = replace(result, packets=(lost, *result.packets[1:]))
    path = tmp_path / 'lost.csv'
    service.export_scenario(updated, path)
    with path.open(encoding='utf-8') as f:
        first = next(csv.DictReader(f))
    assert first['received'] == 'False'
    assert float(first['soil_moisture_percent']) == result.telemetry[0].soil_moisture_percent


def test_sensitivity_does_not_generate_sensor_sequences(inputs, enriched, monkeypatch):
    before = deepcopy(enriched)
    generate = Mock(side_effect=AssertionError('Sensibilidad no debe generar sensores'))
    monkeypatch.setattr(service, 'generate_telemetry', generate)
    rows = service.run_sensitivity(inputs, [0, 22])
    assert len(rows) == 14
    generate.assert_not_called()
    assert enriched == before


def test_graph_units_positions_generated_and_lost(enriched):
    result = enriched[1]
    packets = (replace(result.packets[0], received=False), *result.packets[1:])
    figure = Figure()
    axes = figure.subplots(1, 2)
    telemetry.plot_telemetry(axes, packets, result.telemetry)
    FigureCanvasAgg(figure).draw()
    assert axes[0].get_ylabel() == 'Humedad (%)'
    assert axes[1].get_ylabel() == 'Temperatura (°C)'
    for ax, field in zip(axes, ('soil_moisture_percent', 'soil_temperature_c')):
        assert {t.get_text() for t in ax.texts} == {f'P{i}' for i in range(1, 7)}
        assert list(ax.lines[0].get_xdata()) == list(range(1, 577))
        assert list(ax.lines[0].get_ydata()) == [getattr(s, field) for s in result.telemetry]
        assert len(ax.lines) == 6  # Serie completa y cinco transiciones.
        assert ax.collections[0].get_label() == 'NO RECIBIDO'
        assert len(ax.collections[0].get_offsets()) == 1
    telemetry.plot_telemetry(axes, (), ())
    assert all(not ax.lines for ax in axes)


def test_animation_pause_restart_and_speed_reuse_samples(enriched, monkeypatch):
    result = enriched[1]
    view = SimpleNamespace(
        packets=result.packets, telemetry=result.telemetry, cursor=0, busy=False, playing=False,
        _timer=None, speed=Mock(get=Mock(return_value='10x')), status=Mock(),
        after=Mock(return_value='timer'), after_cancel=Mock(), SPEED_MS=SimulationView.SPEED_MS,
        moisture_text=Mock(), temperature_text=Mock(), received_telemetry=Mock(),
    )
    view._show_packet = lambda: SimulationView._show_telemetry(view)
    view._advance = lambda: SimulationView._advance(view)
    view.pause = lambda: SimulationView.pause(view)
    monkeypatch.setattr(telemetry, 'generate_telemetry', Mock(side_effect=AssertionError('No regenerar')))
    SimulationView.play(view)
    view._advance()
    assert view.cursor == 1
    assert view.moisture_text.set.call_args.args[0] == (
        f'Humedad: {result.telemetry[1].soil_moisture_percent:.1f} %')
    view.pause()
    assert view.cursor == 1
    view._show_packet()
    SimulationView.restart(view)
    assert view.cursor == 0
    view.speed.get.return_value = 'Instantáneo'
    SimulationView.play(view)
    view._advance()
    assert view.cursor == 575
    SimulationView.play(view)
    assert view.cursor == 0
    assert view.telemetry is result.telemetry


def test_invalid_gui_ranges_show_error_without_starting(inputs, monkeypatch):
    from gui import app as module
    dialog = Mock()
    monkeypatch.setattr(module.messagebox, 'showerror', dialog)
    view = SimpleNamespace(inputs=Mock(return_value=inputs),
                           telemetry_config=lambda: telemetry.parse_sensor_ranges('', '', '', ''))
    app = SimpleNamespace(
        busy=False, closed=False, config_view=view,
        simulation_view=SimpleNamespace(scenario=Mock(get=Mock(return_value='ideal'))),
        _start_job=Mock(), test_view=SimpleNamespace(append=Mock()), set_status=Mock(),
    )
    app._show_error = lambda message, detail: module.Application._show_error(app, message, detail)
    module.Application.guard(app, lambda: module.Application.execute_selected(app))
    dialog.assert_called_once()
    app._start_job.assert_not_called()


def test_separate_results_and_comparison_keep_telemetry(enriched):
    before = deepcopy(enriched)
    store = service.ScenarioResults(ideal=enriched[0], realistic=enriched[1])
    service.compare_scenarios(store.ideal, store.realistic)
    assert store.ideal.telemetry == store.realistic.telemetry
    assert enriched == before
