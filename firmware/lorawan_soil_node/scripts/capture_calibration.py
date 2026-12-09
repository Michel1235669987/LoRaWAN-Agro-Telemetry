"""Monitor de calibracion del TX. Un directorio nuevo por sesion conserva los originales."""
import csv
import json
import argparse
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median, stdev
import serial

def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def capture(folder, port_name):
    folder.mkdir(exist_ok=False, parents=True)
    port = serial.Serial(port=None, baudrate=115200, timeout=0.25)
    port.dtr = port.rts = False
    port.port = port_name
    port.open()
    phase = None
    out = None
    done = []
    last_ping = 0.0
    last_sample = 0.0
    count = 0
    values = []
    def state(**fields):
        path = folder / "state.tmp"
        path.write_text(json.dumps(dict(utc=utc(), **fields)), encoding="utf-8")
        path.replace(folder / "state.json")
    try:
        state(phase="waiting_for_samples", port=port.port)
        with (folder / "serial.jsonl").open("x", encoding="utf-8", buffering=1) as log:
            while not (folder / "stop").exists():
                if time.monotonic() - last_ping >= 1.0:
                    port.write(b"K")
                    last_ping = time.monotonic()
                next_phase = "dry" if not done else "wet" if done == ["dry"] else None
                if phase is None and next_phase and (folder / (next_phase + ".start")).exists():
                    port.reset_input_buffer()
                    phase, count, values = next_phase, 0, []
                    out = (folder / (phase + ".csv")).open("x", encoding="utf-8", newline="")
                    writer = csv.writer(out)
                    writer.writerow(["utc", "uptime_ms", "reading", "classification",
                                     "moisture_adc_raw", "adc_valid", "soil_temperature_c"])
                    state(phase=phase, accepted=0)
                raw = port.readline().decode("utf-8", errors="replace").strip()
                if not raw:
                    if phase and last_sample and time.monotonic()-last_sample > 90:
                        raise RuntimeError("Sin muestras durante 90 s; captura incompleta.")
                    continue
                stamp = utc()
                log.write(json.dumps({"utc":stamp,"serial":raw}, ensure_ascii=False)+"\n")
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("type") != "calibration_sample":
                    continue
                adc = event.get("moisture_adc_raw")
                if type(adc) is not int or type(event.get("adc_valid")) is not bool or not 0 <= adc <= 4095:
                    continue
                last_sample = time.monotonic()
                if not phase:
                    state(phase="ready", completed=done, sample=event)
                    continue
                count += 1
                valid = event["adc_valid"] and 0 < adc < 4095
                label = "stabilization" if count <= 5 else "accepted" if valid else "invalid"
                writer.writerow([stamp,event["uptime_ms"],count,label,adc,event["adc_valid"],event["soil_temperature_c"]])
                out.flush()
                if label == "accepted":
                    values.append(adc)
                state(phase=phase, readings=count, accepted=len(values), last=event)
                if len(values) == 30:
                    stats = dict(phase=phase, n=30, discarded_initial=5,
                                 invalid_after_initial=count-35, values=values,
                                 mean=mean(values), median=median(values), minimum=min(values),
                                 maximum=max(values), sample_sd=stdev(values))
                    (folder / (phase+".json")).write_text(json.dumps(stats,indent=2),encoding="utf-8")
                    out.close()
                    out = None
                    done.append(phase)
                    phase = None
                elif count >= 125:
                    raise RuntimeError("Muestras validas insuficientes; revisar sensor antes de continuar.")
    except Exception as error:
        state(phase="error", message=str(error))
        raise
    finally:
        if out: out.close()
        try: port.write(b"Q")
        finally: port.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Carpeta nueva de la sesión")
    parser.add_argument("--port", required=True, help="Puerto serie del transmisor")
    args = parser.parse_args()
    capture(args.folder, args.port)
