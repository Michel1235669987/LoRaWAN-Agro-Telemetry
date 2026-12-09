"""Comparación visual de resúmenes existentes; no recalcula el enlace."""
from tkinter import ttk
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from gui.simulation_service import compare_scenarios
from gui.widgets import ScrollableFrame, DataTable, number
from simulator.geometry import POSITIONS


class ComparisonView(ScrollableFrame):
    def __init__(self, parent):
        super().__init__(parent, padding=12)
        content = self.interior_frame
        self.caption = ttk.Label(content, text='Ejecute ambos escenarios para comparar sus resultados.', wraplength=1100)
        self.caption.pack(anchor='w', pady=(0, 6))
        self.telemetry_note = ttk.Label(content, wraplength=1100, text=(
            'Con el mismo perfil de telemetría y semilla, la telemetría sintética se mantiene constante entre ambos escenarios; '
            'la comparación Ideal vs Realista evalúa únicamente el enlace de comunicaciones.'))
        self.telemetry_note.pack(anchor='w', pady=(0, 4))
        self.columns = [
            ('position', 'Posición'), ('ideal_rssi_mean_dbm', 'RSSI Ideal\npromedio dBm'),
            ('realistic_rssi_mean_dbm', 'RSSI Realista\npromedio dBm'),
            ('ideal_snr_mean_db', 'SNR Ideal\npromedio dB'),
            ('realistic_snr_mean_db', 'SNR Realista\npromedio dB'),
            ('ideal_pdr_percent', 'PDR Ideal %'), ('realistic_pdr_percent', 'PDR Realista %'),
        ]
        self.table = DataTable(content, self.columns, height=7)
        self.table.pack(fill='x', pady=4)
        self.figure = Figure(figsize=(10, 4), dpi=100, layout='constrained')
        self.axes = list(self.figure.subplots(2, 2).flat)
        self.canvas = FigureCanvasTkAgg(self.figure, content)
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.exclude_mousewheel(self.canvas.get_tk_widget())

    def show_results(self, ideal, realistic):
        rows = compare_scenarios(ideal, realistic)
        if ideal.telemetry and ideal.telemetry == realistic.telemetry:
            note = ('La telemetría sintética se mantiene constante entre ambos escenarios; '
                    'la comparación Ideal vs Realista evalúa únicamente el enlace de comunicaciones.')
        else:
            note = ('Telemetría distinta o no configurada: use el mismo perfil de telemetría, semilla e inicio para compartir la fuente. '
                    'Esta comparación evalúa únicamente el enlace de comunicaciones.')
        self.telemetry_note.configure(text=note)
        self.table.replace([[row['position'], *[number(row[key]) for key, _ in self.columns[1:]]]
                           for row in rows])
        a, b = ideal.inputs, realistic.inputs
        caption = (f'IDEAL: {a.node_id} · {a.start_time.isoformat()} · seed {a.seed}\n'
                   f'REALISTIC_NOMINAL: {b.node_id} · {b.start_time.isoformat()} · seed {b.seed}')
        if a != b:
            caption += ' · Entradas operativas distintas; téngalo en cuenta al comparar.'
        if realistic.summary['TOTAL'].incomplete_excess_loss_packets:
            caption += ' · Balance realista incompleto: hay pérdidas pendientes.'
        self.caption.configure(text=caption)
        specs = [('rssi_mean_dbm', 'RSSI promedio', 'RSSI (dBm)'),
                 ('snr_mean_db', 'SNR promedio', 'SNR (dB)'),
                 ('pdr_percent', 'PDR', 'PDR (%)'),
                 ('loss_percent', 'Pérdida', 'Pérdida (%)')]
        positions = list(POSITIONS)
        by_position = {row['position']: row for row in rows}
        for ax, (field, title, unit) in zip(self.axes, specs):
            ax.clear()
            for offset, prefix, label, color in ((-0.2, 'ideal', 'Ideal', '#547c65'),
                                                 (0.2, 'realistic', 'Realista nominal', '#386998')):
                values = [by_position[p][f'{prefix}_{field}'] for p in positions]
                bars = ax.bar([i + offset for i in range(len(positions))], values, width=0.38,
                              label=label, color=color, zorder=3)
                if field != 'loss_percent':
                    # Alterna exterior/interior del extremo para evitar superposición.
                    padding = 3 if prefix == 'ideal' else -13
                    labels = [(f'{value:.1f}'.rstrip('0').rstrip('.') + ' %')
                              if field == 'pdr_percent' else f'{value:.1f}' for value in values]
                    ax.bar_label(bars, labels=labels, padding=padding, fontsize=8,
                                 bbox=dict(facecolor='white', edgecolor='none', alpha=0.85, pad=0.4))
            if field == 'loss_percent' and all(
                    by_position[p][f'{prefix}_{field}'] == 0
                    for p in positions for prefix in ('ideal', 'realistic')):
                ax.text(0.5, 0.57, 'Ideal: 0 % | Realista nominal: 0 %', transform=ax.transAxes,
                        ha='center', va='center', fontsize=9)
                ax.text(0.5, 0.36, 'Sin pérdidas en ambos escenarios', transform=ax.transAxes,
                        ha='center', va='center', fontsize=9, fontweight='bold')
            ax.margins(y=0.25)
            ax.set_xticks(range(len(positions)), positions)
            ax.set_title(title + ': Ideal vs Realista', fontsize=10)
            ax.set_xlabel('Posición')
            ax.set_ylabel(unit)
            ax.grid(axis='y', alpha=0.25)
            if field.endswith('percent'):
                ax.set_ylim(0, 120 if field == 'pdr_percent' else 110)
        # Una leyenda común fuera de los ejes deja visibles valores y mensajes.
        for legend in list(self.figure.legends):
            legend.remove()
        handles, labels = self.axes[0].get_legend_handles_labels()
        self.figure.legend(handles, labels, loc='outside upper center', ncol=2, frameon=False, fontsize=8)
        self.canvas.draw_idle()

    def set_busy(self, busy):
        pass  # Vista de solo lectura, sin cálculos ni controles de ejecución.
