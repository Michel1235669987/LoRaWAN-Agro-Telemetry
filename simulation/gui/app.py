"""Aplicación de escritorio: python -m gui.app.

Los workers solo calculan/leen y encolan mensajes. Tk y matplotlib se actualizan
exclusivamente desde el hilo principal mediante after(). No hay sleep() en Tk.
"""
import logging
from queue import Empty, Queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import traceback
import webbrowser

from gui import simulation_service as service
from gui.config_view import ConfigView
from gui.simulation_view import SimulationView
from gui.results_view import ResultsView
from gui.comparison_view import ComparisonView
from gui.sensitivity_view import SensitivityView
from gui.test_view import TestView
from gui.synthetic_telemetry import NOTICE


class Application(tk.Tk):
    def __init__(self):
        super().__init__()
        # Inicializados antes de las pestañas para permitir cerrar un arranque parcial.
        self.closed = False
        self._poll_id = None
        self._config_id = None
        self._lift_id = None
        self.test_job = None
        try:
            self.title('LoRaWAN · Simulador de tesis')
            self.geometry('1200x750')
            self.minsize(1000, 680)
            self.resizable(True, True)
            self.nominal = None
            self.scenarios = service.ScenarioResults()
            self.busy = False
            self._events = Queue()
            style = ttk.Style(self)
            if 'clam' in style.theme_names():
                style.theme_use('clam')
            style.configure('Heading.TLabel', font=('Segoe UI', 12, 'bold'))
            style.configure('Treeview', rowheight=25)
            style.configure('Treeview.Heading', font=('Segoe UI', 9, 'bold'))
            style.configure('TNotebook.Tab', padding=(14, 7))
            header = ttk.Frame(self, padding=(14, 10))
            header.pack(fill='x')
            ttk.Label(header, text='LoRaWAN · ejecución y visualización del simulador', style='Heading.TLabel').pack(side='left')
            self.grafana_button = ttk.Button(header, text='Abrir Grafana', command=lambda: self.guard(self.open_grafana))
            self.grafana_button.pack(side='right')
            ttk.Label(self, text='  GUI: simulación y demostración · Grafana: dashboard de almacenamiento/análisis').pack(anchor='w')
            ttk.Label(self, text=NOTICE, foreground='#8a4b12').pack(anchor='w', padx=14)
            self.notebook = ttk.Notebook(self)
            self.notebook.pack(fill='both', expand=True, padx=10, pady=8)
            self.config_view = ConfigView(self.notebook, lambda: self.guard(self.execute_selected))
            self.simulation_view = SimulationView(self.notebook, lambda: self.guard(self.execute_selected), self.set_status,
                                                   lambda: self.guard(self.on_scenario_changed))
            self.results_view = ResultsView(self.notebook, lambda: self.guard(self.export_selected))
            self.comparison_view = ComparisonView(self.notebook)
            self.sensitivity_view = SensitivityView(self.notebook, lambda: self.guard(self.execute_sensitivity),
                                                    lambda: self.guard(self.export_sensitivity))
            self.test_view = TestView(self.notebook, lambda: self.guard(self.execute_tests))
            self.views = [self.config_view, self.simulation_view, self.results_view, self.comparison_view, self.sensitivity_view, self.test_view]
            for name, view in zip(('Configuración', 'Simulación', 'Resultados', 'Comparación Ideal vs Realista', 'Sensibilidad', 'Pruebas'), self.views):
                self.notebook.add(view, text=name)
            self.notebook.tab(self.comparison_view, state='disabled')
            self.status = tk.StringVar(value='Listo')
            ttk.Label(self, textvariable=self.status, relief='sunken', padding=(10, 5)).pack(fill='x', side='bottom')
            self.protocol('WM_DELETE_WINDOW', self.on_close)
            self._poll_id = self.after(80, self._poll)
            self._config_id = self.after_idle(self._load_initial_config)
            self._lift_id = self.after(100, self._lift_initial_window)
        except KeyboardInterrupt:
            self.on_close()
            raise
        except Exception as exc:
            logging.exception('[GUI] Falló la construcción de la interfaz.')
            try:
                messagebox.showerror('Error al iniciar la GUI',
                                     f'No se pudo cargar un componente de la interfaz:\n{exc}', parent=self)
            finally:
                self.on_close()
            raise

    def _load_initial_config(self):
        self._config_id = None
        if not self.closed:
            self.guard(self.load_config)

    def _lift_initial_window(self):
        self._lift_id = None
        if not self.closed:
            self.lift()  # Una sola vez; no usa -topmost ni mantiene el foco forzado.

    def load_config(self):
        self.config_view.show_config(service.load_configuration())
        print('[GUI] Configuración cargada.', flush=True)

    def set_status(self, text):
        self.status.set(text)

    def guard(self, action):
        if self.closed:
            return
        try:
            return action()
        except Exception as exc:
            self._show_error(str(exc), traceback.format_exc())

    def _show_error(self, message, detail):
        logging.error(detail)
        self.test_view.append('\n[Log de la aplicación]\n' + detail + '\n')
        self.set_status('Error: ' + message)
        messagebox.showerror('No se pudo completar la operación', message, parent=self)

    def report_callback_exception(self, exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            self.on_close()
            return
        if self.closed:
            return
        self._show_error(str(exc), ''.join(traceback.format_exception(exc_type, exc, tb)))

    def _set_busy(self, busy):
        self.busy = busy
        for view in self.views:
            view.set_busy(busy)
        self.grafana_button.configure(state='disabled' if busy else 'normal')

    def _start_job(self, label, work, finished):
        if self.closed or self.busy:
            return
        self._set_busy(True)
        self.set_status(label)
        def worker():
            try:
                result = work()
                self._events.put(('done', (finished, result)))
            except Exception as exc:
                self._events.put(('error', (str(exc), traceback.format_exc())))
        threading.Thread(target=worker, daemon=True, name='lorawan-gui-worker').start()

    def _poll(self):
        self._poll_id = None
        if self.closed:
            return
        try:
            for _ in range(200):
                if self.closed:
                    return
                kind, payload = self._events.get_nowait()
                if kind == 'log':
                    self.test_view.append(payload)
                elif kind == 'done':
                    self._set_busy(False)
                    callback, result = payload
                    self.guard(lambda: callback(result))
                elif kind == 'error':
                    self._set_busy(False)
                    self.test_view.summary.configure(text='Error de ejecución; consulte el log', foreground='#b3261e')
                    self._show_error(*payload)
        except Empty:
            pass
        finally:
            if not self.closed:
                self._poll_id = self.after(80, self._poll)

    @property
    def ideal_packets(self):
        return self.scenarios.ideal_packets

    @property
    def ideal_summary(self):
        return self.scenarios.ideal_summary

    @property
    def realistic_packets(self):
        return self.scenarios.realistic_packets

    @property
    def realistic_summary(self):
        return self.scenarios.realistic_summary

    def on_scenario_changed(self):
        if self.busy:
            return
        scenario = self.simulation_view.scenario.get()
        self._show_selected()
        config = service.load_ideal_configuration() if scenario == 'ideal' else service.load_configuration()
        self.config_view.show_config(config)
        self.set_status(f'{service.SCENARIO_LABELS[scenario]} · seleccionado')

    def _show_selected(self):
        scenario = self.simulation_view.scenario.get()
        result = self.scenarios.get(scenario)
        if result is not None and result.telemetry:
            self.simulation_view.set_packets(result.packets, scenario, telemetry=result.telemetry)
        else:
            self.simulation_view.set_packets(result.packets if result else (), scenario)
        if result is not None:
            self.results_view.show_result(result)
        else:
            self.results_view.clear(scenario)

    def execute_selected(self):
        if self.busy:
            return
        scenario = self.simulation_view.scenario.get()
        inputs = self.config_view.inputs()
        sensors = self.config_view.telemetry_config()
        self._start_job(f'Ejecutando {service.SCENARIO_LABELS[scenario]}...',
                        lambda: service.run_scenario_with_telemetry(inputs, scenario, sensors), self._scenario_ready)

    def execute_nominal(self):
        # Conserva el punto de entrada anterior para ejecutar explícitamente el nominal.
        if not self.busy:
            self.simulation_view.scenario.set('realistic_nominal')
            self.on_scenario_changed()
            self.execute_selected()

    def _scenario_ready(self, result):
        self.scenarios.store(result)
        if result.scenario == 'realistic_nominal':
            self.nominal = result
        self.simulation_view.scenario.set(result.scenario)
        self._show_selected()
        if self.scenarios.ideal is not None and self.scenarios.realistic is not None:
            self.comparison_view.show_results(self.scenarios.ideal, self.scenarios.realistic)
            self.notebook.tab(self.comparison_view, state='normal')
        self.notebook.select(self.simulation_view)
        self.set_status(f'{len(result.packets)} paquetes generados · {result.scenario} · listo para reproducir')

    _nominal_ready = _scenario_ready

    def execute_sensitivity(self):
        if self.busy:
            return
        inputs = self.config_view.inputs()
        losses = service.parse_losses(self.sensitivity_view.losses.get())
        def finished(rows):
            self.sensitivity_view.show_result(rows, inputs)
            self.notebook.select(self.sensitivity_view)
            self.set_status(f'Análisis de sensibilidad completado · {len(rows)} filas de resumen')
        self._start_job('Ejecutando análisis de sensibilidad...',
                        lambda: service.run_sensitivity(inputs, losses), finished)

    def _choose_csv(self, filename):
        return filedialog.asksaveasfilename(parent=self, title='Guardar en un CSV nuevo',
            initialdir=str(service.PROJECT_ROOT / 'data'), initialfile=filename,
            defaultextension='.csv', filetypes=[('CSV UTF-8', '*.csv')])

    def export_selected(self):
        if self.busy:
            return
        scenario = self.simulation_view.scenario.get()
        result = self.scenarios.get(scenario)
        if result is None:
            return
        output = self._choose_csv(f'{scenario}_telemetry.csv' if result.telemetry else f'{scenario}.csv')
        if output:
            self._start_job(f'Exportando {scenario}...', lambda: service.export_scenario(result, output),
                            lambda count: self.set_status(f'Exportación completada · {scenario} · {count} paquetes · {output}'))

    def export_nominal(self):
        if self.busy or self.nominal is None:
            return
        output = self._choose_csv('realistic_nominal_telemetry.csv' if self.nominal.telemetry else 'realistic_nominal.csv')
        if output:
            result = self.nominal
            self._start_job('Exportando paquetes nominales...', lambda: service.export_nominal(result, output),
                            lambda count: self.set_status(f'Exportación completada · {count} paquetes · {output}'))

    def export_sensitivity(self):
        if self.busy or not self.sensitivity_view.rows:
            return
        output = self._choose_csv('sensitivity_analysis_gui.csv')
        if output:
            rows = self.sensitivity_view.rows
            self._start_job('Exportando sensibilidad...', lambda: service.export_sensitivity(rows, output),
                            lambda count: self.set_status(f'Exportación completada · {count} filas · {output}'))

    def execute_tests(self):
        if self.busy:
            return
        self.test_view.begin()
        self.notebook.select(self.test_view)
        self.test_job = service.ProjectTestJob()
        job = self.test_job
        def finished(report):
            self.test_view.complete(report)
            self.set_status(f'Pruebas terminadas · {report.passed} passed · {report.failed} failed · código {report.returncode}')
        self._start_job('Ejecutando pruebas del proyecto...',
                        lambda: job.run(lambda text: self._events.put(('log', text))), finished)

    def open_grafana(self):
        def launch():
            if not webbrowser.open('http://localhost:3000', new=2):
                raise RuntimeError('No se pudo abrir el navegador predeterminado para Grafana.')
        self._start_job('Abriendo Grafana...', launch,
                        lambda result: self.set_status('Grafana abierto en el navegador · http://localhost:3000'))

    def on_close(self):
        """Cierre idempotente para la X, Ctrl+C y un arranque parcialmente construido."""
        if self.closed:
            return
        self.closed = True
        try:
            view = self.__dict__.get('simulation_view')
            if view is not None:
                try:
                    view.pause()
                except tk.TclError:
                    pass  # El intérprete o el widget pueden estar destruidos.
            if self.test_job is not None:
                try:
                    self.test_job.cancel()
                except Exception:
                    logging.exception('[GUI] No se pudo detener el subproceso de pruebas.')
            for name in ('_poll_id', '_config_id', '_lift_id'):
                callback_id = getattr(self, name)
                setattr(self, name, None)
                if callback_id is not None:
                    try:
                        self.after_cancel(callback_id)
                    except tk.TclError:
                        pass
        finally:
            try:
                self.destroy()
            except tk.TclError:
                pass

    # Conserva compatibilidad con quien ya utilizaba Application.close().
    close = on_close


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    print('[GUI] Iniciando aplicación...', flush=True)
    app = None
    try:
        app = Application()
        print('[GUI] Interfaz lista.', flush=True)
        app.mainloop()
    except KeyboardInterrupt:
        pass  # Ctrl+C es una solicitud de cierre, no un fallo del modelo.
    except Exception:
        logging.exception('[GUI] No se pudo iniciar o mantener la interfaz.')
    finally:
        if app is not None:
            app.on_close()


if __name__ == '__main__':
    main()
