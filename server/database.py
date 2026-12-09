import json, sqlite3
from contextlib import contextmanager
from datetime import datetime
from config import DB
from models import now
from channels import channel_for_frequency

class Database:
    def __init__(self,path=DB):
        self.path=path; path.parent.mkdir(parents=True,exist_ok=True)
        existing=path.exists() and path.stat().st_size>0
        if existing:
            with sqlite3.connect(path) as check:
                tables={r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                columns={r[1] for r in check.execute('PRAGMA table_info(packets)')} if 'packets' in tables else set()
                test_columns={r[1] for r in check.execute('PRAGMA table_info(tests)')} if 'tests' in tables else set()
                needs=('packets' in tables and not {'mode','frequency_mhz','channel','sf','bw_khz','coding_rate'} <= columns) or ('tests' in tables and not {'mode','integrity_note'} <= test_columns)
            if needs:
                backup=path.with_name('field_tests_before_migration_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
                with sqlite3.connect(path) as src, sqlite3.connect(backup) as dst: src.backup(dst)
        with self.conn() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS receivers(receiver_id TEXT PRIMARY KEY, last_seen TEXT, info TEXT);
            CREATE TABLE IF NOT EXISTS tests(test_id INTEGER PRIMARY KEY,name TEXT NOT NULL,start_time TEXT,end_time TEXT,position_label TEXT,distance_2d_m REAL,distance_3d_m REAL,tx_height_m REAL,rx_height_m REAL,frequency_mhz REAL,sf INTEGER,bw_khz REAL,coding_rate TEXT,tx_power_dbm REAL,notes TEXT,status TEXT,created_at TEXT,target_node_id INTEGER,sequence_start INTEGER,sequence_end INTEGER,summary TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active ON tests(status) WHERE status='active';
            CREATE TABLE IF NOT EXISTS packets(packet_id INTEGER PRIMARY KEY,test_id INTEGER REFERENCES tests(test_id),received_at TEXT,receiver_id TEXT,node_id INTEGER,sequence INTEGER,rx_millis INTEGER,rssi_dbm REAL,snr_db REAL,soil_moisture_percent REAL,soil_temperature_c REAL,sensor_status INTEGER,payload_hex TEXT,payload_size INTEGER,valid INTEGER,raw_json TEXT);
            CREATE INDEX IF NOT EXISTS packets_test ON packets(test_id,packet_id);
            CREATE TABLE IF NOT EXISTS events(event_id INTEGER PRIMARY KEY,test_id INTEGER,received_at TEXT,type TEXT,receiver_id TEXT,detail TEXT);''')
            for table,cols in {'tests':{'mode':'TEXT','integrity_note':'TEXT'},'packets':{'mode':'TEXT','frequency_mhz':'REAL','channel':'INTEGER','sf':'INTEGER','bw_khz':'REAL','coding_rate':'TEXT'}}.items():
                present={r['name'] for r in c.execute('PRAGMA table_info('+table+')')}
                for name,kind in cols.items():
                    if name not in present: c.execute(f'ALTER TABLE {table} ADD COLUMN {name} {kind}')
            c.execute("UPDATE tests SET mode='TEST' WHERE mode IS NULL")
            if 'summary' in {r['name'] for r in c.execute('PRAGMA table_info(tests)')}:
                for t in c.execute('SELECT test_id,summary FROM tests WHERE integrity_note IS NULL AND summary IS NOT NULL').fetchall():
                    try: interrupted=json.loads(t['summary']).get('interrupted',False)
                    except (ValueError,TypeError,AttributeError): interrupted=False
                    if interrupted: c.execute("UPDATE tests SET integrity_note='Interrupción de adquisición: PDR no concluyente' WHERE test_id=?",(t['test_id'],))
            c.execute("UPDATE packets SET mode=CASE WHEN test_id IS NULL THEN 'MONITOR' ELSE 'TEST' END WHERE mode IS NULL")
            for row in c.execute('SELECT packet_id,raw_json FROM packets WHERE frequency_mhz IS NULL AND raw_json IS NOT NULL').fetchall():
                try: raw=json.loads(row['raw_json']); freq=raw.get('frequency_mhz'); channel=channel_for_frequency(freq)
                except (TypeError,ValueError): continue
                c.execute('UPDATE packets SET frequency_mhz=?,channel=?,sf=?,bw_khz=?,coding_rate=? WHERE packet_id=?',(freq,channel,raw.get('sf'),raw.get('bw_khz'),raw.get('coding_rate'),row['packet_id']))
    @contextmanager
    def conn(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=10000')
        try: yield c; c.commit()
        except: c.rollback(); raise
        finally: c.close()
    def event(self,kind,detail='',receiver=None,test_id=None):
        with self.conn() as c: c.execute('INSERT INTO events(test_id,received_at,type,receiver_id,detail) VALUES (?,?,?,?,?)',(test_id,now(),kind,receiver,str(detail)[:2000]))
    def events(self,limit=30):
        with self.conn() as c: return [dict(r) for r in c.execute('SELECT * FROM events ORDER BY event_id DESC LIMIT ?',(limit,))]
    def receiver(self,d):
        with self.conn() as c: c.execute('INSERT INTO receivers VALUES (?,?,?) ON CONFLICT(receiver_id) DO UPDATE SET last_seen=excluded.last_seen,info=excluded.info',(d['receiver_id'],d['received_at'],json.dumps(d)))
    def packet(self,d,test_id,mode='MONITOR'):
        keys=['received_at','receiver_id','node_id','sequence','rx_millis','rssi_dbm','snr_db','soil_moisture_percent','soil_temperature_c','status','payload_hex','payload_size','valid','frequency_mhz','sf','bw_khz','coding_rate']
        cols=['received_at','receiver_id','node_id','sequence','rx_millis','rssi_dbm','snr_db','soil_moisture_percent','soil_temperature_c','sensor_status','payload_hex','payload_size','valid','frequency_mhz','sf','bw_khz','coding_rate']
        with self.conn() as c: c.execute('INSERT INTO packets(test_id,mode,channel,raw_json,'+','.join(cols)+') VALUES ('+','.join('?' for _ in range(len(keys)+4))+')',[test_id,mode,channel_for_frequency(d.get('frequency_mhz')),json.dumps(d),*(d.get(k) for k in keys)])
    def start(self,d):
        keys=['name','position_label','distance_2d_m','distance_3d_m','tx_height_m','rx_height_m','frequency_mhz','sf','bw_khz','coding_rate','tx_power_dbm','notes','target_node_id','sequence_start','sequence_end']
        with self.conn() as c:
            cur=c.execute('INSERT INTO tests('+','.join(keys)+',start_time,created_at,status,mode) VALUES ('+','.join('?' for _ in keys)+",?,?,'active','TEST')",[*(d.get(k) for k in keys),now(),now()]); return cur.lastrowid
    def mark_gap(self,id):
        with self.conn() as c: c.execute("UPDATE tests SET integrity_note=COALESCE(integrity_note,'Interrupción de adquisición: PDR no concluyente') WHERE test_id=?",(id,))
    def end(self,id,summary):
        with self.conn() as c: c.execute("UPDATE tests SET status='finished',end_time=?,summary=? WHERE test_id=? AND status='active'",(now(),json.dumps(summary),id))
    def tests(self):
        with self.conn() as c: return [dict(r) for r in c.execute('SELECT * FROM tests ORDER BY test_id DESC')]
    def packets(self,id,limit=None):
        with self.conn() as c:
            q='SELECT * FROM packets WHERE test_id IS ? ORDER BY packet_id DESC'+(' LIMIT ?' if limit else '')
            rows=[dict(r) for r in c.execute(q,(id,limit) if limit else (id,))]
        return list(reversed(rows))
    def recent_packets(self,limit=100):
        with self.conn() as c: return [dict(r) for r in c.execute('SELECT * FROM packets ORDER BY packet_id DESC LIMIT ?',(limit,))]
