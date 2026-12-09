"""Ciclo de vida con dobles de prueba: sin ventanas, clics ni mainloop real."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from gui import app as module


def fake_app(**changes):
    app = SimpleNamespace(
        closed=False, _poll_id='poll', _config_id='config', _lift_id='lift',
        simulation_view=SimpleNamespace(pause=Mock()),
        test_job=SimpleNamespace(cancel=Mock()), after_cancel=Mock(), destroy=Mock(),
    )
    app.__dict__.update(changes)
    app.on_close = lambda: module.Application.on_close(app)
    return app


def test_close_stops_animation_tests_and_callbacks_before_destroying():
    app = fake_app()
    actions = []
    app.simulation_view.pause.side_effect = lambda: actions.append(('pause', app.closed))
    app.test_job.cancel.side_effect = lambda: actions.append(('cancel_tests', app.closed))
    app.after_cancel.side_effect = lambda timer: actions.append((timer, app.closed))
    app.destroy.side_effect = lambda: actions.append(('destroy', app.closed))
    app.on_close()
    assert actions == [(name, True) for name in ('pause', 'cancel_tests', 'poll', 'config', 'lift', 'destroy')]
    assert (app._poll_id, app._config_id, app._lift_id) == (None, None, None)
    app.on_close()
    app.destroy.assert_called_once()
    app.simulation_view.pause.assert_called_once()


def test_close_handles_partially_constructed_interface():
    app = fake_app(test_job=None, _poll_id=None, _config_id=None, _lift_id=None)
    del app.simulation_view
    app.on_close()
    assert app.closed
    app.after_cancel.assert_not_called()
    app.destroy.assert_called_once()


def test_destroyed_tk_widgets_and_callbacks_do_not_prevent_cleanup():
    app = fake_app()
    app.simulation_view.pause.side_effect = module.tk.TclError('widget already destroyed')
    app.after_cancel.side_effect = module.tk.TclError('interpreter destroyed')
    app.destroy.side_effect = module.tk.TclError('application already destroyed')
    app.on_close()
    app.test_job.cancel.assert_called_once()
    assert app.after_cancel.call_args_list == [call('poll'), call('config'), call('lift')]
    app.destroy.assert_called_once()
    app.on_close()  # Repetir el cierre tampoco debe generar errores.


def test_failed_test_process_cancellation_still_cancels_timers_and_destroys(caplog):
    app = fake_app()
    app.test_job.cancel.side_effect = OSError('process could not be terminated')
    app.on_close()
    assert app.after_cancel.call_count == 3
    app.destroy.assert_called_once()
    assert 'subproceso de pruebas' in caplog.text


def test_main_keyboardinterrupt_closes_without_traceback(monkeypatch, capsys, caplog):
    app = Mock()
    app.mainloop.side_effect = KeyboardInterrupt
    factory = Mock(return_value=app)
    monkeypatch.setattr(module, 'Application', factory)
    module.main()
    factory.assert_called_once_with()
    app.mainloop.assert_called_once_with()
    app.on_close.assert_called_once_with()
    output = capsys.readouterr()
    assert '[GUI] Iniciando aplicación...' in output.out
    assert '[GUI] Interfaz lista.' in output.out
    assert 'Traceback' not in output.err
    assert not caplog.records


def test_main_also_cleans_up_after_normal_return(monkeypatch):
    app = Mock()
    monkeypatch.setattr(module, 'Application', Mock(return_value=app))
    module.main()
    app.on_close.assert_called_once_with()


def test_keyboardinterrupt_from_tk_callback_uses_same_close_path():
    app = fake_app()
    app._show_error = Mock()
    module.Application.report_callback_exception(app, KeyboardInterrupt, KeyboardInterrupt(), None)
    app.destroy.assert_called_once()
    app._show_error.assert_not_called()


def test_non_interrupt_callback_failure_keeps_error_reporting():
    app = fake_app()
    app._show_error = Mock()
    module.Application.report_callback_exception(app, ValueError, ValueError('bad input'), None)
    assert app._show_error.call_args.args[0] == 'bad input'
    app.destroy.assert_not_called()


def test_callbacks_do_not_touch_closed_interface():
    app = fake_app(closed=True)
    app.guard = Mock()
    app.load_config = Mock()
    app.lift = Mock()
    app._show_error = Mock()
    module.Application._load_initial_config(app)
    module.Application._lift_initial_window(app)
    module.Application.report_callback_exception(app, ValueError, ValueError('late event'), None)
    assert app._config_id is None
    assert app._lift_id is None
    app.guard.assert_not_called()
    app.lift.assert_not_called()
    app._show_error.assert_not_called()


def test_initial_lift_is_transient_and_does_not_set_topmost():
    app = fake_app()
    app.lift = Mock()
    app.attributes = Mock()
    module.Application._lift_initial_window(app)
    app.lift.assert_called_once_with()
    app.attributes.assert_not_called()
    assert app._lift_id is None


def test_configuration_callback_releases_timer_and_loads_config():
    app = fake_app()
    app.guard = Mock()
    app.load_config = Mock()
    module.Application._load_initial_config(app)
    assert app._config_id is None
    app.guard.assert_called_once_with(app.load_config)


def test_loading_config_prints_success_only_after_loading(monkeypatch, capsys):
    app = SimpleNamespace(config_view=SimpleNamespace(show_config=Mock()))
    config = {'profile': 'realistic'}
    monkeypatch.setattr(module.service, 'load_configuration', Mock(return_value=config))
    module.Application.load_config(app)
    app.config_view.show_config.assert_called_once_with(config)
    assert '[GUI] Configuración cargada.' in capsys.readouterr().out


@pytest.mark.parametrize('error', [RuntimeError('component unavailable'), KeyboardInterrupt()])
def test_failed_construction_closes_partial_root_without_real_tk(monkeypatch, error):
    # Se sustituye solo la construcción de Tk; nunca se abre una ventana.
    monkeypatch.setattr(module.tk.Tk, '__init__', lambda self: None)
    for name in ('title', 'geometry', 'minsize', 'resizable'):
        monkeypatch.setattr(module.Application, name, Mock())
    destroy = Mock()
    dialog = Mock()
    monkeypatch.setattr(module.Application, 'destroy', destroy)
    monkeypatch.setattr(module.ttk, 'Style', Mock(side_effect=error))
    monkeypatch.setattr(module.messagebox, 'showerror', dialog)
    with pytest.raises(type(error)):
        module.Application()
    destroy.assert_called_once()
    if isinstance(error, KeyboardInterrupt):
        dialog.assert_not_called()
    else:
        dialog.assert_called_once()
        assert 'component unavailable' in dialog.call_args.args[1]


def test_closed_app_does_not_launch_new_background_work():
    app = fake_app(closed=True)
    app._set_busy = Mock()
    app.set_status = Mock()
    work = Mock()
    module.Application._start_job(app, 'unused', work, Mock())
    app._set_busy.assert_not_called()
    work.assert_not_called()
