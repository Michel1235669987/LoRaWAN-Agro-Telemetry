"""Interfaz principal V2: python -m webapp.app."""
import argparse
import csv
import io
import json
from datetime import datetime
from pathlib import Path
from dash import Dash, Input, Output, State, dcc, html, no_update
from simulator.geometry import POSITIONS, GATEWAY
from simulator.au915 import get_uplink_channels
from simulator.realistic_simulation import DEFAULT_PROFILE_PATH
from simulator.propagation_models import MODELS
from webapp import services, figures, jobs, part2, exports
from telemetry.run_history import DEFAULT_HISTORY_PATH

SECTIONS=("dashboard","escenario","radio","propagacion","resultados","analisis","metodologia")+part2.EXTRA_SECTIONS
LABELS=("Dashboard","Escenario","Radio","Propagación","Resultados","Análisis","Metodología")+part2.EXTRA_LABELS
FORM_NAMES=tuple(services.FIELDS)+tuple(sorted(services.EXTRA_FIELDS))
BOOLS=("diffraction_enabled","vegetation_enabled","combine_excess_losses")
FIELD_LABELS={
 "spreading_factor":"Spreading Factor","bandwidth_hz":"Ancho de banda (Hz)","coding_rate":"Coding Rate",
 "tx_power_dbm":"Potencia TX (dBm)","receiver_sensitivity_dbm":"Sensibilidad (dBm)",
 "snr_threshold_db":"Umbral SNR (dB)","noise_figure_db":"Noise Figure (dB) · provisional",
 "tx_gain_dbi":"Ganancia TX (dBi)","rx_gain_dbi":"Ganancia RX (dBi)","extra_loss_db":"Pérdida adicional (dB)",
 "node_height_m":"Altura nodo (m)","gateway_height_m":"Altura gateway (m)",
 "path_loss_exponent":"Exponente n · provisional","reference_distance_m":"Referencia d0 (m)",
 "spatial_sigma_db":"Sigma espacial (dB) · provisional","temporal_sigma_db":"Sigma temporal (dB)",
 "temporal_rho":"Correlación temporal rho"}

def table(headers,rows):
    return html.Div(html.Table([html.Thead(html.Tr([html.Th(h) for h in headers])),
        html.Tbody([html.Tr([html.Td(v) for v in row]) for row in rows])],className="data-table"),className="table-scroll")

def panel(title,children,subtitle=None):
    # Dash requiere hijos componentes planos; una lista anidada no es un elemento React.
    content=list(children) if isinstance(children,(list,tuple)) else [children]
    return html.Section([html.H2(title),*([html.P(subtitle,className="muted")] if subtitle else []),
                         *content],className="panel")

def graph(id,fig=None):
    return dcc.Graph(id=id,figure=fig or figures.empty("Sin resultados"),
        config={**figures.GRAPH_CONFIG,"scrollZoom":id=="geographic-map"},responsive=True,
        style={"height":430 if id=="technical-map" else 285 if id=="geographic-map" else 420 if id=="telemetry-chart" else 360},
        className="scientific-chart")

def text_input(id,label,value,kind="text"):
    return html.Div([html.Label(label,htmlFor=id),dcc.Input(id=id,value=value,type=kind,debounce=True)],className="form-field")

def field(name,value):
    if name=="coding_rate":
        control=dcc.Dropdown(id=name,options=["4/5","4/6","4/7","4/8"],value=value,clearable=False)
    else:
        control=dcc.Input(id=name,type="number",value=value,debounce=True,step=1 if name=="spreading_factor" else "any")
    return html.Div([html.Label(FIELD_LABELS[name],htmlFor=name),control],className="form-field")

def _format(v,digits=2):
    return "—" if v is None else f"{v:.{digits}f}"

def _active(store,selected=None):
    return (store or {}).get(selected or (store or {}).get("_active"))

def _options_from_form(values):
    result=dict(zip(FORM_NAMES,values))
    for name in BOOLS:
        result[name]=bool(result[name])
    return result

def _inputs(start,node,seed):
    if not isinstance(start,str):
        raise ValueError("Fecha inicial: ingrese un instante ISO 8601.")
    try:
        time=datetime.fromisoformat(start.strip())
    except ValueError as exc:
        raise ValueError("Fecha inicial inválida. Ejemplo: 2026-10-18T00:00:00.") from exc
    if isinstance(seed,bool) or not isinstance(seed,(int,float)) or seed<0 or int(seed)!=seed:
        raise ValueError("Semilla: ingrese un entero no negativo.")
    return dict(start_time=time,node_id=node,seed=int(seed))

def create_app(config_path=DEFAULT_PROFILE_PATH, *, database_path=DEFAULT_HISTORY_PATH):
    defaults=services.form_defaults(config_path=config_path)
    fields=lambda names:html.Div([field(k,defaults[k]) for k in names],className="form-grid")
    app=Dash(__name__,assets_folder=str(Path(__file__).with_name("assets")),
        title="LoRaWAN V2 · Simulador científico",update_title="Calculando…")
    app.layout=html.Div([
      dcc.Store(id="results-store"),dcc.Store(id="analysis-store"),dcc.Store(id="test-job"),
      dcc.Download(id="download-packets"),dcc.Interval(id="tests-poll",interval=1000,disabled=True),
      html.Aside([
        html.Div([html.Div("L",className="brand-mark"),html.Div([html.Strong("LoRaWAN"),
          html.Span("SIMULADOR CIENTÍFICO",className="brand-sub")])],className="brand"),
        html.Div("EXPERIMENTO",className="nav-caption"),
        dcc.RadioItems(id="navigation",options=[dict(label=l,value=k) for k,l in zip(SECTIONS,LABELS)],
          value="dashboard",className="side-nav"),
        html.Div([html.Strong("AU915"),html.P("Un nodo físico · seis posiciones secuenciales"),
          html.Span("V2 · PARTE 2",className="version")],className="sidebar-bottom")],className="sidebar"),
      html.Main([
        html.Header([html.Div([html.Div("INGENIERÍA EN TELECOMUNICACIONES",className="eyebrow"),
          html.H1("Evaluación del enlace LoRaWAN"),
          html.P("Propagación, recepción y telemetría en un experimento reproducible.",className="muted")]),
          html.Div([html.Span("LOCAL",className="badge success"),html.Span("AU915",className="badge")],className="header-tags")],className="page-header"),
        html.Section([
          html.Div([
            html.Div([html.Label("Escenario"),dcc.Dropdown(id="scenario",options=[
              dict(label="Realista nominal",value="realistic_nominal"),dict(label="Ideal / baseline",value="ideal")],
              value="realistic_nominal",clearable=False)],className="form-field"),
            html.Div([html.Label("Modelo de propagación"),dcc.Dropdown(id="model",
              options=[dict(label=v,value=k) for k,v in MODELS.items()],value="log_distance_shadowing",clearable=False)],className="form-field"),
            html.Button("SIMULAR",id="simulate",n_clicks=0,className="primary-button")],className="run-primary"),
          html.Div([text_input("start-time","Instante inicial (ISO 8601)","2026-10-18T00:00:00"),
            text_input("node-id","Identificador del nodo","NODE-V2-01"),text_input("seed","Semilla reproducible",42,"number"),
            html.Div([html.Strong("576 uplinks"),html.Small("96 por posición · intervalo simulado de 15 min")],className="experiment-stamp")],className="run-secondary"),
          html.Div("Los cambios se aplican con SIMULAR. Hover, zoom y selección visual no recalculan la radio.",className="run-hint"),
          dcc.Loading(html.Div(id="run-status",children="Listo para ejecutar.",role="status"),type="dot",color=figures.TEAL)],className="run-panel"),
        html.Div([
          html.Div([html.Label("Resultados en pantalla"),dcc.Dropdown(id="result-scenario",options=[],placeholder="Ejecute un escenario",clearable=False)],className="form-field"),
          html.Div([html.Label("Posición"),dcc.Dropdown(id="position",options=list(POSITIONS),value="P1",clearable=False)],className="form-field"),
          html.Div(id="active-info",className="active-info")],className="selection-strip"),
        html.Div(id="warnings",className="warnings"),
        html.Section([
          html.Div(id="kpi-grid",className="kpi-grid"),
          panel("Resumen del experimento",html.Div(id="parameter-summary"),"Parámetros efectivos de la última ejecución. El gateway conserva su función de receptor."),
          html.Div([panel("Mapa técnico",graph("technical-map",figures.technical_map())),
            panel("Referencia geográfica",[graph("geographic-map",figures.geographic_map()),
              dcc.Checklist(id="online-map",options=[dict(label="Cargar cartografía OpenStreetMap",value="online")],value=["online"]),
              html.P("Sur de Quito, referencia general aproximada. No localiza la parcela ni participa en RF. Solo la cartografía necesita Internet.",className="muted")])],className="dashboard-maps")
        ],id="section-dashboard",className="page-section"),
        html.Section([
          panel("Geometría oficial",[
            html.P("Parcela 40 × 25 m · 1000 m². Un único nodo recorre P1–P6 secuencialmente."),
            table(["Posición","X (m)","Y (m)"],[[k,p.x_m,p.y_m] for k,p in POSITIONS.items()]),
            html.P(f"Gateway: G = ({GATEWAY.x_m}, {GATEWAY.y_m}) m."),
            dcc.Checklist(id="show-links",options=[dict(label="Mostrar enlace de la posición seleccionada",value="show")],value=["show"]),
            html.Div(id="position-details")]),
          panel("Antenas y plano de referencia",fields(("node_height_m","gateway_height_m"))),
          panel("Zona de Fresnel",[graph("fresnel-chart"),html.Div(id="fresnel-summary"),html.Div(id="obstacle-table"),
            html.P("Perfil vertical aproximado. Inventario vacío no acredita despeje real.",className="muted")])
        ],id="section-escenario",className="page-section"),
        html.Section([
          panel("Configuración de radio",[fields(("spreading_factor","bandwidth_hz","coding_rate","tx_power_dbm")),
            html.P("Preset: AU915 · SF7 · BW125 · CR 4/5 · TX 14 dBm. El perfil multicanal exige BW125. Otros BW pueden explorarse en Ideal como comparación analítica.",className="muted")]),
          panel("Receptor y balance de enlace",fields(("receiver_sensitivity_dbm","snr_threshold_db","noise_figure_db","tx_gain_dbi","rx_gain_dbi")),
            "Al cambiar SF, revise sensibilidad y umbral según el hardware; el programa no los inventa."),
          panel("Canales uplink AU915",[
            html.Label("Canales habilitados BW125"),
            dcc.Dropdown(id="enabled_channels",multi=True,clearable=False,value=defaults["enabled_channels"],
              options=[dict(label=f"{c.channel_index} · {c.frequency_mhz:.1f} MHz",value=c.channel_index) for c in get_uplink_channels(range(64))]),
            html.Div([html.Strong("Canal 65 · 917.5 MHz · BW500"),html.Span("SEPARADO / DESHABILITADO",className="badge")],className="channel65"),
            html.P("Selección pseudoaleatoria reproducible. No implementa MAC completo, colisiones ni planificación dinámica.",className="muted")])
        ],id="section-radio",className="page-section"),
        html.Section([
          panel("Modelo base y efectos adicionales",html.Div(id="model-description")),
          panel("Log-Distance",fields(("reference_distance_m","path_loss_exponent"))),
          panel("Shadowing espacial y temporal",[fields(("spatial_sigma_db","temporal_sigma_db","temporal_rho")),
            html.P("Log-Distance + Shadowing conserva el AR(1) existente. La componente espacial se fija por posición. Sigma temporal 0 desactiva esa componente; no afirma ausencia de variación real.",className="muted")]),
          panel("Difracción, vegetación y pérdidas de montaje",[
            dcc.Checklist(id="diffraction_enabled",options=[dict(label="Difracción ITU-R P.526 cuando existan obstáculos",value=True)],value=[True]),
            dcc.Checklist(id="vegetation_enabled",options=[dict(label="Vegetación ITU-R P.833 con parámetros explícitos",value=True)],value=[True]),
            dcc.Checklist(id="combine_excess_losses",options=[dict(label="Combinar obstáculos bajo una hipótesis explícita de independencia",value=True)],value=[]),
            fields(("extra_loss_db",)),
            html.P("No se inventan obstáculos ni coeficientes. gamma y Am en null siguen pendientes. Extra loss se aplica separado; evite duplicar pérdidas.",className="muted")]),
          panel("Okumura-Hata comparativo",[
            html.Label("Tipo de entorno"),dcc.Dropdown(id="hata_environment",options=[
              dict(label="Urbano · ciudad pequeña/mediana",value="urban"),dict(label="Suburbano",value="suburban"),dict(label="Abierto / rural",value="rural")],value="urban",clearable=False),
            html.P("Dominio: 150–1500 MHz, 1–20 km, gateway/base 30–200 m, nodo/móvil 1–10 m. El escenario oficial está fuera de rango en distancia y altura de gateway.",className="muted")])
        ],id="section-propagacion",className="page-section"),
        html.Section([
          panel("Resultados por posición y total",html.Div(id="summary-table"),"Conteos del modelo de recepción. Criterio estricto: pérdida < 5 % ⇔ PDR > 95 %."),
          html.Div([graph("rssi-chart"),graph("snr-chart"),graph("pdr-chart"),graph("loss-chart")],className="chart-grid"),
          panel("Margen respecto a los umbrales",graph("margin-chart")),
          panel("Comparación P1–P6 · distancias y márgenes",html.Div(id="positions-comparison")),
          panel("Paquetes de la ejecución",[
            html.P("Inspección de eventos ya calculados. Mover el control no vuelve a simular."),
            dcc.Slider(id="packet-index",min=1,max=576,step=1,value=1,marks={1:"1",96:"96",192:"192",288:"288",384:"384",480:"480",576:"576"}),
            html.Div(id="packet-detail",className="packet-detail"),
            html.Button("Descargar CSV de esta ejecución",id="export-packets",className="secondary-button")]),
          panel("Telemetría del payload",graph("telemetry-chart"),"DATOS SINTÉTICOS. Humedad del generador en porcentaje; no se etiqueta como VWC ni como medición física.")
        ],id="section-resultados",className="page-section"),
        html.Section([
          panel("Comparación Ideal vs Realista",html.Div(id="comparison-table"),"Conserva la última ejecución de cada escenario sin alterar los paquetes."),
          html.Div([graph("compare-rssi"),graph("compare-snr"),graph("compare-pdr"),graph("compare-loss")],className="chart-grid"),
          html.Div([graph("compare-rssi-margin"),graph("compare-snr-margin")],className="chart-grid"),
          panel("Sensibilidad del margen del enlace",[
            html.P("Prueba de estrés mediante extra_loss_db. No es Monte Carlo ni una atribución a pérdidas medidas."),
            html.Div([dcc.Input(id="losses",type="text",value="0 5 10 15 18 20 22 25 30",debounce=True),
              html.Button("Analizar sensibilidad",id="run-sweep",className="secondary-button")],className="analysis-controls"),
            dcc.Loading(html.Div(id="sweep-status",role="status"),color=figures.TEAL),
            graph("sensitivity-chart"),html.Div(id="sensitivity-table")])
        ],id="section-analisis",className="page-section"),
        html.Section([
          part2.methodology(panel),
          panel("Alcance de la simulación",[
            html.P("Motor Python existente → servicios internos → Dash → Plotly → navegador local."),
            html.P("SIMULACIÓN: P1–P6 → Gateway. CAMPO: Heltec TX → Heltec RX. La segunda Heltec no sustituye al gateway en el modelo."),
            html.P("Un nodo, seis etapas de 24 h y 576 uplinks en total. Los timestamps simulados no miden latencia real."),
            table(["Parámetro","Origen y estado"],[
              ["AU915 / canales","Referencia técnica regional; configuración conservada."],
              ["SF, BW, CR y TX","Diseño configurable. CR se registra; no hay simulación FEC/PER."],
              ["n = 3.5 / sigma = 4.47 dB","Supuestos iniciales pendientes de calibración; fuente exacta no acreditada."],
              ["NF = 6 dB","Provisional; no es una medición o especificación verificada del receptor definitivo."],
              ["Alturas, ganancias y obstáculos","Diseño/provisional; requiere medición e inventario."],
              ["Telemetría","Datos sintéticos independientes de RF; no VWC medido."]]),
            html.P("FSPL y Log-Distance reutilizan propagation.py. Two-Ray emplea transición Friis/d⁻⁴ sobre plano liso. Hata es comparativo con advertencias de dominio. Fresnel describe despeje geométrico."),
            html.P("Grafana NO forma parte del simulador V2. MQTT es opcional y desacoplado. SQLite y los resultados previos se conservan; esta interfaz no escribe automáticamente sobre ellos."),
            html.P("Sin MAC completo, Rayleigh/Rice, ADR, colisiones ni retransmisiones. Dimensionamiento geométrico y enlaces independientes; consulte docs/V2_PARTE2.md."),
            html.A("Modelos de propagación · documentación ns-3",href="https://www.nsnam.org/docs/release/3.25/models/html/propagation.html",target="_blank")]),
          panel("Pruebas del proyecto",[
            html.Div([html.Button("Ejecutar pytest",id="start-tests",className="secondary-button"),
              html.Button("Cancelar",id="cancel-tests",className="quiet-button")],className="analysis-controls"),
            html.P("Subproceso en un hilo secundario; no bloquea la interfaz."),
            html.Pre(id="test-output",children="Sin ejecución en esta sesión.",className="test-console")])
        ],id="section-metodologia",className="page-section"),
        *part2.layout(panel,graph),
        html.Footer("V2 · Parte 2 | Modelo reproducible previo a calibración experimental",className="page-footer")
      ],className="main-content")
    ],className="app-shell")

    @app.callback([Output("section-"+s,"style") for s in SECTIONS],Input("navigation","value"))
    def navigate(selected):
        return [dict(display="block" if s==selected else "none") for s in SECTIONS]

    @app.callback([Output("model","value"),Output("model","disabled")]+[Output(n,"value") for n in FORM_NAMES],Input("scenario","value"),Input("loaded-scenario","data"))
    def configure(scenario,loaded=None):
        values=services.form_defaults(scenario,config_path,
            profile=loaded["profile"] if loaded else None,ideal_profile=loaded["ideal_profile"] if loaded else None)
        matching=loaded and loaded["mode"]==scenario
        if matching:values.update(loaded["parameters"])
        model=loaded["model"] if matching else ("fspl" if scenario=="ideal" else "log_distance_shadowing")
        return [model,scenario=="ideal"]+[
            ([True] if values[n] else []) if n in BOOLS else values[n] for n in FORM_NAMES]

    @app.callback(Output("model-description","children"),Input("model","value"))
    def describe(model):
        return html.P({
          "fspl":"FSPL / Friis de referencia. Ideal usa distancia horizontal, sin shadowing ni pérdidas extra.",
          "log_distance":"Pérdida determinística log-distance; conserva d0 y n, sin shadowing.",
          "log_distance_shadowing":"Log-distance con shadowing espacial y temporal AR(1) del motor existente.",
          "two_ray":"Plano liso: Friis hasta d_cross y ley d⁻⁴ después. No es reflexión coherente exacta ni terreno real.",
          "hata":"Comparativo empírico; se advierte toda extrapolación. El escenario oficial no valida Hata."
        }.get(model,"Seleccione un modelo."))

    @app.callback(Output("results-store","data"),Output("run-status","children"),Output("result-scenario","options"),Output("result-scenario","value"),
      Input("simulate","n_clicks"),State("results-store","data"),State("scenario","value"),State("model","value"),
      State("start-time","value"),State("node-id","value"),State("seed","value"),*[State(n,"value") for n in FORM_NAMES],
      prevent_initial_call=True,running=[(Output("simulate","disabled"),True,False)])
    def simulate(clicks,store,scenario,model,start,node,seed,*values):
        try:
            loaded=(store or {}).get("_loaded_scenario")
            snapshots={} if not loaded else dict(profile=loaded["profile"],ideal_profile=loaded["ideal_profile"])
            result=services.run_experiment(scenario=scenario,model=model,config_path=config_path,
                overrides=_options_from_form(values),**snapshots,**_inputs(start,node,seed)).to_store()
            saved=dict(store or {});saved[scenario]=result;saved["_active"]=scenario
            options=[dict(label="Ideal / baseline" if k=="ideal" else "Realista · última configuración",value=k) for k in services.SCENARIOS if k in saved]
            return saved,f"Completado · {len(result['packets'])} paquetes · {MODELS[result['model']]}",options,scenario
        except (ValueError,TypeError,OverflowError,OSError) as exc:
            return no_update,html.Span(str(exc),className="error-message",role="alert"),no_update,no_update

    @app.callback(Output("technical-map","figure"),Input("position","value"),Input("show-links","value"))
    def update_map(position,links):
        return figures.technical_map(position,bool(links))

    @app.callback(Output("position","value"),Input("technical-map","clickData"),prevent_initial_call=True)
    def select_position(data):
        value=data["points"][0].get("customdata") if data and data.get("points") else None
        return value if value in POSITIONS else no_update

    @app.callback(Output("geographic-map","figure"),Input("online-map","value"))
    def update_geo(online):
        return figures.geographic_map(bool(online))

    @app.callback(Output("kpi-grid","children"),Output("summary-table","children"),
      Output("rssi-chart","figure"),Output("snr-chart","figure"),Output("pdr-chart","figure"),Output("loss-chart","figure"),
      Output("margin-chart","figure"),Output("fresnel-chart","figure"),Output("position-details","children"),
      Output("fresnel-summary","children"),Output("obstacle-table","children"),Output("telemetry-chart","figure"),
      Output("warnings","children"),Output("parameter-summary","children"),Output("active-info","children"),
      Input("results-store","data"),Input("result-scenario","value"),Input("position","value"))
    def present(store,selection,position):
        run=_active(store,selection);total=run["summary"]["TOTAL"] if run else {}
        cards=[html.Div([html.Span(label,className="kpi-label"),html.Strong(_format(total.get(key),1)+(" "+unit if total else ""),className="kpi-value"),
            html.Small("promedio total" if "mean" in key else "total de eventos")],className="kpi")
            for label,key,unit in (("RSSI","rssi_mean_dbm","dBm"),("SNR","snr_mean_db","dB"),("PDR","pdr_percent","%"),
            ("PÉRDIDA","loss_percent","%"),("MARGEN RSSI","rssi_margin_mean_db","dB"),("MARGEN SNR","snr_margin_mean_db","dB"))]
        headers=["Posición","Enviados","Recibidos","Perdidos","PDR %","Pérdida %","RSSI medio","RSSI mín.","SNR medio","SNR mín.","Cumple"]
        rows=[] if not run else [[p,m["sent"],m["received"],m["lost"],_format(m["pdr_percent"]),_format(m["loss_percent"]),
            _format(m["rssi_mean_dbm"]),_format(m["rssi_min_dbm"]),_format(m["snr_mean_db"]),_format(m["snr_min_db"]),
            "Sí" if m["meets_target"] else "No"] for p,m in run["summary"].items()]
        plots=[figures.metric_chart(run,field,title,unit,percent=percent) for field,title,unit,percent in (
            ("rssi_mean_dbm","RSSI promedio por posición","dBm",False),("snr_mean_db","SNR promedio por posición","dB",False),
            ("pdr_percent","PDR por posición","PDR (%)",True),("loss_percent","Pérdida por posición","Pérdida (%)",True),
            ("rssi_margin_mean_db","Margen respecto a sensibilidad por posición","dB",False))]
        point=POSITIONS[position];details=[["Posición",position],["X / Y",f"{point.x_m} / {point.y_m} m"]]
        fresnel_text="Ejecute una simulación para analizar el enlace.";obstacle_table="Sin datos de ejecución."
        if run:
            g=run["fresnel"][position];m=run["summary"][position]
            details.extend([["Distancia 2D",_format(g["horizontal_distance_m"])+" m"],
              ["Distancia 3D",_format(g["distance_3d_m"])+" m"+(" · referencia, no usada en Ideal" if run["scenario"]=="ideal" else "")],
              ["RSSI / SNR medios",f"{m['rssi_mean_dbm']:.2f} dBm / {m['snr_mean_db']:.2f} dB"],
              ["Margen RSSI / SNR",f"{m['rssi_margin_mean_db']:.2f} / {m['snr_margin_mean_db']:.2f} dB"],
              ["PDR / pérdida",f"{m['pdr_percent']:.2f} % / {m['loss_percent']:.2f} %"]])
            radius=g["midpoint_radius_m"]
            fresnel_text=f"F1 en punto medio: {radius:.3f} m · 60 %: {0.6*radius:.3f} m. Primer uplink de {position}: {g['frequency_mhz']:.1f} MHz."
            obstacle_table=table(["Obstáculo","F1 (m)","60 % (m)","Despeje (m)","Cumple 60 %","Cruza LOS"],[
              [a["name"],_format(a["fresnel_radius_m"]),_format(a["fresnel_60_radius_m"]),_format(a["clearance_m"]),
               "Sí" if a["fresnel_60_clear"] else "No","Sí" if a["los_intersected"] else "No"] for a in g["obstacles"]]) if g["obstacles"] else html.P("Sin obstáculos configurados. Despeje/cumplimiento: no verificado.")
        values=run["parameters"] if run else {**defaults,"seed":42,"region":"AU915","model":"log_distance_shadowing",
          "parcel_width_m":40,"parcel_height_m":25,"area_m2":1000}
        summary=table(["Dato","Configuración"],[
          ["Parcela",f"{values['parcel_width_m']} × {values['parcel_height_m']} m · {values['area_m2']} m²"],
          ["Posiciones / receptor","P1–P6 · un nodo secuencial → Gateway G=(20, −250.5) m"],
          ["Radio",f"AU915 · SF{values['spreading_factor']} · BW {values['bandwidth_hz']/1000:g} kHz · CR {values['coding_rate']} · TX {values['tx_power_dbm']:g} dBm"],
          ["Modelo",MODELS[values["model"]]],["Semilla",values["seed"]],
          ["Vegetación","Sin coeficientes calibrados" if not values.get("vegetation_parameters_configured") else "Parámetros explícitos"]])
        return (cards,table(headers,rows),*plots,figures.fresnel_profile(run,position),table(["Magnitud","Valor"],details),
          fresnel_text,obstacle_table,figures.telemetry_chart(run),[html.P(x) for x in run["warnings"]] if run else [],
          summary,("IDEAL / BASELINE" if run and run["scenario"]=="ideal" else "REALISTA · última configuración" if run else "SIN EJECUCIÓN"))

    @app.callback(Output("packet-detail","children"),Input("results-store","data"),Input("result-scenario","value"),Input("packet-index","value"))
    def packet_detail(store,selection,index):
        run=_active(store,selection)
        if not run:return "Ejecute una simulación."
        p=run["packets"][max(0,min(int(index or 1)-1,len(run["packets"])-1))]
        return table(["Escenario","Paquete","Posición","Frecuencia","RSSI","SNR","Estado","Timestamp"],
          [[run["scenario"],p["sequence"],p["position"],f"{p['frequency_mhz']:.1f} MHz",f"{p['rssi_dbm']:.2f} dBm",
            f"{p['snr_db']:.2f} dB","Recibido" if p["received"] else "Perdido",p["timestamp"]]])

    @app.callback(Output("comparison-table","children"),Output("compare-rssi","figure"),Output("compare-snr","figure"),
      Output("compare-pdr","figure"),Output("compare-loss","figure"),Input("results-store","data"))
    def compare(store):
        store=store or {}
        plots=[figures.comparison_chart(store,field,title,unit) for field,title,unit in (
          ("rssi_mean_dbm","RSSI · Ideal vs Realista","dBm"),("snr_mean_db","SNR · Ideal vs Realista","dB"),
          ("pdr_percent","PDR · Ideal vs Realista","%"),("loss_percent","Pérdida · Ideal vs Realista","%"))]
        if not all(k in store for k in services.SCENARIOS):return ("Ejecute ambos escenarios para habilitar la comparación.",*plots)
        rows=[[p,*[_format(store[s]["summary"][p][f]) for f in ("rssi_mean_dbm","snr_mean_db","pdr_percent","loss_percent","rssi_margin_mean_db","snr_margin_mean_db") for s in services.SCENARIOS]] for p in (*POSITIONS,"TOTAL")]
        return (table(["Posición","RSSI Ideal","RSSI Realista","SNR Ideal","SNR Realista","PDR Ideal","PDR Realista","Pérdida Ideal","Pérdida Realista","Margen RSSI Ideal","Margen RSSI Realista","Margen SNR Ideal","Margen SNR Realista"],rows),*plots)

    @app.callback(Output("analysis-store","data"),Output("sweep-status","children"),Input("run-sweep","n_clicks"),
      State("losses","value"),State("scenario","value"),State("model","value"),State("start-time","value"),
      State("node-id","value"),State("seed","value"),*[State(n,"value") for n in FORM_NAMES],State("results-store","data"),
      prevent_initial_call=True,running=[(Output("run-sweep","disabled"),True,False)])
    def sweep(clicks,text,scenario,model,start,node,seed,*values):
        store=values[-1] if len(values)>len(FORM_NAMES) else None
        values=values[:len(FORM_NAMES)]
        loaded=(store or {}).get("_loaded_scenario")
        snapshots={} if not loaded else dict(profile=loaded["profile"],ideal_profile=loaded["ideal_profile"])
        try:
            rows=services.run_sweep(losses=[float(v) for v in (text or "").split()],scenario=scenario,model=model,
              config_path=config_path,overrides=_options_from_form(values),**snapshots,**_inputs(start,node,seed))
            return rows,"Barrido completado. Solo varía extra_loss_db; criterio estricto pérdida < 5 %."
        except (ValueError,TypeError,OverflowError,OSError) as exc:
            return no_update,html.Span(str(exc),className="error-message")

    @app.callback(Output("sensitivity-chart","figure"),Output("sensitivity-table","children"),Input("analysis-store","data"))
    def present_sweep(rows):
        if not rows:return figures.sensitivity_chart([]),"Sin análisis en esta sesión."
        return figures.sensitivity_chart(rows),table(["Extra dB","Posición","Enviados","Recibidos","Perdidos","PDR %","Pérdida %","Cumple >95 %"],[
          [r["extra_loss_db"],r["position"],r["sent"],r["received"],r["lost"],_format(r["pdr_percent"]),_format(r["loss_percent"]),
           "Sí" if r["meets_target"] else "No"] for r in rows])

    @app.callback(Output("download-packets","data"),Input("export-packets","n_clicks"),State("results-store","data"),
      State("result-scenario","value"),prevent_initial_call=True)
    def download(clicks,store,selection):
        run=_active(store,selection)
        if not run:return no_update
        return dcc.send_string(exports.packets_csv(run),run["scenario"]+".csv")

    @app.callback(Output("test-job","data"),Output("tests-poll","disabled"),Input("start-tests","n_clicks"),prevent_initial_call=True)
    def launch_tests(clicks):
        try:return jobs.start_tests(),False
        except ValueError:return no_update,no_update

    @app.callback(Output("test-output","children"),Output("tests-poll","disabled",allow_duplicate=True),
      Input("tests-poll","n_intervals"),State("test-job","data"),prevent_initial_call=True)
    def poll_tests(interval,token):
        if not token:return "Sin pruebas en ejecución.",True
        status=jobs.test_status(token)
        return status["text"],status["done"]

    @app.callback(Output("cancel-tests","title"),Input("cancel-tests","n_clicks"),State("test-job","data"),prevent_initial_call=True)
    def stop_tests(clicks,token):
        jobs.cancel_tests(token)
        return "Cancelación solicitada"

    app.v2_handlers=dict(simulate=simulate,present=present,compare=compare,sweep=sweep,download=download)
    part2.register(app,config_path,database_path,FORM_NAMES,BOOLS,table,panel,graph)
    return app

def main(argv=None):
    parser=argparse.ArgumentParser(description="Simulador LoRaWAN V2 local · Dash + Plotly")
    parser.add_argument("--host",default="127.0.0.1");parser.add_argument("--port",type=int,default=8050)
    parser.add_argument("--config",type=Path,default=DEFAULT_PROFILE_PATH);args=parser.parse_args(argv)
    if not 1<=args.port<=65535:parser.error("Puerto fuera de 1–65535.")
    application=create_app(args.config)
    print(f"[V2] Interfaz lista: http://{args.host}:{args.port}")
    print("[V2] Cálculos locales; MQTT y Grafana no son necesarios.")
    application.run(host=args.host,port=args.port,debug=False)

if __name__=="__main__":main()
