"""Dos escenarios GUI: motores existentes, separación, comparación y CSV sin alterar modelos."""
from copy import deepcopy
import csv
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from gui import simulation_service as service
from simulator import simulation
from simulator.lora_phy import LoRaConfig
from simulator.reception import ReceptionThresholds


@pytest.fixture(scope='module')
def inputs():
    return service.RunInputs.from_text('2026-10-18T00:00:00', 'NODE-COMPARISON', '42')


@pytest.fixture(scope='module')
def pair(inputs):
    return service.run_ideal(inputs), service.run_nominal(inputs)


def test_both_scenarios_generate_576_original_packet_types(pair):
    ideal, real = pair
    assert ideal.scenario == 'ideal'
    assert real.scenario == 'realistic_nominal'
    for result in pair:
        assert len(result.packets) == 576
        assert [p.position for p in result.packets] == [f'P{i}' for i in range(1, 7) for _ in range(96)]
        assert result.summary['TOTAL'].sent == 576
        assert all(result.summary[f'P{i}'].sent == 96 for i in range(1, 7))
    assert all(isinstance(p, simulation.Packet) for p in ideal.packets)
    assert all(isinstance(p, service.realistic_simulation.RealisticPacket) for p in real.packets)


def test_ideal_matches_direct_existing_engine_and_uses_general_profile(inputs, pair):
    with service.IDEAL_CONFIG.open(encoding='utf-8') as stream:
        config = yaml.safe_load(stream)
    lora = LoRaConfig(**config['radio'])
    direct = simulation.run_simulation(
        **inputs.kwargs(), lora_config=lora, frequency_mhz=config['propagation']['frequency_mhz'],
        thresholds_by_sf={lora.spreading_factor: ReceptionThresholds(**config['reception'])},
        sigma_db=0, noise_figure_db=config['channel']['noise_figure_db'],
        tx_gain_dbi=config['link_budget']['tx_gain_dbi'], rx_gain_dbi=config['link_budget']['rx_gain_dbi'],
        extra_loss_db=0, path_loss_model='fspl',
    )
    assert pair[0].packets == tuple(direct)
    assert all(p.path_loss_model == 'fspl' and p.shadowing_db == 0 for p in direct)
    assert all(p.path_loss_db == p.fspl_db for p in direct)
    assert service.run_ideal(inputs) == pair[0]


def test_ideal_wrapper_only_delegates_to_existing_engine(inputs, pair, monkeypatch):
    run = Mock(return_value=list(pair[0].packets))
    summary = Mock(wraps=simulation.summarize_simulation)
    monkeypatch.setattr(service.simulation, 'run_simulation', run)
    monkeypatch.setattr(service.simulation, 'summarize_simulation', summary)
    service.run_ideal(inputs)
    run.assert_called_once()
    options = run.call_args.kwargs
    assert options['path_loss_model'] == 'fspl'
    assert options['sigma_db'] == options['extra_loss_db'] == 0
    assert options['seed'] == 42
    assert 'obstacles' not in options
    assert 'node_height_m' not in options
    summary.assert_called_once_with(pair[0].packets)


def test_ideal_display_metrics_preserve_counts_and_compute_only_statistics(pair):
    ideal, _ = pair
    counts = simulation.summarize_simulation(ideal.packets)
    for position, metric in ideal.summary.items():
        subset = [p for p in ideal.packets if position == 'TOTAL' or p.position == position]
        assert metric.sent == counts[position].sent
        assert metric.received == counts[position].received
        assert metric.lost == counts[position].lost
        assert metric.pdr_percent == counts[position].pdr_percent
        assert metric.loss_percent == counts[position].loss_percent
        assert metric.rssi_mean_dbm == pytest.approx(sum(p.rssi_dbm for p in subset) / len(subset))
        assert metric.rssi_min_dbm == min(p.rssi_dbm for p in subset)
        assert metric.rssi_max_dbm == max(p.rssi_dbm for p in subset)
        assert metric.snr_mean_db == pytest.approx(sum(p.snr_db for p in subset) / len(subset))
        assert metric.snr_min_db == min(p.snr_db for p in subset)
        assert metric.snr_max_db == max(p.snr_db for p in subset)


def test_separate_storage_retains_other_scenario_when_replacing_one(pair):
    ideal, real = pair
    store = service.ScenarioResults()
    assert store.ideal_packets == store.realistic_packets == ()
    assert store.ideal_summary == store.realistic_summary == {}
    store.store(ideal)
    store.store(real)
    assert store.ideal_packets is ideal.packets
    assert store.realistic_packets is real.packets
    assert store.ideal_summary is ideal.summary
    assert store.realistic_summary is real.summary
    replacement = replace(ideal, inputs=replace(ideal.inputs, node_id='other-input-label'))
    store.store(replacement)
    assert store.get('ideal') is replacement
    assert store.get('realistic_nominal') is real


def test_comparison_copies_metrics_without_altering_either_result(pair):
    ideal, real = pair
    before = deepcopy(pair)
    rows = service.compare_scenarios(ideal, real)
    assert [row['position'] for row in rows] == ['P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'TOTAL']
    for row in rows:
        for prefix, result in (('ideal', ideal), ('realistic', real)):
            metric = result.summary[row['position']]
            for key in ('rssi_mean_dbm', 'snr_mean_db', 'pdr_percent', 'loss_percent'):
                assert row[f'{prefix}_{key}'] == getattr(metric, key)
    rows[0]['ideal_pdr_percent'] = -999  # Modificar la tabla no modifica la corrida.
    assert pair == before


@pytest.mark.parametrize('missing', ['ideal', 'realistic'])
def test_comparison_requires_both_scenarios(pair, missing):
    with pytest.raises(ValueError, match='ambos'):
        service.compare_scenarios(None if missing == 'ideal' else pair[0],
                                  None if missing == 'realistic' else pair[1])


def test_exports_are_separate_correctly_identified_and_lossless(pair, tmp_path):
    for result in pair:
        path = tmp_path / f'{result.scenario}.csv'
        assert service.export_scenario(result, path) == 576
        with path.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        assert {row['scenario'] for row in rows} == {result.scenario}
        for packet, row in zip(result.packets, rows):
            assert row['timestamp'] == packet.timestamp.isoformat()
            assert row['received'] == str(packet.received)
            assert float(row['rssi_dbm']) == packet.rssi_dbm
            assert float(row['snr_db']) == packet.snr_db
        if result.scenario == 'ideal':
            assert 'distance_m' in rows[0]
            assert 'channel_index' not in rows[0]
            assert 'distance_3d_m' not in rows[0]
            for field, value in asdict(result.packets[0]).items():
                if field != 'timestamp':
                    assert rows[0][field] == ('' if value is None else str(value))
        else:
            direct = tmp_path / 'direct.csv'
            service.realistic_runner.export_packets_csv(result.packets, direct)
            assert direct.read_bytes() == path.read_bytes()


def test_missing_ideal_presentation_fields_are_none_not_invented(pair):
    ideal = pair[0].packets[0]
    real = pair[1].packets[0]
    assert service.packet_geometry_fields(ideal) == dict(
        horizontal_distance_m=ideal.distance_m, distance_3d_m=None, channel_index=None)
    assert service.packet_geometry_fields(real) == dict(
        horizontal_distance_m=real.horizontal_distance_m,
        distance_3d_m=real.distance_3d_m, channel_index=real.channel_index)


def test_ideal_selection_does_not_modify_profiles_models_or_existing_csv(inputs):
    root = service.PROJECT_ROOT
    paths = list((root / 'config').glob('*.yaml')) + list((root / 'simulator').glob('*.py'))
    paths += list((root / 'data').glob('*.csv'))
    before = {path: path.read_bytes() for path in paths}
    service.run_ideal(inputs)
    assert {path: path.read_bytes() for path in paths} == before


def test_scenario_dispatch_preserves_each_existing_call(inputs, pair, monkeypatch):
    ideal = Mock(return_value=pair[0])
    real = Mock(return_value=pair[1])
    monkeypatch.setattr(service, 'run_ideal', ideal)
    monkeypatch.setattr(service, 'run_nominal', real)
    assert service.run_scenario(inputs, 'ideal') is pair[0]
    real.assert_not_called()
    assert service.run_scenario(inputs, 'realistic_nominal') is pair[1]
    ideal.assert_called_once_with(inputs)
    real.assert_called_once_with(inputs)


def test_unknown_scenario_and_mixed_export_are_rejected(inputs, pair, tmp_path):
    with pytest.raises(ValueError):
        service.run_scenario(inputs, 'other')
    with pytest.raises(ValueError):
        service.ScenarioResults().get('other')
    with pytest.raises(TypeError):
        service.export_ideal(pair[1], tmp_path / 'incorrect.csv')
    mixed = replace(pair[0], packets=pair[1].packets)
    with pytest.raises(TypeError):
        service.export_ideal(mixed, tmp_path / 'mixed.csv')
    assert list(tmp_path.iterdir()) == []


def test_ideal_export_does_not_overwrite_existing_csv(pair, tmp_path):
    path = tmp_path / 'ideal.csv'
    path.write_bytes(b'prior output')
    with pytest.raises(FileExistsError):
        service.export_ideal(pair[0], path)
    assert path.read_bytes() == b'prior output'


def test_switching_to_unexecuted_scenario_clears_presentation_only(pair):
    from gui.app import Application
    store = service.ScenarioResults(realistic=pair[1])
    view = SimpleNamespace(scenario=Mock(get=Mock(return_value='ideal')), set_packets=Mock())
    results_view = SimpleNamespace(clear=Mock(), show_result=Mock())
    app = SimpleNamespace(scenarios=store, simulation_view=view, results_view=results_view)
    Application._show_selected(app)
    view.set_packets.assert_called_once_with((), 'ideal')
    results_view.clear.assert_called_once_with('ideal')
    results_view.show_result.assert_not_called()
    assert store.realistic is pair[1]
    store.store(pair[0])
    view.set_packets.reset_mock()
    Application._show_selected(app)
    view.set_packets.assert_called_once_with(pair[0].packets, 'ideal')
    results_view.show_result.assert_called_once_with(pair[0])
