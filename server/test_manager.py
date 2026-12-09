import threading
from metrics import Accumulator, calculate, distance_3d

class TestManager:
    __test__=False
    def __init__(self,db):
        self.db=db; self.lock=threading.RLock(); self.active=None; self.acc=None
        # Recover the active test without fabricating an end time or assuming transmissions during downtime.
        active=[t for t in db.tests() if t['status']=='active']
        if active:
            self.active=active[0]; self.db.mark_gap(self.active['test_id']); self.active['integrity_note']='Interrupción de adquisición: PDR no concluyente'; self.acc=Accumulator(self.active)
            for p in db.packets(self.active['test_id']): self.acc.add(p)
            self.active['recovered']=True
    def start(self,d):
        with self.lock:
            if self.active: raise ValueError('Ya hay una prueba activa.')
            if not str(d.get('name') or '').strip(): raise ValueError('Indique un nombre.')
            d['distance_3d_m']=distance_3d(d['distance_2d_m'],d['tx_height_m'],d['rx_height_m'])
            for k in ('target_node_id','sequence_start','sequence_end'):
                v=d.get(k)
                if v is None or isinstance(v,bool) or int(v)!=v or v<0: raise ValueError('Indique nodo, secuencia inicial y final como enteros no negativos.')
                d[k]=int(v)
            if d['sequence_end']<d['sequence_start']: raise ValueError('La secuencia final debe ser mayor o igual a la inicial.')
            id=self.db.start(d); self.active={**d,'test_id':id,'status':'active','mode':'TEST'}; self.acc=Accumulator(self.active)
            self.db.event('test_start','Prueba iniciada',test_id=id); return id
    def ingest(self,d,mode=None):
        with self.lock:
            if mode not in (None,'MONITOR','TEST','SCAN'): raise ValueError('Modo inválido')
            selected=mode or ('TEST' if self.active else 'MONITOR')
            if selected=='TEST' and not self.active: selected='MONITOR'
            id=self.active['test_id'] if selected=='TEST' and self.active else None
            self.db.packet(d,id,selected)
            if id is not None: self.acc.add({**d,'mode':'TEST'})
    def summary(self,final=False):
        with self.lock: return self.acc.snapshot(final=final) if self.acc else None
    def finish(self):
        with self.lock:
            if not self.active: raise ValueError('No hay una prueba activa.')
            id=self.active['test_id']; summary=self.summary(final=True); self.db.end(id,summary); self.db.event('test_end','Prueba finalizada',test_id=id); self.active=None; self.acc=None; return id
    def current(self):
        with self.lock: return self.active.copy() if self.active else None
