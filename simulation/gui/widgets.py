"""Widgets comunes de presentación; no calculan resultados del modelo."""
import tkinter as tk
from tkinter import ttk


def number(value, digits=2):
    return 'N/A' if value is None else f'{value:.{digits}f}'


class WheelDelta:
    """Acumula deltas pequeños de touchpad sin perderlos por truncamiento."""

    def __init__(self):
        self.remainder = 0.0

    def steps(self, delta=0, button=None):
        if button in (4, 5):
            self.remainder = 0.0
            return -1 if button == 4 else 1
        movement = -delta / 120
        if movement * self.remainder < 0:
            self.remainder = 0.0
        self.remainder += movement
        steps = int(self.remainder)
        self.remainder -= steps
        return steps


class ScrollableFrame(ttk.Frame):
    """Scroll vertical local: no bind_all ni cambios a los datos de las vistas.

    Los eventos del toplevel se filtran por el widget bajo el cursor y la
    visibilidad de esta pestaña. Tablas, texto y canvases Matplotlib mantienen
    sus propios eventos. Los bindings se eliminan también al destruir el padre.
    """

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self._disposed = False
        self._wheel = WheelDelta()
        self._wheel_exclusions = set()
        self.scroll_canvas = tk.Canvas(
            self, width=1, height=1, highlightthickness=0)
        self.vertical_scrollbar = ttk.Scrollbar(
            self, orient='vertical', command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=self.vertical_scrollbar.set)
        self.scroll_canvas.grid(row=0, column=0, sticky='nsew')
        self.vertical_scrollbar.grid(row=0, column=1, sticky='ns')
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.interior_frame = ttk.Frame(self.scroll_canvas)
        self._interior_window = self.scroll_canvas.create_window(
            (0, 0), window=self.interior_frame, anchor='nw')
        self.interior_frame.bind('<Configure>', self._sync_region)
        self.scroll_canvas.bind('<Configure>', self._sync_region)
        self._toplevel = self.winfo_toplevel()
        self._wheel_bindings = {
            sequence: self._toplevel.bind(sequence, self._on_mousewheel, add='+')
            for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>')
        }
        self.bind('<Destroy>', self._on_destroy, add='+')

    def exclude_mousewheel(self, widget):
        """Reserva la rueda para un widget con interacción propia (Matplotlib)."""
        self._wheel_exclusions.add(widget)

    def _sync_region(self, event=None):
        if self._disposed:
            return
        canvas = self.scroll_canvas
        # Antes de mapear la pestaña, 1 px es un tamaño transitorio de Tk.
        # Solo fijamos el ancho: la altura natural permite detectar contenido nuevo.
        if canvas.winfo_width() > 1:
            canvas.itemconfigure(self._interior_window, width=canvas.winfo_width())
        canvas.configure(scrollregion=canvas.bbox('all'))

    def _owns_wheel(self, widget):
        if self._disposed or not self.winfo_viewable():
            return False
        while widget is not None and widget is not self:
            if widget in self._wheel_exclusions:
                return False
            if isinstance(widget, (ScrollableFrame, ttk.Treeview, tk.Text,
                                   tk.Listbox, ttk.Combobox, ttk.Spinbox,
                                   tk.Spinbox, ttk.Scrollbar, tk.Scrollbar)):
                return False
            widget = getattr(widget, 'master', None)
        return widget is self

    def _on_mousewheel(self, event):
        if self._disposed:
            return
        widget = self.winfo_containing(event.x_root, event.y_root)
        if not self._owns_wheel(widget):
            return
        if self.scroll_canvas.yview() == (0.0, 1.0):
            return
        steps = self._wheel.steps(
            getattr(event, 'delta', 0), getattr(event, 'num', None))
        if steps:
            self.scroll_canvas.yview_scroll(steps, 'units')
        return 'break'

    def _on_destroy(self, event):
        if event.widget is not self or self._disposed:
            return
        self._disposed = True
        for sequence, binding in self._wheel_bindings.items():
            try:
                self._toplevel.unbind(sequence, binding)
            except tk.TclError:
                pass  # El intérprete puede estar cerrándose con la ventana raíz.
        self._wheel_bindings.clear()
        self._wheel_exclusions.clear()


class DataTable(ttk.Frame):
    def __init__(self, parent, columns, height=8):
        super().__init__(parent)
        self.tree = ttk.Treeview(self, columns=[key for key, title in columns],
                                 show='headings', height=height)
        for key, title in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=95, minwidth=75, anchor='center', stretch=True)
        vertical = ttk.Scrollbar(self, orient='vertical', command=self.tree.yview)
        horizontal = ttk.Scrollbar(self, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.tag_configure('total', background='#e4edf7')

    def replace(self, rows):
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            self.tree.insert('', 'end', values=row, tags=('total',) if 'TOTAL' in row else ())
