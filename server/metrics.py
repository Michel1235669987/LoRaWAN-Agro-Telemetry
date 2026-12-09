"""Métricas por nodo: solo payloads válidos aportan secuencias a PDR."""
import math

def distance_3d(d, tx, rx):
    if any(x is None or isinstance(x,bool) or not math.isfinite(x) or x < 0 for x in (d,tx,rx)): raise ValueError('Distancia y alturas deben ser números no negativos')
    return math.hypot(d,rx-tx)

class Stats:
    def __init__(self): self.n=0; self.mean=0.; self.m2=0.; self.minimum=None; self.maximum=None; self.current=None
    def add(self,v):
        if v is None: return
        self.n+=1; delta=v-self.mean; self.mean+=delta/self.n; self.m2+=delta*(v-self.mean)
        self.minimum=v if self.minimum is None else min(self.minimum,v); self.maximum=v if self.maximum is None else max(self.maximum,v); self.current=v
    def snapshot(self):
        return dict(current=self.current,mean=self.mean if self.n else None,minimum=self.minimum,maximum=self.maximum,stddev=math.sqrt(max(0,self.m2/self.n)) if self.n else None)

class Accumulator:
    def __init__(self,test):
        self.test=dict(test); self.received=0; self.valid=0; self.invalid=0; self.duplicates=0; self.out_of_order=0; self.resets=0; self.seen=set(); self.highest=None; self.rssi=Stats(); self.snr=Stats(); self.outside=False
    def add(self,p):
        if p.get('mode','TEST') != 'TEST' or p.get('node_id') != self.test.get('target_node_id') or self.test.get('target_node_id') is None: return
        self.received+=1
        self.rssi.add(p.get('rssi_dbm')); self.snr.add(p.get('snr_db'))
        if not p.get('valid') or p.get('sequence') is None:
            self.invalid+=1; return
        self.valid+=1; s=p['sequence']; start=self.test.get('sequence_start'); end=self.test.get('sequence_end')
        if start is not None and end is not None and not start <= s <= end: self.outside=True
        if s in self.seen: self.duplicates+=1; return
        if self.highest is not None and s<self.highest:
            self.out_of_order+=1
            if s<=1 and self.highest>16: self.resets+=1
        self.seen.add(s); self.highest=s if self.highest is None else max(self.highest,s)
    def snapshot(self,final=False):
        values=sorted(self.seen); gaps=[b-a-1 for a,b in zip(values,values[1:])]
        d={'received':self.received,'valid':self.valid,'invalid':self.invalid,'unique_sequences':len(values),'duplicates':self.duplicates,'out_of_order':self.out_of_order,'apparent_resets':self.resets,'observed_gaps':sum(gaps),'consecutive_loss_max':max(gaps,default=0),'rssi':self.rssi.snapshot(),'snr':self.snr.snapshot(),'pdr':None,'loss':None,'missing':None,'expected':None,'pdr_reason':'Pendiente: se necesita nodo, rango y al menos una secuencia válida.'}
        if self.test.get('integrity_note'):
            d['pdr_reason']=self.test['integrity_note']; return d
        start,end=self.test.get('sequence_start'),self.test.get('sequence_end')
        if start is None or end is None or self.test.get('target_node_id') is None or end<start or not values: return d
        if self.resets or self.outside:
            d['pdr_reason']='No válido: posible reinicio o secuencias fuera del rango declarado.'; return d
        upper=end if final else self.highest
        in_range=[s for s in values if start <= s <= upper]; expected=upper-start+1; missing=expected-len(in_range)
        points=[start-1,*in_range,upper+1]
        d.update(expected=expected,missing=missing,pdr=100*len(in_range)/expected,loss=100*missing/expected,consecutive_loss_max=max(b-a-1 for a,b in zip(points,points[1:])),pdr_reason='Final según rango declarado.' if final else 'Provisional hasta la mayor secuencia observada; las ausencias pueden llegar fuera de orden.')
        return d

def calculate(packets,test,final=None):
    a=Accumulator(test)
    for p in packets: a.add(p)
    return a.snapshot(final=(test.get('status')=='finished') if final is None else final)
