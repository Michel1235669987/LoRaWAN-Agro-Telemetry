"""Gráficas adicionales V2, sin ecuaciones RF."""
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from simulator.geometry import GATEWAY
from simulator.layouts import node_layout
from webapp.figures import theme, empty, BLUE, TEAL, RED

def model_chart(data,field,title,unit):
    if not data:return empty(title,unit)
    rows=data["rows"]
    labels={"fspl":"FSPL","log_distance":"Log-Distance","log_distance_shadowing":"LD + Shadowing",
            "two_ray":"Two-Ray","hata":"Hata"}
    fig=go.Figure(go.Bar(x=[labels[r["model"]] for r in rows],y=[r[field] for r in rows],
        text=[f"{r[field]:g} %" if field in ("pdr_percent","loss_percent") else f"{r[field]:.1f}" for r in rows],textposition="auto",marker_color=TEAL))
    theme(fig,title);fig.update_yaxes(title=unit)
    if field in ("pdr_percent","loss_percent"):fig.update_yaxes(range=[0,110])
    if field=="loss_percent" and all(r[field]==0 for r in rows):
        fig.add_annotation(text="Sin pérdidas en los cinco modelos<br>0 % con esta configuración",
            x=.5,y=.5,xref="paper",yref="paper",showarrow=False,font=dict(size=15,color=TEAL))
    return fig

def heatmap(data,field):
    title,unit={"rssi":("RSSI del modelo base","dBm"),"snr":("SNR del modelo base","dB"),
                "condition":("Condición de recepción del modelo base","0 = no / 1 = sí")}[field]
    if not data:return empty(title,unit)
    fig=go.Figure(go.Heatmap(x=data["x"],y=data["y"],z=data[field],zsmooth=False,
        colorscale="Viridis",colorbar=dict(title=unit),
        hovertemplate="X=%{x:.1f} m · Y=%{y:.1f} m<br>%{z:.2f} "+unit+"<extra></extra>"))
    if field=="condition":
        fig.data[0].update(zmin=0,zmax=1,colorscale=[[0,RED],[.4999,RED],[.5,TEAL],[1,TEAL]],
                           colorbar=dict(title=unit,tickvals=[0,1],ticktext=["No","Sí"]))
    names=list(data["positions"])
    fig.add_trace(go.Scatter(x=[data["positions"][n]["x_m"] for n in names],
        y=[data["positions"][n]["y_m"] for n in names],mode="markers+text",text=names,
        textposition="top center",textfont=dict(color="white"),marker=dict(color="white",size=10,
        line=dict(width=2,color=RED)),customdata=[
            [data["samples"][n]["rssi_mean_dbm"],data["samples"][n]["snr_mean_db"]] for n in names],
        hovertemplate="%{text} · media corrida<br>RSSI %{customdata[0]:.2f} dBm<br>SNR %{customdata[1]:.2f} dB<extra></extra>",
        showlegend=False))
    fig.add_shape(type="rect",x0=0,y0=0,x1=40,y1=25,line=dict(width=2,color=BLUE))
    short={"fspl":"FSPL","log_distance":"Log-Distance","log_distance_shadowing":"LD + Shadowing",
           "two_ray":"Two-Ray","hata":"Hata"}[data["model"]]
    mode="Ideal" if data["scenario"]=="ideal" else "Nominal"
    theme(fig,f"{title}<br><sup>{mode} · {short} · {data['frequency_mhz']:g} MHz</sup>")
    fig.update_layout(margin=dict(t=70))
    fig.update_xaxes(title="X (m)",range=[-.5,40.5])
    fig.update_yaxes(title="Y (m)",range=[-.5,25.5],scaleanchor="x",scaleratio=1)
    return fig

def layout_map(count=6):
    points=node_layout(count)
    fig=make_subplots(rows=1,cols=2,column_widths=[.7,.3],horizontal_spacing=.14,
                      subplot_titles=(f"{count} ubicaciones de evaluación","Gateway receptor"))
    for col in (1,2):
        fig.add_trace(go.Scatter(x=[0,40,40,0,0],y=[0,0,25,25,0],mode="lines",
            line=dict(color=TEAL),fill="toself",fillcolor="rgba(17,127,121,.05)",
            showlegend=False,hoverinfo="skip"),row=1,col=col)
        fig.add_trace(go.Scatter(x=[p.x_m for p in points.values()],y=[p.y_m for p in points.values()],
            mode="markers+text" if col==1 else "markers",text=list(points),
            textposition="top center",marker=dict(size=10,color=BLUE),
            showlegend=False,hovertemplate="%{text} · (%{x:.2f}, %{y:.2f}) m<extra></extra>"),row=1,col=col)
    fig.add_trace(go.Scatter(x=[GATEWAY.x_m],y=[GATEWAY.y_m],mode="markers+text",
        text=["Gateway"],textposition="top center",marker=dict(size=13,color=RED,symbol="diamond"),
        showlegend=False),row=1,col=2)
    fig.update_xaxes(title="X (m)",range=[-3,43],row=1,col=1)
    fig.update_yaxes(title="Y (m)",range=[-3,29],scaleanchor="x",scaleratio=1,row=1,col=1)
    fig.update_yaxes(range=[-270,40],row=1,col=2)
    theme(fig,height=430);return fig

def layout_chart(data,field,title,unit):
    if not data:return empty(title,unit)
    rows=data["rows"]
    fig=theme(go.Figure(go.Bar(x=[str(r["node_count"]) for r in rows],y=[r[field] for r in rows],
        text=[f"{r[field]:.2f}" for r in rows],textposition="auto",marker_color=TEAL)),title)
    fig.update_xaxes(title="Cantidad de ubicaciones / dispositivos proyectados",type="category")
    fig.update_yaxes(title=unit);return fig
