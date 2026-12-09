# LoRaWAN-Agro-Telemetry

Proyectos de tesis para medir humedad relativa y temperatura del suelo, evaluar la entrega de paquetes y comparar mediciones de campo con escenarios simulados.

## Arquitectura

| Carpeta | Función |
|---|---|
| [firmware/lorawan_soil_node](firmware/lorawan_soil_node/) | Un nodo Heltec WiFi LoRa 32 V3 lee ambos sensores, transmite 8 bytes y entra en sueño profundo. |
| [firmware/Lora-GateWay](firmware/Lora-GateWay/) | Una segunda Heltec escucha el canal fijo, comprueba la trama y publica los eventos como JSON delimitado por líneas a través de USB. |
| [server](server/) | Dashboard Dash de adquisición de campo. Lee el receptor por puerto serie, guarda eventos en SQLite y calcula PDR por ensayo. |
| [simulation](simulation/) | Motor Python, escenarios ideal y realista nominal, análisis de sensibilidad e interfaz Dash. Funciona independientemente del hardware. |
| [calibration](calibration/) | Lecturas y resultados originales de la calibración de la sonda, con sumas de verificación. |
| [docs](docs/) | Validación de la integración y listado de archivos del commit inicial. |

El enlace físico utiliza LoRa punto a punto con dos radios SX1262 y frecuencia fija de 917,4 MHz. AU915 es el plan regional de referencia. El simulador también estudia un escenario de canales AU915 y un gateway de referencia. Para interpretar los resultados conviene registrar qué escenario y qué hardware produjeron cada serie.

## Clonar e instalar

Se necesita Git, Python con `venv` y `pip`, y acceso autorizado al repositorio privado una vez publicado. Se ha utilizado Python 3.14 de 64 bits. La interfaz de escritorio y su suite completa requieren Tcl/Tk y una sesión gráfica. Para firmware se necesita PlatformIO Core o la extensión PlatformIO IDE. La primera instalación descarga las dependencias y herramientas de compilación.

Desde PowerShell, una vez que el propietario haya publicado el repositorio en su cuenta de GitHub:

```powershell
git clone https://github.com/Michel1235669987/LoRaWAN-Agro-Telemetry.git
cd LoRaWAN-Agro-Telemetry
python -m venv server/.venv
./server/.venv/Scripts/python.exe -m pip install -r server/requirements.txt
python -m venv simulation/.venv
./simulation/.venv/Scripts/python.exe -m pip install -r simulation/requirements.txt
```

Servidor y simulador usan entornos independientes para mantener sus versiones de Plotly. En Linux o macOS use `python3 -m venv` y el ejecutable `.venv/bin/python` de cada componente. En Windows, `run_server.bat` también usa el entorno local de `server`.

## Servidor de campo y receptor

Desde la raíz del clon, en la primera terminal:

```powershell
cd server
./.venv/Scripts/python.exe app.py
```

Abra **http://127.0.0.1:8051**. Cierre otros monitores que estén usando el puerto del receptor, conecte el receptor por USB y pulse **Actualizar puertos**. Elija su puerto en **Puerto serial**, compruebe **115200** baudios y pulse **Conectar**. La identificación de `FIELD-RX-01` llega mediante `receiver_ready` o `heartbeat`. Use **Desconectar** para liberar el puerto y Ctrl+C para detener el proceso.

El servidor crea `server/data/field_tests.db` en el primer arranque. Para una prueba aislada puede elegir otro archivo antes de arrancar, por ejemplo:

```powershell
$env:LORA_DB_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("agro-" + [guid]::NewGuid() + ".db")
./.venv/Scripts/python.exe app.py
# Después de detener el proceso, restablecer la ruta habitual en esta terminal.
Remove-Item Env:LORA_DB_PATH
```

Una ruta relativa de `LORA_DB_PATH` se resuelve desde `server/`. Las variables opcionales `LORA_PORT` y `LORA_BAUDRATE` permiten preseleccionar parámetros. Las bases, sus copias de migración y las exportaciones de campo se conservan localmente.

## Simulador

En otra terminal, desde la raíz:

```powershell
cd simulation
./.venv/Scripts/python.exe -m webapp.app
```

Abra **http://127.0.0.1:8050** y elija el escenario. La referencia ideal utiliza FSPL. El realista nominal utiliza el perfil en `config/simulation_realistic.yaml`. Un nodo ocupa P1–P6 de forma sucesiva durante 24 h por posición, con 96 transmisiones por posición y **576 en total**. La simulación procesa los intervalos de 15 minutos sin esperas reales.

Para reproducir el nominal en un archivo nuevo, desde `simulation/`:

```powershell
./.venv/Scripts/python.exe -m simulator.realistic_runner --start-time "2026-10-18T00:00:00" --node-id "NODE-REALISTIC-01" --seed 42 --output data/mi_nominal.csv
```

El flujo web funciona sin broker. Consulte la [guía del simulador](simulation/README.md) para MQTT opcional, escenarios, sensibilidad y exportación. La interfaz de escritorio se inicia con `python -m gui.app` dentro de ese entorno.

## Firmware

Abra una terminal con el comando `pio` disponible (por ejemplo, PlatformIO Core CLI dentro de PlatformIO IDE). Desde la raíz, estos dos comandos **solo compilan**:

```powershell
pio run -d firmware/lorawan_soil_node
pio run -d firmware/Lora-GateWay
```

Para una carga manual posterior, conecte la placa correspondiente con antena, cierre el dashboard o monitor si ocupa su puerto e identifique el dispositivo con `pio device list`. Ejecute solo la orden del proyecto que corresponda a esa placa:

```powershell
$puertoTX = Read-Host "Puerto del transmisor"
pio run -d firmware/lorawan_soil_node -t upload --upload-port $puertoTX
```

```powershell
$puertoRX = Read-Host "Puerto del receptor"
pio run -d firmware/Lora-GateWay -t upload --upload-port $puertoRX
```

| Parámetro de campo | Valor |
|---|---|
| Radio | 917,4 MHz · SF7 · BW 125 kHz · CR 4/5 · TX 14 dBm |
| DS18B20 / ADC capacitivo | GPIO4 / GPIO2 |
| Calibración relativa | Seco = 89631/30, húmedo = 39457/30 cuentas ADC |
| Trama de 8 bytes | Nodo (1), secuencia (2), humedad ×10 (2), temperatura con signo ×100 (2), estado (1). Enteros multibyte en big-endian. |
| Cadencia | 900 s entre intentos con sueño profundo habilitado |

## Ensayo experimental

1. Compruebe el cableado, las antenas, la RF de ambos equipos y los mensajes de presencia del receptor. Registre la posición, distancia y alturas efectivamente utilizadas.
2. En el dashboard seleccione el nodo objetivo, la posición P1–P6, las secuencias inicial y final de esa ventana y los parámetros físicos. Inicie el ensayo antes de la primera transmisión que contabilizará.
3. Mantenga el nodo en esa posición para sus 96 intentos en 24 horas. Finalice el ensayo y guarde los resultados. Repita en la siguiente posición con el mismo nodo. Identifique cualquier reinicio o interrupción de adquisición.
4. Para un ensayo completo con un rango continuo, el PDR es `100 × secuencias válidas únicas dentro del rango / intentos esperados`. Un duplicado aporta una sola secuencia. El conteo provisional depende de la secuencia máxima observada. Use el rango declarado para incluir las pérdidas al final de la ventana.
5. Evalúe humedad y temperatura con sus indicadores de validez. Una trama de comunicación válida puede informar un fallo de sensor. El bit de reinicio identifica el primer intento tras el arranque. Conserve las bases de campo y sus exportaciones en almacenamiento privado separado.

## Pruebas

Desde la raíz, ejecute cada suite en el directorio de su proyecto:

```powershell
Push-Location server
./.venv/Scripts/python.exe -m pytest -q
Pop-Location
Push-Location simulation
./.venv/Scripts/python.exe -m pytest -q
Pop-Location
```

Consulte la [validación de esta copia](docs/VALIDACION.md) y el [inventario de archivos versionados](docs/ARCHIVOS_VERSIONADOS.txt). El repositorio que se facilitó originalmente corresponde al servidor. La publicación del conjunto completo está prevista en un repositorio privado independiente.
