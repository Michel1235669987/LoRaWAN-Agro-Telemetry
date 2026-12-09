import atexit, json
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, dcc, html, dash_table, Input, Output, State, ctx, no_update
from config import DB, PORT, BAUDRATE
from database import Database
from serial_reader import SerialReader, ports
from test_manager import TestManager
from metrics import calculate
from channels import channel_activity, validate_custom, rf_mismatches

db=Database(); manager=TestManager(db); reader=SerialReader(db,manager); atexit.register(reader.close)
app=Dash(__name__,title='LoRa | Pruebas de campo'); app.scripts.config.serve_locally=True

def field(label,id,value=None,kind='number',**kw):
    return html.Label([html.Span(label),dcc.Input(id=id,value=value,type=kind,**kw)])
def metric(name,value='--'): return html.Div([html.Div(name,className='metric-label'),html.Div(value,className='metric-value')],className='metric')
def fmt(v,unit=''):
    if v is None: return 'Sin datos'
    if isinstance(v,(float,int)): return f'{v:.2f}{unit}'
    return str(v)
def table(id,columns):
    return dash_table.DataTable(id=id,columns=[{'name':n,'id':k} for k,n in columns],data=[],page_size=10,style_table={'overflowX':'auto'},style_cell={'textAlign':'left','padding':'10px','fontFamily':'Segoe UI','fontSize':'12px','backgroundColor':'#fff','color':'#26374b','border':'1px solid #e7edf2'},style_header={'fontWeight':'bold','backgroundColor':'#edf3f7'})

packet_cols=[('received_at','Fecha PC (UTC)'),('node_id','Nodo'),('sequence','Secuencia'),('frequency_mhz','Frecuencia MHz'),('sf','SF'),('bw_khz','BW kHz'),('rssi_dbm','RSSI dBm'),('snr_db','SNR dB'),('soil_moisture_percent','Humedad %'),('soil_temperature_c','Temperatura °C'),('sensor_status','Estado'),('payload_hex','Payload HEX'),('valid','Válido')]
history_cols=[('test_id','ID'),('name','Ensayo'),('start_time','Inicio UTC'),('position_label','Posición'),('distance_3d_m','Distancia 3D m'),('rssi','RSSI promedio'),('snr','SNR promedio'),('pdr','PDR %'),('loss','Pérdida %'),('received','Paquetes'),('status','Estado')]

app.layout=html.Div([html.Aside([html.Div('FIELD / LORA',className='brand'),html.Div('SISTEMA DE MEDICIÓN',className='brand-sub'),html.Div('ADQUISICIÓN LOCAL',className='side-title'),*[html.A(label,href='#'+anchor) for label,anchor in [('Dashboard','dashboard'),('Configurar prueba','configurar'),('Recepción en vivo','vivo'),('Exploración de canales','scan'),('Resultados y análisis','resultados'),('Distancia / posición','distancia'),('Simulación vs campo','simulacion'),('Historial','historial'),('Exportar','exportar'),('Metodología','metodologia')]],html.Div('FIELD-RX-01  /  917.4 MHz',className='side-foot')],className='sidebar'),html.Main([
    html.Div([html.Div([html.Div('TELECOMUNICACIONES / MEDICIÓN EN CAMPO',className='eyebrow'),html.H1('Sistema de pruebas de campo LoRa'),html.P('Adquisición, monitoreo y análisis experimental',className='subtitle')]),html.Div(id='connection-badge',className='badge')],className='top',id='dashboard'),
    html.Div(id='status-detail',className='status-panel'),html.Div(id='metrics',className='metric-grid'),
    html.Section([html.Div([html.Div('01 / CONTROL',className='eyebrow'),html.H2('Conexión del receptor')]),html.Div([html.Label([html.Span('Puerto serial'),dcc.Dropdown(id='port',options=[],value=PORT,placeholder='Seleccione el puerto del receptor',clearable=False)]),field('Baudrate','baud',BAUDRATE,min=1,step=1),html.Div([html.Button('Actualizar puertos',id='refresh-ports'),html.Button('Conectar',id='connect',className='primary'),html.Button('Desconectar',id='disconnect'),html.Button('Reconectar',id='reconnect')],className='buttons')],className='form-grid'),html.Div(id='serial-message',className='notice'),html.Small('Cierre PlatformIO Serial Monitor antes de conectar. Abrir el puerto puede activar DTR/RTS y reiniciar algunas placas.')]),
    html.Section([html.Div('02 / ENSAYO',className='eyebrow'),html.H2('Configurar prueba'),html.Strong('MODO ENSAYO - CANAL FIJO'),html.Div([field('Nombre','name',None,'text',placeholder='Ej. ensayo sector norte'),html.Label([html.Span('Posición'),dcc.Dropdown(id='position',options=['LAB','P1','P2','P3','P4','P5','P6','CUSTOM'],value='LAB',clearable=False)]),field('Distancia 2D (m)','distance',None,min=0),field('Altura TX (m)','txheight',None,min=0),field('Altura RX (m)','rxheight',None,min=0),field('Potencia TX (dBm)','power'),field('Frecuencia (MHz)','freq',917.4),field('SF','sf',7,min=5,max=12,step=1),field('BW (kHz)','bw',125),field('CR','cr','4/5','text'),field('Nodo objetivo para PDR','target',None,min=0,step=1),field('Secuencia inicial','seqstart',None,min=0,step=1),field('Secuencia final','seqend',None,min=0,step=1),html.Label([html.Span('Notas'),dcc.Textarea(id='notes',placeholder='Condiciones de medición')])],className='form-grid'),html.Div(id='distance-preview',className='notice'),html.Div(id='rf-warning',className='notice warning'),html.Div([html.Button('Iniciar prueba',id='start',className='primary'),html.Button('Finalizar prueba',id='finish')],className='buttons'),html.Div(id='test-message',className='notice')],id='configurar'),
    html.Section([html.Div('03 / TELEMETRÍA',className='eyebrow'),html.H2('Último paquete recibido'),html.Div(id='last-packet'),html.H2('Paquetes LoRa en vivo'),html.P('Últimos 100 eventos LoRa, más reciente primero. Datos inválidos se conservan solo para diagnóstico.'),table('live-table',packet_cols),html.Details([html.Summary('Último JSON LoRa y eventos recientes'),html.Pre(id='last-json',className='detail'),table('events-table',[('received_at','Hora UTC'),('type','Tipo'),('detail','Detalle')])])],id='vivo'),
    html.Section([html.Div('EXPLORACIÓN / PREPARACIÓN',className='eyebrow'),html.H2('Explorador secuencial de canales LoRa'),html.P('Exploración secuencial: el receptor escucha una frecuencia a la vez. Pueden perderse transmisiones realizadas mientras FIELD-RX-01 está sintonizado en otra frecuencia.'),html.P('Exploración no disponible: el firmware actual no admite comandos de sintonización desde el PC. No se han explorado los canales.'),html.P('Región configurada: AU915. La operación experimental debe mantenerse dentro de la configuración regional y normativa aplicable.'),html.Label([html.Span('Preset (preparación)'),dcc.Dropdown(id='scan-preset',options=[{'label':'Sub-banda del proyecto: 916.8–918.2 MHz','value':'project'},{'label':'AU915 ampliado: 915.2–927.8 MHz / 0.2 MHz','value':'au915'},{'label':'CUSTOM','value':'custom'}],value='project',clearable=False)]),html.Div([field('Frecuencia mínima MHz','scan-min'),field('Frecuencia máxima MHz','scan-max'),field('Paso MHz','scan-step')],className='form-grid'),html.Div(id='scan-validation',className='notice'),table('scan-table',[('channel','Canal'),('frequency_mhz','Frecuencia MHz'),('scan_status','Exploración'),('last_activity','Última actividad'),('packets','Paquetes'),('rssi_last','RSSI último'),('rssi_mean','RSSI promedio'),('snr_last','SNR último'),('snr_mean','SNR promedio')])],id='scan'),
    html.Section([html.Div('04 / ANÁLISIS',className='eyebrow'),html.H2('Resultados de la prueba activa'),html.Div(id='stats'),html.Div([dcc.Graph(id='rssi-time'),dcc.Graph(id='snr-time'),dcc.Graph(id='rssi-seq'),dcc.Graph(id='snr-seq'),dcc.Graph(id='temp-time'),dcc.Graph(id='humidity-time')],className='graphs')],id='resultados'),
    html.Section([html.Div('05 / CAMPO',className='eyebrow'),html.H2('Distancia y posición'),html.P('Cada punto corresponde a un ensayo terminado. La distancia procede de la geometría medida, no del RSSI.'),html.Div([dcc.Graph(id='distance-rssi'),dcc.Graph(id='distance-snr'),dcc.Graph(id='distance-pdr'),dcc.Graph(id='distance-loss')],className='graphs'),table('position-table',history_cols)],id='distancia'),
    html.Section([html.Div('06 / COMPARACIÓN',className='eyebrow'),html.H2('Simulación vs campo'),html.P('Sin resultados de simulación importados. La comparación con el simulador queda pendiente; no hay conexión automática.')],id='simulacion'),
    html.Section([html.Div('07 / REGISTRO',className='eyebrow'),html.H2('Historial de ensayos'),table('history-table',history_cols),html.Label([html.Span('Seleccionar ensayo para detalles y exportación'),dcc.Dropdown(id='test-select',options=[],placeholder='Seleccione un ensayo')]),html.Pre(id='test-detail',className='detail')],id='historial'),
    html.Section([html.Div('08 / DATOS',className='eyebrow'),html.H2('Exportar'),html.Div([html.Button('Paquetes CSV',id='csv'),html.Button('Resumen JSON',id='json')],className='buttons'),html.Div(id='export-message',className='notice'),dcc.Download(id='download')],id='exportar'),
    html.Section([html.Div('09 / MÉTODO',className='eyebrow'),html.H2('Metodología e información'),html.P('PDR = secuencias válidas únicas / secuencias esperadas × 100. En una prueba activa se cuenta desde el inicio declarado hasta la mayor secuencia observada; al finalizar se usa el rango completo. Sin secuencias válidas queda pendiente.'),html.P('Se reportan duplicados, orden fuera de secuencia y saltos observados. Los reinicios y desbordamientos de contador son ambiguos: se requiere un ensayo por época. La humedad es soil_moisture_percent, no VWC. Los timestamps del PC se almacenan en UTC.')],id='metodologia'),dcc.Interval(id='tick',interval=1000,n_intervals=0),dcc.Interval(id='slow-tick',interval=10000,n_intervals=0)
],className='main')])

@app.callback(Output('port','options'),Input('refresh-ports','n_clicks'),Input('slow-tick','n_intervals'),State('port','value'))
def refresh_ports(_,__,current):
    p=ports()
    if current and not any(x['value']==current for x in p): p.insert(0,{'label':current+' — no detectado','value':current})
    return p

@app.callback(Output('serial-message','children'),Input('connect','n_clicks'),Input('disconnect','n_clicks'),Input('reconnect','n_clicks'),State('port','value'),State('baud','value'),prevent_initial_call=True)
def serial_command(a,b,c,port,baud):
    try:
        action={'connect':'connect','disconnect':'disconnect','reconnect':'reconnect'}[ctx.triggered_id]; reader.command(action,port,baud)
        return 'Solicitud enviada al lector serial.'
    except Exception as e: return str(e)

@app.callback(Output('distance-preview','children'),Output('rf-warning','children'),Input('distance','value'),Input('txheight','value'),Input('rxheight','value'),Input('freq','value'),Input('sf','value'),Input('bw','value'),Input('cr','value'),Input('tick','n_intervals'))
def preview(d,tx,rx,f,s,b,c,_):
    from metrics import distance_3d
    try: distance='Distancia 3D: '+fmt(distance_3d(d,tx,rx),' m')
    except (ValueError,TypeError): distance='Complete la distancia 2D y ambas alturas para calcular la distancia 3D.'
    rf=reader.state()['rf']; user={'frequency_mhz':f,'sf':s,'bw_khz':b,'coding_rate':c}
    mismatch=rf_mismatches(rf,user)
    return distance, ('Advertencia RF: '+'; '.join(mismatch)) if mismatch else ('Configuración RF de RX aún no informada.' if not rf else ('Los campos RF reportados coinciden; faltan datos.' if any(k not in rf for k in user) else 'Configuración RF coherente con el receptor.'))

@app.callback(Output('test-message','children'),Input('start','n_clicks'),Input('finish','n_clicks'),*[State(x,'value') for x in ['name','position','distance','txheight','rxheight','power','freq','sf','bw','cr','notes','target','seqstart','seqend']],prevent_initial_call=True)
def manage(a,b,*v):
    try:
        with reader.boundary:
            reader.drain()
            if ctx.triggered_id=='finish': return f'Prueba {manager.finish()} finalizada y guardada.'
            keys=['name','position_label','distance_2d_m','tx_height_m','rx_height_m','tx_power_dbm','frequency_mhz','sf','bw_khz','coding_rate','notes','target_node_id','sequence_start','sequence_end']
            return f'Prueba {manager.start(dict(zip(keys,v)))} iniciada.'
    except Exception as e: return 'No se pudo realizar la operación: '+str(e)

def graph(data,x,y,title):
    if data and any(p.get(y) is not None for p in data):
        fig=px.scatter(data,x=x,y=y,title=title) if x in ('sequence','distance_3d_m') else px.line(data,x=x,y=y,markers=True,title=title)
    else:
        fig=go.Figure(); fig.update_layout(title=title); fig.add_annotation(text='Sin datos',x=.5,y=.5,showarrow=False,xref='paper',yref='paper')
    fig.update_layout(template='plotly_white',height=300,margin=dict(l=45,r=20,t=55,b=45),font=dict(color='#33465b'),uirevision='keep')
    return fig

@app.callback(Output('scan-table','data'),Output('scan-validation','children'),Input('scan-preset','value'),Input('scan-min','value'),Input('scan-max','value'),Input('scan-step','value'))
def scan_view(preset,lo,hi,step):
    text='Preparación: no se sintoniza ningún canal.'
    if preset=='custom':
        try: validate_custom(lo,hi,step); text='Rango válido para preparación; exploración deshabilitada.'
        except ValueError as e: text=str(e)
    return channel_activity(),text

@app.callback(Output('connection-badge','children'),Output('connection-badge','className'),Output('status-detail','children'),Output('metrics','children'),Output('live-table','data'),Output('stats','children'),Output('last-packet','children'),Output('last-json','children'),Output('events-table','data'),*[Output(x,'figure') for x in ['rssi-time','snr-time','rssi-seq','snr-seq','temp-time','humidity-time']],Input('tick','n_intervals'))
def live(_):
    state=reader.state(); active=manager.current(); summary=manager.summary(); rf=state['rf']; hb=state['heartbeat']
    rows=db.recent_packets(100); last=rows[0] if rows else {}; id=active['test_id'] if active else None
    # The visible plot is bounded; metrics use incremental state independent of this limit.
    plots=db.packets(id,1000) if active else list(reversed(rows))
    plot_telemetry=[p for p in plots if p.get('valid')]
    s=summary or {'rssi':{},'snr':{},'pdr':None,'loss':None,'received':0,'missing':None,'pdr_reason':'Sin prueba activa'}
    radio='OK' if state['radio_ready'] is True else ('ERROR' if state['radio_ready'] is False else 'No informado')
    oled='Disponible' if state['oled_ready'] is True else ('Deshabilitada' if state['oled_ready'] is False else 'No informado')
    info=[('Receptor',state.get('receiver_id') or 'Sin confirmar'),('Puerto',state['port']),('Radio',radio),('OLED',oled),('Frecuencia',fmt(rf.get('frequency_mhz'),' MHz')),('SF',fmt(rf.get('sf'))),('BW',fmt(rf.get('bw_khz'),' kHz')),('CR',fmt(rf.get('coding_rate'))),('Fuente RF',fmt(state['rf_source'])),('Firmware',fmt(state['firmware'])),('RX total del receptor',fmt(hb.get('rx_total'))),('RX válidos receptor',fmt(hb.get('rx_valid'))),('RX inválidos receptor',fmt(hb.get('rx_invalid'))),('RX errores receptor',fmt(hb.get('rx_errors'))),('RX timeouts receptor',fmt(hb.get('rx_timeouts'))),('Último heartbeat',fmt(state['last_heartbeat']))]
    detail=[html.Div([html.Span(k),html.Strong(v)]) for k,v in info]+[html.Div(state['message'],className='status-message')]
    values=[('RSSI último paquete',fmt(last.get('rssi_dbm'),' dBm')),('SNR último paquete',fmt(last.get('snr_db'),' dB')),('RSSI promedio ensayo',fmt(s['rssi'].get('mean'),' dBm')),('SNR promedio ensayo',fmt(s['snr'].get('mean'),' dB')),('PDR ensayo',fmt(s['pdr'],' %') if s['pdr'] is not None else 'Pendiente'),('Pérdida ensayo',fmt(s['loss'],' %') if s['loss'] is not None else 'Pendiente'),('Paquetes del nodo objetivo',str(s['received'])),('Secuencias únicas',str(s.get('unique_sequences',0))),('Faltantes ensayo',str(s['missing']) if s['missing'] is not None else 'Pendiente'),('Duplicados',str(s.get('duplicates',0))),('Fuera de orden',str(s.get('out_of_order',0))),('Distancia 3D',fmt(active['distance_3d_m'],' m') if active else 'Sin datos'),('Temperatura',fmt(last.get('soil_temperature_c'),' °C') if last.get('valid') else 'Sin datos válidos'),('Humedad',fmt(last.get('soil_moisture_percent'),' %') if last.get('valid') else 'Sin datos válidos')]
    recovered=' Reanudada tras reiniciar el servidor: revise el intervalo sin adquisición.' if active and active.get('recovered') else ''
    stats=html.Div([html.P((f"Prueba activa: {active['name']} (#{id})." if active else 'No hay prueba activa.')+recovered),html.P(s['pdr_reason']),html.Pre(json.dumps(summary,ensure_ascii=False,indent=2) if summary else 'Sin ensayo activo.',className='detail')])
    display={k:last.get(k) for k in ('received_at','node_id','sequence','frequency_mhz','rssi_dbm','snr_db','soil_temperature_c','soil_moisture_percent','sensor_status','payload_hex','valid')} if last else {}
    if display and not last.get('valid'):
        display['soil_temperature_c']='No válido'; display['soil_moisture_percent']='No válido'
    latest=html.Pre(json.dumps(display,ensure_ascii=False,indent=2),className='detail') if display else 'Esperando primera transmisión LoRa...'
    raw=last.get('raw_json') if last else None
    try: raw=json.dumps(json.loads(raw),ensure_ascii=False,indent=2) if raw else 'Sin datos.'
    except (TypeError,ValueError): raw='JSON histórico no disponible.'
    figs=[graph(data,x,y,t) for data,x,y,t in [(plots,'received_at','rssi_dbm','RSSI vs tiempo'),(plots,'received_at','snr_db','SNR vs tiempo'),(plots,'sequence','rssi_dbm','RSSI vs secuencia'),(plots,'sequence','snr_db','SNR vs secuencia'),(plot_telemetry,'received_at','soil_temperature_c','Temperatura vs tiempo'),(plot_telemetry,'received_at','soil_moisture_percent','Humedad vs tiempo')]]
    badge='badge '+('good' if state['state']=='CONECTADO' else 'warn' if state['state'] in ('SIN RESPUESTA','ESPERANDO','CONECTANDO') else 'bad')
    # Mask invalid decoded sensor values in normal display; raw remains accessible.
    visible=[{**r,'soil_temperature_c':r.get('soil_temperature_c') if r['valid'] else None,'soil_moisture_percent':r.get('soil_moisture_percent') if r['valid'] else None} for r in rows]
    return state['state'],badge,detail,[metric(*x) for x in values],visible,stats,latest,raw,state['recent'],*figs
history_cache={}

@app.callback(Output('history-table','data'),Output('position-table','data'),Output('test-select','options'),*[Output(x,'figure') for x in ['distance-rssi','distance-snr','distance-pdr','distance-loss']],Input('slow-tick','n_intervals'))
def history(_):
    tests=db.tests(); result=[]
    for t in tests:
        summary=manager.summary() if manager.current() and manager.current()['test_id']==t['test_id'] else history_cache.get(t['test_id'])
        if summary is None and t['status']=='finished':
            summary=calculate(db.packets(t['test_id']),t,final=True); history_cache[t['test_id']]=summary
        if not summary: summary={}
        result.append({**t,'rssi':summary.get('rssi',{}).get('mean'),'snr':summary.get('snr',{}).get('mean'),'pdr':summary.get('pdr'),'loss':summary.get('loss'),'received':summary.get('received')})
    finished=[x for x in result if x['status']=='finished']
    figs=[graph(finished,'distance_3d_m',key,title) for key,title in [('rssi','RSSI promedio vs distancia'),('snr','SNR promedio vs distancia'),('pdr','PDR vs distancia'),('loss','Pérdida vs distancia')]]
    options=[{'label':f"#{t['test_id']} · {t['name']}",'value':t['test_id']} for t in tests]
    return result,finished,options,*figs

@app.callback(Output('test-detail','children'),Input('test-select','value'),Input('slow-tick','n_intervals'))
def details(id,_):
    t=next((x for x in db.tests() if x['test_id']==id),None)
    if not t: return 'Seleccione un ensayo.'
    if t['status']=='finished': t['summary']=calculate(db.packets(id),t,final=True)
    elif manager.current() and manager.current()['test_id']==id: t['summary']=manager.summary()
    return json.dumps(t,ensure_ascii=False,indent=2)

@app.callback(Output('download','data'),Output('export-message','children'),Input('csv','n_clicks'),Input('json','n_clicks'),State('test-select','value'),prevent_initial_call=True)
def export(a,b,id):
    t=next((x for x in db.tests() if x['test_id']==id),None)
    if not t: return no_update,'Seleccione un ensayo en el historial.'
    if ctx.triggered_id=='csv':
        data=db.packets(id); columns=['received_at','node_id','sequence','rssi_dbm','snr_db','soil_moisture_percent','soil_temperature_c','sensor_status','valid','payload_hex','rx_millis','mode','frequency_mhz','channel','sf','bw_khz','coding_rate']
        return dcc.send_data_frame(pd.DataFrame(data,columns=columns).to_csv,f'ensayo_{id}_paquetes.csv',index=False), 'CSV generado.'
    t['summary']=calculate(db.packets(id),t,final=t['status']=='finished')
    return dict(content=json.dumps(t,ensure_ascii=False,indent=2),filename=f'ensayo_{id}_resumen.json',type='application/json'), 'Resumen generado.'

if __name__=='__main__':
    try: app.run(host='127.0.0.1',port=8051,debug=False,use_reloader=False)
    finally: reader.close()

