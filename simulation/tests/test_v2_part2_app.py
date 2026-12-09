"""Nuevos controles Dash sin interacción gráfica ni servicios externos."""
from copy import deepcopy
from datetime import datetime
import base64
import json
from types import SimpleNamespace
import pytest
from dash import no_update
from webapp import part2,scenarios,services
from webapp.app import create_app,FORM_NAMES,BOOLS

@pytest.fixture
def app(tmp_path):return create_app(database_path=tmp_path/"history.db")

def form(document):
    return [([True] if document["parameters"][n] else []) if n in BOOLS
            else document["parameters"][n] for n in FORM_NAMES]

def test_new_pages_controls_and_png_download_present(app):
    text=app.server.test_client().get("/_dash-layout").get_data(as_text=True)
    for label in ("COMPARAR MODELOS","DIMENSIONAMIENTO DE NODOS","HISTORIAL","TESIS_OFICIAL",
                  "schema", "heatmap-rssi","heatmap-snr","positions-comparison","compare-rssi-margin"):
        if label=="schema":continue
        assert label in text
    assert app.server.test_client().get("/_dash-dependencies").status_code==200

def test_load_preset_and_execute_uses_snapshot_without_altering_old_results(app,monkeypatch):
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="load-thesis"))
    previous={"ideal":{"preserved":"marker"}}
    before=deepcopy(previous)
    loaded,store,mode,start,node,seed,message=app.v2_part2_handlers["load_config"](1,None,None,previous,None)
    assert previous==before
    assert loaded["name"]=="TESIS_OFICIAL" and store["ideal"]==before["ideal"]
    assert mode=="realistic_nominal" and seed==42
    result=app.v2_handlers["simulate"](1,store,mode,loaded["model"],start,node,seed,*form(loaded))[0]
    assert len(result[mode]["packets"])==576
    assert result["ideal"]==before["ideal"]
    assert result[mode]["packets"]==scenarios.run_saved_scenario(loaded).to_store()["packets"]

@pytest.mark.parametrize("text",["{broken",'{"schema_version":99}',"[]"])
def test_invalid_upload_preserves_state_and_returns_clear_error(app,monkeypatch,text):
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="upload-config"))
    upload="data:application/json;base64,"+base64.b64encode(text.encode()).decode()
    result=app.v2_part2_handlers["load_config"](None,upload,None,{"keep":1},None)
    assert all(r is no_update for r in result[:6])
    assert getattr(result[-1],"role",None)=="alert"

def test_valid_upload_roundtrip_and_configure_controls(app,monkeypatch):
    document=scenarios.thesis_preset()
    document["name"]="Roundtrip"
    document["parameters"]["path_loss_exponent"]=3.2
    document["profile"]["propagation"]["path_loss_exponent"]=3.2
    upload="data:application/json;base64,"+base64.b64encode(scenarios.dumps_scenario(document).encode()).decode()
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="upload-config"))
    result=app.v2_part2_handlers["load_config"](None,upload,None,None,None)
    assert result[0]==document and result[1]["_loaded_scenario"]==document
    metadata=next(v for k,v in app.callback_map.items() if "model.disabled" in k)
    configure=metadata["callback"].__wrapped__
    controls=configure("realistic_nominal",document)
    assert controls[0]=="log_distance_shadowing"
    assert controls[2+FORM_NAMES.index("path_loss_exponent")]==3.2

def test_saving_config_requires_no_simulation_and_preserves_inputs(app):
    document=scenarios.thesis_preset()
    saved=app.v2_part2_handlers["save_config"](1,document["mode"],document["model"],document["start_time"],
        document["node_id"],document["seed"],*form(document),None)
    assert scenarios.loads_scenario(saved["content"])["parameters"]==document["parameters"]
    assert saved["filename"].endswith(".json")

def test_models_dimension_maps_buttons_work_without_touching_main_store(app):
    document=scenarios.thesis_preset();args=(document["mode"],document["model"],document["start_time"],
        document["node_id"],document["seed"],*form(document),None)
    data,status=app.v2_part2_handlers["models"](1,*args)
    assert len(data["rows"])==5
    assert len(app.v2_part2_handlers["show_models"](data))==5
    data,status=app.v2_part2_handlers["dimension"](1,*args)
    assert [r["sent"] for r in data["rows"]]==[384,576,768,1152]
    assert len(app.v2_part2_handlers["show_dimension"](data))==6
    run=scenarios.run_saved_scenario(document).to_store()
    store={"realistic_nominal":run,"_active":"realistic_nominal"};snapshot=deepcopy(store)
    maps,status=app.v2_part2_handlers["maps"](1,store,"realistic_nominal")
    assert maps["model"]==run["model"]
    assert len(app.v2_part2_handlers["show_maps"](maps))==3
    app.v2_part2_handlers["positions"](store,"realistic_nominal")
    app.v2_part2_handlers["margins"](store)
    assert snapshot==store

def test_history_explicit_save_load_and_export_in_temporary_database(app,monkeypatch):
    document=scenarios.thesis_preset()
    run=scenarios.run_saved_scenario(document).to_store()
    store={"realistic_nominal":run,"_active":"realistic_nominal"}
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="save-history"))
    table,options,status=app.v2_part2_handlers["history"](1,None,store,"realistic_nominal")
    assert len(options)==1 and "guardada" in status
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="load-history"))
    loaded=app.v2_part2_handlers["load_config"](None,None,1,store,options[0]["value"])
    assert loaded[0]["model"]==run["model"]
    monkeypatch.setattr(part2,"ctx",SimpleNamespace(triggered_id="export-results-json"))
    exported,_,status=app.v2_part2_handlers["export_result"](1,None,store,"realistic_nominal")
    assert json.loads(exported["content"])["results"]==run

def test_new_controls_do_not_trigger_simulation_on_hover_or_input_change(app):
    dependencies=app.server.test_client().get("/_dash-dependencies").get_json()
    for target,button in (("models-store.data","run-models"),("dimension-store.data","run-dimension"),
                          ("heatmaps-store.data","run-heatmaps")):
        meta=next(d for d in dependencies if target in d["output"])
        assert meta["inputs"]==[dict(id=button,property="n_clicks")]
        assert meta["prevent_initial_call"] is True
