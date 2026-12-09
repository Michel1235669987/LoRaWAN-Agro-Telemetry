"""Figuras Plotly; únicamente presentación y geometría de Fresnel reutilizada."""
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from simulator.geometry import POSITIONS, GATEWAY, PARCEL_WIDTH_M, PARCEL_HEIGHT_M
from simulator.fresnel import first_fresnel_radius_m, los_height_m

BLUE="#285a9d"
TEAL="#117f79"
RED="#bc4450"
GRAPH_CONFIG={"displaylogo":False,"responsive":True,"scrollZoom":False,
              "modeBarButtonsToRemove":["lasso2d","select2d"],
              "toImageButtonOptions":{"format":"png","filename":"lorawan_v2","scale":1}}


def theme(fig, title="", *, height=340):
    fig.update_layout(template="plotly_white",title=dict(text=title,font=dict(size=15)),
        height=height,margin=dict(l=58,r=25,t=55,b=50),paper_bgcolor="#ffffff",
        font=dict(family="Arial, sans-serif",size=12,color="#26394d"),
        colorway=[BLUE,TEAL,RED],legend=dict(orientation="h",y=-.2),
        hoverlabel=dict(bgcolor="white"),uirevision=title)
    fig.update_xaxes(gridcolor="#edf1f5",zeroline=False)
    fig.update_yaxes(gridcolor="#edf1f5",zeroline=False)
    return fig


def empty(title, unit=""):
    fig=theme(go.Figure(),title)
    fig.add_annotation(text="Ejecuta un escenario para visualizar sus resultados",
                       x=.5,y=.5,xref="paper",yref="paper",showarrow=False,font=dict(color="#65768a",size=13))
    fig.update_yaxes(title=unit)
    return fig


def metric_chart(run, field, title, unit, *, percent=False):
    if not run:
        return empty(title,unit)
    x=list(POSITIONS);y=[run["summary"][p][field] for p in x]
    fig=theme(go.Figure(go.Bar(x=x,y=y,marker_color=TEAL,
        text=[f"{v:.0f} %" if percent else f"{v:.1f}" for v in y],
        textposition="auto",hovertemplate="%{x}: %{y:.3f} "+unit+"<extra></extra>")),title)
    fig.update_yaxes(title=unit)
    if percent:
        fig.update_yaxes(range=[0,110])
    if field=="loss_percent" and all(v==0 for v in y):
        fig.add_annotation(text="Sin pérdidas de paquetes<br>0 % en P1–P6",
                           x=.5,y=.5,xref="paper",yref="paper",showarrow=False,font=dict(size=17,color=TEAL))
    return fig


def technical_map(selected="P1", show_links=True):
    fig=make_subplots(rows=1,cols=2,column_widths=[.67,.33],horizontal_spacing=.14,
                      subplot_titles=("Parcela","Enlace al gateway"))
    x=[p.x_m for p in POSITIONS.values()];y=[p.y_m for p in POSITIONS.values()]
    colors=[TEAL if name==selected else BLUE for name in POSITIONS]
    for col in (1,2):
        fig.add_trace(go.Scatter(x=[0,PARCEL_WIDTH_M,PARCEL_WIDTH_M,0,0],
            y=[0,0,PARCEL_HEIGHT_M,PARCEL_HEIGHT_M,0],mode="lines",line=dict(color="#8ba7ad"),
            fill="toself",fillcolor="rgba(17,127,121,.05)",hoverinfo="skip",showlegend=False),row=1,col=col)
        fig.add_trace(go.Scatter(x=x,y=y,mode="markers+text" if col==1 else "markers",text=list(POSITIONS),
            textposition="top center",marker=dict(size=12 if col==1 else 7,color=colors,
            line=dict(width=1,color="white")),customdata=list(POSITIONS),
            hovertemplate="%{text}<br>X=%{x} m · Y=%{y} m<extra></extra>",
            showlegend=False),row=1,col=col)
    fig.add_trace(go.Scatter(x=[GATEWAY.x_m],y=[GATEWAY.y_m],mode="markers+text",
        marker=dict(size=14,symbol="diamond",color=RED),text=["Gateway"],textposition="top center",
        hovertemplate="Gateway<br>X=20 m · Y=−250.5 m<extra></extra>",showlegend=False),row=1,col=2)
    if show_links:
        p=POSITIONS[selected]
        fig.add_trace(go.Scatter(x=[p.x_m,GATEWAY.x_m],y=[p.y_m,GATEWAY.y_m],mode="lines",
            line=dict(color=TEAL,width=1.4,dash="dot"),hoverinfo="skip",showlegend=False),row=1,col=2)
    fig.update_xaxes(title="X (m)",range=[-3,43],row=1,col=1)
    fig.update_yaxes(title="Y (m)",range=[-3,29],scaleanchor="x",scaleratio=1,row=1,col=1)
    fig.update_xaxes(title="X (m)",row=1,col=2)
    fig.update_yaxes(title=None,range=[-270,40],scaleanchor="x2",scaleratio=1,row=1,col=2)
    theme(fig,height=430)
    fig.update_layout(margin=dict(l=45,r=20,t=45,b=45),clickmode="event")
    return fig


def geographic_map(online=True):
    fig=go.Figure(go.Scattermap(lat=[-.30],lon=[-78.55],mode="markers",
        marker=dict(size=13,color=TEAL),text=["Sur de Quito · referencia general"],
        hovertemplate="%{text}<extra></extra>"))
    fig.update_layout(map=dict(style="open-street-map" if online else "white-bg",
        center=dict(lat=-.30,lon=-78.55),zoom=11),height=285,
        margin=dict(l=0,r=0,t=0,b=0),uirevision="quito-reference")
    return fig


def fresnel_profile(run, position):
    if not run:
        return empty("Perfil de la primera zona de Fresnel","Altura (m)")
    data=run["fresnel"][position];d=data["horizontal_distance_m"];f=data["frequency_mhz"]*1e6
    xs=[d*k/80 for k in range(81)]
    los=[data["node_height_m"] if k==0 else data["gateway_height_m"] if k==80 else
         los_height_m(d,x,data["node_height_m"],data["gateway_height_m"]) for k,x in enumerate(xs)]
    radii=[0 if k in (0,80) else first_fresnel_radius_m(x,d-x,f) for k,x in enumerate(xs)]
    fig=go.Figure()
    for fraction,color,label in ((1,"rgba(40,90,157,.10)","F1"),(.6,"rgba(17,127,121,.16)","60 % de F1")):
        fig.add_trace(go.Scatter(x=xs+xs[::-1],y=[h+fraction*r for h,r in zip(los,radii)]+
            [h-fraction*r for h,r in zip(los,radii)][::-1],fill="toself",fillcolor=color,
            line=dict(width=0),name=label,hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=xs,y=los,mode="lines",line=dict(color=BLUE,width=2),
                            name="Línea de vista",hovertemplate="%{x:.1f} m · %{y:.2f} m<extra></extra>"))
    for obstacle in data["obstacles"]:
        fig.add_trace(go.Scatter(x=[obstacle["distance_from_node_m"]]*2,
            y=[0,obstacle["obstacle_height_m"]],mode="lines+markers",name=obstacle["name"],
            line=dict(width=4,color=TEAL if obstacle["fresnel_60_clear"] else RED)))
    if not data["obstacles"]:
        fig.add_annotation(text="Sin obstáculos inventariados · despeje real no verificado",
                           x=.5,y=1.1,xref="paper",yref="paper",showarrow=False,font=dict(size=11))
    theme(fig,f"Fresnel · {position} · {data['frequency_mhz']:.1f} MHz",height=360)
    fig.update_xaxes(title="Distancia horizontal desde el nodo (m)")
    fig.update_yaxes(title="Altura sobre plano común (m)")
    return fig


def comparison_chart(results, field, title, unit):
    if not all(k in results for k in ("ideal","realistic_nominal")):
        return empty(title,unit)
    fig=theme(go.Figure(),title)
    for key,label,color in (("ideal","Ideal",BLUE),("realistic_nominal","Realista",TEAL)):
        values=[results[key]["summary"][p][field] for p in POSITIONS]
        fig.add_bar(x=list(POSITIONS),y=values,name=label,marker_color=color,
                    text=[f"{v:.1f}" for v in values],textposition="auto")
    fig.update_layout(barmode="group")
    fig.update_yaxes(title=unit)
    if field in ("loss_percent","pdr_percent"):
        fig.update_yaxes(range=[0,110])
    if field=="loss_percent" and all(results[k]["summary"][p][field]==0
        for k in ("ideal","realistic_nominal") for p in POSITIONS):
        fig.add_annotation(text="Ideal: 0 % | Realista nominal: 0 %<br>Sin pérdidas en ambos escenarios",
                           x=.5,y=.5,xref="paper",yref="paper",showarrow=False,font=dict(size=14,color=TEAL))
    return fig


def sensitivity_chart(rows):
    if not rows:
        return empty("Sensibilidad del margen del enlace","PDR (%)")
    fig=theme(go.Figure(),"Sensibilidad del margen del enlace")
    for name in (*POSITIONS,"TOTAL"):
        items=[r for r in rows if r["position"]==name]
        fig.add_trace(go.Scatter(x=[r["extra_loss_db"] for r in items],
            y=[r["pdr_percent"] for r in items],name=name,mode="lines+markers",
            line=dict(width=3 if name=="TOTAL" else 1),visible=True if name=="TOTAL" else "legendonly"))
    fig.add_hline(y=95,line_dash="dot",line_color=RED,annotation_text="Criterio estricto: PDR > 95 %")
    fig.update_xaxes(title="Atenuación adicional controlada (dB)")
    fig.update_yaxes(title="PDR (%)",range=[0,105])
    return fig


def telemetry_chart(run):
    if not run:
        return empty("Datos sintéticos del payload")
    fig=make_subplots(rows=2,cols=1,shared_xaxes=True,vertical_spacing=.16,
                     subplot_titles=("Humedad sintética (%)","Temperatura sintética (°C)"))
    for row,field,color in ((1,"soil_moisture_percent",BLUE),(2,"soil_temperature_c",TEAL)):
        fig.add_trace(go.Scatter(x=[p["timestamp"] for p in run["packets"]],
            y=[p.get(field) for p in run["packets"]],mode="lines",line=dict(color=color,width=1.5),
            showlegend=False),row=row,col=1)
    theme(fig,"DATOS SINTÉTICOS · independientes del cálculo RF",height=420)
    fig.update_xaxes(title="Tiempo simulado",row=2,col=1)
    return fig
