"""Flujo Dash por HTTP y callbacks; no necesita navegador ni servicios externos."""
from copy import deepcopy
import csv
import io
import json
import pytest
from dash import no_update
from webapp.app import create_app,FORM_NAMES,BOOLS
from webapp.services import form_defaults

@pytest.fixture(scope="module")
def app():
    return create_app()

def args(scenario="realistic_nominal"):
    values=form_defaults(scenario)
    return [([True] if values[n] else []) if n in BOOLS else values[n] for n in FORM_NAMES]

def run(app,store=None,scenario="realistic_nominal",model=None):
    return app.v2_handlers["simulate"](1,store,scenario,
        model or ("fspl" if scenario=="ideal" else "log_distance_shadowing"),
        "2026-10-18T00:00:00","NODE-V2-HTTP",42,*args(scenario))

def test_app_layout_assets_and_dependencies_http(app):
    client=app.server.test_client()
    for path in ("/","/_dash-layout","/_dash-dependencies","/assets/style.css"):
        assert client.get(path).status_code==200
    layout=client.get("/_dash-layout").get_json()
    text=json.dumps(layout,ensure_ascii=False)
    assert "SIMULAR" in text and "Canal 65" in text
    assert "http://localhost:3000" not in text
    assert "OpenStreetMap" in text

def test_all_ids_unique_and_no_calculation_on_hover(app):
    def walk(obj):
        if hasattr(obj,"id"):
            yield obj.id
        children=getattr(obj,"children",None)
        for c in children if isinstance(children,(list,tuple)) else [children]:
            if c is not None and hasattr(c,"to_plotly_json"):
                yield from walk(c)
    ids=list(walk(app.layout))
    assert len(ids)==len(set(ids))
    dependencies=app.server.test_client().get("/_dash-dependencies").get_json()
    simulation=next(d for d in dependencies if "results-store.data" in d["output"])
    assert simulation["inputs"]==[{"id":"simulate","property":"n_clicks"}]
    assert simulation["prevent_initial_call"] is True

def test_scenario_results_stay_independent_and_compare_is_read_only(app):
    ideal,_,_,_=run(app,scenario="ideal")
    old=deepcopy(ideal["ideal"])
    both,status,options,value=run(app,store=ideal)
    assert both["ideal"]==old
    assert len(both["ideal"]["packets"])==len(both["realistic_nominal"]["packets"])==576
    assert value=="realistic_nominal" and len(options)==2
    before=deepcopy(both)
    outputs=app.v2_handlers["compare"](both)
    assert both==before
    assert len(outputs)==5
    present=app.v2_handlers["present"](both,"realistic_nominal","P3")
    assert len(present)==15
    assert both==before

def test_bad_form_preserves_previous_results(app):
    before=run(app)[0]
    invalid=args()
    invalid[FORM_NAMES.index("path_loss_exponent")]=0
    result=app.v2_handlers["simulate"](1,before,"realistic_nominal","log_distance_shadowing",
        "2026-10-18T00:00:00","NODE",42,*invalid)
    assert result[0] is no_update
    assert result[2] is no_update

@pytest.mark.parametrize("scenario",["ideal","realistic_nominal"])
def test_browser_csv_contains_scenario_and_actual_packet_values(app,scenario):
    store=run(app,scenario=scenario)[0]
    download=app.v2_handlers["download"](1,store,scenario)
    rows=list(csv.DictReader(io.StringIO(download["content"])))
    assert len(rows)==576
    assert {r["scenario"] for r in rows}=={scenario}
    assert float(rows[0]["rssi_dbm"])==store[scenario]["packets"][0]["rssi_dbm"]
    assert float(rows[-1]["snr_db"])==store[scenario]["packets"][-1]["snr_db"]
    assert download["filename"]==scenario+".csv"

def test_simulate_callback_via_real_dash_http_endpoint(app):
    client=app.server.test_client()
    key=next(k for k in app.callback_map if "results-store.data" in k)
    meta=app.callback_map[key]
    raw={"results-store":None,"scenario":"realistic_nominal","model":"log_distance_shadowing",
         "start-time":"2026-10-18T00:00:00","node-id":"NODE-V2-HTTP","seed":42,
         **dict(zip(FORM_NAMES,args()))}
    response=client.post("/_dash-update-component",json={
        "output":key,"outputs":[{"id":o.component_id,"property":o.component_property} for o in meta["output"]],
        "changedPropIds":["simulate.n_clicks"],"inputs":[{"id":"simulate","property":"n_clicks","value":1}],
        "state":[{"id":s["id"],"property":s["property"],"value":raw[s["id"]]} for s in meta["state"]]})
    assert response.status_code==200,response.get_data(as_text=True)[:500]
    data=response.get_json()["response"]["results-store"]["data"]["realistic_nominal"]
    assert len(data["packets"])==576
    assert data["summary"]["TOTAL"]["sent"]==576
    assert data["parameters"]["region"]=="AU915"

@pytest.mark.parametrize("model",["fspl","log_distance","log_distance_shadowing","two_ray","hata"])
def test_model_selection_from_web_callback(app,model):
    data,status,_,_=run(app,model=model)
    assert data["realistic_nominal"]["model"]==model
    assert len(data["realistic_nominal"]["packets"])==576

def test_sweep_callback_preserves_main_store(app):
    store=run(app)[0]
    saved=deepcopy(store)
    rows,status=app.v2_handlers["sweep"](1,"0 5","realistic_nominal","log_distance_shadowing",
        "2026-10-18T00:00:00","NODE-V2-HTTP",42,*args())
    assert len(rows)==14
    assert store==saved


def test_layout_containers_do_not_nest_raw_component_lists(app):
    def check(component):
        children=getattr(component,"children",None)
        items=children if isinstance(children,(list,tuple)) else [children]
        for child in items:
            assert not isinstance(child,(list,tuple)), "Lista anidada inválida para Dash/React"
            if hasattr(child,"to_plotly_json"):
                check(child)
    check(app.layout)
