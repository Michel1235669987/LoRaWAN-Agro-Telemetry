"""Tabla y gráficas del runner de sensibilidad, sin pérdidas inventadas."""
import tkinter as tk
from tkinter import ttk
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from gui.widgets import ScrollableFrame, DataTable, number


class SensitivityView(ScrollableFrame):
    def __init__(self, parent, execute, export):
        super().__init__(parent, padding=12)
        content = self.interior_frame
        self.rows = []
        ttk.Label(content, text='Prueba de estrés del margen: la atenuación NO representa pérdidas medidas del sitio.').pack(anchor='w')
        form = ttk.Frame(content)
        form.pack(fill='x', pady=8)
        ttk.Label(form, text='extra_loss_db:').pack(side='left')
        self.losses = tk.StringVar(value='0 5 10 15 18 20 22 25 30')
        self.entry = ttk.Entry(form, textvariable=self.losses, width=34)
        self.entry.pack(side='left', padx=8)
        self.run_button = ttk.Button(form, text='Ejecutar análisis de sensibilidad', command=execute)
        self.run_button.pack(side='left', padx=4)
        self.export_button = ttk.Button(form, text='Exportar resumen CSV', command=export, state='disabled')
        self.export_button.pack(side='left', padx=4)
        self.caption = ttk.Label(content, text='Usa Start time, Node ID y Seed de Configuración; solo varía extra_loss_db.')
        self.caption.pack(anchor='w')
        self.columns = [('extra_loss_db', 'Extra dB'), ('position', 'Posición'), ('sent', 'Enviados'),
                        ('received', 'Recibidos'), ('lost', 'Perdidos'), ('pdr_percent', 'PDR %'),
                        ('loss_percent', 'Pérdida %'), ('rssi_mean_dbm', 'RSSI prom\ndBm'),
                        ('rssi_min_dbm', 'RSSI mín\ndBm'), ('snr_mean_db', 'SNR prom\ndB'),
                        ('snr_min_db', 'SNR mín\ndB'), ('meets_pdr_target', 'PDR >95 %')]
        self.table = DataTable(content, self.columns, height=9)
        self.table.pack(fill='both', expand=True, pady=8)
        self.figure = Figure(figsize=(10, 2.8), dpi=100, layout='constrained')
        self.axes = list(self.figure.subplots(1, 2))
        self.canvas = FigureCanvasTkAgg(self.figure, content)
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.exclude_mousewheel(self.canvas.get_tk_widget())
        self._plot()

    def show_result(self, rows, inputs):
        self.rows = rows
        self.caption.configure(text=f'sensitivity_analysis · {inputs.node_id} · inicio {inputs.start_time.isoformat()} · seed {inputs.seed}')
        values = []
        for row in rows:
            values.append([number(row[key]) if isinstance(row[key], float) else row[key] for key, _ in self.columns])
        self.table.replace(values)
        if any(row['incomplete_excess_loss_packets'] for row in rows):
            self.caption.configure(text=self.caption.cget('text') + ' · BALANCE INCOMPLETO')
        self._plot()
        self.set_busy(False)

    def _plot(self):
        total = sorted((r for r in self.rows if r['position'] == 'TOTAL'), key=lambda row: row['extra_loss_db'])
        for ax, key, title, ylabel in zip(self.axes, ('pdr_percent', 'rssi_min_dbm'),
                ('PDR total vs atenuación adicional', 'RSSI mínimo total vs atenuación adicional'),
                ('PDR (%)', 'RSSI mínimo (dBm)')):
            ax.clear()
            ax.set_title(title, fontsize=10)
            ax.set_xlabel('Atenuación adicional controlada (dB)')
            ax.set_ylabel(ylabel)
            ax.grid(alpha=0.25)
            if total:
                ax.plot([row['extra_loss_db'] for row in total], [row[key] for row in total], 'o-', color='#386998')
            else:
                ax.text(0.5, 0.5, 'Sin resultados', transform=ax.transAxes, ha='center')
            if key == 'pdr_percent':
                ax.axhline(95, color='#ad5c28', linestyle='--', label='Criterio 95 % (referencia)')
                ax.set_ylim(0, 105)
                ax.legend(fontsize=8, loc='lower left')
        self.canvas.draw_idle()

    def set_busy(self, busy):
        self.entry.configure(state='disabled' if busy else 'normal')
        self.run_button.configure(state='disabled' if busy else 'normal')
        self.export_button.configure(state='normal' if self.rows and not busy else 'disabled')
