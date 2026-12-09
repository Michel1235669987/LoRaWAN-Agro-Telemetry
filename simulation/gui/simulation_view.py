"""Reproducción de RealisticPacket ya calculados, con after(), sin modelo de radio."""
import tkinter as tk
from tkinter import ttk
from gui.widgets import ScrollableFrame

from simulator.geometry import POSITIONS, GATEWAY, PARCEL_WIDTH_M, PARCEL_HEIGHT_M
from gui.simulation_service import SCENARIO_LABELS, SCENARIO_DESCRIPTIONS, packet_geometry_fields
from gui.synthetic_telemetry import display_values, validate_association


class SimulationView(ScrollableFrame):
    SPEED_MS = {'1x': 1000, '10x': 100, '100x': 10, 'Instantáneo': 1}

    def __init__(self, parent, execute, status, scenario_changed=None):
        super().__init__(parent, padding=12)
        content = self.interior_frame
        self.status = status
        self.packets = ()
        self.telemetry = ()
        self.cursor = 0
        self._timer = None
        self.playing = False
        self.busy = False
        selector = ttk.Frame(content)
        selector.pack(fill='x', pady=(0, 6))
        ttk.Label(selector, text='Escenario:', font=('Segoe UI', 11, 'bold')).pack(side='left', padx=(0, 12))
        self.scenario = tk.StringVar(value='realistic_nominal')
        self.scenario_buttons = []
        for title, value in (('Ideal', 'ideal'), ('Realista nominal', 'realistic_nominal')):
            button = ttk.Radiobutton(selector, text=title, value=value, variable=self.scenario,
                                     command=scenario_changed or (lambda: self.set_packets((), self.scenario.get())))
            button.pack(side='left', padx=8)
            self.scenario_buttons.append(button)
        self.scenario_caption = ttk.Label(content, text=SCENARIO_LABELS[self.scenario.get()], style='Heading.TLabel')
        self.scenario_caption.pack(anchor='w')
        self.scenario_description = ttk.Label(content, text=SCENARIO_DESCRIPTIONS[self.scenario.get()])
        self.scenario_description.pack(anchor='w', pady=(0, 6))
        controls = ttk.Frame(content)
        controls.pack(fill='x')
        self.run_button = ttk.Button(controls, text='Ejecutar escenario seleccionado', command=execute)
        self.run_button.pack(side='left', padx=(0, 8))
        self.play_button = ttk.Button(controls, text='Reproducir', command=self.play)
        self.play_button.pack(side='left', padx=4)
        self.pause_button = ttk.Button(controls, text='Pausa', command=self.pause)
        self.pause_button.pack(side='left', padx=4)
        self.reset_button = ttk.Button(controls, text='Reiniciar', command=self.restart)
        self.reset_button.pack(side='left', padx=4)
        self.speed = tk.StringVar(value='10x')
        ttk.Combobox(controls, textvariable=self.speed, values=list(self.SPEED_MS),
                     state='readonly', width=13).pack(side='left', padx=10)
        ttk.Label(content, text='Un único nodo, reubicado P1 → P6. Velocidad visual: 1x = 1 paquete/s; intervalo simulado = 15 min.').pack(
            anchor='w', pady=6)
        panels = ttk.Panedwindow(content, orient='horizontal')
        panels.pack(fill='both', expand=True)
        left = ttk.LabelFrame(panels, text='Vista parcela · coordenadas en metros')
        right = ttk.LabelFrame(panels, text='Vista enlace · vista esquemática - no a escala')
        panels.add(left, weight=1)
        panels.add(right, weight=1)
        self.parcel = tk.Canvas(left, background='#f6faf6', highlightthickness=0, height=300)
        self.link = tk.Canvas(right, background='#f4f7fb', highlightthickness=0, height=300)
        self.parcel.pack(fill='both', expand=True)
        self.link.pack(fill='both', expand=True)
        self.parcel.bind('<Configure>', lambda event: self._draw_parcel())
        self.link.bind('<Configure>', lambda event: self._draw_link())
        packet_panels = ttk.Frame(content)
        packet_panels.pack(fill='x', pady=8)
        details = ttk.LabelFrame(packet_panels, text='MÉTRICAS DEL ENLACE · paquete activo', padding=8)
        details.pack(side='left', fill='both', expand=True)
        sensors = ttk.LabelFrame(packet_panels, text='TELEMETRÍA EDÁFICA SIMULADA', padding=8)
        sensors.pack(side='right', fill='y', padx=(8, 0))
        ttk.Label(sensors, text='Valor generado por nodo', font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        self.moisture_text = tk.StringVar(value='Humedad: —')
        self.temperature_text = tk.StringVar(value='Temperatura: —')
        ttk.Label(sensors, textvariable=self.moisture_text).pack(anchor='w')
        ttk.Label(sensors, textvariable=self.temperature_text).pack(anchor='w')
        ttk.Label(sensors, text='Valor recibido por la red', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(5, 0))
        self.received_telemetry = tk.StringVar(value='Sin telemetría configurada')
        ttk.Label(sensors, textvariable=self.received_telemetry).pack(anchor='w')
        ttk.Label(sensors, text='NO MEDIDO EN PARCELA', foreground='#8a4b12').pack(anchor='w', pady=(5, 0))
        ttk.Label(sensors, text='Referencia: Quito / Pichincha').pack(anchor='w')
        ttk.Label(sensors, text='Origen: datos sintéticos basados\\nen referencias regionales').pack(anchor='w')
        self.variables = {}
        labels = ['Paquete', 'Posición', 'Secuencia local', 'Timestamp', 'Canal AU915', 'Frecuencia',
                  'Distancia horizontal', 'Distancia 3D', 'RSSI', 'SNR', 'Sensibilidad', 'Umbral SNR']
        for index, label in enumerate(labels):
            row, column = divmod(index, 3)
            var = tk.StringVar(value='—')
            self.variables[label] = var
            ttk.Label(details, text=label + ':').grid(row=row, column=column * 2, sticky='w', padx=4, pady=3)
            ttk.Label(details, textvariable=var).grid(row=row, column=column * 2 + 1, sticky='w', padx=4)
            details.columnconfigure(column * 2 + 1, weight=1)
        self.state_label = ttk.Label(details, text='Sin simulación', font=('Segoe UI', 11, 'bold'))
        self.state_label.grid(row=4, column=0, columnspan=6, sticky='w', padx=4, pady=5)
        self.progress = ttk.Progressbar(content, maximum=576)
        self.progress.pack(fill='x')
        self.set_busy(False)

    def set_packets(self, packets, scenario='realistic_nominal', *, telemetry=()):
        packets, telemetry = tuple(packets), tuple(telemetry)
        if telemetry:
            validate_association(packets, telemetry)
        self.pause()
        self.telemetry = telemetry
        self.scenario.set(scenario)
        self.scenario_caption.configure(text=SCENARIO_LABELS[scenario])
        self.scenario_description.configure(text=SCENARIO_DESCRIPTIONS[scenario])
        self.packets = tuple(packets)
        self.cursor = 0
        self.progress.configure(maximum=max(1, len(self.packets)))
        self.set_busy(False)
        self._show_packet()

    def set_busy(self, busy):
        self.busy = busy
        if busy:
            self.pause()
        self.run_button.configure(state='disabled' if busy else 'normal')
        for button in self.scenario_buttons:
            button.configure(state='disabled' if busy else 'normal')
        for button in (self.play_button, self.pause_button, self.reset_button):
            button.configure(state='normal' if self.packets and not busy else 'disabled')

    def play(self):
        if not self.packets or self.busy or self.playing:
            return
        if self.cursor >= len(self.packets) - 1:
            self.cursor = 0
            self._show_packet()
        self.playing = True
        self.status('Reproduciendo paquetes calculados...')
        self._timer = self.after(self.SPEED_MS[self.speed.get()], self._advance)

    def _advance(self):
        self._timer = None
        if not self.playing:
            return
        if self.speed.get() == 'Instantáneo':
            self.cursor = len(self.packets) - 1
        else:
            self.cursor = min(self.cursor + 1, len(self.packets) - 1)
        self._show_packet()
        if self.cursor == len(self.packets) - 1:
            self.playing = False
            self.status('Reproducción completada; resultados sin cambios')
        else:
            self._timer = self.after(self.SPEED_MS[self.speed.get()], self._advance)

    def pause(self):
        self.playing = False
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None

    def restart(self):
        self.pause()
        if self.packets:
            self.cursor = 0
            self._show_packet()
            self.status('Reproducción reiniciada; no se recalculó el modelo')

    def _show_packet(self):
        self._show_telemetry()
        if not self.packets:
            for variable in self.variables.values():
                variable.set('—')
            self.state_label.configure(text='Escenario sin ejecutar', foreground='#32577c')
            self.progress['value'] = 0
            self._draw_parcel()
            self._draw_link()
            return
        p = self.packets[self.cursor]
        geometry = packet_geometry_fields(p)
        channel = 'No aplica' if geometry['channel_index'] is None else str(geometry['channel_index'])
        distance_3d = 'No aplica' if geometry['distance_3d_m'] is None else f"{geometry['distance_3d_m']:.3f} m"
        values = [f'{self.cursor + 1} / {len(self.packets)}', p.position,
                  f'{p.position_sequence} / 96', p.timestamp.isoformat(), channel,
                  f'{p.frequency_mhz:.3f} MHz', f"{geometry['horizontal_distance_m']:.3f} m",
                  distance_3d, f'{p.rssi_dbm:.3f} dBm', f'{p.snr_db:.3f} dB',
                  f'{p.receiver_sensitivity_dbm:.2f} dBm', f'{p.snr_threshold_db:.2f} dB']
        for var, value in zip(self.variables.values(), values):
            var.set(value)
        self.state_label.configure(text='RECIBIDO' if p.received else 'PERDIDO',
                                   foreground='#187044' if p.received else '#b3261e')
        self.progress['value'] = self.cursor + 1
        self._draw_parcel()
        self._draw_link()

    def _show_telemetry(self):
        sample = self.telemetry[self.cursor] if self.telemetry else None
        packet = self.packets[self.cursor] if self.packets else None
        values = display_values(packet, sample)
        self.moisture_text.set('Humedad: ' + values['moisture'])
        self.temperature_text.set('Temperatura: ' + values['temperature'])
        self.received_telemetry.set(values['received'])

    def _draw_parcel(self):
        canvas = self.parcel
        canvas.delete('all')
        w, h = max(canvas.winfo_width(), 200), max(canvas.winfo_height(), 180)
        scale = max(1, min((w - 90) / PARCEL_WIDTH_M, (h - 80) / PARCEL_HEIGHT_M))
        x0, y0 = (w - PARCEL_WIDTH_M * scale) / 2, (h + PARCEL_HEIGHT_M * scale) / 2
        canvas.create_rectangle(x0, y0 - PARCEL_HEIGHT_M * scale,
                                x0 + PARCEL_WIDTH_M * scale, y0, outline='#66896c', width=2)
        canvas.create_text(w / 2, y0 + 23, text=f'X · {PARCEL_WIDTH_M:g} m')
        canvas.create_text(x0 - 25, h / 2, text=f'Y\n{PARCEL_HEIGHT_M:g} m')
        active = self.packets[self.cursor].position if self.packets else None
        for name, position in POSITIONS.items():
            x, y = x0 + position.x_m * scale, y0 - position.y_m * scale
            radius = 9 if name == active else 6
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius,
                               fill='#db8c20' if name == active else '#517c61', outline='')
            canvas.create_text(x, y - 20, text=name, font=('Segoe UI', 10, 'bold'))
        canvas.create_text(w / 2, 16, text='Sitios de evaluación de un mismo nodo')

    def _draw_link(self):
        canvas = self.link
        canvas.delete('all')
        w, h = max(canvas.winfo_width(), 240), max(canvas.winfo_height(), 180)
        x1, x2, y = 70, w - 70, h / 2
        canvas.create_line(x1 + 15, y, x2 - 15, y, arrow='last', width=2, fill='#61778e')
        canvas.create_text(x1, y - 36, text='PARCELA')
        canvas.create_text(x2, y - 36, text='GATEWAY')
        canvas.create_rectangle(x1 - 14, y - 14, x1 + 14, y + 14, fill='#517c61', outline='')
        canvas.create_polygon(x2, y - 20, x2 - 14, y + 14, x2 + 14, y + 14, fill='#32577c')
        canvas.create_text(w / 2, h - 22, text='Vista esquemática - no a escala')
        canvas.create_text(x2, y + 35, text=f'G=({GATEWAY.x_m:g}, {GATEWAY.y_m:g}) m')
        if self.packets:
            packet = self.packets[self.cursor]
            geometry = packet_geometry_fields(packet)
            label = '3D' if geometry['distance_3d_m'] is not None else 'horizontal'
            distance = geometry['distance_3d_m'] if label == '3D' else geometry['horizontal_distance_m']
            canvas.create_text(w / 2, 32, text=f'{packet.position} → gateway · distancia {label}: {distance:.2f} m')
            color = '#187044' if packet.received else '#b3261e'
            canvas.create_oval(w / 2 - 6, y - 6, w / 2 + 6, y + 6, fill=color, outline='')
            canvas.create_text(w / 2, y + 65, text=f'Uplink {packet.sequence} · ' + ('RECIBIDO' if packet.received else 'PERDIDO'), fill=color)
