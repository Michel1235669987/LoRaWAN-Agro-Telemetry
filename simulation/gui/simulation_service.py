"""Servicios sin dependencias gráficas: delegación, validación de entradas y subprocess.

No contiene ecuaciones de radio. La GUI usa las mismas entradas y resultados que
los runners. El perfil y los CSV existentes nunca se escriben automáticamente.
"""

from dataclasses import asdict, dataclass, fields, replace
import csv
from datetime import datetime
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from statistics import fmean

import yaml

from simulator import realistic_simulation, realistic_runner, sensitivity_runner, simulation
from simulator.geometry import POSITIONS
from telemetry.soil_telemetry import SoilTelemetryConfig, SOURCE, with_soil_telemetry
from simulator.lora_phy import LoRaConfig
from simulator.reception import ReceptionThresholds
from gui.synthetic_telemetry import (
    SyntheticTelemetrySample, generate_telemetry, telemetry_seed, validate_association,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = realistic_simulation.DEFAULT_PROFILE_PATH
DEFAULT_LOSSES = (0, 5, 10, 15, 18, 20, 22, 25, 30)
IDEAL_CONFIG = PROJECT_ROOT / 'config' / 'simulation.yaml'
SCENARIO_LABELS = {'ideal': 'IDEAL / BASELINE', 'realistic_nominal': 'REALISTIC_NOMINAL'}
SCENARIO_DESCRIPTIONS = {
    'ideal': 'Escenario de referencia ideal utilizado como línea base de comparación.',
    'realistic_nominal': 'Escenario nominal con parámetros realistas de propagación, previo a calibración de campo.',
}


@dataclass(frozen=True)
class RunInputs:
    start_time: datetime
    node_id: str
    seed: int | None

    @classmethod
    def from_text(cls, start_time, node_id, seed):
        try:
            start = datetime.fromisoformat(start_time.strip())
        except ValueError as exc:
            raise ValueError('Start time debe ser ISO 8601, por ejemplo 2026-10-18T00:00:00.') from exc
        if not node_id.strip():
            raise ValueError('Node ID no puede estar vacío.')
        try:
            number = int(seed.strip()) if seed.strip() else None
        except ValueError as exc:
            raise ValueError('Seed debe ser un entero no negativo, o vacío para usar el YAML.') from exc
        if number is not None and number < 0:
            raise ValueError('Seed debe ser un entero no negativo.')
        return cls(start, node_id.strip(), number)

    def kwargs(self):
        return dict(start_time=self.start_time, node_id=self.node_id, seed=self.seed)


@dataclass(frozen=True)
class NominalResult:
    inputs: RunInputs
    packets: tuple
    summary: dict
    telemetry: tuple[SyntheticTelemetrySample, ...] = ()
    telemetry_seed: int | None = None

    @property
    def scenario(self):
        return 'realistic_nominal'


@dataclass(frozen=True)
class IdealResult:
    inputs: RunInputs
    packets: tuple
    summary: dict
    telemetry: tuple[SyntheticTelemetrySample, ...] = ()
    telemetry_seed: int | None = None

    @property
    def scenario(self):
        return 'ideal'


@dataclass(frozen=True)
class IdealDisplayMetrics(simulation.Metrics):
    """Estadísticas de presentación; los conteos/PDR vienen del resumen ideal."""
    rssi_mean_dbm: float | None
    rssi_min_dbm: float | None
    rssi_max_dbm: float | None
    snr_mean_db: float | None
    snr_min_db: float | None
    snr_max_db: float | None


@dataclass
class ScenarioResults:
    """Conserva ambas corridas independientemente de la selección visual."""
    ideal: IdealResult | None = None
    realistic: NominalResult | None = None

    def store(self, result):
        if isinstance(result, IdealResult):
            self.ideal = result
        elif isinstance(result, NominalResult):
            self.realistic = result
        else:
            raise TypeError('Resultado de escenario desconocido.')

    def get(self, scenario):
        if scenario == 'ideal':
            return self.ideal
        if scenario == 'realistic_nominal':
            return self.realistic
        raise ValueError('Escenario desconocido.')

    @property
    def ideal_packets(self):
        return self.ideal.packets if self.ideal else ()

    @property
    def ideal_summary(self):
        return self.ideal.summary if self.ideal else {}

    @property
    def realistic_packets(self):
        return self.realistic.packets if self.realistic else ()

    @property
    def realistic_summary(self):
        return self.realistic.summary if self.realistic else {}


def load_configuration(config_path=DEFAULT_CONFIG):
    return realistic_simulation.load_realistic_profile(config_path)


def run_nominal(inputs, config_path=DEFAULT_CONFIG):
    packets = tuple(realistic_simulation.run_realistic_simulation(
        **inputs.kwargs(), config_path=config_path))
    summary = realistic_simulation.summarize_realistic_simulation(packets)
    return NominalResult(inputs, packets, summary)


def load_ideal_configuration(config_path=IDEAL_CONFIG):
    """Lee parámetros del proyecto y prepara una selección FSPL en memoria.

    simulation.yaml actualmente selecciona log-distance. No se ejecuta ese perfil
    como si fuera ideal: la GUI pide al motor existente FSPL, sigma=0 y extra=0,
    sin alturas, obstáculos ni shadowing espacio-temporal. Radio, frecuencia,
    NF, ganancias y umbrales se conservan del perfil general, no del realista.
    Nunca se escribe el YAML ni se toman valores controlados de los tests.
    """
    with Path(config_path).open(encoding='utf-8') as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict):
        raise ValueError('El perfil general debe ser un mapa YAML.')
    for section in ('radio', 'propagation', 'channel', 'reception', 'link_budget'):
        if not isinstance(config.get(section), dict):
            raise ValueError(f'Falta la sección {section} del perfil general.')
    config['profile'] = 'ideal'
    config['propagation']['path_loss_model'] = 'fspl'
    config['channel']['shadowing_sigma_db'] = 0.0
    config['link_budget']['extra_loss_db'] = 0.0
    return config


def summarize_ideal(packets):
    """Agrega RSSI/SNR para la pantalla, sin volver a evaluar la recepción."""
    packets = tuple(packets)
    counts = simulation.summarize_simulation(packets)
    groups = {position: [] for position in POSITIONS}
    for packet in packets:
        groups[packet.position].append(packet)
    groups['TOTAL'] = packets
    summary = {}
    for position, group in groups.items():
        rssi = [p.rssi_dbm for p in group]
        snr = [p.snr_db for p in group]
        summary[position] = IdealDisplayMetrics(
            sent=counts[position].sent, received=counts[position].received,
            rssi_mean_dbm=fmean(rssi) if rssi else None,
            rssi_min_dbm=min(rssi) if rssi else None, rssi_max_dbm=max(rssi) if rssi else None,
            snr_mean_db=fmean(snr) if snr else None,
            snr_min_db=min(snr) if snr else None, snr_max_db=max(snr) if snr else None,
        )
    return summary


def run_ideal(inputs, config_path=IDEAL_CONFIG):
    config = load_ideal_configuration(config_path)
    lora = LoRaConfig(**config['radio'])
    options = inputs.kwargs()
    if inputs.seed is None:
        options['seed'] = config['channel'].get('random_seed')
    packets = tuple(simulation.run_simulation(
        **options, lora_config=lora,
        thresholds_by_sf={lora.spreading_factor: ReceptionThresholds(**config['reception'])},
        sigma_db=config['channel']['shadowing_sigma_db'],
        noise_figure_db=config['channel']['noise_figure_db'],
        frequency_mhz=config['propagation']['frequency_mhz'],
        path_loss_model='fspl', **config['link_budget'],
    ))
    return IdealResult(inputs, packets, summarize_ideal(packets))


def run_scenario(inputs, scenario):
    if scenario == 'ideal':
        return run_ideal(inputs)
    if scenario == 'realistic_nominal':
        return run_nominal(inputs)
    raise ValueError('Escenario desconocido.')


def with_synthetic_telemetry(result, sensor_config):
    """Adjunta payload regional o muestras legacy, conservando el resumen de radio."""
    if not isinstance(result, (IdealResult, NominalResult)):
        raise TypeError('Resultado de escenario desconocido.')
    seed = telemetry_seed(result.inputs.seed)
    if isinstance(sensor_config, SoilTelemetryConfig):
        packets = with_soil_telemetry(result.packets, sensor_config, seed=seed)
        samples = tuple(SyntheticTelemetrySample(
            p.sequence, p.position, p.timestamp, p.soil_moisture_percent,
            p.soil_temperature_c, SOURCE) for p in packets)
        return replace(result, packets=packets, telemetry=samples, telemetry_seed=seed)
    samples = generate_telemetry(result.packets, sensor_config, seed=seed)
    return replace(result, telemetry=samples, telemetry_seed=seed)


def run_scenario_with_telemetry(inputs, scenario, sensor_config):
    """Valida antes de ejecutar; los parámetros de sensores no llegan a la radio."""
    if not isinstance(sensor_config, (simulation.SyntheticSensorConfig, SoilTelemetryConfig)):
        raise TypeError('Configure rangos válidos de telemetría sintética.')
    return with_synthetic_telemetry(run_scenario(inputs, scenario), sensor_config)


def export_telemetry_csv(result, output):
    """CSV exclusivo de GUI; preserva exporters CLI y archivos históricos."""
    if not isinstance(result, (IdealResult, NominalResult)):
        raise TypeError('Resultado de escenario desconocido.')
    validate_association(result.packets, result.telemetry)
    if not result.telemetry:
        raise ValueError('No hay telemetría para exportar.')
    path = Path(output)
    if path.suffix.lower() != '.csv':
        raise ValueError('La salida debe ser un archivo .csv.')
    if path.exists():
        raise FileExistsError('El archivo ya existe. Elija un nombre nuevo.')
    if isinstance(result, NominalResult):
        records = realistic_runner.packets_to_records(result.packets)
    else:
        if any(not isinstance(p, simulation.Packet) for p in result.packets):
            raise TypeError('El escenario ideal requiere Packet.')
        records = [
            dict(scenario='ideal', **{**asdict(p), 'timestamp': p.timestamp.isoformat()})
            for p in result.packets
        ]
    for row, sample in zip(records, result.telemetry):
        row.update(soil_moisture_percent=sample.soil_moisture_percent,
                   soil_temperature_c=sample.soil_temperature_c, telemetry_type='synthetic')
        if sample.telemetry_source == SOURCE:
            row['telemetry_source'] = SOURCE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def compare_scenarios(ideal, realistic):
    """Copia métricas ya calculadas; no mezcla paquetes ni modifica corridas."""
    if not isinstance(ideal, IdealResult) or not isinstance(realistic, NominalResult):
        raise ValueError('Ejecute ambos escenarios antes de compararlos.')
    rows = []
    for position in (*POSITIONS, 'TOTAL'):
        row = {'position': position}
        for label, result in (('ideal', ideal), ('realistic', realistic)):
            metric = result.summary[position]
            for field in ('rssi_mean_dbm', 'snr_mean_db', 'pdr_percent', 'loss_percent'):
                row[f'{label}_{field}'] = getattr(metric, field)
        rows.append(row)
    return rows


def packet_geometry_fields(packet):
    """Campos de presentación: distancia horizontal ideal conocida; 3D/canal ausentes."""
    if isinstance(packet, simulation.Packet):
        return dict(horizontal_distance_m=packet.distance_m, distance_3d_m=None, channel_index=None)
    if isinstance(packet, realistic_simulation.RealisticPacket):
        return dict(horizontal_distance_m=packet.horizontal_distance_m,
                    distance_3d_m=packet.distance_3d_m, channel_index=packet.channel_index)
    raise TypeError('Tipo de paquete desconocido.')


def export_ideal(result, output):
    if isinstance(result, IdealResult) and result.telemetry:
        return export_telemetry_csv(result, output)
    if not isinstance(result, IdealResult):
        raise TypeError('Se requiere el resultado ideal.')
    path = Path(output)
    if path.suffix.lower() != '.csv':
        raise ValueError('La salida debe ser un archivo .csv.')
    if path.exists():
        raise FileExistsError('El archivo ya existe. Elija un nombre nuevo.')
    records = []
    for packet in result.packets:
        if not isinstance(packet, simulation.Packet):
            raise TypeError('El CSV ideal solo admite Packet del simulador ideal.')
        row = {'scenario': 'ideal', **asdict(packet)}
        row['timestamp'] = packet.timestamp.isoformat()
        records.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['scenario', *[field.name for field in fields(simulation.Packet)]],
                                lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def export_scenario(result, output):
    if isinstance(result, IdealResult):
        return export_ideal(result, output)
    if isinstance(result, NominalResult):
        return export_nominal(result, output)
    raise TypeError('Resultado de escenario desconocido.')


def parse_losses(text):
    """Solo convierte la lista visual; el runner valida finitud y dominio en dB."""
    try:
        values = [float(value) for value in text.split()]
    except ValueError as exc:
        raise ValueError('Las atenuaciones deben ser números separados por espacios; use punto decimal.') from exc
    if not values:
        raise ValueError('Ingrese al menos una atenuación en dB.')
    return values


def run_sensitivity(inputs, losses, config_path=DEFAULT_CONFIG):
    return sensitivity_runner.run_sensitivity_analysis(
        **inputs.kwargs(), config_path=config_path, losses=losses)


def export_nominal(result, output):
    if result.telemetry:
        return export_telemetry_csv(result, output)
    path = Path(output)
    if path.exists():
        raise FileExistsError('El archivo ya existe. Elija un nombre nuevo para conservar las exportaciones previas.')
    return realistic_runner.export_packets_csv(result.packets, path)


def export_sensitivity(rows, output):
    return sensitivity_runner.export_summary_csv(rows, output)


@dataclass(frozen=True)
class TestReport:
    returncode: int
    passed: int
    failed: int
    errors: int
    cancelled: bool = False


def parse_test_report(output, returncode, cancelled=False):
    """Lee los conteos finales de pytest; nunca interpreta un error como aprobación."""
    counts = {}
    for count, kind in re.findall(r'(\d+) (passed|failed|errors?)\b', output):
        counts['errors' if kind.startswith('error') else kind] = int(count)
    return TestReport(returncode, counts.get('passed', 0), counts.get('failed', 0),
                      counts.get('errors', 0), cancelled)


class ProjectTestJob:
    """Subproceso cancelable. run() se ejecuta en un worker, nunca en el hilo Tk.

    El callback recibe texto y debe encolarlo, no tocar widgets. Usa el intérprete
    actual para ejecutar pytest del mismo entorno que abrió la aplicación.
    """

    def __init__(self):
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._process = None

    def cancel(self):
        self._cancel.set()
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                self._process.terminate()

    def run(self, on_output):
        # pytest vacía basetemp: no permitir que sea un enlace a otra carpeta.
        temp = PROJECT_ROOT / '.pytest_tmp'
        if temp.is_symlink() or (hasattr(temp, 'is_junction') and temp.is_junction()):
            raise ValueError('.pytest_tmp no debe ser un enlace ni una unión de directorios.')
        if temp.resolve().parent != PROJECT_ROOT.resolve():
            raise ValueError('El directorio temporal debe permanecer dentro del proyecto.')
        command = [sys.executable, '-u', '-m', 'pytest', '-q', r'--basetemp=.\.pytest_tmp']
        if os.name != 'nt':
            command[-1] = '--basetemp=./.pytest_tmp'
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1', NO_COLOR='1')
        output = []
        with self._lock:
            if self._cancel.is_set():
                return parse_test_report('', -1, True)
            self._process = subprocess.Popen(
                command, cwd=PROJECT_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', bufsize=1, env=env,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            process = self._process
        try:
            for line in process.stdout:
                output.append(line)
                on_output(line)
            code = process.wait()
            return parse_test_report(''.join(output), code, self._cancel.is_set())
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdout.close()
            with self._lock:
                self._process = None
