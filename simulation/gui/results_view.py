"""Métricas y gráficas nominales; todos los valores proceden del resumen existente."""
from tkinter import ttk
from statistics import fmean
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from simulator.geometry import POSITIONS
from gui.widgets import ScrollableFrame, DataTable, number
from gui.simulation_service import SCENARIO_LABELS
from gui.synthetic_telemetry import plot_telemetry

METRICS = (
    ('sent', 'Enviados'), ('received', 'Recibidos'), ('lost', 'Perdidos'),
    ('pdr_percent', 'PDR %'), ('loss_percent', 'Pérdida %'),
    ('rssi_mean_dbm', 'RSSI prom\ndBm'), ('rssi_min_dbm', 'RSSI mín\ndBm'),
    ('rssi_max_dbm', 'RSSI máx\ndBm'), ('snr_mean_db', 'SNR prom\ndB'),
    ('snr_min_db', 'SNR mín\ndB'), ('snr_max_db', 'SNR máx\ndB'),
)


class ResultsView(ScrollableFrame):
    def __init__(self, parent, export):
        super().__init__(parent, padding=12)
        content = self.interior_frame
        self.has_data = False
        self.caption = ttk.Label(content, text='Ejecute el escenario seleccionado para ver resultados.')
        self.caption.pack(anchor='w')
        self.export_button = ttk.Button(content, text='Exportar resultados CSV', command=export, state='disabled')
        self.export_button.pack(anchor='e', pady=4)
        self.table = DataTable(content, [('position', 'Posición'), *METRICS], height=7)
        self.table.pack(fill='x', pady=4)
        margins = ttk.LabelFrame(content, text='Margen RSSI promedio respecto a sensibilidad (dB) · solo informativo', padding=(8, 4))
        margins.pack(fill='x', pady=(2, 5))
        self.margin_labels = {}
        for column, position in enumerate(POSITIONS):
            label = ttk.Label(margins, text=f'{position}: —')
            label.grid(row=0, column=column, sticky='w', padx=5)
            margins.columnconfigure(column, weight=1)
            self.margin_labels[position] = label
        ttk.Label(content, text='MÉTRICAS DEL ENLACE', style='Heading.TLabel').pack(anchor='w')
        self.figure = Figure(figsize=(10, 4), dpi=100, layout='constrained')
        self.axes = self.figure.subplots(2, 2).flat
        self.axes = list(self.axes)
        self.canvas = FigureCanvasTkAgg(self.figure, content)
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.exclude_mousewheel(self.canvas.get_tk_widget())
        telemetry_box = ttk.LabelFrame(content, text='TELEMETRÍA EDÁFICA · Quito/Pichincha', padding=8)
        telemetry_box.pack(fill='both', expand=True, pady=(8, 0))
        ttk.Label(telemetry_box, text='NO MEDIDO EN PARCELA · Referencia regional; temperatura provisional',
                  foreground='#8a4b12').pack(anchor='w')
        ttk.Label(telemetry_box, text='Valores generados por nodo; las marcas NO RECIBIDO conservan el valor perdido en radio.').pack(anchor='w')
        self.telemetry_figure = Figure(figsize=(10, 3), dpi=100, layout='constrained')
        self.telemetry_axes = list(self.telemetry_figure.subplots(1, 2))
        self.telemetry_canvas = FigureCanvasTkAgg(self.telemetry_figure, telemetry_box)
        self.telemetry_canvas.get_tk_widget().pack(fill='both', expand=True)
        self.exclude_mousewheel(self.telemetry_canvas.get_tk_widget())
        self._plot(None)
        self._plot_telemetry((), ())

    def show_result(self, result):
        self.has_data = True
        self.caption.configure(text=f'{SCENARIO_LABELS[result.scenario]} · {result.inputs.node_id} · inicio {result.inputs.start_time.isoformat()} · seed {result.inputs.seed}')
        rows = []
        for position, metric in result.summary.items():
            rows.append([position, *[getattr(metric, key) if key in ('sent', 'received', 'lost')
                                    else number(getattr(metric, key)) for key, _ in METRICS]])
        self.table.replace(rows)
        # Métrica de presentación sobre todos los paquetes, incluidos los perdidos.
        # No interviene en received, PDR ni en ningún cálculo del simulador.
        for position, label in self.margin_labels.items():
            values = [packet.rssi_dbm - packet.receiver_sensitivity_dbm
                      for packet in result.packets if packet.position == position]
            label.configure(text=f'{position}: {number(fmean(values) if values else None, 1)} dB')
        self._plot(result.summary)
        self._plot_telemetry(result.packets, result.telemetry)
        self.set_busy(False)
        if getattr(result.summary['TOTAL'], 'incomplete_excess_loss_packets', 0):
            self.caption.configure(text=self.caption.cget('text') + ' · BALANCE INCOMPLETO: hay pérdidas pendientes')

    def clear(self, scenario):
        self.has_data = False
        self.caption.configure(text=f'{SCENARIO_LABELS[scenario]} · escenario sin ejecutar')
        self.table.replace([])
        for position, label in self.margin_labels.items():
            label.configure(text=f'{position}: —')
        self._plot(None)
        self._plot_telemetry((), ())
        self.set_busy(False)

    def _plot(self, summary):
        specs = [('rssi_mean_dbm', 'RSSI promedio por posición', 'RSSI (dBm)', '#386998'),
                 ('snr_mean_db', 'SNR promedio por posición', 'SNR (dB)', '#547c65'),
                 ('pdr_percent', 'PDR por posición', 'PDR (%)', '#386998'),
                 ('loss_percent', 'Pérdida por posición', 'Pérdida (%)', '#b66a3d')]
        for ax, (key, title, unit, color) in zip(self.axes, specs):
            ax.clear()
            ax.set_title(title, fontsize=10)
            ax.set_xlabel('Posición')
            ax.set_ylabel(unit)
            ax.grid(axis='y', alpha=0.25)
            if summary:
                values = [getattr(summary[p], key) for p in POSITIONS]
                bars = ax.bar(list(POSITIONS), values, color=color, zorder=3)
                if key == 'loss_percent' and all(value == 0 for value in values):
                    ax.text(0.5, 0.58, 'Sin pérdidas de paquetes', transform=ax.transAxes,
                            ha='center', va='center', fontsize=10, fontweight='bold')
                    ax.text(0.5, 0.38, '0 % en P1–P6', transform=ax.transAxes,
                            ha='center', va='center', fontsize=9)
                elif key != 'loss_percent':
                    labels = [(f'{value:.1f}'.rstrip('0').rstrip('.') + ' %')
                              if key == 'pdr_percent' else f'{value:.1f}' for value in values]
                    ax.bar_label(bars, labels=labels, padding=3, fontsize=8)
                    ax.margins(y=0.18)
            else:
                ax.set_xticks(range(6), list(POSITIONS))
                ax.text(0.5, 0.5, 'Sin resultados', transform=ax.transAxes, ha='center')
            if key.endswith('percent'):
                ax.set_ylim(0, 115 if key == 'pdr_percent' else 105)
        self.canvas.draw_idle()

    def _plot_telemetry(self, packets, samples):
        plot_telemetry(self.telemetry_axes, packets, samples)
        self.telemetry_canvas.draw_idle()

    def set_busy(self, busy):
        self.export_button.configure(state='normal' if self.has_data and not busy else 'disabled')
