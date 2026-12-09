"""Comparaciones y dimensionamiento: motores existentes, sin pérdidas impuestas."""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timedelta
from math import nan,inf
from pathlib import Path
import pytest
from simulator.geometry import POSITIONS,GATEWAY
from simulator.layouts import node_layout,spatial_indicators,validate_positions
from simulator.propagation_models import MODELS,PropagationModel
from simulator.acceptance import meets_reception_target
from simulator.propagation import received_power_dbm
from simulator.channel import thermal_noise_dbm,snr_db
from webapp import analysis,analysis_figures
from webapp.services import run_experiment,run_sweep

OPTIONS=dict(start_time=datetime(2026,10,18),node_id="PART2-TEST",seed=42)

@pytest.fixture(scope="module")
def nominal():return run_experiment(**OPTIONS,sensors=False).to_store()
@pytest.fixture(scope="module")
def models():return analysis.compare_models(**OPTIONS)
@pytest.fixture(scope="module")
def layouts():return analysis.compare_layouts(**OPTIONS)

def test_five_models_same_radio_geometry_seed_channel_and_thresholds(models):
    assert set(models["runs"])==set(MODELS)
    reference=models["runs"]["log_distance_shadowing"]
    for key,run in models["runs"].items():
        assert len(run["packets"])==576
        for actual,expected in zip(run["packets"],reference["packets"]):
            for field in ("timestamp","node_id","sequence","position","position_sequence","channel_index",
                          "frequency_mhz","bandwidth_hz","spreading_factor","tx_power_dbm","distance_3d_m",
                          "horizontal_distance_m","receiver_sensitivity_dbm","snr_threshold_db","noise_dbm"):
                assert actual[field]==expected[field]
        assert run["model"]==key
        assert run["parameters"]["seed"]==42
        if key!="log_distance_shadowing":
            assert all(p["total_shadowing_db"]==0 for p in run["packets"])

def test_model_summary_and_hata_domain_warning(models):
    for row in models["rows"]:
        assert row["sent"]==row["received"]+row["lost"]
        assert row["pdr_percent"]+row["loss_percent"]==pytest.approx(100)
        assert row["rssi_margin_mean_db"]==pytest.approx(row["rssi_mean_dbm"]+125)
    hata=models["runs"]["hata"]
    assert any("distancia fuera" in w.lower() for w in hata["warnings"])
    assert any("altura gateway/base fuera" in w.lower() for w in hata["warnings"])
    assert hata["packets"][0]["rssi_dbm"]!=models["runs"]["fspl"]["packets"][0]["rssi_dbm"]

def test_comparing_models_does_not_mutate_inputs(models):
    overrides={"path_loss_exponent":3.2}
    before=deepcopy(overrides)
    analysis.compare_models(**OPTIONS,overrides=overrides)
    assert overrides==before

def test_models_reject_ideal_instead_of_mislabeling_five_fspl_runs():
    with pytest.raises(ValueError):analysis.compare_models(**OPTIONS,scenario="ideal")

@pytest.mark.parametrize("count,area,events",[(4,250,384),(6,1000/6,576),(8,125,768),(12,1000/12,1152)])
def test_layout_dimensions_traffic_and_positions(count,area,events,layouts):
    points=node_layout(count);row=next(r for r in layouts["rows"] if r["node_count"]==count)
    assert len(points)==count
    assert all(0<p.x_m<40 and 0<p.y_m<25 for p in points.values())
    assert row["area_per_node_m2"]==pytest.approx(area)
    assert row["events_per_node_day"]==96
    assert row["theoretical_events_day"]==row["sent"]==events
    assert row["total_hardware_count"]==count+1
    assert row["relative_complexity"]==pytest.approx(count/6)
    assert row["nearest_spacing_mean_m"]>0
    run=layouts["runs"][str(count)]
    assert Counter(p["position"] for p in run["packets"])==dict.fromkeys(points,96)
    assert {p["node_id"] for p in run["packets"]}=={OPTIONS["node_id"]}
    assert [p["sequence"] for p in run["packets"]]==list(range(1,events+1))
    assert [p["timestamp"] for p in run["packets"]]==[
        (OPTIONS["start_time"]+k*timedelta(minutes=15)).isoformat() for k in range(events)]
    assert row["sent"]==row["received"]+row["lost"]
    assert row["pdr_percent"]+row["loss_percent"]==pytest.approx(100)

def test_six_layout_exactly_official_and_nominal_unchanged(layouts,nominal):
    assert node_layout(6)==dict(POSITIONS)
    assert layouts["runs"]["6"]["packets"]==nominal["packets"]

def test_alternative_locations_do_not_inherit_official_obstacle_inventory():
    from simulator.realistic_simulation import load_realistic_profile
    profile=load_realistic_profile()
    profile["environment"]["positions"]["P1"]["obstacles"]=[
        dict(name="CONTROLLED",obstacle_type="wall",distance_from_node_m=100.,height_m=20.,enabled=True)]
    run=run_experiment(**OPTIONS,positions=node_layout(4),profile=profile,sensors=False)
    assert all(p.excess_loss_db==0 for p in run.packets)
    assert any("inventario" in w for w in run.warnings)

@pytest.mark.parametrize("bad",[0,1,5,7,13,-1,6.,True,"6",None])
def test_layout_rejects_invalid_count(bad):
    with pytest.raises((TypeError,ValueError)):node_layout(bad)

@pytest.mark.parametrize("bad",[{},[],{"TOTAL":next(iter(POSITIONS.values()))},{"P1":(1,2)}])
def test_positions_validation(bad):
    with pytest.raises((TypeError,ValueError)):validate_positions(bad)

def test_spatial_resolution_and_warning_not_calibrated_coverage(layouts):
    assert layouts["rows"][-1]["max_nearest_sample_distance_m"]<layouts["rows"][0]["max_nearest_sample_distance_m"]
    assert "no modela" in layouts["note"]
    assert "no demuestran" in layouts["note"]

def test_dimensioning_reproducible_and_ideal_preserved(layouts):
    again=analysis.compare_layouts(**OPTIONS)
    assert again==layouts
    with pytest.raises(ValueError):analysis.compare_layouts(**OPTIONS,scenario="ideal")

def test_position_comparison_read_only_with_distances_and_margins(nominal):
    snapshot=deepcopy(nominal);rows=analysis.position_comparison(nominal)
    assert [r["position"] for r in rows]==list(POSITIONS)
    assert all(r["distance_3d_m"]>=r["distance_2d_m"] for r in rows)
    assert all(r["rssi_margin_mean_db"]==pytest.approx(r["rssi_mean_dbm"]+125) for r in rows)
    assert nominal==snapshot

def test_heatmap_is_direct_model_evaluation_not_interpolation(nominal):
    data=analysis.deterministic_heatmap(nominal,resolution=5)
    p=nominal["parameters"];frequency=data["frequency_mhz"]
    assert len(data["rssi"])==5 and len(data["rssi"][0])==5
    from simulator.geometry import Position
    from simulator.link_geometry import distance_3d_m
    distance=distance_3d_m(Position(data["x"][2],data["y"][1]),
        node_height_m=p["node_height_m"],gateway_height_m=p["gateway_height_m"])
    model=PropagationModel(nominal["model"],p["reference_distance_m"],p["path_loss_exponent"],
                           p["node_height_m"],p["gateway_height_m"],p["hata_environment"])
    power=received_power_dbm(propagation_loss_db=model(distance,frequency),tx_power_dbm=p["tx_power_dbm"],
        tx_gain_dbi=p["tx_gain_dbi"],rx_gain_dbi=p["rx_gain_dbi"],extra_loss_db=p["extra_loss_db"])
    assert data["rssi"][1][2]==power
    assert data["snr"][1][2]==snr_db(power,thermal_noise_dbm(p["bandwidth_hz"],p["noise_figure_db"]))
    assert set(v for row in data["condition"] for v in row)<={0.,1.}
    assert "No interpola" in data["scope"]
    assert data["positions"]==nominal["parameters"]["positions"]

def test_heatmap_does_not_invent_continuous_shadowing_from_six_samples(nominal):
    changed=deepcopy(nominal)
    for row in changed["packets"]:row["rssi_dbm"]-=50
    for metric in changed["summary"].values():metric["rssi_mean_dbm"]-=50
    a=analysis.deterministic_heatmap(nominal,resolution=3)
    b=analysis.deterministic_heatmap(changed,resolution=3)
    assert a["rssi"]==b["rssi"]
    assert a["samples"]!=b["samples"]

@pytest.mark.parametrize("bad",[0,2,62,4.,True,None])
def test_heatmap_resolution_validation(nominal,bad):
    with pytest.raises(ValueError):analysis.deterministic_heatmap(nominal,resolution=bad)

def test_heatmap_figures_units_and_no_smoothing(nominal):
    data=analysis.deterministic_heatmap(nominal,resolution=3)
    for field,unit in (("rssi","dBm"),("snr","dB"),("condition","0 = no / 1 = sí")):
        fig=analysis_figures.heatmap(data,field)
        assert fig.data[0].zsmooth is False
        assert fig.data[0].colorbar.title.text==unit
        assert list(fig.data[1].text)==list(POSITIONS)

def test_sensitivity_reference_calculated_not_forced(nominal):
    losses=[0,5,10,15,18,20,22,25,30]
    rows=run_sweep(**OPTIONS,losses=losses)
    totals=[r for r in rows if r["position"]=="TOTAL"]
    assert len(totals)==9
    assert [r["pdr_percent"] for r in totals]==pytest.approx([100]*6+[100*5/6,50,100/6])
    for loss,row in zip(losses,totals):
        assert row["rssi_mean_dbm"]==pytest.approx(nominal["summary"]["TOTAL"]["rssi_mean_dbm"]-loss)
        assert row["pdr_percent"]==row["received"]/row["sent"]*100
        assert row["meets_target"]==meets_reception_target(row["loss_percent"])

@pytest.mark.parametrize("pdr,expected",[(0,False),(94.99,False),(95.,False),(95.01,True),(100.,True)])
def test_project_boundary_is_strict(pdr,expected):
    assert meets_reception_target(pdr,metric="pdr") is expected


def test_condition_heatmap_has_fixed_binary_scale(nominal):
    fig=analysis_figures.heatmap(analysis.deterministic_heatmap(nominal,resolution=3),"condition")
    assert fig.data[0].zmin==0 and fig.data[0].zmax==1
    assert list(fig.data[0].colorbar.tickvals)==[0,1]

def test_zero_loss_model_chart_does_not_invent_nonzero_bars(models):
    fig=analysis_figures.model_chart(models,"loss_percent","Pérdida","%")
    assert list(fig.data[0].y)==[0]*5
    assert any("Sin pérdidas" in a.text for a in fig.layout.annotations)
