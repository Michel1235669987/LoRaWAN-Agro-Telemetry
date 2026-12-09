# Receptor LoRa de campo — FIELD-RX-01

Firmware 1.0.0 para Heltec WiFi LoRa 32 V3 (ESP32-S3, SX1262 y OLED
SSD1306 128×64). Recibe telemetría binaria de suelo y entrega eventos NDJSON
por el puente USB–UART de la placa a 115200 baud.

Es un receptor LoRa punto a punto de una frecuencia. El nombre de carpeta
`Lora-GateWay` no lo convierte en un gateway LoRaWAN multicanal SX1302.
No implementa un concentrador, packet forwarder ni servidor de red LoRaWAN.

## Arquitectura y alcance

```text
Heltec TX futura -- LoRa binario --> Heltec RX -- USB Serial/NDJSON --> Python futuro
                                                                        |
                                                               SQLite, Dash, Plotly
```

Este proyecto implementa solamente RX. No calcula PDR, pérdidas, distancia,
promedios, estadísticas ni comparación simulación/campo. No usa Wi-Fi,
MQTT, Grafana ni hopping. No envía ACK ni otros paquetes por radio. `sequence`
permite que el servidor futuro analice la recepción; no cuenta transmisiones
que RX no haya observado.

## Entorno realmente inspeccionado

| Componente | Versión/configuración local |
|---|---|
| PlatformIO Core | 6.2.0 |
| Plataforma | espressif32 8.0.0, fijada en `platformio.ini` |
| Board | heltec_wifi_lora_32_V3 |
| Framework | Arduino ESP32 3.3.12; paquete 4.30312.261024 |
| Toolchain | Xtensa GCC 14.2.0+20260121 |
| Dependencia explícita | heltecautomation/Heltec ESP32 Dev-Boards 2.1.7 |
| Dependencias declaradas por Heltec | Adafruit GFX Library 1.13.0, Adafruit BusIO 1.17.4, heltec-eink-modules 4.5.0 |

No se agregó ArduinoJson, RadioLib ni otra biblioteca de radio/pantalla. Las
dependencias transitivas de Heltec las gestiona PlatformIO. La librería contiene
código para otros sensores y pantallas que puede compilar aunque no se use.
La aplicación no inicializa esos dispositivos.

Inspección previa: inventario de `src`, `include`, `lib`, `test`, `.vscode`,
`platformio.ini`, sus README de plantilla, configuración del editor, metadatos
de `.pio/libdeps`, plataforma, framework, board JSON y `pins_arduino.h`.
Solo existía `src/main.cpp` como código de aplicación; no había README principal.

En la dependencia instalada se revisaron:

- `library.properties` y `.piopm` (versión, autor y dependencias).
- `examples/LoRaBasic/README.md`, `LoRaReceiver/LoRaReceiver.ino`,
  `LoRaSender/LoRaSender.ino` y `LoRaReceiverShow/LoRaReceiverShow.ino`.
- `examples/OLED/SimpleDemo/SimpleDemo.ino`.
- `src/ESP32_Mcu.h`, `LoRaWan_APP.h/.cpp`, `radio/radio.h/.c`.
- `src/driver/board-config.h`, `board.c`, `gpio-board.c`, `debug.h`,
  `sx1262-board.c`, `sx126x.h/.c`, `clk.c`.
- `src/HT_SSD1306Wire.h`, `HT_Display.h/.cpp` y `HT_DisplayFonts.h`.
- Símbolos y rutina `McuClass::begin` del archivo precompilado
  `src/esp32s3/liblorawan.a`.

No existe un ejemplo instalado llamado literalmente `SX1262`; `LoRaBasic`
utiliza esa capa, como indica su README. Se inspeccionó el controlador real.
No se utilizó Git ni se leyó/modificó el proyecto transmisor.

## API y opciones verificadas

Se usan `LoRaWan_APP.h`, `Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE)`,
`RadioEvents_t`, `Radio.Init`, `Radio.SetChannel`, `Radio.SetRxConfig`,
`Radio.SetMaxPayloadLength`, `Radio.SetPublicNetwork`, `Radio.Read`,
`Radio.Rx(0)` y `Radio.IrqProcess()`.

`HELTEC_BOARD=30` está documentado en `ESP32_Mcu.h`. `WIFI_LORA_32_V3`
selecciona los pines reales en `board-config.h`; `RADIO_CHIP_SX1262`
habilita su controlador. `MCU_ESP32_S3`, `SLOW_CLK_TPYE=0` (la grafía
`TPYE` es la real) y `LoRaWAN_DEBUG_LEVEL=0` corresponden a la biblioteca.
Se retiró `HELTEC_WIFI_LORA_32_V3`, que no se utiliza en sus fuentes.
`CORE_DEBUG_LEVEL=0` es una macro real de Arduino (`esp32-hal-log.h`).

OLED: `SSD1306Wire(0x3c, 500000, SDA_OLED, SCL_OLED, GEOMETRY_128_64,
RST_OLED)`, Vext en LOW, espera de 100 ms, `display.init()`, fuente
`ArialMT_Plain_10`. Pines de la variante: SDA=17, SCL=18, RST=21, Vext=36.
Se verifica además ACK I2C porque `connect()` de esta librería retorna true
sin comprobarlo. Si falla OLED, radio/Serial continúan y `oled_ready=false`.

## Parámetros de radio

| Parámetro | Valor |
|---|---|
| Referencia de frecuencias | AU915; no se ejecuta la pila regional LoRaWAN |
| Frecuencia fija de prueba | 917400000 Hz = 917.4 MHz |
| SF | 7 |
| BW | 125 kHz; valor Heltec 0 |
| Coding rate | 4/5; valor Heltec 1 |
| Preámbulo | 8 símbolos |
| CRC | Activado |
| Cabecera | Explícita (`fixLen=false`) |
| Inversión IQ | Desactivada |
| Sync word | Privado SX1262 0x1424 (`SetPublicNetwork(false)`) |
| Recepción | Continua, sin timeout software programado |
| Payload esperado | 8 bytes; se admiten hasta 255 para diagnosticar tamaños incorrectos |

917.4 MHz es la frecuencia acordada para la primera prueba de campo. No se
exploran otros canales. La futura TX debe coincidir en todos los parámetros,
incluidos sync word, CRC, cabecera e IQ. La etiqueta AU915 aquí es referencia
del experimento, no una implementación LoRaWAN ni una certificación normativa.

## Payload binario de 8 bytes

| Byte(s) | Campo | Codificación |
|---|---|---|
| 0 | Node ID | uint8 |
| 1–2 | Sequence | uint16 big endian |
| 3–4 | Humedad ×10 | uint16 big endian; 325 → 32.5 % |
| 5–6 | Temperatura ×100 | int16 big endian, complemento a dos; 1427 → 14.27 °C |
| 7 | Status | 0x01 temperatura inválida, 0x02 humedad inválida o sin calibrar, 0x04 reinicio de secuencia |

Ejemplo: `01 00 7D 01 45 05 93 00` → nodo 1, secuencia 125, humedad
32.5 %, temperatura 14.27 °C, status 0. `EA 84` representa −55.00 °C;
`FF FF` representa −0.01 °C en el campo temperatura.

Cada RxDone con ocho bytes íntegros produce `decoded=true` y `valid=true`.
`moisture_valid` exige un valor de 0 a 1000 y el bit 0x02 apagado.
`temperature_valid` exige un valor de −5500 a 12500 y el bit 0x01 apagado.
El valor del sensor afectado se publica como `null` si falla su validación,
incluidos los sentinelas 0xFFFF para humedad y 0x8000 para temperatura.
El bit 0x04 se publica como `sequence_restart`. La secuencia cuenta para PDR
aunque ambos sensores estén indisponibles.

Un paquete de tamaño incorrecto conserva bytes, tamaño y métricas. Se marca
con `decoded=false` y `valid=false`. `payload_truncated` será
false para cualquier paquete posible del controlador (0–255 bytes); la
defensa ante tamaños imposibles conserva el tamaño original y evita desbordes.

## Estado, callbacks y recepción

El ISR DIO1 del controlador solo marca `IrqFired`. Los callbacks RX se ejecutan
desde `Radio.IrqProcess()` en el propio `loop`. No se inicia el timer software
porque se llama `Radio.Rx(0)`. Por eso el buffer/flags RX pertenecen a la misma
tarea; no necesitan una cola ni mutex en esta configuración verificada.
Cambiar la biblioteca o añadir tareas/timers requiere revisar esta premisa.

RxDone solo copia bytes, tamaño, RSSI, SNR, `millis()` y un flag. RxError y
RxTimeout solo marcan flags. Validación, contadores, NDJSON y OLED se realizan
en el bucle. Se llama `Radio.Rx(0)` tras cada paquete/error/timeout antes de
Serial/OLED. `SetRxConfig(..., true)` hace que el driver use
`SX126xSetRx(0xFFFFFF)`: no basta interpretar el argumento cero aisladamente.

Contadores desde el último arranque:

- `rx_total`: callbacks RxDone recibidos; `rx_valid + rx_invalid`.
- `rx_valid` y `rx_invalid` cuentan tramas completas e inválidas, respectivamente.
- `rx_errors`: callbacks RxError, por ejemplo fallo de CRC.
- `rx_timeouts`: callbacks RxTimeout reales, sin fabricar eventos por silencio.

Los errores CRC no ofrecen payload ni métricas en RxError, por lo que no se
inventan esos datos ni se suman a `rx_total`. El driver también traduce un
IRQ de error de cabecera, si lo procesa, a RxTimeout; este contador describe
la API, no necesariamente ausencia de TX. RX continuo no agenda timeouts.

`Radio.Init()` devuelve siempre cero en esta versión. Para no anunciar éxito
basándose solo en ese retorno, se comprueba por SPI el sync word escrito.
Un fallo de configuración no emite `receiver_ready`; el heartbeat muestra
`radio_ready=false`. Un timeout de BUSY/SPI se considera fallo de hardware:
se emite `radio_error` y se detiene el acceso repetitivo a radio hasta reiniciar.
Los errores normales RxError/RxTimeout sí vuelven automáticamente a RX.

## RSSI, SNR y tiempo

RSSI (`int16_t`) es potencia de paquete reportada por el controlador, en dBm.
SNR (`int8_t`) es su relación señal/ruido, en dB. No se estiman desde distancia.
En Heltec 2.1.7, `SX126xGetPacketStatus()` desplaza dos bits el SNR del chip
antes de llamar RxDone: el callback ya perdió la resolución fraccional.
Se conserva exactamente el entero recibido; no se inventan decimales ni se
vuelve a leer una métrica que pudiera corresponder al siguiente paquete.

`rx_millis` se captura al entrar en RxDone, antes de JSON/OLED. Es tiempo local
de procesamiento, no timestamp RF de precisión ni fecha UTC. `uptime_ms` y
`rx_millis` usan millis de 32 bits y desbordan aproximadamente a los 49.7 días.
La resta unsigned mantiene periódico el heartbeat a través del desbordamiento.
Los contadores de 32 bits también desbordan al alcanzar su límite.

## Serial: una línea, un JSON

115200 baud; JSON Lines/NDJSON terminado en LF. Solo el enlace RX–PC usa JSON.
El buffer de salida es fijo, de 1400 bytes; el hex tiene 511 bytes. Se verifica
el resultado de `vsnprintf`: un desbordamiento genera un diagnóstico completo,
nunca un fragmento JSON. No hay concatenación dinámica de String para Serial.

`-Wl,--wrap=lora_printf` intercepta el diagnóstico de Heltec, incluido su texto
`spi timeout`, sin editar la dependencia. El wrapper únicamente registra flags
y contadores bajo sección crítica; el bucle los convierte en JSON. Se desactiva
la depuración Serial de Arduino y el log ordinario de ESP-IDF. Los mensajes
de ROM/bootloader o un panic anterior/ajeno a la aplicación no los puede convertir
el firmware: el futuro lector debe resincronizar líneas durante el arranque.

Eventos: `receiver_ready`, `heartbeat` cada 5000 ms aproximadamente,
`lora_rx` por RxDone, `rx_error`, `rx_timeout`, `radio_error` y `diagnostic`.
`count` en rx_error/rx_timeout/radio_error es acumulado para ese tipo;
en `heltec_driver_messages` cuenta avisos agrupados desde el último vaciado.

Ejemplos de los formatos implementados, con entradas de prueba. Se validaron
con snprintf en el host y `json.loads`; **no son capturas de hardware**:

```jsonl
{"type":"receiver_ready","receiver_id":"FIELD-RX-01","firmware":"1.0.0","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","payload_size":8,"oled_ready":true}
{"type":"heartbeat","receiver_id":"FIELD-RX-01","uptime_ms":35000,"rx_total":12,"rx_valid":12,"rx_invalid":0,"rx_errors":0,"rx_timeouts":0,"radio_ready":true}
{"type":"lora_rx","receiver_id":"FIELD-RX-01","valid":true,"decoded":true,"rx_millis":45120,"rx_count":13,"payload_size":8,"payload_hex":"01007D0145059300","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","rssi_dbm":-92,"snr_db":8,"payload_truncated":false,"node_id":1,"sequence":125,"soil_moisture_percent":32.5,"soil_temperature_c":14.27,"status":0,"moisture_valid":true,"temperature_valid":true,"sequence_restart":false}
{"type":"lora_rx","receiver_id":"FIELD-RX-01","valid":false,"decoded":false,"rx_millis":46000,"rx_count":14,"payload_size":2,"payload_hex":"0102","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","rssi_dbm":-101,"snr_db":-3,"payload_truncated":false}
{"type":"lora_rx","receiver_id":"FIELD-RX-01","valid":true,"decoded":true,"rx_millis":48000,"rx_count":16,"payload_size":8,"payload_hex":"010000FFFF081B06","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","rssi_dbm":-99,"snr_db":1,"payload_truncated":false,"node_id":1,"sequence":0,"soil_moisture_percent":null,"soil_temperature_c":20.75,"status":6,"moisture_valid":false,"temperature_valid":true,"sequence_restart":true}
{"type":"rx_error","receiver_id":"FIELD-RX-01","count":3}
{"type":"rx_timeout","receiver_id":"FIELD-RX-01","count":1}
{"type":"radio_error","receiver_id":"FIELD-RX-01","count":1,"reason":"spi_busy_timeout"}
{"type":"diagnostic","receiver_id":"FIELD-RX-01","reason":"oled_init_failed"}
{"type":"diagnostic","receiver_id":"FIELD-RX-01","reason":"heltec_driver_messages","count":2}
{"type":"diagnostic","receiver_id":"FIELD-RX-01","reason":"json_buffer_overflow"}
```

Otros motivos de `radio_error`: `radio_init_failed` y `radio_config_check_failed`.
El futuro Python podrá leer una línea, parsearla, validar el tipo, guardar en
SQLite y actualizar Dash/Plotly. Ese servidor no forma parte de esta entrega.

## OLED y memoria

Cinco filas en y=0,12,24,36,48. Se agrupan RSSI y SNR en `R:... dBm S:... dB`
para que quepan título, nodo/secuencia, sensores y contador. Se comprobó la
tabla de glifos real de ArialMT_Plain_10: los casos extremos revisados ocupan
hasta 117/128 píxeles horizontales y no recortan ni solapan píxeles entre filas.
La última caja de fuente termina antes de y=61 en una pantalla de 64 píxeles.

Solo la API OLED usa String temporales cortos; su implementación también
asigna temporalmente texto y reserva sus framebuffers. Radio, payload y JSON
usan buffers fijos. Debe verificarse estabilidad de heap con hardware en una
prueba prolongada; la compilación no demuestra ausencia de fragmentación.

## Estructura final

```text
Lora-GateWay/
  platformio.ini                  configuración de placa, librería y build
  README.md                       contrato de radio/Serial y validación
  include/config.h                parámetros centralizados
  include/protocol.h              estructura decodificada
  src/main.cpp                    estado, radio, callbacks, NDJSON y OLED
  src/protocol.cpp                decodificación y límites de sensores
  scripts/windows_toolchain.py    ajuste local del compilador Windows
  include/README, lib/README,
  test/README, .vscode/            archivos previos conservados
  .pio/                           dependencias y artefactos de compilación
```

Modificados: `platformio.ini`, `src/main.cpp`.
Creados: `README.md`, `include/config.h`, `include/protocol.h`,
`src/protocol.cpp`, `scripts/windows_toolchain.py`.

## Compilación y compatibilidad Windows

Desde `firmware/Lora-GateWay`:

```powershell
pio run
```

El wrapper `xtensa-esp32s3-elf-*` instalado falló antes de compilar con
`Failed to get path name. Error code: 5`. El script local usa los ejecutables
reales `xtensa-esp-elf-*` del mismo paquete. Selecciona explícitamente
`-mdynconfig=xtensa_esp32s3.so` (ISA y multilib ESP32-S3) y `XTENSA_GNU_CONFIG`
para binutils. Se comprobó que GCC selecciona el multilib `esp32s3`.
No se parchearon herramientas ni bibliotecas globales. El script solo ajusta
la compilación en Windows; no es un servidor Python ni interactúa con hardware.

Referencia del mecanismo de configuración dinámica:
[documentación oficial de Espressif](https://github.com/espressif/xtensa-dynconfig).
Hardware de referencia:
[Heltec WiFi LoRa 32 V3](https://heltec.org/project/wifi-lora-32-v3/).
Las APIs implementadas se comprobaron en las fuentes locales 2.1.7, no en una
versión distinta descargada de un ejemplo web.

## Verificación y límites de la entrega

Compilación completa del 7 de noviembre de 2026: **SUCCESS**, salida 0.

| Recurso | Uso informado por PlatformIO |
|---|---|
| RAM estática | 26488 / 327680 bytes (8.1 %) |
| Flash de aplicación | 393237 / 3342336 bytes (11.8 %) |
| Flash física de la placa | 8 MB; la cifra anterior corresponde a la partición de aplicación |
| Duración de la recompilación completa final | 54.96 s |

Artefactos: `.pio/build/heltec_wifi_lora_32_V3/firmware.elf` y `firmware.bin`.
Registro de la compilación completa: `.pio/build/field_rx_build.log`.
El uso de RAM mostrado por PlatformIO no incluye el pico de heap/pilas en ejecución.

No hubo errores ni warnings del código propio en la recompilación final.
La biblioteca Heltec produjo 36 warnings: 8 por variables no usadas, 5 por
funciones no usadas, 16 por expresiones sin efecto, 2 por comentarios anidados,
1 por fallthrough, 2 por formatos printf y 2 por conversiones en su sensor DA217.
Los avisos corresponden a `GXHTC.cpp`, `HT_TinyGPS++.cpp`, `HT_st7789spi.cpp`,
`chsc6x.cpp`, `da217.cpp`, `LoRaWan_APP.cpp`, `driver/board.c`,
`driver/gpio-board.c` y `loramac/LoRaMac.c`. No se ocultaron esos warnings ni
se modificaron las fuentes del proveedor para eliminarlos.

Se compilaron comprobaciones `static_assert` de endian, complemento a dos,
temperaturas negativas y límites inclusivos/exclusivos. Se verificaron los
formatos C reales de JSON mediante snprintf en el host y `json.loads`, incluyendo
payload vacío, incorrecto, fuera de rango y máximo de 255 bytes. El evento máximo
de longitud revisado ocupó 771 bytes frente a un buffer de 1400. Se verificaron
las tres pantallas usando la tabla de píxeles de la fuente instalada.

El archivo precompilado de Heltec incluye validación de licencia en `Mcu.begin`.
Una placa sin licencia válida puede quedar esperando allí, antes de ready o
heartbeat. No se alteró ese mecanismo; se debe confirmar el arranque en la
Heltec real. La compilación no verifica licencia, alimentación, antena ni RF.

El SX1262 y este procesamiento secuencial no garantizan capturar tráfico
arbitrariamente denso: Serial y OLED consumen tiempo y no hay una cola hardware
de paquetes ilimitada. El ensayo debe verificar su intervalo de transmisión
real. No se afirma que se hayan medido PDR ni pérdidas.

Pendiente con hardware, fuera de esta tarea: arranque y licencia, OLED real,
recepción del vector conocido, coincidencia completa TX/RX, CRC/errores y retorno
a RX, estabilidad de varias horas, integridad Serial y comportamiento ante
desconexión/reconexión. No se abrió COM, monitor, ni se ejecutó carga o borrado.
