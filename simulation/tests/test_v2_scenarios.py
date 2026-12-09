"""JSON reproducible, exportaciones e historial en bases temporales."""
from copy import deepcopy
import csv
from datetime import datetime
import io
import json
from math import nan,inf
from pathlib import Path
import sqlite3
import pytest
from webapp import scenarios,exports
from webapp.services import run_experiment
from telemetry import run_history

@pytest.fixture(scope="module")
def preset():return scenarios.thesis_preset()
@pytest.fixture(scope="module")
def run():return run_experiment(start_time=datetime(2026,10,18),node_id="PART2-EXPORT",seed=42).to_store()

def test_thesis_preset_official_parameters_and_pending_calibration(preset):
    assert preset["name"]=="TESIS_OFICIAL"
    assert preset["radio_region"]=="AU915"
    p=preset["parameters"]
    assert (p["spreading_factor"],p["bandwidth_hz"],p["coding_rate"],p["tx_power_dbm"])==(7,125000,"4/5",14)
    assert p["enabled_channels"]==list(range(8,16))
    assert (p["path_loss_exponent"],p["spatial_sigma_db"],p["noise_figure_db"])==(3.5,4.47,6)
    assert preset["seed"]==42 and preset["model"]=="log_distance_shadowing"
    assert preset["geometry"]["gateway"]==dict(x_m=20.,y_m=-250.5)
    assert preset["profile"]["excess_loss"]["vegetation"]["gamma_db_per_m"] is None
    assert preset["profile"]["excess_loss"]["vegetation"]["max_attenuation_db"] is None

@pytest.mark.parametrize("mode",["ideal","realistic_nominal"])
def test_json_roundtrip_reproduces_packets_including_synthetic_payload(mode):
    original=run_experiment(scenario=mode,start_time=datetime(2026,10,18),node_id="ROUNDTRIP",seed=42).to_store()
    document=scenarios.scenario_from_run(original)
    loaded=scenarios.loads_scenario(scenarios.dumps_scenario(document))
    assert loaded==document
    regenerated=scenarios.run_saved_scenario(loaded).to_store()
    assert regenerated["packets"]==original["packets"]
    assert regenerated["summary"]==original["summary"]

def test_snapshot_remains_reproducible_without_reading_any_yaml(preset,monkeypatch):
    from webapp import services
    def fail(*a,**k):raise AssertionError("No debe releer un perfil guardado")
    expected=scenarios.run_saved_scenario(preset).to_store()
    monkeypatch.setattr(services,"load_realistic_profile",fail)
    monkeypatch.setattr(services,"load_ideal_configuration",fail)
    actual=scenarios.run_saved_scenario(scenarios.loads_scenario(scenarios.dumps_scenario(preset))).to_store()
    assert actual["packets"]==expected["packets"]

@pytest.mark.parametrize("field,value",[
 ("schema_version",2),("schema_version",True),("application_version","9.0"),
 ("mode","unknown"),("model","unknown"),("seed",-1),("seed",True),("seed",1.5),
 ("start_time","not-a-date"),("start_time",123),("node_id",""),("radio_region","EU868"),
 ("geometry",[]),("parameters",[]),("profile",[]),("ideal_profile",[]),("name",None)])
def test_invalid_json_fields_rejected(preset,field,value):
    doc=deepcopy(preset);doc[field]=value
    with pytest.raises((ValueError,TypeError)):scenarios.loads_scenario(json.dumps(doc))

@pytest.mark.parametrize("field,value",[
 ("spreading_factor",6),("spreading_factor",True),("bandwidth_hz",0),
 ("path_loss_exponent",0),("reference_distance_m",-1),("node_height_m",-1),
 ("spatial_sigma_db",-1),("temporal_rho",1),("tx_power_dbm",nan),
 ("noise_figure_db",inf),("enabled_channels",[]),("enabled_channels",[65]),
 ("diffraction_enabled",1),("hata_environment","unknown")])
def test_invalid_parameter_ranges_and_types(preset,field,value):
    doc=deepcopy(preset);doc["parameters"][field]=value
    with pytest.raises((ValueError,TypeError)):scenarios.loads_scenario(json.dumps(doc))

@pytest.mark.parametrize("payload",["{broken", "[]", "null", '"hello"', '{"schema_version":1}',b"\xff", " "*8_000_001], ids=["corrupt","array","null","text","missing","non_utf8","oversized"])
def test_corrupt_or_oversized_json_rejected(payload):
    with pytest.raises(ValueError):scenarios.loads_scenario(payload)

def test_json_inconsistent_or_unknown_structure_rejected(preset):
    for mutation in (
        lambda d:d.update(unexpected=True),
        lambda d:d["parameters"].pop("noise_figure_db"),
        lambda d:d["geometry"].update(width_m=41),
        lambda d:d["geometry"]["positions"]["P1"].update(x_m=6),
        lambda d:d["profile"]["radio"].update(spreading_factor=12)):
        doc=deepcopy(preset);mutation(doc)
        with pytest.raises(ValueError):scenarios.loads_scenario(json.dumps(doc))

def test_export_csv_contains_576_real_values_and_required_columns(run):
    rows=list(csv.DictReader(io.StringIO(exports.packets_csv(run))))
    assert len(rows)==576
    assert set(rows[0])>=set(("scenario","position","frequency_mhz","channel_index","distance_2d_m",
        "distance_3d_m","rssi_dbm","snr_db","received","pdr_percent","loss_percent","rssi_margin_db","snr_margin_db"))
    for row,packet in zip(rows,run["packets"]):
        assert row["scenario"]==run["scenario"]
        assert float(row["rssi_dbm"])==packet["rssi_dbm"]
        assert float(row["snr_db"])==packet["snr_db"]
        assert row["received"]==str(packet["received"])
        assert float(row["rssi_margin_db"])==packet["rssi_dbm"]-packet["receiver_sensitivity_dbm"]
        assert float(row["pdr_percent"])==run["summary"][packet["position"]]["pdr_percent"]
    assert exports.packets_csv(run)==exports.packets_csv(run)

def test_ideal_export_does_not_invent_channel_or_use_3d():
    run=run_experiment(scenario="ideal",start_time=datetime(2026,10,18),node_id="IDEAL",seed=42).to_store()
    row=next(csv.DictReader(io.StringIO(exports.packets_csv(run))))
    assert row["channel_index"]==""
    assert row["distance_3d_used"]=="False"
    assert row["scenario"]=="ideal"

def test_json_export_config_results_preserved(run):
    before=deepcopy(run);data=json.loads(exports.results_json(run))
    assert data["results"]==run
    assert scenarios.validate_scenario(data["scenario"])["seed"]==42
    assert run==before

def test_printable_html_self_contained_escape_and_units(run):
    data=deepcopy(run);data["warnings"].append("<script>alert('test')</script>")
    result=exports.summary_html(data)
    assert result.startswith("<!doctype html>")
    assert "plotly.js" in result.lower()
    assert '<script src="https://cdn.plot.ly' not in result
    assert "&lt;script&gt;" in result
    assert "PDR %" in result and "SINTÉTICO" in result
    assert "2026-10-18" in result

def test_history_is_additive_persistent_and_read_only_until_explicit_save(tmp_path,run):
    path=tmp_path/"existing.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE telemetry (value TEXT)")
        connection.execute("INSERT INTO telemetry VALUES (?)",("preserved",))
        connection.execute("CREATE TABLE other (id INTEGER)")
    before=path.read_bytes()
    assert run_history.list_runs(path)==[]
    assert path.read_bytes()==before
    first=run_history.save_run(run,path)
    second=run_history.save_run(run,path)
    assert first!=second
    rows=run_history.list_runs(path)
    assert len(rows)==2
    assert rows[0]["sent"]==576
    assert rows[0]["model"]=="log_distance_shadowing"
    assert rows[0]["seed"]==42 and rows[0]["spatial_sigma_db"]==4.47
    loaded=run_history.get_run(first,path)
    assert loaded["results"]==run
    assert scenarios.run_saved_scenario(loaded["scenario"]).to_store()["packets"]==run["packets"]
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT value FROM telemetry").fetchall()==[("preserved",)]
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='other'").fetchone()
    with pytest.raises(ValueError):run_history.get_run("' OR 1=1 --",path)

def test_empty_history_does_not_create_database(tmp_path):
    path=tmp_path/"missing.db"
    assert run_history.list_runs(path)==[]
    assert not path.exists()
    with pytest.raises(ValueError):run_history.get_run("missing",path)

@pytest.mark.parametrize("bad",[0,-1,1001,1.,True])
def test_history_limit_validation(tmp_path,bad):
    with pytest.raises(ValueError):run_history.list_runs(tmp_path/"db",limit=bad)

def test_scenario_and_export_do_not_touch_yaml_or_archived_csv(run):
    paths=[Path("config/simulation.yaml"),Path("config/simulation_realistic.yaml")]
    paths+=list(Path("data").glob("*.csv"))
    before={p:p.read_bytes() for p in paths}
    scenarios.run_saved_scenario(scenarios.scenario_from_run(run))
    exports.packets_csv(run);exports.results_json(run)
    assert before=={p:p.read_bytes() for p in paths}


def test_scenario_rejects_obstacle_outside_link_at_load(preset):
    data=deepcopy(preset)
    data["profile"]["environment"]["positions"]["P1"]["obstacles"]=[
        dict(name="CONTROLLED",obstacle_type="wall",distance_from_node_m=1000.,height_m=5.,enabled=True)]
    with pytest.raises(ValueError):scenarios.loads_scenario(json.dumps(data))

def test_scenario_validates_ideal_profile_numbers(preset):
    data=deepcopy(preset);data["ideal_profile"]["channel"]["noise_figure_db"]="invalid"
    with pytest.raises(ValueError):scenarios.loads_scenario(json.dumps(data))

def test_scenario_rejects_unknown_radio_structure(preset):
    data=deepcopy(preset);data["profile"]["radio"]["unknown"]=1
    with pytest.raises(ValueError):scenarios.loads_scenario(json.dumps(data))
