"""Layout y enrutamiento de scroll, sin mainloop ni movimientos físicos."""
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
from unittest.mock import Mock, patch
import os
from pathlib import Path
import subprocess
import sys

import pytest

from gui.widgets import ScrollableFrame, WheelDelta, DataTable


@pytest.mark.parametrize("delta, expected", [(120, -1), (-120, 1), (240, -2), (-360, 3), (0, 0)])
def test_windows_wheel_direction_and_steps(delta, expected):
    assert WheelDelta().steps(delta) == expected


def test_touchpad_accumulates_small_deltas():
    wheel = WheelDelta()
    assert [wheel.steps(-30) for _ in range(8)] == [0, 0, 0, 1, 0, 0, 0, 1]


def test_reversing_touchpad_direction_does_not_reuse_old_remainder():
    wheel = WheelDelta()
    assert wheel.steps(-90) == 0
    assert wheel.steps(60) == 0
    assert wheel.steps(60) == -1


@pytest.mark.parametrize("button, expected", [(4, -1), (5, 1)])
def test_linux_buttons(button, expected):
    assert WheelDelta().steps(button=button) == expected


@pytest.fixture(scope='module')
def tk_window():
    # Un intérprete compartido evita reinicializar Tcl/Tk para cada aserción.
    window = tk.Tk()
    window.attributes('-alpha', 0)
    yield window
    window.destroy()


@pytest.fixture
def root(tk_window):
    tk_window.geometry('500x260')
    yield tk_window
    for child in list(tk_window.winfo_children()):
        child.destroy()
    tk_window.update()



def populated_frame(root):
    frame = ScrollableFrame(root)
    frame.pack(fill='both', expand=True)
    for index in range(40):
        ttk.Label(frame.interior_frame, text=f"Sección {index}").pack(anchor='w')
    root.update()
    return frame


def test_creation_region_resizing_and_last_element_accessible(root):
    frame = populated_frame(root)
    canvas = frame.scroll_canvas
    assert canvas.bbox('all')[3] >= frame.interior_frame.winfo_reqheight()
    assert frame.interior_frame.winfo_width() == canvas.winfo_width()
    assert canvas.yview()[1] < 1
    canvas.yview_moveto(1)
    root.update()
    assert canvas.yview()[1] == pytest.approx(1)
    last = frame.interior_frame.winfo_children()[-1]
    assert last.winfo_rooty() + last.winfo_height() <= canvas.winfo_rooty() + canvas.winfo_height()
    root.geometry('850x450')
    root.update()
    assert frame.interior_frame.winfo_width() == canvas.winfo_width()
    assert frame.vertical_scrollbar.winfo_ismapped()


def test_content_growth_updates_scrollregion(root):
    frame = populated_frame(root)
    old_height = frame.scroll_canvas.bbox('all')[3]
    ttk.Label(frame.interior_frame, text="Última sección\n" * 20).pack()
    root.update()
    assert frame.scroll_canvas.bbox('all')[3] > old_height


def test_short_content_fills_viewport_without_need_to_scroll(root, monkeypatch):
    frame = ScrollableFrame(root)
    frame.pack(fill='both', expand=True)
    label = ttk.Label(frame.interior_frame, text='Corto')
    label.pack()
    root.update()
    assert frame.scroll_canvas.yview() == (0.0, 1.0)
    monkeypatch.setattr(frame, 'winfo_containing', lambda x, y: label)
    assert frame._on_mousewheel(SimpleNamespace(x_root=0, y_root=0, delta=-120)) is None


def test_wheel_scrolls_only_own_visible_content(root, monkeypatch):
    frame = populated_frame(root)
    label = frame.interior_frame.winfo_children()[0]
    monkeypatch.setattr(frame, 'winfo_containing', lambda x, y: label)
    event = SimpleNamespace(x_root=0, y_root=0, delta=-120)
    before = frame.scroll_canvas.yview()
    assert frame._on_mousewheel(event) == 'break'
    assert frame.scroll_canvas.yview()[0] > before[0]
    frame.pack_forget()
    root.update()
    before = frame.scroll_canvas.yview()
    assert frame._on_mousewheel(event) is None
    assert frame.scroll_canvas.yview() == before


@pytest.mark.parametrize("kind", ['table', 'text', 'combobox', 'plot', 'foreign', 'nested'])
def test_native_widgets_and_plots_keep_own_wheel(root, kind):
    frame = populated_frame(root)
    parent = frame.interior_frame
    if kind == 'table':
        table = DataTable(parent, [('a', 'A')])
        widget = table.tree
        assert widget.cget('yscrollcommand')
        assert widget.cget('xscrollcommand')
    elif kind == 'text':
        widget = tk.Text(parent)
    elif kind == 'combobox':
        widget = ttk.Combobox(parent)
    elif kind == 'plot':
        widget = tk.Canvas(parent)
        frame.exclude_mousewheel(widget)
    elif kind == 'foreign':
        widget = ttk.Label(root)
    else:
        widget = ScrollableFrame(parent).interior_frame
    assert not frame._owns_wheel(widget)


def test_destroy_removes_only_owned_bindings_and_no_global_bindings(root):
    global_before = root.bind_all('<MouseWheel>')
    other = root.bind('<MouseWheel>', lambda event: None, add='+')
    frame = populated_frame(root)
    bindings = dict(frame._wheel_bindings)
    assert root.bind_all('<MouseWheel>') == global_before
    frame.destroy()
    assert frame._disposed
    assert not frame._wheel_bindings
    assert other in root.bind('<MouseWheel>')
    for sequence, binding in bindings.items():
        assert binding not in root.bind(sequence)
        assert not root.tk.call('info', 'commands', binding)
    assert frame._on_mousewheel(SimpleNamespace()) is None


def test_notebook_switch_preserves_scroll_and_isolates_tabs(root):
    notebook = ttk.Notebook(root)
    notebook.pack(fill='both', expand=True)
    frames = [ScrollableFrame(notebook) for _ in range(2)]
    for index, frame in enumerate(frames):
        notebook.add(frame, text=str(index))
        for _ in range(40):
            ttk.Label(frame.interior_frame, text='Contenido').pack()
    root.update()
    frames[0].scroll_canvas.yview_moveto(.4)
    before = frames[0].scroll_canvas.yview()
    notebook.select(frames[1])
    root.update()
    assert not frames[0]._owns_wheel(frames[0].interior_frame)
    assert not frames[1]._owns_wheel(frames[0].interior_frame)
    assert frames[1]._owns_wheel(frames[1].interior_frame)
    notebook.select(frames[0])
    root.update()
    assert frames[0].scroll_canvas.yview() == before


def test_all_existing_tabs_construct_resize_and_close_without_mainloop():
    # El fixture tk_window sigue vivo hasta terminar este módulo. Application
    # necesita su propia raíz: aislarla evita dos Tk simultáneos en el hilo de
    # pytest y conserva las comprobaciones reales de construcción/redimensión.
    project = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, '-B', '-c',
         'from tests.test_gui_scroll import _check_all_existing_tabs; _check_all_existing_tabs()'],
        cwd=project, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=60,
        env=dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1'),
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    assert result.returncode == 0, (
        'Falló la comprobación GUI en su proceso aislado. '
        'Si no puede cargar init.tcl, revise Tcl/Tk del Python del proyecto.\\n'
        + result.stdout + result.stderr
    )


def _check_all_existing_tabs():
    from gui.app import Application
    from gui.test_view import TestView

    # El hijo comienza sin raíces de otros tests ni parches de Tkinter.
    assert tk._default_root is None
    errors = Mock()
    # No simulación, pytest desde la GUI ni mainloop: solo geometría y cierre.
    with patch.multiple(
        Application, _load_initial_config=lambda self: None,
        _poll=lambda self: None, _lift_initial_window=lambda self: None,
        report_callback_exception=errors,
    ):
        app = Application()
        assert tk._default_root is app
        app.attributes('-alpha', 0)
        try:
            assert len(app.notebook.tabs()) == 6
            for size in ('1000x680', '1500x1000'):
                app.geometry(size)
                for view in app.views:
                    app.notebook.tab(view, state='normal')
                    app.notebook.select(view)
                    app.update()
                    if isinstance(view, ScrollableFrame):
                        assert view.interior_frame.winfo_width() == view.scroll_canvas.winfo_width()
                        view.scroll_canvas.yview_moveto(1)
                        assert view.scroll_canvas.yview()[1] == pytest.approx(1)
                    else:
                        assert isinstance(view, TestView)
                        assert view.output.cget('yscrollcommand')
            for view in (app.results_view, app.comparison_view, app.sensitivity_view):
                assert view.canvas.get_tk_widget() in view._wheel_exclusions
            assert app.results_view.telemetry_canvas.get_tk_widget() in app.results_view._wheel_exclusions
        finally:
            app.on_close()
        assert app.closed
        assert all(view._disposed for view in app.views if isinstance(view, ScrollableFrame))
        errors.assert_not_called()
        assert tk._default_root is None
