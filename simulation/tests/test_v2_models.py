"""Vectores matemáticos y dominios de los modelos adicionales; sin interfaz."""
import math
import pytest
from simulator.acceptance import meets_reception_target
from simulator.propagation import fspl,log_distance_path_loss
from simulator.propagation_models import PropagationModel,MODELS
from simulator.propagation_models.two_ray import two_ray_ground_path_loss,crossover_distance_m
from simulator.propagation_models.hata import (
    okumura_hata_path_loss,hata_applicability,HataApplicabilityWarning)

def test_registry_models():
    assert set(MODELS)=={"fspl","log_distance","log_distance_shadowing","two_ray","hata"}

@pytest.mark.parametrize("key",["unknown","",None,42,True])
def test_unknown_model_rejected(key):
    with pytest.raises(ValueError):PropagationModel(key)

@pytest.mark.parametrize("distance",[1,10,257,270,1000])
def test_existing_fspl_and_log_distance_are_reused(distance):
    assert PropagationModel("fspl")(distance,917.5)==fspl(distance,917.5)
    assert PropagationModel("log_distance")(distance,917.5)==log_distance_path_loss(distance,917.5)
    assert PropagationModel("log_distance_shadowing")(distance,917.5)==log_distance_path_loss(distance,917.5)

def test_two_ray_far_field_known_and_slope():
    # h_t=h_r=1 m; a 1 km la ley d^-4 da pérdida de 120 dB.
    kw=dict(node_height_m=1,gateway_height_m=1)
    assert two_ray_ground_path_loss(1000,917.5,**kw)==pytest.approx(120)
    assert two_ray_ground_path_loss(2000,917.5,**kw)-two_ray_ground_path_loss(1000,917.5,**kw)==pytest.approx(40*math.log10(2))

def test_two_ray_near_branch_and_frequency():
    kw=dict(node_height_m=1.5,gateway_height_m=15)
    expected=20*math.log10(4*math.pi*250*917.5e6/299792458)
    assert two_ray_ground_path_loss(250,917.5,**kw)==pytest.approx(expected)
    assert two_ray_ground_path_loss(250,918.2,**kw)>two_ray_ground_path_loss(250,916.8,**kw)

def test_two_ray_continuity_and_crossover_depend_on_frequency():
    kw=dict(node_height_m=1.5,gateway_height_m=15)
    cross=crossover_distance_m(917.5,**kw)
    near=two_ray_ground_path_loss(cross,917.5,**kw)
    far=40*math.log10(cross)-20*math.log10(1.5)-20*math.log10(15)
    assert near==pytest.approx(far,abs=1e-10)
    assert two_ray_ground_path_loss(cross*1.000001,917.5,**kw)==pytest.approx(near,abs=0.0001)

@pytest.mark.parametrize("field",["distance_m","frequency_mhz","node_height_m","gateway_height_m"])
@pytest.mark.parametrize("value",[0,-1,float("nan"),float("inf"),-float("inf"),"1",True,None])
def test_new_models_reject_invalid_physical_inputs(field,value):
    kw=dict(distance_m=1000,frequency_mhz=900,node_height_m=1.5,gateway_height_m=30)
    kw[field]=value
    for fn in (two_ray_ground_path_loss,okumura_hata_path_loss):
        with pytest.raises((ValueError,TypeError)):fn(**kw)

def test_hata_known_urban_vector_and_distance_slope():
    kw=dict(frequency_mhz=900,node_height_m=1.5,gateway_height_m=30)
    assert okumura_hata_path_loss(1000,**kw)==pytest.approx(126.40328648,abs=1e-7)
    assert okumura_hata_path_loss(10000,**kw)-okumura_hata_path_loss(1000,**kw)==pytest.approx(44.9-6.55*math.log10(30))

def test_hata_environment_corrections():
    kw=dict(distance_m=2000,frequency_mhz=900,node_height_m=1.5,gateway_height_m=50)
    urban=okumura_hata_path_loss(**kw)
    suburban=okumura_hata_path_loss(**kw,environment="suburban")
    rural=okumura_hata_path_loss(**kw,environment="rural")
    assert urban>suburban>rural
    assert urban-suburban==pytest.approx(2*math.log10(900/28)**2+5.4)
    assert urban-rural==pytest.approx(4.78*math.log10(900)**2-18.33*math.log10(900)+40.94)

def test_hata_warns_official_geometry_without_clamping():
    kw=dict(distance_m=257,frequency_mhz=917.5,node_height_m=1.5,gateway_height_m=15)
    messages=hata_applicability(**kw)
    assert len(messages)==2
    with pytest.warns(HataApplicabilityWarning,match="extrapolación"):
        result=okumura_hata_path_loss(**kw)
    assert math.isfinite(result)
    assert result!=okumura_hata_path_loss(1000,917.5,node_height_m=1.5,gateway_height_m=30)

@pytest.mark.parametrize("f,d,hm,hb",[(150,1000,1,30),(1500,20000,10,200),(900,5000,1.5,50)])
def test_hata_domain_includes_boundaries(f,d,hm,hb):
    assert not hata_applicability(d,f,node_height_m=hm,gateway_height_m=hb)

def test_hata_environment_invalid():
    with pytest.raises(ValueError):
        okumura_hata_path_loss(1000,900,node_height_m=1.5,gateway_height_m=30,environment="crop")

@pytest.mark.parametrize("loss,pdr,expected",[(0,100,True),(4.999999,95.000001,True),(5,95,False),(5.000001,94.999999,False),(100,0,False)])
def test_one_strict_target_for_loss_and_pdr(loss,pdr,expected):
    assert meets_reception_target(loss) is expected
    assert meets_reception_target(pdr,metric="pdr") is expected

@pytest.mark.parametrize("value",[float("nan"),float("inf"),-1,101,"95",True])
@pytest.mark.parametrize("metric",["loss","pdr"])
def test_criterion_rejects_invalid_percentages(value,metric):
    with pytest.raises((ValueError,TypeError)):meets_reception_target(value,metric=metric)

def test_undefined_metrics_and_custom_target():
    assert meets_reception_target(None) is False
    assert meets_reception_target(9,target_loss_percent=10) is True
    assert meets_reception_target(90,metric="pdr",target_loss_percent=10) is False
