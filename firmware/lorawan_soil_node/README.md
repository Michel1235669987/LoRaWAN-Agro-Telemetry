# Nodo transmisor de suelo — Heltec WiFi LoRa 32 V3

Firmware de la prueba física de tesis: **DS18B20 + humedad capacitiva → Heltec TX → LoRa directo → Heltec RX → USB Serial → servidor Python**. Esta comunicación punto a punto no constituye por sí sola una red LoRaWAN completa. El gateway de referencia del simulador pertenece a otra fase metodológica.

Solo se interviene `lorawan_soil_node`. No se requiere modificar receptor, servidor ni simulador. No se implementan OTAA, ACK, retransmisiones, ADR, hopping, Wi-Fi, Bluetooth, MQTT ni GPS.

## Inspección del estado previo

- `src/main.cpp`: prueba DS18B20 con OneWire en GPIO4, lectura bloqueante DallasTemperature y detección de DEVICE_DISCONNECTED_C; repetía cada 2 s. Se conserva ese bus, las mismas librerías y la detección de desconexión, ampliadas para el ciclo TX/sleep.
- `platformio.ini`: Heltec V3/Arduino, Serial 115200, macros Heltec/SX1262 y tres dependencias sin versiones fijadas. Ahora se fijan las versiones ya instaladas; no se añaden dependencias directas.
- `include/README`, `lib/README`, `test/README`: plantillas de PlatformIO, sin implementación propia adicional. Se revisaron también los archivos de configuración de `.vscode`.
- No se encontró código propio previo de humedad, calibración seca/húmeda, ni prueba OLED guardada. Los ejemplos OLED instalados con Heltec no constituyen una prueba física ni una calibración de este proyecto.
- Entorno inspeccionado: PlatformIO Core **6.2.0**, plataforma **espressif32 8.0.0**, Arduino ESP32 **3.3.12** (paquete `4.30312.261024`), Heltec ESP32 Dev-Boards **2.1.7**, OneWire **2.3.8**, DallasTemperature **4.0.6 según library.json/PlatformIO** (su `library.properties` conserva **4.0.5**, discrepancia de metadatos del mismo paquete). Se conserva el framework ya instalado.
- Dependencias transitivas instaladas de Heltec: Adafruit GFX Library 1.13.0, Adafruit BusIO 1.17.4, heltec-eink-modules 4.5.0. No se utilizan pantallas e-paper en este firmware.

### Fuentes locales revisadas

En `.pio/libdeps/heltec_wifi_lora_32_V3/Heltec ESP32 Dev-Boards/`:

- `library.properties`, `.piopm` y `examples/LoRaBasic/LoRaSender/LoRaSender.ino`.
- `src/LoRaWan_APP.h`, `src/ESP32_Mcu.h`, `src/radio/radio.h`, `src/radio/radio.c`.
- `src/driver/board-config.h`, `board.c`, `sx126x.h`, `sx126x.c`, `sx1262-board.c`.
- `src/heltec.cpp`, `src/HT_SSD1306Wire.h` y sus definiciones de pantalla.

También: `DallasTemperature.cpp`, los metadatos de dependencias, `platform.json`, la definición `heltec_wifi_lora_32_V3.json`, la variante `pins_arduino.h`, `esp_arduino_version.h`, `esp32-hal-adc.h/.c` y `driver/rtc_io.h` instalados en PlatformIO. La implementación de `Mcu.begin` se distribuye precompilada en `src/esp32s3/liblorawan.a`; se comprueba su declaración y uso en el ejemplo oficial, sin atribuirle código fuente no disponible.

## Archivos del firmware

- `include/config.h`: nodo, modos, sensores, calibración y radio.
- `include/protocol.h`: codificación de 8 bytes, redondeo, sentinelas, HEX y secuencia.
- `src/main.cpp`: sensores, radio, diagnóstico y ciclo de bajo consumo.
- `src/protocol_checks.cpp`: pruebas `static_assert` evaluadas en cada compilación, sin ejecutar firmware.
- `scripts/windows_toolchain.py`: ajuste local de compilación para el lanzador GCC de Windows (explicado abajo).

## Hardware y conexiones

| Componente | Conexión |
|---|---|
| DS18B20 DATA | GPIO4, conservado de la prueba original |
| DS18B20 VDD / GND | 3.3 V / GND; alimentación de tres hilos, no parásita |
| Pull-up DS18B20 | Resistor externo **4.7 kΩ entre DATA y 3.3 V** |
| Capacitivo V2.0 AO | GPIO2 = ADC1_CH1 |
| Capacitivo VCC / GND | 3.3 V / GND; comprobar especificaciones y salida del módulo real |
| OLED reset / SDA / SCL | GPIO21 / GPIO17 / GPIO18, según variante instalada |
| Vext control | GPIO36; este firmware no modifica su nivel |
| SX1262 NSS / SCK / MOSI / MISO | GPIO8 / GPIO9 / GPIO10 / GPIO11 |
| SX1262 RESET / BUSY / DIO1 | GPIO12 / GPIO13 / GPIO14 |

Unir las masas. No aplicar 5 V a GPIO2 ni a GPIO4. No alimentar sensores desde una salida GPIO. Los colores de cables de sondas DS18B20 no están estandarizados: verificar el cableado de la sonda real. Se documenta alimentación desde 3.3 V; revisar físicamente si el montaje existente usa Vext antes de cambiarlo.

**No realizar transmisiones LoRa sin una antena adecuada para la banda conectada.**

## Radio

| Parámetro | Valor |
|---|---|
| Frecuencia fija | 917400000 Hz = 917.4 MHz |
| SF / BW / CR | 7 / 125 kHz / 4/5 |
| Argumentos Heltec BW / CR | 0 / 1 |
| Potencia | 14 dBm |
| Preámbulo | 8 símbolos |
| CRC / IQ invertido | ON / OFF |
| Cabecera | Explícita (`fixLen=false`), datos de aplicación siempre 8 bytes |
| Sync word | Privado `0x1424`, `SetPublicNetwork(false)` |
| Timeout controlador / guardia software | 3000 / 5000 ms |

Los parámetros enumerados por el usuario coinciden con el RX descrito. Cabecera explícita y sync word privado siguen el ejemplo Heltec LoRa directo instalado; el pedido no especificaba esos dos ajustes del RX. Confirmarlos en la prueba física si no hay recepción. No se inspeccionó ni modificó el proyecto RX.

API verificada y usada: `Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE)`, `RadioEvents_t`, `Radio.Init`, `SetChannel`, `SetTxConfig`, `SetPublicNetwork`, `Send`, `IrqProcess`, `Standby`, `Sleep`; callbacks `TxDone` y `TxTimeout`. Incluir `LoRaWan_APP.h` sirve aquí para acceder a esa API, no para iniciar LoRaWAN.

Se usa además `SX126xCalibrateImage(RF_FREQUENCY)` tras `Radio.Init`: Heltec 2.1.7 resetea físicamente el SX1262, pero conserva `ImageCalibrated` en RTC. La llamada explícita asegura repetir esa calibración de radio después de despertar. No confundirla con calibración de humedad.

## Sensores y calibración

DS18B20: detectar familia 0x28, configurar 12 bits, solicitar conversión por dirección y esperar 750 ms; durante ese tiempo se toman las muestras ADC. Verificar fin de conversión y lectura con CRC mediante DallasTemperature. Rechazar desconexión, no fin de conversión, valores no finitos o fuera de −55 a +125 °C. El valor de arranque no se lee antes de completar la conversión. La alimentación parásita se marca como error porque este montaje exige tres hilos. No se inventa temperatura de reemplazo. `setAutoSaveScratchPad(false)` evita escrituras EEPROM del sensor al configurar resolución.

Humedad: ADC configurado explícitamente a **12 bits (0–4095)** y `ADC_11db` (nombre de la API Arduino instalada; corresponde al ajuste de máxima atenuación de este core). Se desecha una primera lectura, se promedian **16 muestras separadas 5 ms**, y se declara inválido el grupo si alguna muestra alcanza 0 o 4095. La estabilización inicial es 100 ms más la inicialización del sensor digital; validar esos tiempos con el módulo real. No se supone una conversión lineal exacta de cuentas a voltios. Una entrada desconectada flotante puede dar cuentas intermedias: este filtro no garantiza detectar toda desconexión analógica.

La calibración relativa del 24 de noviembre de 2026 usa 30 lecturas válidas por condición del mismo suelo, después de cinco lecturas de estabilización. Cada lectura es el promedio de 16 muestras del GPIO2. El extremo seco es `89631 / 30 = 2987.7` cuentas y el húmedo es `39457 / 30 ≈ 1315.2333`. Las lecturas originales están en [dry.csv](../../calibration/20261124_tx_1795564948440/dry.csv) y [wet.csv](../../calibration/20261124_tx_1795564948440/wet.csv).

Con `MOISTURE_CALIBRATION_VALID = true`, la humedad se calcula como `100 * (ADC - DRY) / (WET - DRY)` y se limita al intervalo 0–100 %. Esta escala expresa humedad relativa a las dos muestras de referencia. Para estimar contenido volumétrico de agua se necesitaría una calibración independiente. Serial conserva `moisture_adc_raw`. Si falla el ADC o la configuración de calibración, el porcentaje se emite como `null`, se activa el bit 1 de status y la humedad se codifica como `0xFFFF`.

## Payload binario exacto

| Bytes | Campo | Codificación |
|---|---|---|
| 0 | Node ID | uint8, inicial 1; configurable 1–6 |
| 1–2 | Sequence | uint16 Big Endian |
| 3–4 | soil_moisture_percent ×10 | uint16 Big Endian, redondeado |
| 5–6 | soil_temperature_c ×100 | int16 Big Endian, complemento a dos, redondeado |
| 7 | Status | uint8 |

No se transmite JSON ni texto por radio. No se transmite una estructura C con padding: `Radio.Send` recibe únicamente el arreglo de 8 bytes.

Status:

| Bit | Máscara | Significado cuando vale 1 |
|---|---|---|
| 0 | 0x01 | DS18B20 inválido; temperatura binaria `0x8000` (−32768) |
| 1 | 0x02 | Humedad no calibrada/configuración inválida/ADC inválido; humedad `0xFFFF` (65535) |
| 2 | 0x04 | Primer intento de una secuencia reiniciada |
| 3–7 | — | Siempre 0 |

Los sentinelas están fuera del rango físico normal y **no son mediciones**. El consumidor debe respetar status/sentinelas; un decodificador que solo divide campos mostraría 6553.5 % o −327.68 °C. Esto se documenta sin cambiar el RX ni el servidor. El timeout del intento actual solo se registra en Serial: no puede agregarse retrospectivamente al paquete que ya salió.

Vector exigido: nodo 1, secuencia 125, humedad 32.5 %, temperatura 14.27 °C, status 0:

```text
01 00 7D 01 45 05 93 00
```

Temperatura −10.25 °C → −1025 → `FB FF`. Ambos sensores inválidos en el primer intento → `01 00 00 FF FF 80 00 07`.

Las pruebas de compilación verifican ese vector byte a byte, reconstrucción, signo, límites, redondeo de mitades, sentinelas, status y wrap de secuencia. No requieren subir firmware ni ejecutar `pio test`.

## Sequence, PDR y reinicios

`RTC_DATA_ATTR uint16_t sequence` guarda el próximo intento. Se consume exactamente una secuencia junto a cada llamada `Radio.Send`, antes de esperar callback. Un timeout también consume la secuencia; no hay ACK ni retransmisión. `tx_done` confirma finalización local, **no recepción remota**. Una interrupción eléctrica entre la reserva y la emisión efectiva no puede resolverse con este protocolo mínimo.

La secuencia sobrevive al deep sleep por temporizador. Un power-cycle, reset manual, software, watchdog u otro arranque que no sea ese despertar inicia desde cero, activa bit 2 en el primer intento y registra `sequence_retained:false`. No se escribe Flash por ciclo. El desbordamiento 65535→0 es normal, no reinicio, y debe tratarse módulo 65536. El bit de reinicio solo viaja en el primer intento; si ese paquete se pierde, no garantiza identificar la nueva sesión remotamente. Delimitar ensayos con Serial/reset conocido; no mezclar sesiones para PDR. El status no sustituye un identificador persistente de ensayo.

## Modos y sueño

En `include/config.h`, `TX_INTERVAL_SECONDS = 900` fija un intento cada 15 minutos. `FIELD_MODE=true` activa el sueño profundo entre intentos y `ENABLE_OLED=false` mantiene la pantalla apagada. El evento `tx_event` conserva el ADC crudo junto al porcentaje de humedad calibrado.

Cada ciclo lee sensores, arma payload, llama Send y procesa `Radio.IrqProcess()` hasta TxDone/TxTimeout o guardia software. Si falta la IRQ, Standby aborta la radio; después se emite Sleep. Solo entonces se retiene OLED apagada, se vacía Serial, se configura el temporizador y se entra en `esp_deep_sleep_start()`. No se espera a conectar un monitor Serial. Un error al configurar el temporizador se registra y usa espera de banco, sin reintentos rápidos de TX.

El temporizador de sueño descuenta el tiempo activo del intervalo. La cadencia real se puede medir con los timestamps RX.

## OLED y consumo

La variante de placa define RST_OLED=21 y Vext=36. Se mantiene **GPIO21 bajo con RTC GPIO hold** desde el comienzo de setup y durante deep sleep, sin inicializar el controlador de pantalla por defecto. No se muestran logos ni se actualiza OLED. El firmware no llama `Heltec.begin`, no inicia Wi-Fi ni Bluetooth y no modifica Vext, evitando cortar una alimentación externa cuyo cableado no está verificado.

Esto deja el panel en reset/negro; no equivale a desconectar toda su alimentación ni a prometer consumo nulo. La retención mantiene reset durante el arranque tras deep sleep. Antes de ejecutar firmware en un arranque eléctrico inicial, la pantalla depende del reset/alimentación del hardware; comprobar ausencia de destellos físicamente. `ENABLE_OLED=true` habilita un texto opcional de banco, nunca necesario para transmitir; requiere que la pantalla tenga alimentación y vuelve a reset antes de esperar/dormir.

Los sensores conectados a 3.3 V permanecen alimentados en deep sleep. El regulador, conversor USB-UART, sensores y demás circuitos contribuyen al consumo. Medir corriente real de toda la placa y del montaje con batería; no inferir autonomía solo del deep sleep del ESP32. No se añadió conmutación de alimentación sin conocer el cableado.

Referencias oficiales contrastadas con los archivos locales:

- [Esquema Heltec V3](https://resource.heltec.cn/download/WiFi_LoRa_32_V3/HTIT-WB32LA%28F%29_V3_Schematic_Diagram.pdf)
- [GPIO/RTC del ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/gpio.html)

## Diagnóstico Serial

115200 baudios, eventos propios JSON Lines. Valores inválidos son `null`, nunca NaN en JSON. Tipos: boot, tx_ready, tx_event (intento), tx_done, tx_timeout, tx_guard_timeout, deep_sleep y sleep_error. Los mensajes ROM/bootloader o de librerías de terceros podrían no ser JSON; el consumidor debe seleccionar las líneas de aplicación JSON válidas.

Ejemplo ilustrativo con calibración ya realizada (no corresponde a una medición actual):

```json
{"type":"tx_event","phase":"attempt","node_id":1,"sequence":125,"soil_temperature_c":14.27,"soil_moisture_percent":32.5,"moisture_adc_raw":1850,"adc_valid":true,"moisture_calibration_valid":true,"status":0,"payload_hex":"01007D0145059300","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","tx_power_dbm":14}
```

Ejemplo ilustrativo del primer intento con calibración pendiente y temperatura válida:

```json
{"type":"tx_event","phase":"attempt","node_id":1,"sequence":0,"soil_temperature_c":14.27,"soil_moisture_percent":null,"moisture_adc_raw":1850,"adc_valid":true,"moisture_calibration_valid":false,"status":6,"payload_hex":"010000FFFF059306","frequency_mhz":917.4,"sf":7,"bw_khz":125,"coding_rate":"4/5","tx_power_dbm":14}
```

## Compilar, cargar después y usar Serial

En este entorno, el lanzador `xtensa-esp32s3-elf-g++` falló antes de compilar con `Failed to get path name. Error code: 5`. El script local de PlatformIO invoca los ejecutables reales `xtensa-esp-elf-*`, conserva `XTENSA_GNU_CONFIG` y `-mdynconfig=xtensa_esp32s3.so`, tal como selecciona el [lanzador oficial de Espressif](https://github.com/espressif/esp-toolchain-bin-wrappers/blob/master/gnu-xtensa-toolchian/main.rs). Se verificó que el compilador selecciona la multilib `esp32s3`. No se modifican ejecutables, plataforma ni otros proyectos; el ajuste se aplica solo a este proyecto en Windows. Las dependencias se restauraron desde los paquetes ya presentes en la caché local de PlatformIO, sin actualizar sus fuentes.

Desde PowerShell en este proyecto:

```powershell
Set-Location .\firmware\lorawan_soil_node
pio run
```

Solo posteriormente, por acción manual, con antena conectada y puerto confirmado:

```powershell
pio run --target upload --upload-port COM4
pio device monitor --port COM4 --baud 115200
```

COM4 es un ejemplo provisional, no está fijado en firmware ni en platformio.ini. No se ejecutan upload, detección/selección de COM ni monitor como parte de esta entrega.

## Validación física pendiente

Confirmar antena, cableado y pull-up; observar OLED negra al arranque y al despertar; validar temperatura y desconexión; registrar ADC seco/húmedo y estabilidad; calibrar con muestras reales; comparar HEX TX/RX y parámetros PHY (incluidos header/sync word); verificar secuencia retenida y reinicio de ensayo; comprobar intervalos de 10/900 s; observar timeout sin reintentos; medir consumo activo y dormido. La compilación valida software/enlace, no demuestra recepción ni consumo en hardware.
