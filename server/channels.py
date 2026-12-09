"""Canales preparados, sin retuning ni afirmación de medición."""
PROJECT_CHANNELS=[{'channel':i,'frequency_mhz':round(916.8+(i-8)*.2,1)} for i in range(8,16)]
def channel_for_frequency(freq):
    if freq is None: return None
    return next((x['channel'] for x in PROJECT_CHANNELS if abs(x['frequency_mhz']-freq)<.0001),None)
def channel_activity():
    return [{**x,'scan_status':'No explorado','last_activity':None,'packets':None,'rssi_last':None,'rssi_mean':None,'snr_last':None,'snr_mean':None} for x in PROJECT_CHANNELS]
def validate_custom(low,high,step):
    if any(x is None or isinstance(x,bool) or not isinstance(x,(int,float)) for x in (low,high,step)): raise ValueError('Complete los tres valores numéricos.')
    import math
    if not all(math.isfinite(x) for x in (low,high,step)) or not (150 <= low < high <= 960) or step<=0: raise ValueError('Use 150–960 MHz, mínimo menor que máximo y paso positivo.')
    if (high-low)/step>1000: raise ValueError('El rango supera 1001 puntos.')
    return True


def rf_mismatches(reported, expected):
    return [f'{k}: ensayo {v} / RX {reported[k]}' for k,v in expected.items() if reported.get(k) is not None and v != reported[k]]
