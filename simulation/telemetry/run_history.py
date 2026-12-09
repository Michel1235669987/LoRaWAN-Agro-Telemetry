"""Historial V2 aditivo. No altera telemetry ni otras tablas de la base existente."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4
from webapp.scenarios import scenario_from_run, validate_scenario

DEFAULT_HISTORY_PATH=Path(__file__).resolve().parents[1]/"data"/"telemetry.db"
TABLE="simulation_runs_v2"
CREATE_SQL="""CREATE TABLE IF NOT EXISTS simulation_runs_v2 (
    run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
    model TEXT NOT NULL, mode TEXT NOT NULL, seed INTEGER NOT NULL,
    sf INTEGER NOT NULL, bandwidth_hz REAL NOT NULL, tx_power_dbm REAL NOT NULL,
    path_loss_exponent REAL NOT NULL, spatial_sigma_db REAL NOT NULL,
    sent INTEGER NOT NULL, received INTEGER NOT NULL,
    pdr_percent REAL, loss_percent REAL, rssi_mean_dbm REAL, snr_mean_db REAL,
    scenario_json TEXT NOT NULL, result_json TEXT NOT NULL
)"""

def save_run(run,database_path=DEFAULT_HISTORY_PATH):
    """Escritura explícita append-only; cada corrida tiene UUID y fecha UTC."""
    scenario=scenario_from_run(run)
    parameters=run["parameters"];total=run["summary"]["TOTAL"]
    scenario_json=json.dumps(scenario,ensure_ascii=False,allow_nan=False)
    result_json=json.dumps(run,ensure_ascii=False,allow_nan=False)
    path=Path(database_path);path.parent.mkdir(parents=True,exist_ok=True)
    run_id=str(uuid4());created=datetime.now(timezone.utc).isoformat()
    values=(run_id,created,run["model"],run["scenario"],parameters["seed"],parameters["spreading_factor"],
        parameters["bandwidth_hz"],parameters["tx_power_dbm"],parameters["path_loss_exponent"],
        parameters["spatial_sigma_db"],total["sent"],total["received"],total["pdr_percent"],
        total["loss_percent"],total["rssi_mean_dbm"],total["snr_mean_db"],scenario_json,result_json)
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            connection.execute(CREATE_SQL)
            connection.execute("INSERT INTO simulation_runs_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",values)
    return run_id

def _read_connection(database_path):
    path=Path(database_path)
    if not path.exists():return None
    connection=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    connection.row_factory=sqlite3.Row
    exists=connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone()
    if not exists:
        connection.close();return None
    return connection

def list_runs(database_path=DEFAULT_HISTORY_PATH,*,limit=100):
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError("Límite entre 1 y 1000.")
    connection=_read_connection(database_path)
    if connection is None:return []
    with closing(connection):
        return [dict(row) for row in connection.execute(
            "SELECT run_id,created_at,model,mode,seed,sf,bandwidth_hz,tx_power_dbm,path_loss_exponent,"
            "spatial_sigma_db,sent,received,pdr_percent,loss_percent,rssi_mean_dbm,snr_mean_db "
            "FROM simulation_runs_v2 ORDER BY created_at DESC,run_id DESC LIMIT ?",(limit,))]

def get_run(run_id,database_path=DEFAULT_HISTORY_PATH):
    if not isinstance(run_id,str) or not run_id.strip():raise ValueError("ID inválido.")
    connection=_read_connection(database_path)
    if connection is None:raise ValueError("No existe historial.")
    with closing(connection):
        row=connection.execute("SELECT scenario_json,result_json FROM simulation_runs_v2 WHERE run_id=?",(run_id,)).fetchone()
    if row is None:raise ValueError("Corrida no encontrada.")
    return dict(scenario=validate_scenario(json.loads(row["scenario_json"])),results=json.loads(row["result_json"]))
