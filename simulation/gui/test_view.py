"""Salida de pytest en vivo; este módulo es una vista, no una prueba pytest."""
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

__test__ = False


class TestView(ttk.Frame):
    __test__ = False

    def __init__(self, parent, execute):
        super().__init__(parent, padding=12)
        ttk.Label(self, text=r'pytest -q --basetemp=.\.pytest_tmp · mismo entorno Python de la aplicación').pack(anchor='w')
        self.run_button = ttk.Button(self, text='Ejecutar pruebas del proyecto', command=execute)
        self.run_button.pack(anchor='w', pady=8)
        self.summary = ttk.Label(self, text='Sin ejecutar', font=('Segoe UI', 12, 'bold'))
        self.summary.pack(anchor='w', pady=6)
        self.output = ScrolledText(self, wrap='word', font=('Consolas', 10), state='disabled')
        self.output.pack(fill='both', expand=True)

    def begin(self):
        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.configure(state='disabled')
        self.summary.configure(text='Ejecutando pruebas...', foreground='#32577c')

    def append(self, text):
        self.output.configure(state='normal')
        self.output.insert('end', text)
        self.output.see('end')
        self.output.configure(state='disabled')

    def complete(self, report):
        state = 'Canceladas' if report.cancelled else ('Aprobadas' if report.returncode == 0 else 'Fallaron / error de ejecución')
        self.summary.configure(
            text=f'{report.passed} passed · {report.failed} failed · {report.errors} errors · {state}',
            foreground='#187044' if report.returncode == 0 and not report.cancelled else '#b3261e')

    def set_busy(self, busy):
        self.run_button.configure(state='disabled' if busy else 'normal')
