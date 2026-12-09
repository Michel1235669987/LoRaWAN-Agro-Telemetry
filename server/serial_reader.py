import json, threading, time, queue
from collections import deque
import serial
from serial.tools import list_ports
from config import PORT, BAUDRATE, RECEIVER_ID, TIMEOUT
from models import parse_line

def ports():
    return [{'label':f"{p.device} — {p.description} (VID:PID {p.vid:04X}:{p.pid:04X})" if p.vid is not None and p.pid is not None else f'{p.device} — {p.description}', 'value':p.device} for p in list_ports.comports()]

class SerialReader:
    def __init__(self,db,manager):
        self.db=db; self.manager=manager; self.lock=threading.RLock(); self.stop_event=threading.Event(); self.wake=threading.Event(); self.lines=queue.Queue(); self.recent=deque(maxlen=30); self.boundary=threading.Lock(); self.storage_error=None
        self.port=PORT; self.baud=BAUDRATE; self.desired=False; self.generation=0
        self.data={'state':'DESCONECTADO','message':'Conexión manual pendiente','port':PORT,'baud':BAUDRATE,'receiver_id':None,'last_heartbeat':None,'last_signal':None,'rf':{},'rf_source':None,'heartbeat':{},'oled_ready':None,'radio_ready':None,'firmware':None}
        self.last_signal_mono=None; self.thread=threading.Thread(target=self.run,name='SerialReader',daemon=True); self.worker=threading.Thread(target=self.consume,name='SerialPersist',daemon=True); self.worker.start(); self.thread.start()
    def command(self,action,port=None,baud=None):
        with self.lock:
            if action=='disconnect': self.desired=False
            else:
                if not port or not baud or int(baud)<=0: raise ValueError('Puerto o baudrate inválido')
                if action=='connect' and self.desired and self.port==port and self.baud==int(baud): return
                self.port=port; self.baud=int(baud); self.desired=True
            self.generation+=1; self.wake.set()
    def state(self):
        with self.lock:
            d={**self.data,'rf':self.data['rf'].copy(),'heartbeat':self.data['heartbeat'].copy(),'recent':list(self.recent)}
            if d['state']=='CONECTADO' and self.last_signal_mono is not None and time.monotonic()-self.last_signal_mono > TIMEOUT: d['state']='SIN RESPUESTA'; d['message']='Sin heartbeat durante más de 15 s'
            return d
    def set(self,**kw):
        with self.lock: self.data.update(kw)
    def process(self,line):
        try: d=parse_line(line)
        except (ValueError,UnicodeError,json.JSONDecodeError) as e:
            self.db.event('parse_error',str(e)); return
        if d['receiver_id'] != RECEIVER_ID:
            self.db.event('unexpected_receiver',d['receiver_id']); return
        kind=d['type']
        with self.lock:
            self.recent.appendleft({'received_at':d['received_at'],'type':kind,'detail':'Secuencia '+str(d.get('sequence')) if kind=='lora_rx' else ''})
            if kind in ('receiver_ready','heartbeat'):
                self.last_signal_mono=time.monotonic(); self.data.update(state='CONECTADO',message='Identidad confirmada',receiver_id=d['receiver_id'],last_signal=d['received_at'])
                if kind=='heartbeat': self.data.update(last_heartbeat=d['received_at'],heartbeat=d,radio_ready=d['radio_ready'])
                else: self.data.update(firmware=d.get('firmware'),oled_ready=d.get('oled_ready'))
            if kind in ('receiver_ready','lora_rx'):
                rf={k:d[k] for k in ('frequency_mhz','sf','bw_khz','coding_rate') if k in d}
                if rf: self.data['rf'].update(rf); self.data['rf_source']=kind
        if kind=='receiver_ready': self.db.receiver(d); self.db.event(kind,json.dumps(d),d['receiver_id'])
        elif kind=='heartbeat': pass
        elif kind=='lora_rx': self.manager.ingest(d)
        else: self.db.event(kind,json.dumps(d),d['receiver_id'])
    def consume(self):
        while True:
            line=self.lines.get()
            try:
                if line is None: return
                while True:
                    try:
                        self.process(line); self.storage_error=None; break
                    except Exception as e:
                        self.storage_error=str(e); self.set(state='ERROR',message='Error de persistencia; reintentando: '+str(e))
                        if self.stop_event.wait(2):
                            print('AVISO: evento sin guardar al cerrar:',repr(line)); break
            finally: self.lines.task_done()
    def drain(self):
        deadline=time.monotonic()+5
        while self.lines.unfinished_tasks:
            if self.storage_error: raise RuntimeError('Persistencia no disponible: '+self.storage_error)
            if time.monotonic()>deadline: raise RuntimeError('Persistencia ocupada; intente de nuevo.')
            time.sleep(.05)
    def run(self):
        while not self.stop_event.is_set():
            with self.lock: desired,port,baud,generation=self.desired,self.port,self.baud,self.generation
            if not desired:
                with self.lock:
                    if self.data['state'] != 'DESCONECTADO': self.data.update(state='DESCONECTADO',message='Desconectado',receiver_id=None)
                self.wake.wait(0.5); self.wake.clear(); continue
            ser=None
            try:
                self.set(state='CONECTANDO',message='Abriendo puerto',port=port,baud=baud,receiver_id=None,rf={},rf_source=None,heartbeat={},oled_ready=None,radio_ready=None,firmware=None,last_heartbeat=None)
                ser=serial.Serial(port=None,baudrate=baud,timeout=0.5); ser.dtr=False; ser.rts=False; ser.port=port; ser.open()
                self.db.event('serial_connect',port); self.set(state='ESPERANDO',message='Puerto abierto; esperando receiver_ready o heartbeat')
                partial=b''; discard=False
                while not self.stop_event.is_set():
                    with self.lock:
                        if generation!=self.generation or not self.desired: break
                    chunk=ser.read(512)
                    if not chunk: continue
                    for byte in chunk:
                        if byte==10:
                            if partial and not discard:
                                with self.boundary: self.lines.put(partial.rstrip(b'\r'))
                            partial=b''; discard=False
                        elif not discard:
                            partial+=bytes([byte])
                            if len(partial)>16384: self.db.event('parse_error','Línea excede 16384 bytes'); partial=b''; discard=True
            except (serial.SerialException,PermissionError,OSError) as e:
                self.set(state='DESCONECTADO',message=f'{port}: no disponible u ocupado. Cierre otros monitores. {e}',receiver_id=None)
                self.db.event('serial_disconnect',str(e))
            except Exception as e:
                self.set(state='ERROR',message=str(e),receiver_id=None); self.db.event('reader_error',repr(e))
            finally:
                if ser and ser.is_open: ser.close(); self.db.event('serial_disconnect',port)
            self.wake.wait(5); self.wake.clear()
    def close(self):
        self.stop_event.set(); self.wake.set(); self.thread.join(timeout=4)
        if self.worker.is_alive(): self.lines.put(None); self.worker.join(timeout=10)
