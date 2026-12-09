"""Secciones y callbacks de la Parte 2; los cálculos pertenecen a servicios."""
import base64
import binascii
from copy import deepcopy
from datetime import datetime
import json
import sqlite3
from dash import Input, Output, State, ctx, dcc, html, no_update
from simulator.propagation_models import MODELS
from telemetry import run_history
from webapp import analysis, analysis_figures, exports, figures, scenarios, services

EXTRA_SECTIONS=("modelos","mapas","dimensionamiento","archivos","historial")
EXTRA_LABELS=("Comparar modelos","Mapas de calor","Dimensionamiento","Escenarios y exportación","Historial")

METHODOLOGY = """
### Escenario y cadena de cálculo
La parcela mide 40 × 25 m. P1–P6 son seis ubicaciones del mismo nodo físico,
evaluadas secuencialmente 24 h cada una: 96 uplinks cada 15 minutos y 576 en total.
El gateway receptor conserva G=(20, −250.5) m. La vista geográfica es orientativa;
no georreferencia la parcela ni determina las distancias del motor.

### Radio y modelos
AU915 utiliza inicialmente canales 8–15 de 125 kHz, de 916.8 a 918.2 MHz.
El uplink 65 de 500 kHz permanece separado y deshabilitado.
Ideal conserva FSPL horizontal, frecuencia fija y ausencia de shadowing/obstáculos.
La comparación de cinco modelos usa una misma geometría 3D y radio.
Log-Distance + Shadowing incluye el proceso espacial/temporal existente;
los otros cuatro modelos son determinísticos. Two-Ray usa la transición
Friis/d⁻⁴ sobre plano liso. Hata es comparativo: las alturas y distancias oficiales
están fuera de su dominio; la extrapolación no valida ese modelo para esta parcela.

### Ecuaciones documentales (no se calculan aquí)
- d₂D = √[(xG − xN)² + (yG − yN)²], en m.
- d₃D = √[d₂D² + (hG − hN)²], en m.
- FSPL = 32.44 + 20 log₁₀(d_km) + 20 log₁₀(f_MHz), en dB.
- PL(d) = PL(d₀) + 10 n log₁₀(d/d₀), en dB.
- RSSI = Pt + Gt + Gr − PL − Lextra − Lexcess + Sespacial + Stemporal, en dBm.
- N = −174 + 10 log₁₀(BW_Hz) + NF, en dBm.
- SNR = RSSI − N, en dB.
- PDR = recibidos/enviados × 100; pérdida = perdidos/enviados × 100.
- λ = c/f_Hz; r₁ = √[λ d₁ d₂/(d₁+d₂)], en m.
- Margen RSSI = RSSI − sensibilidad; margen SNR = SNR − umbral.
La recepción exige simultáneamente RSSI ≥ sensibilidad y SNR ≥ umbral.
El objetivo se evalúa después: pérdida < 5 % equivale a PDR > 95 % (estricto).

### Shadowing, Fresnel y sensibilidad
La componente espacial es constante por ubicación. La temporal es AR(1)
estacionaria y se reinicia por posición. La semilla principal deriva flujos separados
para canales y shadowing; el payload sintético usa otra rama y no altera la radio.
n=3.5, sigma=4.47 dB y NF=6 dB son valores iniciales, no mediciones de la parcela.
Fresnel describe despeje geométrico: no impone una pérdida fija ni decide recepción.
Los obstáculos requieren inventario explícito. La vegetación genérica requiere
profundidad y parámetros P.833; null no se convierte en atenuación inventada.
La prueba de sensibilidad cambia solamente extra_loss_db, con semilla y demás
parámetros constantes; no es una estimación de pérdidas medidas del sitio.

### Mapas y dimensionamiento
Los heatmaps calculan el componente determinístico del modelo en una malla,
sin interpolar seis valores aleatorios. Se indica una frecuencia de referencia fija.
Los marcadores muestran las medias de los paquetes ya calculados y pueden diferir.
La condición de recepción no es una probabilidad ni un modelo PER.
Las distribuciones 4/6/8/12 comparan resolución geométrica y enlaces independientes.
Área/nodo no demuestra cobertura de sensado ni supone un radio agronómico.
Seis conserva exactamente P1–P6. Puede representar un compromiso entre resolución,
tráfico, complejidad y recursos; no se ha demostrado un óptimo matemático.
N×96 es tráfico diario proyectado de N equipos, no una simulación MAC concurrente.

### Telemetría y reproducibilidad
Temperatura y humedad del payload son SINTÉTICO, exclusivamente para probar software.
No son mediciones físicas ni se identifican como contenido volumétrico medido.
Los escenarios JSON guardan versiones, parámetros y snapshots de los perfiles.
La misma configuración, fecha inicial y semilla reproduce los paquetes.
El historial SQLite se guarda explícitamente en una tabla nueva; telemetry se conserva.
El motor funciona localmente y no depende de MQTT. Grafana está excluido.

### Limitaciones explícitas
No se implementan completamente MAC LoRaWAN, colisiones multiusuario, ADR dinámico,
ACK, retransmisiones, PER físico probabilístico, Time on Air completo, fading rápido
avanzado, latencia E2E real ni interferencia simultánea completa entre seis nodos.
La implementación física podría usar seis dispositivos, pero esta evaluación secuencial
no reproduce esos fenómenos. No se ajustan parámetros para imponer un PDR objetivo.
"""

def layout(panel,graph):
    return [
        dcc.Store(id="loaded-scenario"),dcc.Store(id="models-store"),
        dcc.Store(id="heatmaps-store"),dcc.Store(id="dimension-store"),
        dcc.Download(id="download-config"),dcc.Download(id="download-results-json"),
        dcc.Download(id="download-report"),
        html.Section([
            panel("COMPARAR MODELOS",[
                html.P("Misma configuración 3D, radio, canales y semilla. Solo cambia la estrategia. "
                       "El shadowing se activa únicamente en Log-Distance + Shadowing. Ideal se compara por separado."),
                html.Button("COMPARAR MODELOS",id="run-models",className="secondary-button"),
                dcc.Loading(html.Div(id="models-status",role="status"),color=figures.TEAL),
                html.Div(id="models-table")]),
            html.Div([graph("models-rssi"),graph("models-snr"),graph("models-pdr"),graph("models-loss")],className="chart-grid")
        ],id="section-modelos",className="page-section"),
        html.Section([
            panel("Mapas sobre la parcela",[
                html.P("Evaluación del modelo base activo en una malla, sin interpolar las seis muestras. "
                       "No incluye un campo de shadowing ni obstáculos no inventariados. "
                       "Los puntos muestran medias de la corrida, con sus efectos configurados."),
                html.Button("Calcular mapas del resultado seleccionado",id="run-heatmaps",className="secondary-button"),
                html.Div(id="heatmaps-status",role="status")]),
            html.Div([graph("heatmap-rssi"),graph("heatmap-snr")],className="chart-grid"),
            panel("Condición de recepción",graph("heatmap-condition"),
                  "Criterio determinístico del modelo base; no es probabilidad real de recepción.")
        ],id="section-mapas",className="page-section"),
        html.Section([
            panel("DIMENSIONAMIENTO DE NODOS",[
                html.P("Distribuciones 4 / 6 / 8 / 12. Seis conserva P1–P6. "
                       "Enlaces evaluados secuencialmente; no hay MAC simultáneo."),
                html.Button("Comparar 4 / 6 / 8 / 12",id="run-dimension",className="secondary-button"),
                dcc.Loading(html.Div(id="dimension-status",role="status"),color=figures.TEAL),
                html.Div(id="dimension-table"),
                html.P(id="dimension-note",className="muted")]),
            panel("Distribución y enlace al receptor",[
                dcc.RadioItems(id="layout-count",options=[dict(label=str(n),value=n) for n in (4,6,8,12)],
                               value=6,inline=True),graph("layout-map",analysis_figures.layout_map())]),
            html.Div([graph("dimension-rssi"),graph("dimension-snr"),graph("dimension-coverage"),graph("dimension-traffic")],className="chart-grid"),
            panel("Cómo interpretar seis ubicaciones",[
                html.P("Seis ubicaciones pueden representar un compromiso entre resolución espacial, "
                       "cobertura de sensado que deberá validarse, tráfico generado, complejidad del prototipo "
                       "y recursos disponibles. La tabla permite evaluar ese compromiso; no demuestra un óptimo."),
                html.P("Separación: vecino más cercano. Resolución: máxima distancia de la parcela a una "
                       "muestra, evaluada en malla geométrica; no es un radio de cobertura de un sensor. "
                       "Complejidad relativa = número de dispositivos / 6. Hardware = N nodos + 1 gateway.")])
        ],id="section-dimensionamiento",className="page-section"),
        html.Section([
            panel("Preset oficial",[
                html.Button("Cargar TESIS_OFICIAL",id="load-thesis",className="secondary-button"),
                html.P("40 × 25 m · P1–P6 · gateway actual · AU915 8–15 · SF7/BW125/CR4/5/TX14 · "
                       "Log-Distance + Shadowing · seed42. n, sigma y NF siguen pendientes de calibración.")]),
            panel("Guardar y cargar escenario JSON",[
                html.Button("Guardar configuración actual JSON",id="save-config",className="secondary-button"),
                dcc.Upload(id="upload-config",children=html.Button("Abrir escenario JSON",className="secondary-button"),
                           accept=".json,application/json",multiple=False),
                html.Div(id="config-status",role="status"),
                html.P("El archivo validado actualiza los controles. Pulse SIMULAR para ejecutarlo. "
                       "Se conservan snapshots de los perfiles sin escribir en YAML.")]),
            panel("Exportar resultado seleccionado",[
                html.P("CSV enriquecido: utilice el botón de Resultados. Las gráficas incluyen descarga PNG "
                       "en su barra Plotly. Ideal: channel_index vacío y distancia 3D solo como referencia."),
                html.Button("Exportar configuración + resultados JSON",id="export-results-json",className="secondary-button"),
                html.Button("Resumen HTML imprimible",id="export-report",className="secondary-button"),
                html.Div(id="export-status",role="status")])
        ],id="section-archivos",className="page-section"),
        html.Section([
            panel("HISTORIAL",[
                html.P("Guardado explícito en SQLite, tabla simulation_runs_v2. No modifica telemetry ni otras tablas."),
                html.Button("Guardar corrida seleccionada",id="save-history",className="secondary-button"),
                html.Button("Actualizar historial",id="refresh-history",className="secondary-button"),
                html.Div(id="history-status",role="status"),html.Div(id="history-table"),
                dcc.Dropdown(id="history-id",options=[],placeholder="Seleccione una corrida guardada",clearable=False),
                html.Button("Cargar configuración de corrida",id="load-history",className="secondary-button")])
        ],id="section-historial",className="page-section")
    ]

def methodology(panel):
    return panel("Metodología, ecuaciones y límites",dcc.Markdown(METHODOLOGY))

def register(app,config_path,database_path,form_names,bools,table,panel,graph):
    def active(store,selection):
        return (store or {}).get(selection or (store or {}).get("_active"))
    def fmt(value):
        return "—" if value is None else f"{value:.2f}" if isinstance(value,float) else str(value)
    def error(exc):
        return html.Span(str(exc),className="error-message",role="alert")
    def options(scenario,model,start,node,seed,values,store):
        from webapp.app import _inputs,_options_from_form
        result=dict(scenario=scenario,model=model,config_path=config_path,
                    overrides=_options_from_form(values),**_inputs(start,node,seed))
        saved=(store or {}).get("_loaded_scenario")
        if saved:
            saved=scenarios.validate_scenario(saved)
            result.update(profile=saved["profile"],ideal_profile=saved["ideal_profile"])
        return result
    shared=[State("scenario","value"),State("model","value"),State("start-time","value"),
            State("node-id","value"),State("seed","value"),
            *[State(n,"value") for n in form_names],State("results-store","data")]

    @app.callback(Output("models-store","data"),Output("models-status","children"),
        Input("run-models","n_clicks"),*shared,prevent_initial_call=True,
        running=[(Output("run-models","disabled"),True,False)])
    def models(click,scenario,model,start,node,seed,*tail):
        try:
            result=analysis.compare_models(**options(scenario,model,start,node,seed,tail[:-1],tail[-1]))
            # El navegador solo necesita los resúmenes, no cinco copias de paquetes.
            return dict(rows=result["rows"],note=result["note"]),"Cinco modelos calculados; no se alteró la corrida principal."
        except (ValueError,TypeError,KeyError,OverflowError,OSError) as exc:return no_update,error(exc)

    @app.callback(Output("models-table","children"),Output("models-rssi","figure"),Output("models-snr","figure"),
        Output("models-pdr","figure"),Output("models-loss","figure"),Input("models-store","data"))
    def show_models(data):
        columns=("label","rssi_mean_dbm","rssi_min_dbm","snr_mean_db","snr_min_db","pdr_percent",
                 "loss_percent","rssi_margin_mean_db","snr_margin_mean_db")
        rows=[] if not data else [[*(fmt(r[c]) for c in columns),
            html.Details([html.Summary("Ver advertencias"),html.Ul([html.Li(w) for w in r["warnings"]])])]
            for r in data["rows"]]
        return (table(["Modelo","RSSI medio dBm","RSSI mínimo dBm","SNR medio dB","SNR mínimo dB",
            "PDR %","Pérdida %","Margen RSSI dB","Margen SNR dB","Advertencias"],rows),
            *[analysis_figures.model_chart(data,f,t,u) for f,t,u in (
                ("rssi_mean_dbm","RSSI por modelo","dBm"),("snr_mean_db","SNR por modelo","dB"),
                ("pdr_percent","PDR por modelo","%"),("loss_percent","Pérdida por modelo","%"))])

    @app.callback(Output("heatmaps-store","data"),Output("heatmaps-status","children"),
        Input("run-heatmaps","n_clicks"),State("results-store","data"),State("result-scenario","value"),
        prevent_initial_call=True)
    def maps(click,store,selection):
        try:
            run=active(store,selection)
            if not run:raise ValueError("Primero ejecute y seleccione un escenario.")
            data=analysis.deterministic_heatmap(run)
            return data,data["scope"]
        except (ValueError,TypeError,KeyError,OverflowError) as exc:return no_update,error(exc)

    @app.callback(Output("heatmap-rssi","figure"),Output("heatmap-snr","figure"),Output("heatmap-condition","figure"),
                  Input("heatmaps-store","data"))
    def show_maps(data):
        return tuple(analysis_figures.heatmap(data,k) for k in ("rssi","snr","condition"))

    @app.callback(Output("dimension-store","data"),Output("dimension-status","children"),
        Input("run-dimension","n_clicks"),*shared,prevent_initial_call=True,
        running=[(Output("run-dimension","disabled"),True,False)])
    def dimension(click,scenario,model,start,node,seed,*tail):
        try:
            result=analysis.compare_layouts(**options(scenario,model,start,node,seed,tail[:-1],tail[-1]))
            return dict(rows=result["rows"],note=result["note"]),"Distribuciones 4/6/8/12 calculadas sin MAC simultáneo."
        except (ValueError,TypeError,KeyError,OverflowError,OSError) as exc:return no_update,error(exc)

    @app.callback(Output("dimension-table","children"),Output("dimension-note","children"),
        Output("dimension-rssi","figure"),Output("dimension-snr","figure"),
        Output("dimension-coverage","figure"),Output("dimension-traffic","figure"),Input("dimension-store","data"))
    def show_dimension(data):
        keys=("node_count","area_per_node_m2","nearest_spacing_mean_m","max_nearest_sample_distance_m",
              "distance_3d_mean_m","rssi_mean_dbm","snr_mean_db","pdr_percent","loss_percent",
              "theoretical_events_day","total_hardware_count","relative_complexity")
        rows=[] if not data else [[fmt(r[k]) for k in keys] for r in data["rows"]]
        return (table(["Nodos","m²/nodo","Separación media m","Dist. máxima a muestra m","d3D media m",
            "RSSI medio dBm","SNR medio dB","PDR %","Pérdida %","Eventos/día teóricos","Equipos N+1","Complejidad N/6"],rows),
            data["note"] if data else "Ejecute el dimensionamiento para comparar.",
            *[analysis_figures.layout_chart(data,f,t,u) for f,t,u in (
                ("rssi_mean_dbm","RSSI por distribución","dBm"),("snr_mean_db","SNR por distribución","dB"),
                ("max_nearest_sample_distance_m","Resolución geométrica · distancia máxima a muestra","m"),
                ("theoretical_events_day","Tráfico diario proyectado","eventos/día"))])

    @app.callback(Output("layout-map","figure"),Input("layout-count","value"))
    def update_layout(count):return analysis_figures.layout_map(count)

    @app.callback(Output("positions-comparison","children"),Input("results-store","data"),Input("result-scenario","value"))
    def positions(store,selection):
        run=active(store,selection)
        if not run:return "Ejecute un escenario."
        columns=("position","rssi_mean_dbm","snr_mean_db","pdr_percent","loss_percent",
                 "rssi_margin_mean_db","snr_margin_mean_db","distance_2d_m","distance_3d_m")
        return table(["Posición","RSSI dBm","SNR dB","PDR %","Pérdida %","Margen RSSI dB","Margen SNR dB","d2D m","d3D m"],
                     [[fmt(r[k]) for k in columns] for r in analysis.position_comparison(run)])

    @app.callback(Output("compare-rssi-margin","figure"),Output("compare-snr-margin","figure"),Input("results-store","data"))
    def margins(store):
        return (figures.comparison_chart(store or {},"rssi_margin_mean_db","Margen RSSI · Ideal vs Realista","dB"),
                figures.comparison_chart(store or {},"snr_margin_mean_db","Margen SNR · Ideal vs Realista","dB"))

    @app.callback(Output("download-config","data"),Input("save-config","n_clicks"),*shared,prevent_initial_call=True)
    def save_config(click,scenario,model,start,node,seed,*tail):
        try:
            document=scenarios.make_scenario(**options(scenario,model,start,node,seed,tail[:-1],tail[-1]))
            return dcc.send_string(scenarios.dumps_scenario(document),"scenario_v2.json")
        except (ValueError,TypeError,KeyError,OverflowError,OSError):
            return no_update

    @app.callback(Output("loaded-scenario","data"),Output("results-store","data",allow_duplicate=True),
        Output("scenario","value"),Output("start-time","value"),Output("node-id","value"),Output("seed","value"),
        Output("config-status","children"),
        Input("load-thesis","n_clicks"),Input("upload-config","contents"),Input("load-history","n_clicks"),
        State("results-store","data"),State("history-id","value"),prevent_initial_call=True)
    def load_config(preset,upload,history,store,run_id):
        try:
            source=ctx.triggered_id
            if source=="load-thesis":
                document=scenarios.thesis_preset(config_path)
            elif source=="load-history":
                document=run_history.get_run(run_id,database_path)["scenario"]
            else:
                if not isinstance(upload,str) or "," not in upload or len(upload)>12_000_000:
                    raise ValueError("Archivo JSON inválido o demasiado grande.")
                decoded=base64.b64decode(upload.split(",",1)[1],validate=True).decode("utf-8-sig")
                document=scenarios.loads_scenario(decoded)
            saved=deepcopy(store or {});saved["_loaded_scenario"]=document
            return (document,saved,document["mode"],document["start_time"],document["node_id"],document["seed"],
                    f"Configuración cargada: {document['name']}. Pulse SIMULAR. YAML intacto.")
        except (ValueError,TypeError,KeyError,UnicodeError,binascii.Error,OSError,sqlite3.Error) as exc:
            return (no_update,)*6+(error(exc),)

    @app.callback(Output("download-results-json","data"),Output("download-report","data"),
        Output("export-status","children"),Input("export-results-json","n_clicks"),Input("export-report","n_clicks"),
        State("results-store","data"),State("result-scenario","value"),prevent_initial_call=True)
    def export_result(j,h,store,selection):
        try:
            run=active(store,selection)
            if not run:raise ValueError("Seleccione una corrida ejecutada.")
            if ctx.triggered_id=="export-report":
                return no_update,dcc.send_string(exports.summary_html(run),run["scenario"]+"_report.html"),"HTML listo para imprimir."
            return dcc.send_string(exports.results_json(run),run["scenario"]+"_results.json"),no_update,"JSON exportado."
        except (ValueError,TypeError,KeyError) as exc:return no_update,no_update,error(exc)

    @app.callback(Output("history-table","children"),Output("history-id","options"),Output("history-status","children"),
        Input("save-history","n_clicks"),Input("refresh-history","n_clicks"),
        State("results-store","data"),State("result-scenario","value"))
    def history(save,refresh,store,selection):
        try:
            message="Historial conservado; guardar es una acción explícita."
            if ctx.triggered_id=="save-history":
                run=active(store,selection)
                if not run:raise ValueError("Seleccione una corrida ejecutada.")
                run_id=run_history.save_run(run,database_path)
                message="Corrida guardada: "+run_id
            rows=run_history.list_runs(database_path)
            keys=("run_id","created_at","mode","model","seed","sf","bandwidth_hz","tx_power_dbm",
                  "path_loss_exponent","spatial_sigma_db","sent","received","pdr_percent","loss_percent")
            return (table(["ID","Fecha UTC","Modo","Modelo","Seed","SF","BW Hz","TX dBm","n","Sigma dB",
                "Enviados","Recibidos","PDR %","Pérdida %"],[[fmt(r[k]) for k in keys] for r in rows]),
                [dict(label=f"{r['created_at']} · {r['mode']} · {r['model']} · {r['run_id'][:8]}",value=r["run_id"]) for r in rows],
                message)
        except (ValueError,TypeError,KeyError,OSError,sqlite3.Error) as exc:return no_update,no_update,error(exc)

    app.v2_part2_handlers=dict(models=models,show_models=show_models,maps=maps,show_maps=show_maps,
        dimension=dimension,show_dimension=show_dimension,positions=positions,margins=margins,
        save_config=save_config,load_config=load_config,history=history,export_result=export_result)
