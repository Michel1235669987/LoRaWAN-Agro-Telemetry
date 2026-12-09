"""Pruebas de servicios GUI sin ventanas ni automatización de clics."""
from collections import Counter
import csv
from datetime import datetime
import io
from pathlib import Path
from unittest.mock import Mock

import pytest

from gui import simulation_service as service
from simulator.realistic_simulation import run_realistic_simulation, summarize_realistic_simulation
from simulator.sensitivity_runner import run_sensitivity_analysis


@pytest.fixture(scope='module')
def inputs():
    return service.RunInputs.from_text('2026-10-18T00:00:00', 'NODE-REALISTIC-01', '42')


@pytest.fixture(scope='module')
def nominal(inputs):
    return service.run_nominal(inputs)


def test_nominal_produces_576_packets_with_96_at_each_position(nominal):
    assert len(nominal.packets) == 576
    assert Counter(p.position for p in nominal.packets) == {f'P{i}': 96 for i in range(1, 7)}
    assert {p.node_id for p in nominal.packets} == {'NODE-REALISTIC-01'}
    assert [p.sequence for p in nominal.packets] == list(range(1, 577))


def test_summary_contains_all_positions_and_total(nominal):
    assert list(nominal.summary) == ['P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'TOTAL']
    assert nominal.summary['TOTAL'].sent == 576
    assert nominal.summary == summarize_realistic_simulation(nominal.packets)


def test_service_does_not_alter_direct_simulation_results(inputs, nominal):
    direct = run_realistic_simulation(**inputs.kwargs())
    assert nominal.packets == tuple(direct)
    assert nominal.summary == summarize_realistic_simulation(direct)
    assert service.run_nominal(inputs) == nominal


def test_service_delegates_inputs_and_summary_to_existing_functions(inputs, nominal, monkeypatch, tmp_path):
    run = Mock(return_value=list(nominal.packets))
    summarize = Mock(return_value=nominal.summary)
    monkeypatch.setattr(service.realistic_simulation, 'run_realistic_simulation', run)
    monkeypatch.setattr(service.realistic_simulation, 'summarize_realistic_simulation', summarize)
    profile = tmp_path / 'selected.yaml'
    result = service.run_nominal(inputs, profile)
    run.assert_called_once_with(**inputs.kwargs(), config_path=profile)
    summarize.assert_called_once_with(nominal.packets)
    assert result.packets == nominal.packets


def test_csv_export_matches_existing_exporter_exactly(nominal, tmp_path):
    direct = tmp_path / 'direct.csv'
    exported = tmp_path / 'gui.csv'
    assert service.export_nominal(nominal, exported) == 576
    service.realistic_runner.export_packets_csv(nominal.packets, direct)
    assert exported.read_bytes() == direct.read_bytes()
    with exported.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 576
    assert {row['scenario'] for row in rows} == {'realistic_nominal'}
    for packet, row in zip(nominal.packets, rows):
        assert float(row['rssi_dbm']) == packet.rssi_dbm
        assert float(row['snr_db']) == packet.snr_db
        assert row['received'] == str(packet.received)


def test_export_never_overwrites_an_existing_nominal_csv(nominal, tmp_path):
    path = tmp_path / 'realistic_nominal.csv'
    path.write_bytes(b'existing nominal data')
    with pytest.raises(FileExistsError):
        service.export_nominal(nominal, path)
    assert path.read_bytes() == b'existing nominal data'


def test_sensitivity_is_identical_to_existing_runner(inputs, tmp_path):
    losses = service.parse_losses('0 5 10 15 18 20 22 25 30')
    rows = service.run_sensitivity(inputs, losses)
    assert rows == run_sensitivity_analysis(**inputs.kwargs(), losses=losses)
    assert len(rows) == 63
    path = tmp_path / 'sensitivity_gui.csv'
    assert service.export_sensitivity(rows, path) == 63
    with path.open(encoding='utf-8', newline='') as stream:
        exported = list(csv.DictReader(stream))
    assert len(exported) == 63
    assert {row['scenario'] for row in exported} == {'sensitivity_analysis'}
    assert all(row['meets_pdr_target'] == str(original['meets_pdr_target'])
               for row, original in zip(exported, rows))


def test_operations_preserve_yaml_simulators_and_existing_exports(inputs, tmp_path):
    root = service.PROJECT_ROOT
    paths = list((root / 'simulator').glob('*.py')) + list((root / 'config').glob('*.yaml'))
    paths += [root / 'data' / name for name in ('realistic_nominal.csv', 'sensitivity_analysis.csv')]
    before = {path: path.read_bytes() if path.exists() else None for path in paths}
    config = service.load_configuration()
    config['geometry']['node_height_m'] = 999  # Edición de una copia en memoria, nunca del perfil.
    result = service.run_nominal(inputs)
    rows = service.run_sensitivity(inputs, [0, 30])
    service.export_nominal(result, tmp_path / 'nominal.csv')
    service.export_sensitivity(rows, tmp_path / 'sensitivity.csv')
    assert before == {path: path.read_bytes() if path.exists() else None for path in paths}
    assert result.packets[0].node_height_m != 999


def test_input_timezone_and_yaml_seed_mode():
    inputs = service.RunInputs.from_text('2030-01-02T03:04:05-05:00', ' node-1 ', '')
    assert inputs.start_time == datetime.fromisoformat('2030-01-02T03:04:05-05:00')
    assert inputs.node_id == 'node-1'
    assert inputs.seed is None


def test_empty_seed_preserves_yaml_nominal_exactly():
    inputs = service.RunInputs.from_text('2026-10-18T00:00:00', 'same-node', '')
    assert service.run_nominal(inputs).packets == tuple(run_realistic_simulation(**inputs.kwargs()))


@pytest.mark.parametrize('start,node,seed', [
    ('invalid', 'node', '42'), ('2026-10-18T00:00:00', ' ', '42'),
    ('2026-10-18T00:00:00', 'node', '-1'), ('2026-10-18T00:00:00', 'node', '1.5'),
    ('2026-10-18T00:00:00', 'node', 'nan')])
def test_invalid_form_inputs(start, node, seed):
    with pytest.raises(ValueError):
        service.RunInputs.from_text(start, node, seed)


@pytest.mark.parametrize('text', ['', 'texto', '0 1,5'])
def test_loss_list_parse_errors(text):
    with pytest.raises(ValueError):
        service.parse_losses(text)


@pytest.mark.parametrize('text', ['-1', 'nan', 'inf'])
def test_loss_domain_validation_remains_in_existing_runner(inputs, text):
    with pytest.raises(ValueError):
        service.run_sensitivity(inputs, service.parse_losses(text))


@pytest.mark.parametrize('output,code,expected', [
    ('1454 passed in 12.99s\n', 0, (1454, 0, 0)),
    ('2 failed, 1452 passed in 12s\n', 1, (1452, 2, 0)),
    ('1 error in 0.4s\n', 2, (0, 0, 1)),
    ('No module named pytest\n', 1, (0, 0, 0)),
])
def test_pytest_summary_handles_success_failures_and_errors(output, code, expected):
    report = service.parse_test_report(output, code)
    assert (report.passed, report.failed, report.errors) == expected
    assert report.returncode == code


def test_pytest_command_streaming_and_environment_without_recursive_test_run(monkeypatch, tmp_path):
    process = Mock()
    process.stdout = io.StringIO('..\n2 passed in 0.10s\n')
    process.wait.return_value = 0
    process.poll.return_value = 0
    popen = Mock(return_value=process)
    monkeypatch.setattr(service.subprocess, 'Popen', popen)
    monkeypatch.setattr(service, 'PROJECT_ROOT', tmp_path)
    output = []
    report = service.ProjectTestJob().run(output.append)
    assert report.passed == 2
    assert report.returncode == 0
    assert ''.join(output) == '..\n2 passed in 0.10s\n'
    args, kwargs = popen.call_args
    assert args[0][:5] == [service.sys.executable, '-u', '-m', 'pytest', '-q']
    assert args[0][-1].replace('\\', '/') == '--basetemp=./.pytest_tmp'
    assert kwargs['cwd'] == tmp_path
    assert kwargs['stderr'] == service.subprocess.STDOUT
    assert kwargs['env']['PYTHONIOENCODING'] == 'utf-8'
    assert not kwargs.get('shell', False)
    assert process.stdout.closed


def test_cancel_before_tests_start_does_not_spawn_a_process(monkeypatch, tmp_path):
    popen = Mock()
    monkeypatch.setattr(service.subprocess, 'Popen', popen)
    monkeypatch.setattr(service, 'PROJECT_ROOT', tmp_path)
    job = service.ProjectTestJob()
    job.cancel()
    report = job.run(lambda line: None)
    popen.assert_not_called()
    assert report.cancelled
    assert report.returncode != 0


def test_cancelling_running_tests_terminates_owned_subprocess(monkeypatch, tmp_path):
    process = Mock()
    process.stdout = io.StringIO('started\n')
    process.poll.side_effect = [None, 1]
    process.wait.return_value = 1
    monkeypatch.setattr(service.subprocess, 'Popen', Mock(return_value=process))
    monkeypatch.setattr(service, 'PROJECT_ROOT', tmp_path)
    job = service.ProjectTestJob()
    report = job.run(lambda line: job.cancel())
    process.terminate.assert_called_once()
    assert report.cancelled
    assert report.returncode == 1
