"""Perfil de solo lectura y entradas operativas de la corrida."""
import tkinter as tk
from tkinter import ttk
from gui.simulation_service import RunInputs
from gui.widgets import ScrollableFrame, DataTable
from gui.synthetic_telemetry import EXPLANATION
from telemetry.soil_telemetry import NOTICE, load_soil_config


class ConfigView(ScrollableFrame):
    def __init__(self, parent, execute):
        super().__init__(parent, padding=12)
        content = self.interior_frame
        self.heading = ttk.Label(content, text='realistic_nominal · parámetros iniciales pendientes de calibración de campo',
                                 style='Heading.TLabel')
        self.heading.pack(anchor='w', pady=(0, 8))
        ttk.Label(content, text='Perfil informativo. Abrir o ejecutar la GUI no modifica el YAML.').pack(anchor='w')
        self.table = DataTable(content, [('parameter', 'Parámetro'), ('value', 'Valor / unidad')], height=6)
        self.table.tree.column('parameter', width=390, anchor='w')
        self.table.tree.column('value', width=400, anchor='w')
        self.table.pack(fill='both', expand=True, pady=8)
        form = ttk.LabelFrame(content, text='Entradas de ejecución', padding=10)
        form.pack(fill='x')
        self.start = tk.StringVar(value='2026-10-18T00:00:00')
        self.node = tk.StringVar(value='NODE-REALISTIC-01')
        self.seed = tk.StringVar(value='42')
        self.entries = []
        for column, (title, variable) in enumerate((('Start time (ISO 8601)', self.start),
                                                    ('Node ID', self.node), ('Seed', self.seed))):
            ttk.Label(form, text=title).grid(row=0, column=column, sticky='w', padx=5)
            entry = ttk.Entry(form, textvariable=variable, width=28)
            entry.grid(row=1, column=column, sticky='ew', padx=5, pady=4)
            form.columnconfigure(column, weight=1)
            self.entries.append(entry)
        ttk.Label(form, text='Seed explícita usa la semántica del simulador; vacío conserva las semillas del YAML.').grid(
            row=2, column=0, columnspan=3, sticky='w', padx=5, pady=4)
        sensors = ttk.LabelFrame(content, text='TELEMETRÍA EDÁFICA SIMULADA · automática', padding=8)
        sensors.pack(fill='x', pady=(8, 0))
        self.soil_config = load_soil_config()
        moisture, temperature = self.soil_config.moisture, self.soil_config.temperature
        descriptions = (
            NOTICE,
            f'Humedad nominal sintética: {moisture.nominal_percent:g} % · rango normal: '
            f'{moisture.normal_min_percent:g}–{moisture.normal_max_percent:g} %',
            f'Temperatura central provisional: {temperature.nominal_c:g} °C · rango normal: '
            f'{temperature.normal_min_c:g}–{temperature.normal_max_c:g} °C',
            'Referencia: Quito / Pichincha · Estado: NO MEDIDO EN PARCELA',
            'Origen: datos sintéticos basados en referencias regionales. Valores actualizados durante la reproducción.',
            'Perfil: config/soil_telemetry.yaml · Seed vacío usa 42 solo para payload.',
            EXPLANATION,
        )
        for text in descriptions:
            ttk.Label(sensors, text=text, wraplength=880).pack(anchor='w', pady=2)
        self.run_button = ttk.Button(form, text='Ejecutar escenario seleccionado', command=execute)
        self.run_button.grid(row=3, column=0, columnspan=3, sticky='w', padx=5, pady=5)

    def show_config(self, config):
        specs = (
            ('Región', 'radio', 'region', ''), ('Spreading factor', 'radio', 'spreading_factor', ''),
            ('Ancho de banda', 'radio', 'bandwidth_hz', 'Hz'), ('Coding rate', 'radio', 'coding_rate', ''),
            ('Potencia TX', 'radio', 'tx_power_dbm', 'dBm'),
            ('Modelo de propagación', 'propagation', 'model', ''),
            ('Exponente de pérdidas', 'propagation', 'path_loss_exponent', ''),
            ('Distancia de referencia', 'propagation', 'reference_distance_m', 'm'),
            ('Altura nodo', 'geometry', 'node_height_m', 'm'),
            ('Altura gateway', 'geometry', 'gateway_height_m', 'm'),
            ('Noise Figure', 'channel', 'noise_figure_db', 'dB'),
            ('Sensibilidad receptor', 'reception', 'receiver_sensitivity_dbm', 'dBm'),
            ('Umbral SNR', 'reception', 'snr_threshold_db', 'dB'),
            ('Ganancia TX', 'link_budget', 'tx_gain_dbi', 'dBi'),
            ('Ganancia RX', 'link_budget', 'rx_gain_dbi', 'dBi'),
            ('Pérdidas adicionales', 'link_budget', 'extra_loss_db', 'dB'),
            ('Sigma espacial', 'realistic_shadowing', 'spatial_sigma_db', 'dB'),
            ('Sigma temporal', 'realistic_shadowing', 'temporal_sigma_db', 'dB'),
            ('Correlación temporal', 'realistic_shadowing', 'temporal_rho', ''),
            ('Semilla principal YAML', 'realistic_shadowing', 'random_seed', ''),
            ('Semilla canales YAML', 'au915', 'random_seed', ''),
            ('Canales AU915 habilitados', 'au915', 'enabled_channels', ''),
        )
        if config.get('profile') == 'ideal':
            self.heading.configure(text='IDEAL / BASELINE · FSPL, sin shadowing ni pérdidas adicionales')
            specs = (
                ('Región', 'radio', 'region', ''), ('Spreading factor', 'radio', 'spreading_factor', ''),
                ('Ancho de banda', 'radio', 'bandwidth_hz', 'Hz'), ('Coding rate', 'radio', 'coding_rate', ''),
                ('Potencia TX', 'radio', 'tx_power_dbm', 'dBm'),
                ('Modelo de propagación', 'propagation', 'path_loss_model', ''),
                ('Frecuencia fija', 'propagation', 'frequency_mhz', 'MHz'),
                ('Shadowing', 'channel', 'shadowing_sigma_db', 'dB'),
                ('Noise Figure', 'channel', 'noise_figure_db', 'dB'),
                ('Sensibilidad receptor', 'reception', 'receiver_sensitivity_dbm', 'dBm'),
                ('Umbral SNR', 'reception', 'snr_threshold_db', 'dB'),
                ('Ganancia TX', 'link_budget', 'tx_gain_dbi', 'dBi'),
                ('Ganancia RX', 'link_budget', 'rx_gain_dbi', 'dBi'),
                ('Pérdidas adicionales', 'link_budget', 'extra_loss_db', 'dB'),
                ('Semilla YAML', 'channel', 'random_seed', ''),
            )
        else:
            self.heading.configure(text='REALISTIC_NOMINAL · parámetros iniciales pendientes de calibración de campo')
        self.table.replace([(title, f'{config.get(section, {}).get(key)} {unit}'.strip())
                            for title, section, key, unit in specs])

    def inputs(self):
        return RunInputs.from_text(self.start.get(), self.node.get(), self.seed.get())

    def telemetry_config(self):
        return self.soil_config

    def set_busy(self, busy):
        for widget in [*self.entries, self.run_button]:
            widget.configure(state='disabled' if busy else 'normal')
