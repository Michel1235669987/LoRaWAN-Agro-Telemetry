"""Exportaciones nuevas; no sobrescribe los CSV científicos existentes."""
import csv
import html
import io
import json
from datetime import datetime, timezone
import plotly.io as pio
from webapp.scenarios import scenario_from_run
from webapp.figures import metric_chart

def enriched_rows(run):
    for packet in run["packets"]:
        row=dict(scenario=run["scenario"],**packet)
        metric=run["summary"][packet["position"]]
        geometry=run["fresnel"][packet["position"]]
        row.update(channel_index=packet.get("channel_index"),
            distance_2d_m=geometry["horizontal_distance_m"],distance_3d_m=geometry["distance_3d_m"],
            distance_3d_used=run["scenario"]!="ideal",pdr_percent=metric["pdr_percent"],
            loss_percent=metric["loss_percent"],
            rssi_margin_db=packet["rssi_dbm"]-packet["receiver_sensitivity_dbm"],
            snr_margin_db=packet["snr_db"]-packet["snr_threshold_db"])
        yield row

def packets_csv(run):
    rows=list(enriched_rows(run))
    if not rows:raise ValueError("No hay paquetes para exportar.")
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k:json.dumps(v,ensure_ascii=False,allow_nan=False) if isinstance(v,(dict,list,tuple))
                         else v for k,v in row.items()})
    return stream.getvalue()

def results_json(run):
    return json.dumps(dict(schema_version=1,scenario=scenario_from_run(run),results=run),
                      ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2)+"\n"

def summary_html(run):
    """Documento HTML imprimible autocontenido, no depende de CDN."""
    title=f"LoRaWAN · {run['scenario']} · {run['model']}"
    columns=("sent","received","lost","pdr_percent","loss_percent","rssi_mean_dbm","snr_mean_db",
             "rssi_margin_mean_db","snr_margin_mean_db")
    headers=("Posición","Enviados","Recibidos","Perdidos","PDR %","Pérdida %","RSSI medio (dBm)",
             "SNR medio (dB)","Margen RSSI (dB)","Margen SNR (dB)")
    rows=[]
    for name,metric in run["summary"].items():
        values=[name]+[f"{metric[c]:.3f}" if isinstance(metric[c],float) else str(metric[c]) for c in columns]
        rows.append("<tr>"+"".join("<td>"+html.escape(v)+"</td>" for v in values)+"</tr>")
    charts=[]
    for index,(field,label,unit,percent) in enumerate((
        ("rssi_mean_dbm","RSSI promedio por posición","dBm",False),
        ("snr_mean_db","SNR promedio por posición","dB",False),
        ("pdr_percent","PDR por posición","%",True),("loss_percent","Pérdida por posición","%",True))):
        charts.append(pio.to_html(metric_chart(run,field,label,unit,percent=percent),full_html=False,
            include_plotlyjs=True if index==0 else False,config={"displaylogo":False},
            div_id=f"report-chart-{index}"))
    scenario=scenario_from_run(run)
    return ("<!doctype html><html lang='es'><meta charset='utf-8'><title>"+html.escape(title)+
        "</title><style>body{font:14px Arial;color:#23374c;max-width:1200px;margin:30px auto;padding:20px}"
        "table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #ddd;padding:8px}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere} @media print{.modebar{display:none}}</style><body>"
        "<h1>"+html.escape(title)+"</h1><p>Exportado: "+datetime.now(timezone.utc).isoformat()+
        "</p><p>Escenario de referencia previo a calibración de campo. Un nodo evaluado secuencialmente; "
        "sin MAC simultáneo. Criterio estricto: pérdida &lt; 5 % / PDR &gt; 95 %.</p><table><thead><tr>"+
        "".join("<th>"+h+"</th>" for h in headers)+"</tr></thead><tbody>"+"".join(rows)+
        "</tbody></table>"+"".join(charts)+"<h2>Advertencias</h2><ul>"+
        "".join("<li>"+html.escape(w)+"</li>" for w in run["warnings"])+
        "</ul><h2>Configuración reproducible</h2><pre>"+
        html.escape(json.dumps(scenario,ensure_ascii=False,indent=2))+
        "</pre><p>Telemetría del payload: SINTÉTICO. No son mediciones físicas.</p></body></html>")
