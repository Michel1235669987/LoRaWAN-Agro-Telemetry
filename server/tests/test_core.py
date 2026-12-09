import json, pytest
from pathlib import Path
from models import parse_line
from metrics import calculate, distance_3d
from database import Database
from test_manager import TestManager

ready={'type':'receiver_ready','receiver_id':'FIELD-RX-01','firmware':'1.0.0','frequency_mhz':917.4,'sf':7,'bw_khz':125,'coding_rate':'4/5','payload_size':8,'oled_ready':True}
heartbeat={'type':'heartbeat','receiver_id':'FIELD-RX-01','uptime_ms':5575,'rx_total':0,'rx_valid':0,'rx_invalid':0,'rx_errors':0,'rx_timeouts':0,'radio_ready':True}
packet={'type':'lora_rx','receiver_id':'FIELD-RX-01','valid':True,'rx_millis':45120,'payload_size':8,'payload_hex':'01007D0145059300','rssi_dbm':-92,'snr_db':8.5,'node_id':1,'sequence':125,'soil_moisture_percent':32.5,'soil_temperature_c':14.27,'status':0}
@pytest.mark.parametrize('item',[ready,heartbeat,packet])
def test_parse(item):
    p=parse_line(json.dumps(item)); assert p['type']==item['type']; assert p['received_at'].endswith('+00:00')
def test_bad():
    with pytest.raises(ValueError): parse_line('{')
    with pytest.raises(ValueError): parse_line(json.dumps({**packet,'payload_hex':'12'}))
    with pytest.raises(ValueError): parse_line(json.dumps({k:v for k,v in packet.items() if k!='sequence'}))
def test_distance():
    assert distance_3d(3,0,4)==5
    with pytest.raises(ValueError): distance_3d(-1,0,0)
def test_sequences():
    def p(s): return {'valid':1,'node_id':1,'sequence':s,'rssi_dbm':-90,'snr_db':8}
    plan={'target_node_id':1,'sequence_start':1,'sequence_end':4}
    assert calculate([p(1),p(2),p(3),p(4)],plan)['pdr']==100
    result=calculate([p(1),p(3),p(3),p(2)],plan)
    assert result['pdr']==100 and result['missing']==0 and result['duplicates']==1 and result['out_of_order']==1
    assert calculate([p(1)],{})['pdr'] is None
    assert calculate([p(1),p(5)],plan)['pdr'] is None
def test_sqlite(tmp_path):
    db=Database(tmp_path/'db.sqlite'); m=TestManager(db)
    data={'name':'test','distance_2d_m':3,'tx_height_m':0,'rx_height_m':4,'target_node_id':1,'sequence_start':125,'sequence_end':126}
    id=m.start(data); m.ingest(parse_line(json.dumps(packet)))
    assert db.packets(id)[0]['sequence']==125
    assert m.summary()['pdr']==100
    m.finish(); assert db.tests()[0]['status']=='finished'
    assert db.tests()[0]['distance_3d_m']==5

def test_serial_identity(tmp_path):
    from serial_reader import SerialReader
    db=Database(tmp_path/'serial.sqlite'); m=TestManager(db); r=SerialReader(db,m)
    try:
        r.process(json.dumps(heartbeat).encode()); assert r.state()['state']=='CONECTADO'
        r.process(json.dumps(ready).encode()); assert r.state()['rf']['sf']==7
        r.process(b'{'); assert len(db.tests())==0
    finally: r.close()

def test_busy_port_and_shutdown(tmp_path,monkeypatch):
    import time, serial
    from serial_reader import SerialReader
    class Busy:
        is_open=False
        def __init__(self,**kwargs): pass
        def open(self): raise serial.SerialException('Acceso denegado: puerto ocupado')
    monkeypatch.setattr(serial,'Serial',Busy)
    db=Database(tmp_path/'busy.sqlite'); r=SerialReader(db,TestManager(db))
    try:
        r.command('connect','COM4',115200)
        for _ in range(40):
            if 'ocupado' in r.state()['message']: break
            time.sleep(.05)
        assert r.state()['state']=='DESCONECTADO'
        assert 'ocupado' in r.state()['message']
    finally: r.close()
    assert not r.thread.is_alive()
