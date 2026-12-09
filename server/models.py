import json, math
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def parse_line(line):
    if isinstance(line, bytes):
        line = line.decode('utf-8')
    d = json.loads(line, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('número no finito')))
    if not isinstance(d, dict) or not isinstance(d.get('type'), str) or not isinstance(d.get('receiver_id'), str):
        raise ValueError('Faltan type o receiver_id')
    kind = d['type']
    required = {'receiver_ready':['firmware','frequency_mhz','sf','bw_khz','coding_rate','payload_size','oled_ready'], 'heartbeat':['uptime_ms','rx_total','rx_valid','rx_invalid','rx_errors','rx_timeouts','radio_ready'], 'lora_rx':['valid','rx_millis','payload_size','payload_hex']}
    for key in required.get(kind, []):
        if key not in d: raise ValueError('Falta ' + key)
    for key in ('valid','radio_ready','oled_ready'):
        if key in d and not isinstance(d[key], bool): raise ValueError(key + ' debe ser booleano')
    if kind == 'lora_rx':
        if d['valid']:
            for key in ('node_id','sequence','rssi_dbm','snr_db','soil_moisture_percent','soil_temperature_c','status'):
                if key not in d: raise ValueError('Falta ' + key)
        p = d['payload_hex']
        if not isinstance(p,str) or not isinstance(d['payload_size'],int) or (d['valid'] and len(p) != d['payload_size']*2): raise ValueError('payload incompleto')
        if len(bytes.fromhex(p))*2 != len(p): raise ValueError('payload hexadecimal inválido')
    for k in ('rx_millis','uptime_ms','rx_count','rx_total','rx_valid','rx_invalid','rx_errors','rx_timeouts','node_id','sequence','status','payload_size','sf'):
        if k in d and (isinstance(d[k],bool) or not isinstance(d[k],int) or d[k] < 0): raise ValueError(k + ' debe ser entero no negativo')
    for k in ('rssi_dbm','snr_db','soil_moisture_percent','soil_temperature_c','frequency_mhz','bw_khz'):
        if kind == 'lora_rx' and k in ('soil_moisture_percent', 'soil_temperature_c') and d.get(k) is None:
            continue
        if k in d and (isinstance(d[k],bool) or not isinstance(d[k],(int,float)) or not math.isfinite(d[k])): raise ValueError(k+' inválido')
    d['received_at'] = now()
    return d
