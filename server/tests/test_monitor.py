import json, sqlite3, pytest
from metrics import calculate
from database import Database
from test_manager import TestManager
from serial_reader import SerialReader
from channels import channel_activity,validate_custom

PLAN={'target_node_id':1,'sequence_start':0,'sequence_end':29}
def pkt(n,valid=True,node=1,mode='TEST'):
    return {'type':'lora_rx','receiver_id':'FIELD-RX-01','node_id':node,'sequence':n,'valid':valid,'rssi_dbm':-85,'snr_db':8.5,'rx_millis':0,'payload_hex':'0100000000000000','payload_size':8,'soil_moisture_percent':25,'soil_temperature_c':20,'status':0,'frequency_mhz':917.4,'sf':7,'bw_khz':125,'coding_rate':'4/5','mode':mode,'received_at':'2026-01-01T00:00:00+00:00'}

def test_no_valid_sequences():
    s=calculate([pkt(1,False)],PLAN)
    assert s['received']==1 and s['unique_sequences']==0 and s['pdr'] is None and s['missing'] is None
    assert s['rssi']['current']==-85 and s['snr']['current']==8.5
@pytest.mark.parametrize('seqs,expected,unique,missing,pdr',[([0],1,1,0,100),([0,1,2],3,3,0,100),([0,2],3,2,1,200/3),([0,2,1],3,3,0,100),([0,1,1,2],3,3,0,100)])
def test_live_pdr(seqs,expected,unique,missing,pdr):
    s=calculate([pkt(x) for x in seqs],PLAN)
    assert (s['expected'],s['unique_sequences'],s['missing'])==(expected,unique,missing)
    assert s['pdr']==pytest.approx(pdr)
    assert s['duplicates']==(1 if seqs==[0,1,1,2] else 0)
    assert s['out_of_order']==(1 if seqs==[0,2,1] else 0)
def test_final_pdr_and_loss_streak():
    s=calculate([pkt(i) for i in range(30) if i!=17],PLAN,final=True)
    assert s['expected']==30 and s['missing']==1 and s['unique_sequences']==29 and s['consecutive_loss_max']==1
    assert s['pdr']==pytest.approx(96.6666667) and s['loss']==pytest.approx(3.3333333)
def test_initial_and_final_no_data_pending():
    assert calculate([],PLAN,final=True)['pdr'] is None
def test_other_node_and_scan_excluded():
    s=calculate([pkt(0),pkt(1,node=2),pkt(2,mode='SCAN')],PLAN)
    assert s['received']==1 and s['expected']==1 and s['pdr']==100

def start(m):
    return m.start({'name':'test','distance_2d_m':1,'tx_height_m':1,'rx_height_m':1,**PLAN})
def test_receiver_heartbeat_does_not_count_and_rf_is_preserved(tmp_path):
    db=Database(tmp_path/'db.sqlite'); m=TestManager(db); start(m); r=SerialReader(db,m)
    ready={'type':'receiver_ready','receiver_id':'FIELD-RX-01','firmware':'1.0.0','frequency_mhz':917.4,'sf':7,'bw_khz':125,'coding_rate':'4/5','payload_size':8,'oled_ready':True}
    hb={'type':'heartbeat','receiver_id':'FIELD-RX-01','uptime_ms':10,'rx_total':3,'rx_valid':0,'rx_invalid':3,'rx_errors':0,'rx_timeouts':0,'radio_ready':True}
    try:
        r.process(json.dumps(ready));r.process(json.dumps(hb)); assert m.summary()['received']==0
        assert r.state()['rf']['frequency_mhz']==917.4 and r.state()['firmware']=='1.0.0'
        d=pkt(0);d.pop('received_at');d.pop('mode');r.process(json.dumps(d))
        assert m.summary()['received']==1 and m.summary()['rssi']['current']==-85 and m.summary()['snr']['current']==8.5
    finally:r.close()
def test_scan_does_not_modify_test_and_ui_limit_preserves_data(tmp_path):
    db=Database(tmp_path/'db.sqlite');m=TestManager(db);test_id=start(m)
    for i in range(110): m.ingest(pkt(i%30))
    before=m.summary();m.ingest(pkt(0),mode='SCAN')
    assert before==m.summary()
    rows=db.recent_packets(100);assert len(rows)==100 and rows[0]['mode']=='SCAN'
    assert len(db.packets(test_id))==110
    with db.conn() as c: assert c.execute('select count(*) from packets').fetchone()[0]==111
    assert rows[0]['packet_id']>rows[-1]['packet_id']
def test_channel_no_measurements():
    assert len(channel_activity())==8
    assert all(x['scan_status']=='No explorado' and x['packets'] is None for x in channel_activity())
    assert validate_custom(916,918,.2)
    with pytest.raises(ValueError): validate_custom(918,916,.2)
def test_recovery_keeps_active(tmp_path):
    db=Database(tmp_path/'db.sqlite');m=TestManager(db);id=start(m);m.ingest(pkt(0));m2=TestManager(db)
    assert m2.current()['test_id']==id and m2.current()['recovered'] and m2.summary()['pdr'] is None and 'Interrupción' in m2.summary()['pdr_reason']
    assert db.tests()[0]['end_time'] is None

def test_migration_preserves_and_backfills(tmp_path):
    path=tmp_path/'legacy.db'; c=sqlite3.connect(path)
    c.executescript("CREATE TABLE tests(test_id INTEGER PRIMARY KEY,status TEXT); CREATE TABLE packets(packet_id INTEGER PRIMARY KEY,test_id INTEGER,raw_json TEXT); INSERT INTO tests VALUES(1,'finished');")
    c.execute('insert into packets values(?,?,?)',(1,1,json.dumps({'frequency_mhz':917.4,'sf':7,'bw_khz':125,'coding_rate':'4/5'})));c.commit();c.close()
    db=Database(path)
    with db.conn() as c:
        row=c.execute('select * from packets').fetchone(); assert row['mode']=='TEST' and row['frequency_mhz']==917.4 and row['channel']==11
    assert list(tmp_path.glob('field_tests_before_migration_*.db'))


def test_rf_mismatch():
    from channels import rf_mismatches
    assert rf_mismatches({'sf':7,'frequency_mhz':917.4},{'sf':5,'frequency_mhz':917.4}) == ['sf: ensayo 5 / RX 7']
    assert not rf_mismatches({'sf':7},{'sf':7})
