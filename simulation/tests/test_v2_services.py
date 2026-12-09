"""Regresión real del motor y configuración V2 sin navegador, broker ni escritura DB."""
from copy import deepcopy
from dataclasses import asdict,fields
from datetime import datetime
from pathlib import Path
import hashlib
import json
import pytest
from gui.simulation_service import RunInputs,run_ideal,run_nominal
from simulator.realistic_simulation import RealisticPacket,run_realistic_simulation
from simulator.simulation import Packet
from webapp.services import run_experiment,run_sweep,form_defaults
from webapp import figures

START=datetime(2026,10,18)
OPTIONS=dict(start_time=START,node_id="NODE-V2-TEST",seed=42)
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope="module")
def real():
    return run_experiment(**OPTIONS)

@pytest.fixture(scope="module")
def ideal():
    return run_experiment(scenario="ideal",**OPTIONS)

def test_nominal_matches_original_engine_every_radio_field(real):
    previous=run_nominal(RunInputs(START,"NODE-V2-TEST",42))
    for old,new in zip(previous.packets,real.packets):
        assert {f.name:getattr(new,f.name) for f in fields(RealisticPacket)}==asdict(old)
    assert real.summary==previous.summary

def test_ideal_matches_original_engine_every_radio_field(ideal):
    previous=run_ideal(RunInputs(START,"NODE-V2-TEST",42))
    for old,new in zip(previous.packets,ideal.packets):
        assert {f.name:getattr(new,f.name) for f in fields(Packet) if not f.name.startswith("soil_")}=={
            k:v for k,v in asdict(old).items() if not k.startswith("soil_")}
    assert ideal.summary==previous.summary

@pytest.mark.parametrize("scenario",["ideal","realistic_nominal"])
def test_single_node_sequential_schedule(scenario):
    result=run_experiment(scenario=scenario,**OPTIONS)
    assert len(result.packets)==576
    assert [p.sequence for p in result.packets]==list(range(1,577))
    assert {p.node_id for p in result.packets}=={"NODE-V2-TEST"}
    assert [p.position for p in result.packets]==[f"P{i}" for i in range(1,7) for _ in range(96)]
    assert all((b.timestamp-a.timestamp).total_seconds()==900 for a,b in zip(result.packets,result.packets[1:]))

def test_reproducible_config_and_seed(real):
    assert run_experiment(**OPTIONS).to_store()==real.to_store()
    assert run_experiment(**{**OPTIONS,"seed":43}).to_store()!=real.to_store()

@pytest.mark.parametrize("model",["fspl","log_distance","log_distance_shadowing","two_ray","hata"])
def test_all_models_execute_without_artificial_loss(model):
    result=run_experiment(model=model,**OPTIONS)
    assert len(result.packets)==576
    for packet in result.packets:
        assert packet.received == (packet.rssi_dbm>=packet.receiver_sensitivity_dbm and packet.snr_db>=packet.snr_threshold_db)
        assert packet.channel_index in range(8,16)
        assert packet.frequency_mhz in (916.8,917,917.2,917.4,917.6,917.8,918,918.2)
        assert packet.excess_loss_db==0
    if model=="hata":
        assert any("fuera de" in m for m in result.warnings)
    if model!="log_distance_shadowing":
        assert all(p.total_shadowing_db==0 for p in result.packets)

def test_spatial_and_temporal_existing_logic(real):
    assert len({p.spatial_shadowing_db for p in real.packets if p.position=="P1"})==1
    assert all(p.temporal_shadowing_db==0 for p in real.packets)
    temporal=run_experiment(overrides=dict(temporal_sigma_db=1,temporal_rho=.8),**OPTIONS)
    assert len({p.temporal_shadowing_db for p in temporal.packets if p.position=="P1"})>1

def test_overrides_configure_radio_channels_and_budget():
    result=run_experiment(overrides=dict(spreading_factor=8,tx_power_dbm=10,coding_rate="4/6",
        receiver_sensitivity_dbm=-121,snr_threshold_db=-10,noise_figure_db=3,
        tx_gain_dbi=1,rx_gain_dbi=2,enabled_channels=[8,10],node_height_m=2,
        gateway_height_m=12,path_loss_exponent=3,extra_loss_db=2),**OPTIONS)
    assert {p.spreading_factor for p in result.packets}=={8}
    assert {p.tx_power_dbm for p in result.packets}=={10}
    assert {p.channel_index for p in result.packets}<={8,10}
    assert result.parameters["coding_rate"]=="4/6"
    assert all(p.node_height_m==2 and p.gateway_height_m==12 for p in result.packets)

def test_extra_loss_only_shifts_power_and_snr(real):
    extra=run_experiment(overrides=dict(extra_loss_db=5),**OPTIONS)
    for a,b in zip(real.packets,extra.packets):
        assert a.rssi_dbm-b.rssi_dbm==pytest.approx(5)
        assert a.snr_db-b.snr_db==pytest.approx(5)
        assert a.total_shadowing_db==b.total_shadowing_db
        assert a.channel_index==b.channel_index

def test_ideal_ignores_shadow_and_excess_overrides(ideal):
    other=run_experiment(scenario="ideal",overrides=dict(spatial_sigma_db=5,extra_loss_db=20),**OPTIONS)
    assert other.packets==ideal.packets

def test_ideal_bandwidth_edit_is_explicit_analytical_comparison():
    r=run_experiment(scenario="ideal",overrides=dict(bandwidth_hz=250000),**OPTIONS)
    assert r.parameters["bandwidth_hz"]==250000
    assert any("BW del baseline" in s for s in r.warnings)

def test_yaml_archive_and_database_untouched(real):
    names=("config/simulation.yaml","config/simulation_realistic.yaml","config/soil_telemetry.yaml",
           "data/realistic_nominal.csv","data/sensitivity_analysis.csv","data/telemetry.db")
    def snapshot():
        # En un clon nuevo el historial SQLite todavía puede no existir.
        return {n: hashlib.sha256((ROOT/n).read_bytes()).digest()
                for n in names if (ROOT/n).is_file()}

    assert all((ROOT/n).is_file() for n in names if not n.endswith(".db"))
    before = snapshot()
    run_experiment(**OPTIONS)
    assert snapshot() == before

def test_sensor_payload_has_no_effect_on_radio(real):
    plain=run_experiment(sensors=False,**OPTIONS)
    for p,q in zip(real.packets,plain.packets):
        assert all(getattr(p,f.name)==getattr(q,f.name) for f in fields(RealisticPacket))
        assert p.soil_temperature_c is not None and p.soil_moisture_percent is not None

def test_summary_and_store_are_finite_structured_and_consistent(real):
    store=real.to_store()
    json.dumps(store,allow_nan=False)
    for name,m in store["summary"].items():
        packets=real.packets if name=="TOTAL" else [p for p in real.packets if p.position==name]
        assert m["sent"]==len(packets)==m["received"]+m["lost"]
        assert m["pdr_percent"]+m["loss_percent"]==pytest.approx(100)
        assert m["meets_target"]==(m["loss_percent"]<5)
    assert store["fresnel"]["P1"]["obstacles"]==[]
    assert store["fresnel"]["P1"]["midpoint_radius_m"]>0
    assert real.parameters["region"]=="AU915"

def test_sweep_reuses_same_radio_and_zero_nominal(real):
    rows=run_sweep(losses=[0,20,22],**OPTIONS)
    total=[r for r in rows if r["position"]=="TOTAL"]
    assert len(rows)==21
    assert total[0]["rssi_mean_dbm"]==real.summary["TOTAL"].rssi_mean_dbm
    assert total[0]["rssi_mean_dbm"]-total[1]["rssi_mean_dbm"]==pytest.approx(20)
    assert total==[r for r in run_sweep(losses=[0,20,22],**OPTIONS) if r["position"]=="TOTAL"]

@pytest.mark.parametrize("change",[
    {"enabled_channels":[]},{"enabled_channels":[65]},{"enabled_channels":[8,8]},
    {"spreading_factor":6},{"spreading_factor":7.5},{"path_loss_exponent":0},
    {"node_height_m":-1},{"noise_figure_db":float("nan")},{"rx_gain_dbi":float("inf")},
    {"spatial_sigma_db":-1},{"temporal_rho":1},{"receiver_sensitivity_dbm":None},
    {"bandwidth_hz":0},{"bandwidth_hz":500000},{"coding_rate":"4/9"},
    {"extra_loss_db":-1},{"unknown":2}])
def test_invalid_configuration_rejected(change):
    with pytest.raises((TypeError,ValueError)):run_experiment(overrides=change,**OPTIONS)

def test_profile_objects_not_mutated():
    data=form_defaults();saved=deepcopy(data)
    run_experiment(overrides=data,**OPTIONS)
    assert data==saved

def test_zero_loss_annotation_and_fresnel_geometry(real):
    data=real.to_store()
    chart=figures.metric_chart(data,"loss_percent","Pérdida","%",percent=True)
    assert all(v==0 for v in chart.data[0].y)
    assert any("Sin pérdidas" in a.text for a in chart.layout.annotations)
    profile=figures.fresnel_profile(data,"P1")
    assert profile.data[0].fill=="toself"
    assert any("no verificado" in a.text for a in profile.layout.annotations)

def test_geographic_map_is_separate_and_token_free():
    geo=figures.geographic_map()
    assert geo.data[0].type=="scattermap"
    assert geo.layout.map.style=="open-street-map"
    assert figures.geographic_map(False).layout.map.style=="white-bg"
    technical=figures.technical_map("P1")
    assert any(GATEWAY_Y in list(trace.y or []) for trace in technical.data if hasattr(trace,"y"))

GATEWAY_Y=-250.5


def test_configured_obstacle_uses_existing_diffraction_and_can_be_disabled(tmp_path):
    import yaml
    profile=yaml.safe_load((ROOT/"config/simulation_realistic.yaml").read_text(encoding="utf-8"))
    profile["environment"]["positions"]["P1"]["obstacles"]=[
        dict(name="borde_controlado",obstacle_type="wall",distance_from_node_m=100,height_m=30)]
    path=tmp_path/"obstacle.yaml"
    path.write_text(yaml.safe_dump(profile),encoding="utf-8")
    active=run_experiment(config_path=path,**OPTIONS)
    disabled=run_experiment(config_path=path,overrides={"diffraction_enabled":False},**OPTIONS)
    assert all(p.excess_loss_db>0 for p in active.packets if p.position=="P1")
    assert all(p.excess_loss_db==0 for p in active.packets if p.position!="P1")
    assert all(p.excess_loss_db==0 for p in disabled.packets)
    assert active.fresnel["P1"]["obstacles"][0]["los_intersected"]

def test_vegetation_null_remains_unknown_not_an_invented_attenuation(tmp_path):
    import yaml
    profile=yaml.safe_load((ROOT/"config/simulation_realistic.yaml").read_text(encoding="utf-8"))
    profile["environment"]["positions"]["P2"]["obstacles"]=[
        dict(name="vegetacion_prueba",obstacle_type="vegetation",distance_from_node_m=100,
             height_m=10,vegetation_depth_m=5)]
    path=tmp_path/"vegetation.yaml"
    path.write_text(yaml.safe_dump(profile),encoding="utf-8")
    result=run_experiment(config_path=path,**OPTIONS)
    assert all(p.excess_loss_db==0 for p in result.packets)
    assert all(not p.excess_loss_complete for p in result.packets if p.position=="P2")
    assert any("Balance incompleto" in text for text in result.warnings)
