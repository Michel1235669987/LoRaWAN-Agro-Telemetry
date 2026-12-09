"""Pruebas en worker local; reutiliza el subproceso cancelable del proyecto."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from uuid import uuid4
from gui.simulation_service import ProjectTestJob

_EXECUTOR=ThreadPoolExecutor(max_workers=1,thread_name_prefix="v2-pytest")
_LOCK=Lock()
_JOBS={}


def start_tests():
    with _LOCK:
        if any(not j["future"].done() for j in _JOBS.values()):
            raise ValueError("Ya existe una ejecución de pruebas en curso.")
        if len(_JOBS)>=8:
            _JOBS.clear()
        token=uuid4().hex
        lines=[]
        job=ProjectTestJob()
        future=_EXECUTOR.submit(job.run,lambda line: lines.append(line))
        _JOBS[token]=dict(job=job,lines=lines,future=future)
    return token


def test_status(token):
    with _LOCK:
        item=_JOBS.get(token)
        if item is None:
            return {"done":True,"text":"Ejecución no disponible."}
        done=item["future"].done()
        text="".join(item["lines"])[-18000:]
        if done:
            try:
                report=item["future"].result()
                text+=f"\nResultado: {report.passed} aprobadas · {report.failed} fallidas · {report.errors} errores."
            except Exception as exc:
                text+=f"\nError al ejecutar pruebas: {exc}"
        return {"done":done,"text":text or "Iniciando pytest en un proceso independiente…"}


def cancel_tests(token):
    with _LOCK:
        if token in _JOBS:
            _JOBS[token]["job"].cancel()
