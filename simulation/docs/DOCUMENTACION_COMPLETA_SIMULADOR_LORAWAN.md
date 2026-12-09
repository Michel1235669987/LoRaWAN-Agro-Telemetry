# Documentación Técnica del Simulador LoRaWAN para Telemetría Agroecológica

**Proyecto:** Diseño y evaluación de un prototipo de red de sensores inalámbricos basado en tecnología LoRaWAN para la telemetría de humedad y temperatura del suelo

**Fecha:** 19 de octubre de 2026, America/Guayaquil.  
**Proyecto inspeccionado:** `simulation`, no la copia de Documents.  
**Python detectado:** CPython 3.14.4, 64 bits, MSC v.1944, Windows.  
**Validación actual:** **1512 pruebas aprobadas en 16.58 s**.

## Actualización de telemetría — 27 de octubre de 2026

La descripción fechada del modelo radioeléctrico se conserva. El funcionamiento
normal de telemetría ahora es automático: véase
[Telemetría edáfica sintética](TELEMETRIA_EDAFICA_SINTETICA.md) para perfil,
trazabilidad regional, integración GUI/CSV/MQTT/SQLite y límites de interpretación.
Los rangos uniformes explícitos descritos más abajo siguen disponibles por
compatibilidad; ya no son una entrada obligatoria de la GUI. El publisher admite
también RealisticPacket enriquecido y su CLI añade payload después de la radio.
No se modificaron los perfiles radioeléctricos ni los resultados históricos.

## Índice de navegación

- [1. Objetivo, alcance y evidencia](#1-objetivo-alcance-y-evidencia)
- [2. Resumen del experimento](#2-resumen-del-experimento)
- [3. Arquitectura y fronteras](#3-arquitectura-y-fronteras)
- [4. Historia técnica reconstruida](#4-historia-técnica-reconstruida)
- [5. Ecuaciones implementadas](#5-ecuaciones-implementadas)
- [6. Escenarios, configuración efectiva y reproducibilidad](#6-escenarios-configuración-efectiva-y-reproducibilidad)
- [7. MQTT, persistencia y Grafana](#7-mqtt-persistencia-y-grafana)
- [8. Interfaz gráfica](#8-interfaz-gráfica)
- [9. Árbol completo de archivos relevantes](#9-árbol-completo-de-archivos-relevantes)
- [10. Catálogo de todos los archivos Python](#10-catálogo-de-todos-los-archivos-python)
- [11. Pruebas: inventario completo](#11-pruebas-inventario-completo)
- [12. Archivos de configuración: todas las claves actuales](#12-archivos-de-configuración-todas-las-claves-actuales)
- [13. Parámetros, símbolos y unidades](#13-parámetros-símbolos-y-unidades)
- [14. Resultados actuales: auditoría de archivos existentes](#14-resultados-actuales-auditoría-de-archivos-existentes)
- [15. Mapa de trazabilidad](#15-mapa-de-trazabilidad)
- [16. Guía rápida de ejecución](#16-guía-rápida-de-ejecución)
- [17. Limitaciones y alcance deliberado](#17-limitaciones-y-alcance-deliberado)
- [18. Relación con las fases de la tesis](#18-relación-con-las-fases-de-la-tesis)
- [19. Cómo leer el código](#19-cómo-leer-el-código)
- [20. Glosario de siglas, unidades y términos técnicos](#20-glosario-de-siglas-unidades-y-términos-técnicos)
- [21. Estadísticas y validación final](#21-estadísticas-y-validación-final)

## 1. Objetivo, alcance y evidencia

Este documento explica cómo estudiar, ejecutar y defender técnicamente el software existente. Describe modelos, composición, escenarios, datos, interfaz y telemetría. No introduce modelos ni parámetros nuevos y no constituye validación experimental del sitio.

La evidencia procede de archivos reales: inspección de definiciones Python mediante AST, lectura de implementaciones, YAML/CONF, CSV, SQLite en modo de solo lectura y pytest. Las firmas del catálogo corresponden a definiciones existentes. No se copia la implementación completa.

Las afirmaciones sobre hardware o campo que no puedan demostrarse con estos archivos se identifican como **«no verificado en el código»**. Los comentarios acreditan intención y procedencia declarada, no sustituyen datasheets ni mediciones. El glosario incluye definiciones explicativas sin implicar que todos esos protocolos estén implementados.

No se ejecutaron nuevas corridas para reemplazar CSV. Los resultados se resumen a partir de archivos guardados. Las simulaciones de pytest son casos de validación y no reemplazan resultados científicos.

| Dependencia | Versión instalada | Utilización |
|---|---:|---|
| Python | 3.14.4 | Entorno .venv |
| NumPy | 2.5.4 | Aleatoriedad y arreglos |
| PyYAML | 6.0.3 | Lectura segura de perfiles |
| paho-mqtt | 2.1.0 | MQTT v3.1.1, callbacks VERSION2 |
| matplotlib | 3.11.2 | Gráficas TkAgg |
| pytest | 9.1.1 | Validación automatizada |

También se utiliza biblioteca estándar: datetime, dataclasses, math, statistics, csv, json, sqlite3, threading, subprocess, pathlib y tkinter. Tkinter requiere Tcl/Tk. No se encontraron requirements.txt ni pyproject.toml; las versiones describen el entorno inspeccionado, no requisitos mínimos generales. telemetry/__init__.py sí declara paho-mqtt >=2.0.

## 2. Resumen del experimento

Se estudia telemetría de humedad y temperatura del suelo en una parcela de **40 × 25 m = 1000 m²**, mediante **un nodo físico reubicado secuencialmente**, no seis nodos simultáneos.

| Posición | x (m) | y (m) |
|---|---:|---:|
| P1 | 5 | 6.25 |
| P2 | 20 | 6.25 |
| P3 | 35 | 6.25 |
| P4 | 5 | 18.75 |
| P5 | 20 | 18.75 |
| P6 | 35 | 18.75 |
| Gateway G | 20 | -250.5 |

Cada posición tiene 96 uplinks durante 24 horas a intervalos de 15 minutos: 576 mensajes en seis días simulados. La primera transmisión ocurre al inicio y la última de cada etapa a las 23:45; el extremo de 24 horas se excluye. Secuencias globales 1–576 y locales 1–96 identifican los mensajes. El tiempo de cómputo no es el tiempo físico simulado.

El baseline ideal permite comparar con `realistic_nominal`, que incorpora geometría 3D, AU915, log-distance y shadowing espacial/temporal, con obstáculos opcionales. `sensitivity_analysis` varía una atenuación controlada sin imponer éxito. La GUI ejecuta y presenta; MQTT transporta registros del simulador general; SQLite conserva eventos. Grafana dispone de enlace desde la GUI, pero no se incluye su datasource/dashboard.

Los sensores sintéticos opcionales del simulador general prueban el flujo de software: no son resultados agronómicos. La simulación no sustituye las pruebas de campo y los parámetros deben contrastarse con mediciones.

## 3. Arquitectura y fronteras

### 3.1 Red física conceptual

```text
Sensores físicos [integración no verificada]
    ↓
Nodo LoRaWAN [firmware físico no incluido]
    ↓
Canal de radio → Gateway [despliegue no incluido]
    ↓
ChirpStack [servidor/configuración no incluidos]
    ↓
MQTT / Mosquitto [cliente Python y mosquitto.conf incluidos]
    ↓
Python subscriber → SQLite
    ↓
Grafana [enlace localhost:3000; datasource/dashboard no verificados]
```

El topic aproxima conceptualmente el flujo ChirpStack, pero el JSON plano del simulador no implementa su contrato completo. Este diagrama no acredita un despliegue físico operativo.

### 3.2 Flujo numérico

```text
geometry → link_geometry (horizontal y 3D)
         + lora_phy + au915 (frecuencia por uplink)
                         ↓
propagation.log_distance_path_loss
                         +
realistic_shadowing (S_p constante + T_p[k] AR(1))
                         +
environment → fresnel → excess_loss
                         ↓
received_power_dbm + shadowing → RSSI
                         ↓
thermal_noise_dbm → snr_db → evaluate_reception
                         ↓
RealisticPacket → summarize_realistic_simulation
                         ↓
runner / GUI / CSV
```

Es una dependencia física, no una obligación de recalcular cada caja por iteración. Geometría y ruido pueden reutilizarse; las pérdidas dependientes de frecuencia corresponden al canal seleccionado.

```text
Usuario → gui.app → gui.simulation_service
                   ├─ run_ideal → simulation.run_simulation → Packet
                   ├─ run_nominal → run_realistic_simulation → RealisticPacket
                   └─ run_sensitivity → sensitivity_runner
                                ↓
                       resúmenes → GUI

mqtt_publisher → run_simulation → Packet → JSON UTF-8
 → Mosquitto → mqtt_subscriber → validación → SQLite → callback
```

No existe integración automática del runner realista con MQTT/SQLite. QoS y procesamiento MQTT no cambian received, que pertenece al modelo de radio.

## 4. Historia técnica reconstruida

El orden se reconstruye por dependencias. Fechas, commits y orden histórico efectivo de creación son **no verificado en el código**.

| Etapa | Problema y archivo | Entradas → salidas y dependencias | Validación |
|---|---|---|---|
| 1 | Parcela, geometry.py | Coordenadas m → distancia 2D | test_geometry.py |
| 2 | PHY, lora_phy.py | SF/BW/CR/TX → configuración y símbolo | test_lora_phy.py |
| 3 | Referencia, propagation.py | d/f/ganancias → FSPL/Pr; geometry/lora_phy | test_propagation.py |
| 4 | Canal, channel.py | Pr/sigma/BW/NF/semilla → RSSI/ruido/SNR | test_channel.py |
| 5 | Recepción, reception.py | RSSI/SNR/umbrales → booleano y márgenes | test_reception.py |
| 6 | Secuencia, simulation.py | Inicio/nodo/parámetros → 576 Packet/métricas | test_simulation.py |
| 7 | MQTT, telemetry/ | Packet → JSON → callback; Paho | Tests publisher/subscriber |
| 8 | SQLite, database.py | Diccionario → fila sin duplicados | test_database.py |
| 9 | Grafana externo | SQLite → visualización histórica prevista | Dashboard no verificado |
| 10 | Log-distance, propagation.py | d0/n/f/d → PL seleccionable | test_log_distance.py |
| 11 | AU915, au915.py | Canales/modo/semilla → secuencia | test_au915.py |
| 12 | 3D, link_geometry.py | Coordenadas/alturas → distancia 3D | test_link_geometry.py |
| 13 | Shadowing, realistic_shadowing.py | Sigmas/rho/semilla → S_p/T_p[k] | test_realistic_shadowing.py |
| 14 | Fresnel, fresnel.py | f/distancias/alturas → radio/LOS/despeje | test_fresnel.py |
| 15 | Obstáculos, environment.py | Objetos por posición → análisis | test_environment.py |
| 16 | Excesivas, excess_loss.py | Análisis/parámetros → knife-edge/P.833 | test_excess_loss.py |
| 17 | Integración, realistic_simulation.py | YAML/overrides → paquetes/métricas | test_realistic_simulation.py |
| 18 | Ejecución, realistic_runner.py | CLI → resumen/CSV nominal | test_realistic_runner.py |
| 19 | Sensibilidad, sensitivity_runner.py | Lista de pérdidas → comparación | test_sensitivity_runner.py |
| 20 | GUI, gui/ | Usuario → servicios/animación/exportación | Tests GUI services/scenarios/lifecycle |

## 5. Ecuaciones implementadas

**Propagación recibe MHz; Fresnel y knife-edge reciben Hz.** Potencias absolutas: dBm; pérdidas y diferencias: dB; ganancias de antena: dBi.

| Cálculo | Ecuación | Variables/unidades e implementación |
|---|---|---|
| Distancia 2D | d_h=√[(x_g−x_p)²+(y_g−y_p)²] | m; geometry.distance_to_gateway |
| Distancia 3D | d_3=√[d_h²+(h_g−h_n)²] | m; link_geometry.distance_3d_m |
| Símbolo | T_s=2^SF/BW; T_ms=1000T_s | BW Hz, T_s s; lora_phy.symbol_duration y SymbolDuration.milliseconds |
| FSPL | 32.44+20log10(d_m/1000)+20log10(f_MHz) | dB; propagation.fspl |
| Log-distance | PL(d)=FSPL(d0,f)+10n log10(d/d0) | d,d0 m, n adimensional, d>=d0; propagation.log_distance_path_loss |
| Onda | λ=c/f; c=299792458 m/s | f Hz, λ m; fresnel.wavelength_m |
| Fresnel | r1=√[λ d1 d2/(d1+d2)] | m; fresnel.first_fresnel_radius_m |
| LOS | h_LOS=(1−d1/D)h_n+(d1/D)h_g | Distancias horizontales m; fresnel.los_height_m |
| Despeje | C=h_LOS−h_obst; ratio=C/r1 | C m, ratio adimensional; fresnel.analyze_fresnel_clearance |
| 60 % | C>=0.60r1 | Métrica geométrica; misma función |
| Potencia | Pr=Pt+Gt+Gr−Lprop−Lextra | Pt/Pr dBm, G dBi, L dB; propagation.received_power_dbm |
| Shadowing general | RSSI=Pr+X; X~Normal(0,σ) | σ desviación estándar dB; channel.sample_shadowing_db y apply_shadowing |
| Shadowing realista | S_p~Normal(0,σ_s); X_p[k]=S_p+T_p[k] | dB; realistic_shadowing.generate_realistic_shadowing |
| AR(1) | T[k]=ρT[k−1]+√(1−ρ²)ε[k], ε~Normal(0,σ_t) | 0<=ρ<1, T[0]~Normal(0,σ_t); realistic_shadowing._sample_ar1 |
| Ruido | N=−174+10log10(BW_Hz)+NF | N dBm, NF dB; channel.thermal_noise_dbm |
| SNR | SNR=RSSI−N | dB; channel.snr_db |
| Recepción | (RSSI>=sensibilidad) AND (SNR>=umbral) | reception.evaluate_reception y ReceptionResult |
| Márgenes | M_RSSI=RSSI−sensibilidad; M_SNR=SNR−umbral | dB; ReceptionResult.__post_init__ |
| Knife-edge v | v=√2 h_ef/r1; h_ef=h_obst−h_LOS | v adimensional; excess_loss.knife_edge_parameter |
| Knife-edge J | 0 si v<=−0.78; si no 6.9+20log10[√((v−0.1)²+1)+v−0.1] | dB; excess_loss.knife_edge_loss_db |
| Vegetación | Aev=Am[1−exp(−d gamma/Am)] | d m, gamma dB/m, Am/Aev dB; excess_loss.vegetation_attenuation_db |
| Perdidos | lost=sent−received | Enteros; simulation.Metrics.lost |
| PDR | 100received/sent | %; simulation.Metrics.pdr_percent |
| Pérdida | 100lost/sent | %; simulation.Metrics.loss_percent |

El AR(1) inicia con varianza estacionaria. Para componentes independientes, la varianza total es σ_s²+σ_t²; no se fuerza una división de 4.47. El valor espacial se sortea una vez por posición; no se implementa correlación espacial entre posiciones.

Se usan hypot, expm1 y la identidad asinh para estabilidad numérica sin cambiar ecuaciones. Gamma=0 o profundidad=0 producen cero; con gamma>0 la vegetación crece hacia Am. El corte knife-edge corresponde aproximadamente a C/r1>=0.552, distinto del 60 % geométrico.

Fresnel utiliza un perfil vertical casi horizontal, no relieve, curvatura, refracción ni desplazamiento lateral. La intersección LOS incluye contacto exacto (clearance<=0), sin declarar automáticamente pérdida de paquete.

Las medias RSSI/SNR son aritméticas sobre dBm/dB, incluyendo paquetes perdidos; no son medias de potencia lineal. Con cero enviados, los porcentajes son None.

### 5.1 Validaciones y unidades

Se rechazan booleanos donde se exige número, tipos incompatibles y NaN/infinito. Propagación exige distancia/frecuencia positivas; log-distance no extrapola debajo de d0. Alturas no negativas comparten plano; coordenadas horizontales pueden ser negativas. SF entero 7–12, sigmas>=0, rho en [0,1).

No se imponen límites regulatorios arbitrarios de potencia. El balance general acepta valores finitos; las restricciones adicionales, como extra_loss_db>=0 para sensibilidad, pertenecen a su capa de uso. La duración de símbolo no equivale a Time on Air completo. El término −174 representa la densidad espectral de ruido de referencia usada por el código, en dBm/Hz; el programa no tiene un parámetro de temperatura térmica.


## 6. Escenarios, configuración efectiva y reproducibilidad

### 6.1 Ideal / Baseline

La entrada GUI `gui.simulation_service.run_ideal` lee `config/simulation.yaml` y selecciona **en memoria** FSPL, sigma=0 y extra_loss_db=0. No usa alturas, obstáculos, canales individuales ni shadowing espacial-temporal. Conserva la radio, frecuencia, NF, ganancias y umbrales del perfil general:

| Parámetro efectivo del ideal GUI | Valor actual |
|---|---:|
| Frecuencia fija | 917.5 MHz |
| SF / BW / CR | 7 / 125000 Hz / 4/5 |
| TX | 14 dBm |
| NF | 6 dB |
| Ganancias TX / RX | 0 / 0 dBi |
| Sensibilidad / umbral SNR | -125 dBm / -7.5 dB |
| Propagación / shadowing / extra | FSPL / 0 dB / 0 dB |
| Distancia | Horizontal original |
| Secuencia | 96 por posición, 576 total |

**No debe confundirse el baseline GUI con ejecutar directamente simulation.yaml:** ese YAML actualmente selecciona log-distance y sigma=4.47. Tampoco las condiciones históricas guardadas en SQLite son necesariamente las del ideal GUI actual.

El generador `run_simulation` obtiene el balance de las posiciones con shadowing cero y luego aplica las muestras por transmisión. La decisión siempre pasa por recepción. En ideal, sigma cero conserva exactamente la potencia determinística. Los sensores opcionales, cuando se solicitan por API/CLI general, usan rangos explícitos y un flujo aleatorio separado; no representan mediciones. El caso GUI ideal no los habilita.

Su propósito es referencia ideal de propagación, no una implementación completa del protocolo LoRaWAN ni un modelo calibrado del sitio. «Ideal» no significa ausencia de ruido del receptor: NF y umbrales siguen existiendo.

### 6.2 Realistic_nominal

`run_realistic_simulation` carga el perfil realista y admite overrides explícitos. Para alturas, sigmas, rho, sensibilidad, umbral y balance, un argumento distinto de None tiene prioridad; si no existe, se usa YAML. Un parámetro requerido ausente/null en ambos lugares produce error.

Se usa log-distance sobre distancia 3D. La frecuencia procede del canal AU915 seleccionado: índices 8–15, frecuencias 916.8, 917.0, 917.2, 917.4, 917.6, 917.8, 918.0 y 918.2 MHz, todos BW125 kHz. El canal 65 de 917.5 MHz/BW500 kHz queda identificado separadamente y deshabilitado; no se selecciona automáticamente. El integrador exige BW125 para esta configuración.

La geometría nominal usa alturas 1.5 y 15.0 m sobre el mismo plano, provisionales. La componente espacial de 4.47 dB persiste durante cada posición; temporal_sigma=0 deja T[k]=0. Por ello, dentro de una posición puede variar ligeramente RSSI por la frecuencia elegida, aunque el shadowing temporal sea nulo.

La potencia determinística descuenta path loss, extra_loss_db y las pérdidas de obstáculos calculables; después suma el shadowing total. El ruido usa BW y NF. La recepción exige ambos umbrales. Los resultados conservan potencias, pérdidas, márgenes, canal, geometría y auditoría de pérdidas pendientes.

Los obstáculos se analizan a la frecuencia del mensaje sobre distancia horizontal y alturas verticales. Sin obstáculos, excess_loss_db=0. Con vegetación incompleta, no se inventa pérdida: el resultado conserva None/not_configured, se omite del balance aplicado y el paquete queda con `excess_loss_complete=False`. Esto no demuestra que físicamente no exista atenuación.

Vegetación usa solo P.833; wall/building/other solo knife-edge. No hay pérdidas fijas por material. Si varios obstáculos aportan pérdidas positivas, su combinación necesita `combine_excess_losses=True`: aceptación explícita de independencia, no un modelo multiborde ni garantía contra doble conteo con una propagación calibrada.

El rótulo `profile: realistic` del archivo selecciona el tipo de configuración. La etiqueta de corrida/exportación es `realistic_nominal`: escenario nominal con parámetros realistas de propagación, previo a calibración de campo; no reproducción exacta del sitio.

### 6.3 Semillas: reproducible no significa intercambiable

NumPy default_rng evita modificar el generador global. Shadowing usa SeedSequence y subflujos separados por posición y mecanismo. Cada posición reinicia su proceso temporal, no continúa la serie de P1 en P2.

En el integrador realista, la semilla principal se divide en ramas para canales y shadowing. Un argumento seed explícito gobierna ambas ramas y tiene prioridad sobre las semillas YAML. Si se omite, la semilla específica au915.random_seed puede controlar directamente el selector, mientras realistic_shadowing.random_seed alimenta el flujo de shadowing.

Por tanto, **seed=42 explícito y omitir seed con dos claves YAML iguales a 42 no tienen por qué producir la misma secuencia de canales**. Cada modalidad es reproducible en sí misma. La GUI inicia Seed en 42; dejarlo vacío conserva la modalidad YAML. Para comparar corridas hay que mantener también esa modalidad, no solo el número visible.

Los CSV nominales no contienen una columna de semilla: la semilla exacta de una corrida archivada no puede reconstruirse únicamente a partir de ese archivo. Las versiones de dependencias indicadas son relevantes para reproducción futura.

### 6.4 Análisis de sensibilidad

`run_sensitivity_analysis` valida una lista finita de pérdidas no negativas y ejecuta repetidamente el mismo modelo. Solo cambia el argumento `extra_loss_db`. Cada nivel **reemplaza** ese parámetro, no se suma automáticamente al valor YAML. El nivel 0 coincide con nominal si el nominal usa extra=0 y se conserva exactamente la configuración y modalidad de semilla.

No se dibujan muestras nuevas deliberadamente entre escenarios: se reinicia la misma configuración aleatoria para mantener geometría, canales y shadowing. Cada fila resume P1–P6 o TOTAL con conteos, PDR, pérdida, medias/mínimos RSSI/SNR y balance incompleto.

Los niveles 0, 5, 10, 15, 18, 20, 22, 25 y 30 dB están en el CSV actual y en los valores iniciales de la GUI. El CLI exige la lista; no afirma que represente muros o vegetación medidos.

`meets_pdr_target` usa PDR>=95 %, sin redondear para decidir. `simulation.meets_loss_target` usa pérdida<5 %. **No son equivalentes en el límite exacto:** PDR=95 % satisface el primero y pérdida=5 % no satisface el segundo. Ambos son evaluación posterior, no control de la recepción.

## 7. MQTT, persistencia y Grafana

### 7.1 MQTT real en software

`telemetry/__init__.py` concentra validación y conexión Paho. Host por defecto 127.0.0.1, puerto1883, QoS0 y timeout10s. Puerto válido1–65535, QoS0/1/2, texto UTF-8 no vacío sin NUL. Topics de publicación no admiten comodines; filtros de suscripción validan + por nivel y # al final.

La conexión espera CONNACK; el subscriber espera además SUBACK. loop_start gestiona el hilo de red y los context managers garantizan desconexión/loop_stop. El cliente es inyectable para pruebas sin broker.

`build_topic` genera `application/simulation/device/0000000000000001/event/up`; device_id puede cambiar, sin /+#. El subscriber usa `application/+/device/+/event/up`.

`serialize_packet` recibe específicamente Packet, no RealisticPacket. Serializa todos sus campos como JSON UTF-8 estricto, timestamp ISO8601, sensores ausentes null y received booleano. Rechaza NaN, infinito y objetos no serializables. No usa pickle.

El publisher ejecutable llama a run_simulation; no carga automáticamente el perfil realista y no publica por sí mismo sus CSV. Publica tanto received=True como False, sin retain. Espera que Paho complete el envío; con QoS0 eso no confirma que un subscriber haya procesado el mensaje. El retardo por defecto es cero y no espera los 15 minutos de timestamp.

`decode_payload` exige objeto JSON, rechaza UTF-8 inválido, JSON corrupto, claves repetidas y números no finitos incluso anidados. Sin SQLite admite objetos genéricos; con SQLite se exige el esquema de almacenamiento. El callback se ejecuta después de commit. Un duplicado válido cuenta para max_messages aunque no cree fila. Mensajes fallidos no incrementan el contador; errores del callback quedan registrados. El cierre CLI detiene MQTT antes de cerrar SQLite.

En una red física, un paquete perdido por radio no llega a ChirpStack/MQTT. Almacenarlo como received=False aquí es posible porque el simulador conoce todos los mensajes generados. En campo la pérdida tendrá que inferirse, por ejemplo con secuencias, dentro de un protocolo experimental definido.

### 7.2 SQLite

`TelemetryDatabase` usa exclusivamente sqlite3, ruta por defecto data/telemetry.db relativa al directorio de ejecución. Crea padres, tabla e índice si faltan; no borra ni migra destructivamente una tabla incompatible. RLock serializa acceso entre hilos, cada inserción usa transacción y consultas parametrizadas.

La identidad es (node_id,sequence,timestamp), respaldada por `ux_telemetry_packet`. `ON CONFLICT ... DO NOTHING` devuelve False para duplicado y preserva la fila original. Timestamp conserva exactamente el texto ISO8601: representaciones textuales distintas del mismo instante no se normalizan para deduplicar.

received se almacena como0/1. received_at es la hora de procesamiento UTC por defecto, distinta de la fecha simulada, y mqtt_topic se toma del transporte, no del JSON. Campos opcionales ausentes se convierten en NULL. Campos JSON adicionales no pertenecientes al esquema se ignoran.

`count_records` devuelve total; `get_records_by_position` filtra con ? y ordena por id; `get_last_record` obtiene la última inserción por id, no la mayor fecha simulada. close es idempotente. La tabla no tiene scenario ni los campos completos de RealisticPacket: no debe atribuirse una corrida a partir de una etiqueta inexistente.

El inventario exacto de tablas, columnas y registros se incluye en la sección de datos auditados.

### 7.3 Grafana

La evidencia local es gui/README.md y `Application.open_grafana`, que abre `http://localhost:3000` con webbrowser. No configura ni consulta un servidor Grafana. No se encontraron dashboards JSON, provisioning, plugin de datasource, consultas SQL de paneles ni configuración ChirpStack.

El papel previsto es presentar historia de RSSI, SNR, PDR, pérdidas y recibidos/perdidos almacenados en SQLite. **Qué datasource está instalado y qué paneles existen actualmente: no verificado en el código.** SQLite guarda los datos; Grafana sería su visualización histórica, no el almacenamiento implementado por este proyecto.

La GUI Python sirve para ejecutar/demostrar y comparar simulaciones; no reemplaza Grafana ni acredita que el servicio externo esté disponible. Esta documentación no modifica ni pone en marcha ese servicio.

## 8. Interfaz gráfica

`python -m gui.app` crea una sola Application derivada de tk.Tk. La construcción no ejecuta simulaciones. Mantiene resultados ideal y nominal independientes, sin relabelar los paquetes del otro escenario.

| Pestaña | Función y datos |
|---|---|
| Configuración | Lectura del perfil seleccionado; fecha ISO8601, node_id y semilla operativos; no edita YAML |
| Simulación | Selector Ideal/Realista nominal, ejecución, mapa P1–P6 y reproducción de paquetes calculados |
| Resultados | P1–P6/TOTAL, exportación y gráficas de RSSI/SNR/PDR/pérdida |
| Comparación Ideal vs Realista | Se habilita al disponer de ambos; tabla y cuatro gráficas; muestra entradas de cada corrida |
| Sensibilidad | Usa siempre modelo realista y el runner existente; lista de pérdidas y criterio95 % |
| Pruebas | Subproceso pytest con salida en vivo y conteos |

Los servicios devuelven IdealResult/NominalResult, que contienen entradas, tupla de paquetes y resumen. ScenarioResults conserva ambos y cambiar de selector solo cambia presentación. Si el seleccionado no está ejecutado, la vista queda vacía sin borrar el otro.

La animación usa after:1x=1000ms por paquete visible,10x=100ms,100x=10ms; Instantáneo usa1ms y salta al último paquete. No son velocidades físicas LoRa. Pausa/reinicio no recalculan radio. El mapa representa coordenadas de parcela; el enlace al gateway es esquemático, explícitamente no a escala. Frecuencia y RSSI/SNR proceden del paquete; canal individual y distancia3D ideal aparecen «No aplica».

Resultados y comparación añaden etiquetas numéricas, conservan barras cero y explican «Sin pérdidas de paquetes» cuando corresponde. El margen RSSI promedio por posición se calcula solo para presentación como media(RSSI−sensibilidad). No decide recepción ni cambia CSV.

Matplotlib se usa directamente, sin seaborn. Las medias incluyen los perdidos, no solo los recibidos. La sensibilidad muestra PDR total y RSSI mínimo frente a atenuación; la línea95 % es referencia posterior.

Los trabajos largos se ejecutan en worker; los resultados regresan por cola. Tk y matplotlib se actualizan desde el hilo principal mediante after. ProjectTestJob ejecuta el mismo Python que abrió la GUI, con -m pytest; no ejecuta pruebas en el hilo de Tk.

El cierre on_close marca closed, pausa animación, cancela callbacks conocidos y el subproceso de pruebas, y destruye Tk. Tolera cierre repetido/estado parcialmente construido. main y la captura de callbacks manejan KeyboardInterrupt: Ctrl+C solicita cierre, no demuestra fallo matemático. No se utiliza os._exit. La ventana se eleva inicialmente sin topmost permanente.

Las exportaciones GUI rechazan sobrescribir archivos existentes; nominal delega al exporter realista y conserva valores originales. Los redondeos de pantalla no afectan datos. El runner nominal CLI, por separado, puede reemplazar un CSV existente válido: usar rutas nuevas para conservar corridas.

### 8.1 Comentarios históricos frente a implementación actual

Hay textos de etapas anteriores: excess_loss.py dice que aún no se integra con paquetes y el YAML contiene un comentario equivalente. La implementación actual de realistic_simulation.py sí llama calculate_obstacle_excess_loss por transmisión. Aquí prevalecen implementación y pruebas; los comentarios no se han corregido porque esta tarea es solo documentación.

Asimismo, algunos docstrings de vistas mencionan solo nominal/RealisticPacket, aunque el servicio y las vistas admiten ambos escenarios. El catálogo reproduce documentación de origen como referencia, con esta advertencia de alcance.

## 9. Árbol completo de archivos relevantes

Se excluyen entorno, cachés y temporales. analysis/ no existe. docs/ contiene el documento de esta tarea.

~~~text
simulation/
├── config/
│   ├── mosquitto.conf
│   ├── simulation.yaml
│   └── simulation_realistic.yaml
├── data/
│   ├── realistic_nominal.csv
│   ├── sensitivity_analysis.csv
│   └── telemetry.db
├── docs/
│   └── DOCUMENTACION_COMPLETA_SIMULADOR_LORAWAN.md
├── gui/
│   ├── __init__.py
│   ├── app.py
│   ├── comparison_view.py
│   ├── config_view.py
│   ├── README.md
│   ├── results_view.py
│   ├── sensitivity_view.py
│   ├── simulation_service.py
│   ├── simulation_view.py
│   ├── test_view.py
│   └── widgets.py
├── simulator/
│   ├── __init__.py
│   ├── au915.py
│   ├── channel.py
│   ├── environment.py
│   ├── excess_loss.py
│   ├── fresnel.py
│   ├── geometry.py
│   ├── link_geometry.py
│   ├── lora_phy.py
│   ├── propagation.py
│   ├── realistic_runner.py
│   ├── realistic_shadowing.py
│   ├── realistic_simulation.py
│   ├── reception.py
│   ├── sensitivity_runner.py
│   └── simulation.py
├── telemetry/
│   ├── __init__.py
│   ├── database.py
│   ├── mqtt_publisher.py
│   └── mqtt_subscriber.py
└── tests/
    ├── __init__.py
    ├── test_au915.py
    ├── test_channel.py
    ├── test_database.py
    ├── test_environment.py
    ├── test_excess_loss.py
    ├── test_fresnel.py
    ├── test_geometry.py
    ├── test_gui_lifecycle.py
    ├── test_gui_scenarios.py
    ├── test_gui_services.py
    ├── test_link_geometry.py
    ├── test_log_distance.py
    ├── test_lora_phy.py
    ├── test_mqtt_publisher.py
    ├── test_mqtt_subscriber.py
    ├── test_propagation.py
    ├── test_realistic_runner.py
    ├── test_realistic_shadowing.py
    ├── test_realistic_simulation.py
    ├── test_reception.py
    ├── test_sensitivity_runner.py
    └── test_simulation.py
~~~

## 10. Catálogo de todos los archivos Python

Firmas extraídas del AST: funciones públicas, métodos públicos/constructor y campos declarados. Las propiedades son consultas aunque su firma AST parezca método. Los helpers privados se identifican aparte. Los docstrings sintetizados son documentación de origen; véanse las advertencias sobre comentarios históricos.

Unidades por sufijo: _m metros; _hz Hz; _mhz MHz; _dbm potencia dBm; _db diferencia/pérdida dB; _dbi ganancia dBi; _percent porcentaje; _c grados Celsius. Semilla, secuencia, SF, rho e índices no tienen unidad física. Timestamp es datetime; nombres/tipos/modos son texto.

### gui/__init__.py

**Propósito:** Identifica el paquete mediante docstring; no define APIs ni cálculos.

**Dependencias internas directas:** ninguna.


### gui/app.py

**Propósito:** Orquesta una raíz Tk, pestañas, trabajos secundarios y cierre seguro.

**Dependencias internas directas:** gui → simulation_service; gui.config_view → ConfigView; gui.simulation_view → SimulationView; gui.results_view → ResultsView; gui.comparison_view → ComparisonView; gui.sensitivity_view → SensitivityView; gui.test_view → TestView

- **main**: Punto de entrada ejecutable; argparse en los módulos CLI.

  ~~~python
  main()
  ~~~

**Clase Application** (base: tk.Tk). Orquesta una raíz Tk, pestañas, trabajos secundarios y cierre seguro.

Estado/atributos de instancia detectados: _config_id, _events, _lift_id, _poll_id, busy, closed, comparison_view, config_view, grafana_button, nominal, notebook, results_view, scenarios, sensitivity_view, simulation_view, status, test_job, test_view, views. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **Application.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self).
- **Application.load_config**: Lee el perfil realista, lo presenta y confirma carga en consola. Retorno None. Firma: load_config(self).
- **Application.set_status**: Recibe texto y actualiza la variable de estado visible. Retorno None. Firma: set_status(self, text).
- **Application.guard**: Recibe una acción invocable; devuelve su resultado o muestra el error. Si la aplicación está cerrada no ejecuta la acción. Firma: guard(self, action).
- **Application.report_callback_exception**: Recibe tipo, excepción y traceback de Tk. KeyboardInterrupt cierra; otros errores se muestran si la aplicación sigue abierta. Firma: report_callback_exception(self, exc_type, exc, tb).
- **Application.ideal_packets**: Propiedad: paquetes de ese escenario, o tupla vacía. Firma: ideal_packets(self).
- **Application.ideal_summary**: Propiedad: resumen de ese escenario, o diccionario vacío. Firma: ideal_summary(self).
- **Application.realistic_packets**: Propiedad: paquetes de ese escenario, o tupla vacía. Firma: realistic_packets(self).
- **Application.realistic_summary**: Propiedad: resumen de ese escenario, o diccionario vacío. Firma: realistic_summary(self).
- **Application.on_scenario_changed**: Recupera la corrida seleccionada y su configuración; actualiza presentación sin recalcular ni borrar el otro escenario. Firma: on_scenario_changed(self).
- **Application.execute_selected**: Inicia la operación mediante servicios y trabajo secundario. Firma: execute_selected(self).
- **Application.execute_nominal**: Inicia la operación mediante servicios y trabajo secundario. Firma: execute_nominal(self).
- **Application.execute_sensitivity**: Inicia la operación mediante servicios y trabajo secundario. Firma: execute_sensitivity(self).
- **Application.export_selected**: Solicita destino y delega exportación de datos existentes. Firma: export_selected(self).
- **Application.export_nominal**: Delega exporter nominal, rechaza archivo existente y devuelve cantidad de paquetes exportados. Firma: export_nominal(self).
- **Application.export_sensitivity**: Delega exporter de sensibilidad y devuelve cantidad de filas exportadas. Firma: export_sensitivity(self).
- **Application.execute_tests**: Inicia la operación mediante servicios y trabajo secundario. Firma: execute_tests(self).
- **Application.open_grafana**: Abre localhost:3000 mediante navegador en un trabajo secundario; no configura ni verifica datasource/dashboard. Firma: open_grafana(self).
- **Application.on_close**: Cierre idempotente para la X, Ctrl+C y un arranque parcialmente construido. Firma: on_close(self).

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~powershell
python -m gui.app
~~~

### gui/comparison_view.py

**Propósito:** Presenta resultados independientes con tablas y gráficas comparativas.

**Dependencias internas directas:** gui.simulation_service → compare_scenarios; gui.widgets → DataTable, number; simulator.geometry → POSITIONS

**Clase ComparisonView** (base: ttk.Frame). Presenta resultados independientes con tablas y gráficas comparativas.

Estado/atributos de instancia detectados: axes, canvas, caption, columns, figure, table. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **ComparisonView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent).
- **ComparisonView.show_results**: Recibe ambas corridas y presenta comparación. Firma: show_results(self, ideal, realistic).
- **ComparisonView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/config_view.py

**Propósito:** Presenta perfil de solo lectura y entradas operativas.

**Dependencias internas directas:** gui.simulation_service → RunInputs; gui.widgets → DataTable

**Clase ConfigView** (base: ttk.Frame). Presenta perfil de solo lectura y entradas operativas.

Estado/atributos de instancia detectados: entries, heading, node, run_button, seed, start, table. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **ConfigView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, execute).
- **ConfigView.show_config**: Presenta configuración sin escribir YAML. Firma: show_config(self, config).
- **ConfigView.inputs**: Obtiene entradas operativas validadas. Firma: inputs(self).
- **ConfigView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/results_view.py

**Propósito:** Presenta métricas y margen RSSI; explica pérdidas cero sin barras ficticias.

**Dependencias internas directas:** simulator.geometry → POSITIONS; gui.widgets → DataTable, number; gui.simulation_service → SCENARIO_LABELS

**Clase ResultsView** (base: ttk.Frame). Presenta métricas y margen RSSI; explica pérdidas cero sin barras ficticias.

Estado/atributos de instancia detectados: axes, canvas, caption, export_button, figure, has_data, margin_labels, table. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **ResultsView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, export).
- **ResultsView.show_result**: Recibe datos calculados y actualiza presentación. Firma: show_result(self, result).
- **ResultsView.clear**: Vacía presentación del escenario. Firma: clear(self, scenario).
- **ResultsView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/sensitivity_view.py

**Propósito:** Presenta lista de atenuaciones, tabla y gráficos del runner.

**Dependencias internas directas:** gui.widgets → DataTable, number

**Clase SensitivityView** (base: ttk.Frame). Presenta lista de atenuaciones, tabla y gráficos del runner.

Estado/atributos de instancia detectados: axes, canvas, caption, columns, entry, export_button, figure, losses, rows, run_button, table. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **SensitivityView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, execute, export).
- **SensitivityView.show_result**: Recibe datos calculados y actualiza presentación. Firma: show_result(self, rows, inputs).
- **SensitivityView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/simulation_service.py

**Propósito:** Separa GUI y simulador: entradas, delegación, resultados independientes, CSV y pytest.

**Dependencias internas directas:** simulator → realistic_simulation, realistic_runner, sensitivity_runner, simulation; simulator.geometry → POSITIONS; simulator.lora_phy → LoRaConfig; simulator.reception → ReceptionThresholds

- **load_configuration**: Devuelve diccionario del perfil realista.

  ~~~python
  load_configuration(config_path=DEFAULT_CONFIG)
  ~~~

- **run_nominal**: Delega simulación/resumen y devuelve NominalResult.

  ~~~python
  run_nominal(inputs, config_path=DEFAULT_CONFIG)
  ~~~

- **load_ideal_configuration**: Lee parámetros del proyecto y prepara una selección FSPL en memoria. simulation.yaml actualmente selecciona log-distance. No se ejecuta ese perfil como si fuera ideal: la GUI pide al motor existente FSPL, sigma=0 y extra=0, sin alturas, obstáculos ni shadowing espacio-temporal. Radio, frecuencia, NF, ganancias y umbrales se conservan del perfil general, no del realista. Nunca se escribe el YAML ni se toman valores controlados de los tests.

  ~~~python
  load_ideal_configuration(config_path=IDEAL_CONFIG)
  ~~~

- **summarize_ideal**: Agrega RSSI/SNR para la pantalla, sin volver a evaluar la recepción.

  ~~~python
  summarize_ideal(packets)
  ~~~

- **run_ideal**: Delega FSPL en memoria y devuelve IdealResult.

  ~~~python
  run_ideal(inputs, config_path=IDEAL_CONFIG)
  ~~~

- **run_scenario**: Despacha ideal o realistic_nominal.

  ~~~python
  run_scenario(inputs, scenario)
  ~~~

- **compare_scenarios**: Copia métricas ya calculadas; no mezcla paquetes ni modifica corridas.

  ~~~python
  compare_scenarios(ideal, realistic)
  ~~~

- **packet_geometry_fields**: Campos de presentación: distancia horizontal ideal conocida; 3D/canal ausentes.

  ~~~python
  packet_geometry_fields(packet)
  ~~~

- **export_ideal**: Exporta Packet con scenario=ideal y devuelve cantidad de filas; exige archivo nuevo.

  ~~~python
  export_ideal(result, output)
  ~~~

- **export_scenario**: Escoge exporter por tipo de resultado y devuelve la cantidad de filas exportadas.

  ~~~python
  export_scenario(result, output)
  ~~~

- **parse_losses**: Solo convierte la lista visual; el runner valida finitud y dominio en dB.

  ~~~python
  parse_losses(text)
  ~~~

- **run_sensitivity**: Delega al runner; devuelve filas de resumen.

  ~~~python
  run_sensitivity(inputs, losses, config_path=DEFAULT_CONFIG)
  ~~~

- **export_nominal**: Delega exporter nominal, rechaza archivo existente y devuelve cantidad de paquetes exportados.

  ~~~python
  export_nominal(result, output)
  ~~~

- **export_sensitivity**: Delega exporter de sensibilidad y devuelve cantidad de filas exportadas.

  ~~~python
  export_sensitivity(rows, output)
  ~~~

- **parse_test_report**: Lee los conteos finales de pytest; nunca interpreta un error como aprobación.

  ~~~python
  parse_test_report(output, returncode, cancelled=False)
  ~~~

**Clase RunInputs** (base: sin base explícita). Separa GUI y simulador: entradas, delegación, resultados independientes, CSV y pytest.

Campos declarados; los heredados conservan el contrato de su base:

- start_time: datetime
- node_id: str
- seed: int | None

- **RunInputs.from_text**: Valida fecha ISO8601, nodo y semilla; devuelve RunInputs. Firma: from_text(cls, start_time, node_id, seed).
- **RunInputs.kwargs**: Devuelve start_time, node_id y seed como argumentos. Firma: kwargs(self).

**Clase NominalResult** (base: sin base explícita). Separa GUI y simulador: entradas, delegación, resultados independientes, CSV y pytest.

Campos declarados; los heredados conservan el contrato de su base:

- inputs: RunInputs
- packets: tuple
- summary: dict

- **NominalResult.scenario**: Propiedad: etiqueta de escenario. Firma: scenario(self).

**Clase IdealResult** (base: sin base explícita). Separa GUI y simulador: entradas, delegación, resultados independientes, CSV y pytest.

Campos declarados; los heredados conservan el contrato de su base:

- inputs: RunInputs
- packets: tuple
- summary: dict

- **IdealResult.scenario**: Propiedad: etiqueta de escenario. Firma: scenario(self).

**Clase IdealDisplayMetrics** (base: simulation.Metrics). Estadísticas de presentación; los conteos/PDR vienen del resumen ideal.

Campos declarados; los heredados conservan el contrato de su base:

- rssi_mean_dbm: float | None
- rssi_min_dbm: float | None
- rssi_max_dbm: float | None
- snr_mean_db: float | None
- snr_min_db: float | None
- snr_max_db: float | None


**Clase ScenarioResults** (base: sin base explícita). Conserva ambas corridas independientemente de la selección visual.

Campos declarados; los heredados conservan el contrato de su base:

- ideal: IdealResult | None = None
- realistic: NominalResult | None = None

- **ScenarioResults.store**: Guarda la corrida en el espacio del escenario correspondiente. Firma: store(self, result).
- **ScenarioResults.get**: Recupera un resultado por escenario. Firma: get(self, scenario).
- **ScenarioResults.ideal_packets**: Propiedad: paquetes de ese escenario, o tupla vacía. Firma: ideal_packets(self).
- **ScenarioResults.ideal_summary**: Propiedad: resumen de ese escenario, o diccionario vacío. Firma: ideal_summary(self).
- **ScenarioResults.realistic_packets**: Propiedad: paquetes de ese escenario, o tupla vacía. Firma: realistic_packets(self).
- **ScenarioResults.realistic_summary**: Propiedad: resumen de ese escenario, o diccionario vacío. Firma: realistic_summary(self).

**Clase TestReport** (base: sin base explícita). Separa GUI y simulador: entradas, delegación, resultados independientes, CSV y pytest.

Campos declarados; los heredados conservan el contrato de su base:

- returncode: int
- passed: int
- failed: int
- errors: int
- cancelled: bool = False


**Clase ProjectTestJob** (base: sin base explícita). Subproceso cancelable. run() se ejecuta en un worker, nunca en el hilo Tk. El callback recibe texto y debe encolarlo, no tocar widgets. Usa el intérprete actual para ejecutar pytest del mismo entorno que abrió la aplicación.

Estado/atributos de instancia detectados: _cancel, _lock, _process. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **ProjectTestJob.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self).
- **ProjectTestJob.cancel**: Solicita cancelación del proceso controlado. Firma: cancel(self).
- **ProjectTestJob.run**: Recibe on_output(text), ejecuta pytest con el intérprete actual, transmite su salida y devuelve TestReport. Rechaza basetemp fuera del proyecto o enlazado; limpia su subproceso. Firma: run(self, on_output).

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from gui.simulation_service import RunInputs, run_ideal, run_nominal, compare_scenarios
inputs = RunInputs.from_text('2026-10-18T00:00:00', 'NODE-DEMO', '42')
ideal, nominal = run_ideal(inputs), run_nominal(inputs)
comparison = compare_scenarios(ideal, nominal)
~~~

### gui/simulation_view.py

**Propósito:** Reproduce resultados almacenados con after y mapa/esquema del enlace.

**Dependencias internas directas:** simulator.geometry → POSITIONS, GATEWAY, PARCEL_WIDTH_M, PARCEL_HEIGHT_M; gui.simulation_service → SCENARIO_LABELS, SCENARIO_DESCRIPTIONS, packet_geometry_fields

**Clase SimulationView** (base: ttk.Frame). Reproduce resultados almacenados con after y mapa/esquema del enlace.

Estado/atributos de instancia detectados: _timer, busy, cursor, link, packets, parcel, pause_button, play_button, playing, progress, reset_button, run_button, scenario, scenario_buttons, scenario_caption, scenario_description, speed, state_label, status, variables. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **SimulationView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, execute, status, scenario_changed=None).
- **SimulationView.set_packets**: Carga la colección visible y su etiqueta. Firma: set_packets(self, packets, scenario='realistic_nominal').
- **SimulationView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).
- **SimulationView.play**: Programa reproducción mediante after. Firma: play(self).
- **SimulationView.pause**: Detiene animación y cancela callback. Firma: pause(self).
- **SimulationView.restart**: Regresa al primer paquete sin recalcular. Firma: restart(self).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/test_view.py

**Propósito:** Vista de pytest; __test__=False impide tratarla como prueba.

**Dependencias internas directas:** ninguna.

**Clase TestView** (base: ttk.Frame). Vista de pytest; __test__=False impide tratarla como prueba.

Estado/atributos de instancia detectados: output, run_button, summary. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **TestView.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, execute).
- **TestView.begin**: Prepara salida de pytest. Firma: begin(self).
- **TestView.append**: Añade texto a salida de pruebas. Firma: append(self, text).
- **TestView.complete**: Presenta informe de pytest. Firma: complete(self, report).
- **TestView.set_busy**: Habilita/deshabilita controles durante trabajo. Firma: set_busy(self, busy).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### gui/widgets.py

**Propósito:** Tabla reutilizable y formato numérico; solo presentación.

**Dependencias internas directas:** ninguna.

- **number**: Devuelve una cadena con los decimales solicitados o N/A para None; no modifica datos.

  ~~~python
  number(value, digits=2)
  ~~~

**Clase DataTable** (base: ttk.Frame). Tabla reutilizable y formato numérico; solo presentación.

Estado/atributos de instancia detectados: tree. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **DataTable.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, parent, columns, height=8).
- **DataTable.replace**: Reemplaza filas de la tabla. Firma: replace(self, rows).

**Uso:** Application construye la vista con un contenedor Tk y callbacks. Ejecutar python -m gui.app; no crear otra raíz.

### simulator/__init__.py

**Propósito:** Inicializador vacío; no define APIs ni cálculos.

**Dependencias internas directas:** ninguna.


### simulator/au915.py

**Propósito:** Define canales AU915 válidos y selección aleatoria persistente o round-robin.

**Dependencias internas directas:** ninguna.

AU915Channel valida índice/frecuencia/BW conjuntamente. Índices0–63: (9152+2i)/10 MHz y125kHz;64–71: (9159+16(i−64))/10 MHz y500kHz. No hay ADR ni validación regulatoria integral.

- **get_uplink_channels**: Construye la lista habilitada en el orden suministrado (inicialmente 8–15). Permite elegir otros índices uplink AU915 explícitamente. No añade BW500. Rechaza listas vacías e índices repetidos para no sesgar la selección.

  ~~~python
  get_uplink_channels(enabled_channels: Iterable[int]=DEFAULT_CHANNEL_INDICES) -> tuple[AU915Channel, ...]
  ~~~

- **select_channels**: Selecciona count canales; misma lista, modo y semilla reproducen la secuencia. Para selección transmisión a transmisión se reutiliza ChannelSelector. count=0 devuelve una lista vacía, pero exige una configuración válida.

  ~~~python
  select_channels(count: int, channels: Iterable[AU915Channel]=DEFAULT_UPLINK_CHANNELS, *, mode: str='random', seed: int | None=None) -> list[AU915Channel]
  ~~~

**Helpers internos:** _channel_parameters. Validación/preparación/coordinación de la API.

**Clase AU915Channel** (base: sin base explícita). Canal del plan uplink LoRa AU915; enabled es un booleano explícito.

Campos declarados; los heredados conservan el contrato de su base:

- channel_index: int
- frequency_mhz: float
- bandwidth_hz: float
- enabled: bool = True


**Clase ChannelSelector** (base: sin base explícita). Selector con estado: una llamada a select_channel() por transmisión. random usa un único numpy.random.default_rng(seed), sin reinicializarlo en cada selección. round_robin conserva el orden de los canales habilitados. La lista se copia al construir el selector; reconstruirlo para cambiarla. No selecciona canales BW500 salvo que se suministren y habiliten explícitamente.

Estado/atributos de instancia detectados: _next_index, _rng, channels, mode. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **ChannelSelector.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, channels: Iterable[AU915Channel]=DEFAULT_UPLINK_CHANNELS, *, mode: str='random', seed: int | None=None).
- **ChannelSelector.select_channel**: Devuelve un canal habilitado y avanza el estado del selector. Firma: select_channel(self) -> AU915Channel.

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.au915 import select_channels
channels = select_channels(10, mode='round_robin', seed=42)
~~~

### simulator/channel.py

**Propósito:** Genera shadowing independiente general y calcula ruido/SNR; no decide recepción.

**Dependencias internas directas:** simulator.lora_phy → LoRaConfig; simulator.propagation → get_position_propagation, received_power_dbm

- **sample_shadowing_db**: Genera size muestras X ~ Normal(0, sigma_db) en dB. sigma_db es la desviación estándar, no la varianza; debe ser >= 0. size es un entero positivo. seed es None o un entero no negativo. Se utiliza un generador local, sin alterar el estado aleatorio global. Con sigma_db = 0 se devuelven ceros exactos.

  ~~~python
  sample_shadowing_db(sigma_db: float, *, size: int=1, seed: int | None=None) -> np.ndarray
  ~~~

- **apply_shadowing**: Devuelve RSSI en dBm = Pr determinística en dBm + X_sigma en dB.

  ~~~python
  apply_shadowing(deterministic_power_dbm: float, sigma_db: float, *, seed: int | None=None) -> float
  ~~~

- **thermal_noise_dbm**: Calcula N en dBm = -174 + 10*log10(BW_Hz) + NF_dB. Usa la densidad de referencia -174 dBm/Hz de la fórmula inicial. BW debe ser positivo; NF es una entrada explícita pendiente de calibración.

  ~~~python
  thermal_noise_dbm(bandwidth_hz: float, noise_figure_db: float) -> float
  ~~~

- **snr_db**: Devuelve SNR en dB = RSSI en dBm - ruido en dBm.

  ~~~python
  snr_db(rssi_dbm: float, noise_dbm: float) -> float
  ~~~

- **get_position_channel**: Evalúa P1–P6 secuencialmente para un solo nodo, sin evaluar paquetes. Las distancias, FSPL y pérdida seleccionada provienen de get_position_propagation(), que reutiliza geometry. BW y potencia TX provienen de LoRaConfig. Sigma, NF, ganancias y pérdidas extra se requieren explícitamente. Una sola secuencia aleatoria genera las seis muestras en orden P1–P6. La misma semilla y entradas reproducen el conjunto de resultados.

  ~~~python
  get_position_channel(*, sigma_db: float, noise_figure_db: float, tx_gain_dbi: float, rx_gain_dbi: float, extra_loss_db: float, lora_config: LoRaConfig | None=None, frequency_mhz: float=917.5, seed: int | None=None, path_loss_model: str='fspl', reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> list[PositionChannel]
  ~~~

**Helpers internos:** _validate_finite_real. Validación/preparación/coordinación de la API.

**Clase PositionChannel** (base: sin base explícita). Resultado de canal por posición; las unidades figuran en cada campo.

Campos declarados; los heredados conservan el contrato de su base:

- position_name: str
- distance_m: float
- frequency_mhz: float
- fspl_db: float
- deterministic_power_dbm: float
- shadowing_db: float
- rssi_dbm: float
- noise_dbm: float
- snr_db: float
- path_loss_db: float
- path_loss_model: str


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.channel import thermal_noise_dbm, snr_db
noise = thermal_noise_dbm(125000, 0.0)  # NF matemático de prueba
snr = snr_db(-110.0, noise)
~~~

### simulator/environment.py

**Propósito:** Asocia obstáculos descriptivos por posición y reutiliza Fresnel.

**Dependencias internas directas:** simulator.fresnel → FresnelClearance, _height, _positive, _validate_link, analyze_fresnel_clearance; simulator.geometry → POSITIONS, get_distances

- **analyze_path**: Analiza obstáculos habilitados en el orden recibido; devuelve datos. total_distance_m y las distancias a obstáculos son proyecciones horizontales. Cada obstáculo habilitado debe estar estrictamente entre las antenas. Valida el enlace incluso si la lista de obstáculos está vacía.

  ~~~python
  analyze_path(*, total_distance_m: float, frequency_hz: float, node_height_m: float, gateway_height_m: float, obstacles: Iterable[Obstacle], fresnel_clearance_fraction: float=0.6) -> list[ObstacleAnalysis]
  ~~~

- **analyze_positions**: Analiza P1–P6 con sus distancias horizontales originales de geometry. Una posición omitida tiene una lista vacía, no obstáculos inferidos. Las seis posiciones pertenecen al mismo nodo reubicado secuencialmente. No carga YAML.

  ~~~python
  analyze_positions(obstacles_by_position: Mapping[str, Iterable[Obstacle]], *, frequency_hz: float, node_height_m: float, gateway_height_m: float, fresnel_clearance_fraction: float=0.6) -> dict[str, list[ObstacleAnalysis]]
  ~~~

**Clase Obstacle** (base: sin base explícita). Altura superior y distancia horizontal al nodo, ambas en metros. height_m usa el mismo plano de referencia que ambas antenas. No es la altura relativa al suelo local si éste tiene otra cota. enabled=False excluye del análisis; los tipos solo describen el objeto y no asignan pérdida alguna.

Campos declarados; los heredados conservan el contrato de su base:

- name: str
- obstacle_type: str
- distance_from_node_m: float
- height_m: float
- enabled: bool = True


**Clase ObstacleAnalysis** (base: FresnelClearance). Identidad del obstáculo y métricas de Fresnel; sin campos de pérdida en dB.

Campos declarados; los heredados conservan el contrato de su base:

- name: str
- obstacle_type: str


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.environment import analyze_positions
analysis = analyze_positions({}, frequency_hz=917.5e6,
    node_height_m=1.5, gateway_height_m=15.0)
~~~

### simulator/excess_loss.py

**Propósito:** Calcula P.833 o knife-edge con parámetros explícitos y política contra doble conteo.

**Dependencias internas directas:** simulator.environment → ObstacleAnalysis; simulator.fresnel → _finite_real, _positive, first_fresnel_radius_m

Obstacle no fue extendido: los parámetros vegetales pertenecen a VegetationParameters. El comentario histórico sobre falta de integración no describe al integrador actual.

- **vegetation_attenuation_db**: Aev = Am*(1-exp(-d*gamma/Am)), en dB; d en m y gamma en dB/m. d y gamma son >= 0; Am > 0. gamma=0 implica atenuación cero para toda d. Para gamma>0 crece con la profundidad y tiende a Am (puede alcanzarlo por redondeo de punto flotante). expm1 evita cancelación para profundidades cortas. Los tres parámetros se suministran explícitamente; None no es un valor físico.

  ~~~python
  vegetation_attenuation_db(depth_m: float, gamma_db_per_m: float, max_attenuation_db: float) -> float
  ~~~

- **knife_edge_parameter**: v = h*sqrt(2*(d1+d2)/(lambda*d1*d2)) = sqrt(2)*h/r1. Frecuencia en Hz; distancias en m, positivas. h es altura sobre LOS: admite signo negativo si el borde queda por debajo. v es adimensional. Reutiliza fresnel.py para calcular lambda y r1, sin duplicar sus cálculos.

  ~~~python
  knife_edge_parameter(effective_height_m: float, frequency_hz: float, d1_m: float, d2_m: float) -> float
  ~~~

- **knife_edge_loss_db**: J(v) en dB: 0 para v <= -0.78 (despeje suficiente según este modelo). Para v > -0.78: 6.9 + 20*log10(sqrt((v-0.1)**2+1)+v-0.1). Se usa la identidad log(sqrt(x²+1)+x)=asinh(x), equivalente y estable. El corte corresponde a clearance/r1 >= 0.78/sqrt(2), aproximadamente 0.552; no se confunde con la métrica geométrica independiente de despeje del 60%.

  ~~~python
  knife_edge_loss_db(v: float) -> float
  ~~~

- **calculate_obstacle_excess_loss**: Evalúa un resultado de environment.analyze_path()/analyze_positions(). Usa h=altura_obstáculo-altura_LOS y el r1 ya calculado por fresnel.py. Los obstáculos deshabilitados ya son omitidos por environment. Un radio calculado para otra frecuencia requiere repetir el análisis geométrico. vegetation nunca recibe knife-edge, ni siquiera si cruza LOS. Si d=0 explícito, Aev=0 aunque gamma/Am estén pendientes. En otro caso, cualquier parámetro ausente deja el resultado pendiente. Para otros tipos no se aceptan parámetros vegetales: no se suma un mecanismo adicional por conveniencia numérica.

  ~~~python
  calculate_obstacle_excess_loss(analysis: ObstacleAnalysis, *, vegetation: VegetationParameters | None=None, diffraction_enabled: bool=True, vegetation_enabled: bool=True) -> ExcessLossResult
  ~~~

**Helpers internos:** _nonnegative, _parameter_from_radius. Validación/preparación/coordinación de la API.

**Clase VegetationParameters** (base: sin base explícita). Datos opcionales asociados explícitamente a UN obstáculo vegetation. No modifica Obstacle ni infiere profundidad a partir de su altura o nombre. None significa pendiente de bibliografía específica o calibración de campo.

Campos declarados; los heredados conservan el contrato de su base:

- depth_m: float | None = None
- gamma_db_per_m: float | None = None
- max_attenuation_db: float | None = None


**Clase ExcessLossResult** (base: sin base explícita). Pérdidas en dB y modelo aplicado a un obstáculo. status='not_configured' usa vegetation_loss_db=None y total=None; representa un cálculo pendiente, NO una pérdida física nula. Un mecanismo deshabilitado aporta 0 al cálculo solicitado y se identifica con status='disabled'. Cuando ambas pérdidas son conocidas, total es su suma exacta.

Campos declarados; los heredados conservan el contrato de su base:

- obstacle_name: str
- obstacle_type: str
- diffraction_loss_db: float
- vegetation_loss_db: float | None
- method: str
- status: str
- diffraction_parameter_v: float | None = None
- total_excess_loss_db: float | None = field(init=False)


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.excess_loss import knife_edge_parameter, knife_edge_loss_db
v = knife_edge_parameter(0.0, 917.5e6, 100.0, 100.0)
loss_db = knife_edge_loss_db(v)
~~~

### simulator/fresnel.py

**Propósito:** Calcula onda, radio Fresnel, LOS y despeje; no asigna pérdida.

**Dependencias internas directas:** ninguna.

- **wavelength_m**: lambda = c/f en metros; f debe suministrarse en Hz, no en MHz.

  ~~~python
  wavelength_m(frequency_hz: float) -> float
  ~~~

- **first_fresnel_radius_m**: Radio r1 en metros para un punto interior: d1 > 0 y d2 > 0. d1 y d2 son distancias a los extremos, usando una misma convención. Se evalúa d1*d2/(d1+d2) sin productos o sumas susceptibles de desbordarse.

  ~~~python
  first_fresnel_radius_m(d1_m: float, d2_m: float, frequency_hz: float) -> float
  ~~~

- **los_height_m**: Altura LOS interpolada verticalmente en un punto interior del enlace. Distancias horizontales en metros: 0 < distance_from_node_m < total_distance_m. Los extremos no se admiten en este análisis de obstáculos (radio Fresnel cero).

  ~~~python
  los_height_m(total_distance_m: float, distance_from_node_m: float, node_height_m: float, gateway_height_m: float) -> float
  ~~~

- **analyze_fresnel_clearance**: Despeje vertical del extremo superior de un obstáculo sobre el trayecto. Se supone que el obstáculo ocupa desde el plano de referencia hasta su altura. No se convierte la obstrucción en pérdida ni se infiere recepción de paquetes.

  ~~~python
  analyze_fresnel_clearance(*, total_distance_m: float, distance_from_node_m: float, frequency_hz: float, node_height_m: float, gateway_height_m: float, obstacle_height_m: float, fresnel_clearance_fraction: float=0.6) -> FresnelClearance
  ~~~

**Helpers internos:** _finite_real, _positive, _height, _fraction, _validate_link. Validación/preparación/coordinación de la API.

**Clase FresnelClearance** (base: sin base explícita). Resultado geométrico en metros; clearance_ratio es adimensional. los_intersected incluye el contacto exacto con LOS (clearance <= 0). fresnel_60_clear siempre evalúa 60%, incluso si se solicita otra fracción.

Campos declarados; los heredados conservan el contrato de su base:

- distance_from_node_m: float
- distance_to_gateway_m: float
- los_height_m: float
- obstacle_height_m: float
- fresnel_radius_m: float
- fresnel_60_radius_m: float
- clearance_m: float
- clearance_ratio: float
- fresnel_60_clear: bool
- los_intersected: bool
- fresnel_clearance_fraction: float
- required_clearance_m: float
- meets_clearance_requirement: bool


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.fresnel import first_fresnel_radius_m
radius = first_fresnel_radius_m(100.0, 100.0, 917.5e6)
~~~

### simulator/geometry.py

**Propósito:** Define parcela, gateway y posiciones inmutables; calcula distancias horizontales en metros.

**Dependencias internas directas:** ninguna.

- **distance_to_gateway**: Calcula sqrt((x - x_G)² + (y - y_G)²) en metros, sin redondear.

  ~~~python
  distance_to_gateway(position: Position, gateway: Position=GATEWAY) -> float
  ~~~

- **get_distances**: Devuelve las distancias al gateway en metros, en orden de P1 a P6.

  ~~~python
  get_distances() -> dict[str, float]
  ~~~

**Clase Position** (base: sin base explícita). Posición (x, y) en metros con coordenadas reales finitas.

Campos declarados; los heredados conservan el contrato de su base:

- x_m: float
- y_m: float


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.geometry import get_distances
horizontal = get_distances()
~~~

### simulator/link_geometry.py

**Propósito:** Añade alturas y distancia3D sin modificar las distancias2D originales.

**Dependencias internas directas:** simulator.geometry → GATEWAY, POSITIONS, Position, distance_to_gateway

- **horizontal_distance_m**: Distancia horizontal en metros, exactamente la del módulo geometry.

  ~~~python
  horizontal_distance_m(position: Position, gateway: Position=GATEWAY) -> float
  ~~~

- **distance_3d_m**: sqrt(horizontal² + (altura_gateway - altura_nodo)²), en metros. No hay alturas por defecto: los valores deben medirse o indicarse para pruebas. hypot evita elevar al cuadrado explícitamente números grandes.

  ~~~python
  distance_3d_m(position: Position, gateway: Position=GATEWAY, *, node_height_m: float, gateway_height_m: float) -> float
  ~~~

- **get_position_link_geometry**: P1–P6 en orden: ubicaciones secuenciales de un único nodo físico.

  ~~~python
  get_position_link_geometry(*, node_height_m: float, gateway_height_m: float) -> list[PositionLinkGeometry]
  ~~~

**Helpers internos:** _validate_height, _height_difference. Validación/preparación/coordinación de la API.

**Clase PositionLinkGeometry** (base: sin base explícita). Geometría por posición, en metros; diferencia firmada gateway menos nodo.

Campos declarados; los heredados conservan el contrato de su base:

- position_name: str
- horizontal_distance_m: float
- node_height_m: float
- gateway_height_m: float
- height_difference_m: float
- distance_3d_m: float


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.link_geometry import get_position_link_geometry
links = get_position_link_geometry(node_height_m=1.5, gateway_height_m=15.0)
~~~

### simulator/lora_phy.py

**Propósito:** Valida configuración física y devuelve tiempo de símbolo en segundos/milisegundos; no airtime completo.

**Dependencias internas directas:** ninguna.

- **symbol_duration**: Calcula Ts = 2**SF / BW con BW en Hz, sin redondeo explícito. El resultado ofrece .seconds y .milliseconds. La región, CR y potencia TX no intervienen en esta fórmula de duración de un símbolo.

  ~~~python
  symbol_duration(config: LoRaConfig) -> SymbolDuration
  ~~~

- **compare_symbol_durations**: Devuelve SF7–SF12 en orden ascendente con BW fijo de 125000 Hz. Conserva los valores iniciales de región, CR y potencia TX. Cada resultado permite consultar la duración en segundos y milisegundos.

  ~~~python
  compare_symbol_durations() -> dict[int, SymbolDuration]
  ~~~

**Helpers internos:** _validate_finite_real. Validación/preparación/coordinación de la API.

**Clase LoRaConfig** (base: sin base explícita). Parámetros iniciales, reemplazables al crear otra configuración. region y coding_rate son etiquetas de diseño, por defecto AU915 y 4/5. spreading_factor es un entero adimensional entre 7 y 12. bandwidth_hz se expresa en Hz y debe ser real, finito y positivo. tx_power_dbm se expresa en dBm y debe ser real y finito. Cero y valores negativos son válidos en dBm; no se establece un intervalo arbitrario.

Campos declarados; los heredados conservan el contrato de su base:

- region: str = 'AU915'
- bandwidth_hz: float = 125000.0
- coding_rate: str = '4/5'
- spreading_factor: int = 7
- tx_power_dbm: float = 14.0


**Clase SymbolDuration** (base: sin base explícita). Duración de un símbolo almacenada en segundos (s).

Campos declarados; los heredados conservan el contrato de su base:

- seconds: float

- **SymbolDuration.milliseconds**: Devuelve la duración en milisegundos (1 s = 1000 ms). Firma: milliseconds(self) -> float.

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.lora_phy import LoRaConfig, symbol_duration
ts = symbol_duration(LoRaConfig())
assert ts.milliseconds == 1.024
~~~

### simulator/propagation.py

**Propósito:** Conserva FSPL y añade log-distance; separa propagación y balance de potencia.

**Dependencias internas directas:** simulator.geometry → get_distances; simulator.lora_phy → LoRaConfig

- **fspl**: Devuelve la pérdida ideal en espacio libre en dB. FSPL = 32.44 + 20*log10(d_km) + 20*log10(f_MHz). distance_m se recibe en metros y se convierte a kilómetros. frequency_mhz se recibe en MHz: 917.5 es el valor inicial configurable de referencia del diseño AU915, no una frecuencia obligatoria. Ambas entradas deben ser reales, finitas y mayores que cero.

  ~~~python
  fspl(distance_m: float, frequency_mhz: float=917.5) -> float
  ~~~

- **log_distance_path_loss**: PL(d) = FSPL(d0) + 10*n*log10(d/d0), en dB, sin shadowing. d y d0 en metros, frecuencia en MHz y n adimensional, real, finito y > 0. Se exige d >= d0: no se extrapola el modelo por debajo de su referencia. Para n=2 coincide con FSPL (dentro de la precisión de punto flotante). n=3.5 es un valor bibliográfico inicial, pendiente de contraste de campo.

  ~~~python
  log_distance_path_loss(distance_m: float, frequency_mhz: float=917.5, *, reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> float
  ~~~

- **calculate_path_loss**: Selecciona fspl o log_distance; FSPL conserva el comportamiento previo. d0 y n solo intervienen cuando se selecciona log_distance.

  ~~~python
  calculate_path_loss(distance_m: float, frequency_mhz: float=917.5, *, path_loss_model: str='fspl', reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> float
  ~~~

- **received_power_dbm**: Calcula Pr = Pt + Gt + Gr - Lprop - Lextra, en dBm. Pt se expresa en dBm (inicialmente 14, reutilizado de LoRaConfig). Gt y Gr son las ganancias del nodo y del gateway en dBi. Lprop y Lextra son pérdidas en dB, restadas en el balance. Las ganancias y pérdidas adicionales se proporcionan explícitamente: no se asignan valores definitivos ni se presuponen antenas concretas. Todos los argumentos deben ser números reales finitos.

  ~~~python
  received_power_dbm(*, propagation_loss_db: float, tx_gain_dbi: float, rx_gain_dbi: float, extra_loss_db: float, tx_power_dbm: float=LoRaConfig().tx_power_dbm) -> float
  ~~~

- **get_position_propagation**: Devuelve P1–P6 con FSPL de referencia y pérdida seleccionada separadas. Reutiliza las distancias sin redondear de geometry.get_distances(). Son ubicaciones secuenciales de un solo nodo. Esta función es determinista.

  ~~~python
  get_position_propagation(frequency_mhz: float=917.5, *, path_loss_model: str='fspl', reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> list[PositionPropagation]
  ~~~

**Helpers internos:** _validate_finite_real. Validación/preparación/coordinación de la API.

**Clase PositionPropagation** (base: sin base explícita). Geometría y pérdidas en dB; fspl_db siempre conserva la referencia ideal.

Campos declarados; los heredados conservan el contrato de su base:

- position_name: str
- distance_m: float
- frequency_mhz: float
- fspl_db: float
- path_loss_db: float
- path_loss_model: str


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.propagation import fspl, log_distance_path_loss
baseline_db = fspl(250.0, 917.5)
model_db = log_distance_path_loss(250.0, 917.5, reference_distance_m=1.0, path_loss_exponent=3.5)
~~~

### simulator/realistic_runner.py

**Propósito:** CLI nominal; imprime métricas y exporta paquetes sin aleatoriedad adicional.

**Dependencias internas directas:** simulator.geometry → POSITIONS; simulator.realistic_simulation → RealisticMetrics, RealisticPacket, run_realistic_simulation, summarize_realistic_simulation

- **packets_to_records**: Registros ordenados, timestamp ISO 8601 y números sin redondeo. received y excess_loss_complete permanecen booleanos (CSV: True/False). pending_excess_loss_obstacles es una lista JSON de nombres pendientes; evita presentar la ausencia de parámetros vegetales como pérdida nula medida. Se conservan tanto paquetes recibidos como perdidos.

  ~~~python
  packets_to_records(packets: Iterable[RealisticPacket]) -> list[dict]
  ~~~

- **export_packets_csv**: Escribe CSV UTF-8 con cabecera estable y devuelve la cantidad de filas. Crea carpetas de salida si faltan y reemplaza un CSV existente. Valida los registros antes de abrir el archivo. Separador coma y saltos LF explícitos para exportaciones reproducibles; csv se encarga de escapar texto.

  ~~~python
  export_packets_csv(packets: Iterable[RealisticPacket], output) -> int
  ~~~

- **format_summary**: Tabla de P1–P6 y TOTAL; porcentajes heredados de Metrics, sin recalcular.

  ~~~python
  format_summary(summary: Mapping[str, RealisticMetrics]) -> str
  ~~~

- **main**: Punto de entrada ejecutable; argparse en los módulos CLI.

  ~~~python
  main(argv=None) -> int
  ~~~

**Helpers internos:** _csv_path, _seed. Validación/preparación/coordinación de la API.

**Uso:** comando CLI completo en la guía rápida; elegir salida nueva.

### simulator/realistic_shadowing.py

**Propósito:** Genera componente espacial por posición y series temporales AR(1) independientes por posición.

**Dependencias internas directas:** simulator.geometry → POSITIONS

Subflujos espacial/temporal separados; T[0] estacionario. Cambiar parámetros temporales no cambia los sorteos espaciales.

- **sample_temporal_shadowing_db**: Una realización AR(1) estacionaria en dB para una posición fija. T[k] = rho*T[k-1] + sqrt(1-rho²)*epsilon[k], epsilon ~ N(0, sigma). T[0] es independiente de las innovaciones posteriores y tiene varianza sigma². rho=0 genera muestras independientes; sigma=0 devuelve ceros exactos. Utiliza un generador local y no altera el estado aleatorio global de NumPy.

  ~~~python
  sample_temporal_shadowing_db(temporal_sigma_db: float, temporal_rho: float, *, size: int=96, seed: int | None=None) -> np.ndarray
  ~~~

- **generate_realistic_shadowing**: Devuelve P1–P6 en orden, con 96 muestras por posición por defecto. SeedSequence deriva flujos separados para cada posición y componente. S_p se sortea una sola vez y la serie T_p reinicia en régimen estacionario. Cambiar el número de muestras no cambia S_p ni el prefijo temporal de ninguna posición; cambiar sigma espacial tampoco consume aleatoriedad temporal. Una nueva llamada con la misma configuración y semilla reproduce la lista. Las posiciones son evaluaciones secuenciales de un único nodo físico.

  ~~~python
  generate_realistic_shadowing(config: RealisticShadowingConfig, *, samples_per_position: int=96) -> list[ShadowingSample]
  ~~~

**Helpers internos:** _validate_real, _validate_sigma, _validate_rho, _validate_seed, _validate_size, _sample_ar1. Validación/preparación/coordinación de la API.

**Clase RealisticShadowingConfig** (base: sin base explícita). Sigmas en dB y rho explícitos, sin valores experimentales implícitos. random_seed es una semilla principal; None permite nuevas realizaciones. Los null pendientes de calibración del YAML no son parámetros ejecutables.

Campos declarados; los heredados conservan el contrato de su base:

- spatial_sigma_db: float
- temporal_sigma_db: float
- temporal_rho: float
- random_seed: int | None = None


**Clase ShadowingSample** (base: sin base explícita). Componentes en dB por transmisión; secuencia local comienza en 1.

Campos declarados; los heredados conservan el contrato de su base:

- position: str
- position_sequence: int
- spatial_shadowing_db: float
- temporal_shadowing_db: float
- total_shadowing_db: float = field(init=False)


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.realistic_shadowing import RealisticShadowingConfig, generate_realistic_shadowing
config = RealisticShadowingConfig(4.47, 0.0, 0.0, random_seed=42)
samples = generate_realistic_shadowing(config)
~~~

### simulator/realistic_simulation.py

**Propósito:** Integra el perfil realista independiente y genera576 RealisticPacket y métricas auditables.

**Dependencias internas directas:** simulator.au915 → ChannelSelector, get_uplink_channels; simulator.channel → snr_db, thermal_noise_dbm; simulator.environment → Obstacle, analyze_path; simulator.excess_loss → ExcessLossResult, VegetationParameters, calculate_obstacle_excess_loss; simulator.geometry → POSITIONS; simulator.link_geometry → get_position_link_geometry; simulator.lora_phy → LoRaConfig; simulator.propagation → log_distance_path_loss, received_power_dbm; simulator.realistic_shadowing → RealisticShadowingConfig, generate_realistic_shadowing; simulator.reception → ReceptionThresholds, evaluate_reception; simulator.simulation → Metrics

- **load_realistic_profile**: Carga YAML seguro; no completa parámetros científicos ausentes.

  ~~~python
  load_realistic_profile(config_path=DEFAULT_PROFILE_PATH) -> dict
  ~~~

- **run_realistic_simulation**: Genera 96 uplinks por posición, cada 15 min durante 6 días consecutivos. Todos los argumentos científicos None usan el YAML; si siguen ausentes/null, fallan de forma explícita. Ruido, n, d0 y radio siempre proceden del YAML. reception opcional usa receiver_sensitivity_dbm/snr_threshold_db para el SF seleccionado; link_budget opcional usa tx_gain_dbi/rx_gain_dbi/extra_loss_db. seed explícita domina ambas fuentes aleatorias y deriva ramas separadas. Sin argumento seed, realistic_shadowing.random_seed es la semilla principal; au915.random_seed, si no es null, selecciona un flujo de canales independiente. None en ambas permite realizaciones nuevas. Mismos datos y semillas enteras reproducen todos los resultados. Timestamps con zona avanzan en UTC.

  ~~~python
  run_realistic_simulation(*, start_time: datetime, node_id: str, config_path=DEFAULT_PROFILE_PATH, node_height_m=None, gateway_height_m=None, spatial_sigma_db=None, temporal_sigma_db=None, temporal_rho=None, receiver_sensitivity_dbm=None, snr_threshold_db=None, tx_gain_dbi=None, rx_gain_dbi=None, extra_loss_db=None, seed: int | None=None, combine_excess_losses: bool=False) -> list[RealisticPacket]
  ~~~

- **calculate_realistic_metrics**: No modifica resultados ni evalúa el objetivo como condición de simulación.

  ~~~python
  calculate_realistic_metrics(packets: Iterable[RealisticPacket]) -> RealisticMetrics
  ~~~

- **summarize_realistic_simulation**: Devuelve P1–P6 y TOTAL; admite iteradores de una sola pasada.

  ~~~python
  summarize_realistic_simulation(packets: Iterable[RealisticPacket]) -> dict[str, RealisticMetrics]
  ~~~

**Helpers internos:** _mapping, _required, _finite, _obstacles_by_position. Validación/preparación/coordinación de la API.

**Clase RealisticPacket** (base: sin base explícita). Mensaje generado, recibido o perdido; SI para m/Hz, potencias dBm y pérdidas dB. excess_loss_db suma solo pérdidas conocidas aplicadas. Si excess_loss_complete=False, consultar excess_loss_results: None significa pérdida no evaluada, NO evidencia de ausencia de atenuación.

Campos declarados; los heredados conservan el contrato de su base:

- node_id: str
- position: str
- sequence: int
- position_sequence: int
- timestamp: datetime
- horizontal_distance_m: float
- distance_3d_m: float
- node_height_m: float
- gateway_height_m: float
- channel_index: int
- frequency_mhz: float
- bandwidth_hz: float
- spreading_factor: int
- tx_power_dbm: float
- path_loss_model: str
- path_loss_db: float
- spatial_shadowing_db: float
- temporal_shadowing_db: float
- total_shadowing_db: float
- excess_loss_db: float
- rssi_dbm: float
- noise_dbm: float
- snr_db: float
- receiver_sensitivity_dbm: float
- snr_threshold_db: float
- received: bool
- deterministic_power_dbm: float
- rssi_margin_db: float
- snr_margin_db: float
- tx_gain_dbi: float
- rx_gain_dbi: float
- extra_loss_db: float
- excess_loss_complete: bool
- excess_loss_results: tuple[ExcessLossResult, ...]


**Clase RealisticMetrics** (base: Metrics). Estadísticas sobre TODOS los uplinks, incluidos los perdidos por radio. Hereda conteos/PDR/pérdida de Metrics; sin mensajes, porcentajes y estadísticas son None. incomplete_excess_loss_packets identifica balances incompletos.

Campos declarados; los heredados conservan el contrato de su base:

- rssi_mean_dbm: float | None
- rssi_min_dbm: float | None
- rssi_max_dbm: float | None
- snr_mean_db: float | None
- snr_min_db: float | None
- snr_max_db: float | None
- incomplete_excess_loss_packets: int


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from datetime import datetime
from simulator.realistic_simulation import run_realistic_simulation, summarize_realistic_simulation
packets = run_realistic_simulation(start_time=datetime(2026, 10, 18),
    node_id='NODE-REALISTIC-01', seed=42)
summary = summarize_realistic_simulation(packets)
~~~

### simulator/reception.py

**Propósito:** Decide recepción mediante umbrales configurables y calcula márgenes sin pérdida artificial.

**Dependencias internas directas:** simulator.channel → get_position_channel; simulator.lora_phy → LoRaConfig

- **evaluate_reception**: Recibe si RSSI >= sensibilidad Y SNR >= umbral SNR, incluida la igualdad. Los dos umbrales son obligatorios y deben corresponder al SF suministrado. Esta función no infiere sensibilidad ni umbral a partir del SF.

  ~~~python
  evaluate_reception(*, rssi_dbm: float, snr_db: float, spreading_factor: int, receiver_sensitivity_dbm: float, snr_threshold_db: float) -> ReceptionResult
  ~~~

- **get_position_reception**: Evalúa una condición de recepción por posición P1–P6, en ese orden. Selecciona sensibilidad y umbral desde thresholds_by_sf usando el SF de LoRaConfig (SF7 inicialmente). channel calcula distancia, FSPL, RSSI y SNR. El generador aleatorio y la semilla pertenecen exclusivamente a channel; la decisión de recepción no añade aleatoriedad.

  ~~~python
  get_position_reception(*, thresholds_by_sf: Mapping[int, ReceptionThresholds], sigma_db: float, noise_figure_db: float, tx_gain_dbi: float, rx_gain_dbi: float, extra_loss_db: float, lora_config: LoRaConfig | None=None, frequency_mhz: float=917.5, seed: int | None=None, path_loss_model: str='fspl', reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> list[PositionReception]
  ~~~

**Helpers internos:** _validate_finite_real, _thresholds_for_sf. Validación/preparación/coordinación de la API.

**Clase ReceptionThresholds** (base: sin base explícita). Parámetros explícitos para un SF: sensibilidad en dBm y umbral en dB. Una tabla puede representarse como dict[int, ReceptionThresholds], con claves 7, 8, 9, 10, 11 y 12. Puede contener solo los SF disponibles. No se supone que esta tabla siga siendo válida si cambia el hardware, BW u otra condición para la que se caracterizaron los umbrales.

Campos declarados; los heredados conservan el contrato de su base:

- receiver_sensitivity_dbm: float
- snr_threshold_db: float


**Clase ReceptionResult** (base: sin base explícita). Entradas y decisión: potencias en dBm, SNR y márgenes en dB, SF entero. Los campos derivados se calculan automáticamente para mantener coherencia entre los valores de entrada, los márgenes y el estado de recepción.

Campos declarados; los heredados conservan el contrato de su base:

- rssi_dbm: float
- snr_db: float
- spreading_factor: int
- receiver_sensitivity_dbm: float
- snr_threshold_db: float
- rssi_margin_db: float = field(init=False)
- snr_margin_db: float = field(init=False)
- received: bool = field(init=False)


**Clase PositionReception** (base: ReceptionResult). Resultado de recepción con nombre, distancia en m y FSPL en dB.

Campos declarados; los heredados conservan el contrato de su base:

- position_name: str
- distance_m: float
- fspl_db: float
- path_loss_db: float
- path_loss_model: str


**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from simulator.reception import evaluate_reception
result = evaluate_reception(rssi_dbm=-110, snr_db=-5, spreading_factor=7,
    receiver_sensitivity_dbm=-120, snr_threshold_db=-7.5)  # demostración
~~~

### simulator/sensitivity_runner.py

**Propósito:** Barrido de extra_loss_db con entradas aleatorias comunes; exporta resúmenes.

**Dependencias internas directas:** simulator.geometry → POSITIONS; simulator.realistic_simulation → DEFAULT_PROFILE_PATH, load_realistic_profile, run_realistic_simulation, summarize_realistic_simulation

- **meets_pdr_target**: Criterio posterior PDR >= 95 %, sin redondear; None no acredita el objetivo.

  ~~~python
  meets_pdr_target(pdr_percent: float | None) -> bool
  ~~~

- **run_sensitivity_analysis**: Devuelve siete filas (P1–P6, TOTAL) por pérdida, en el orden solicitado. losses expresa atenuación controlada no negativa en dB. Se valida toda la lista antes de simular. Cada corrida reinicia exactamente las mismas semillas. Si no hay semilla explícita ni principal en YAML, se rechaza el barrido para evitar comparar realizaciones aleatorias diferentes. Nunca escribe perfiles.

  ~~~python
  run_sensitivity_analysis(*, start_time: datetime, node_id: str, losses, config_path=DEFAULT_PROFILE_PATH, seed: int | None=None) -> list[dict]
  ~~~

- **export_summary_csv**: Crea un CSV UTF-8 nuevo, sin redondeo y sin sobrescribir salidas previas. Una fila por pérdida/posición. incomplete_excess_loss_packets conserva el aviso del modelo cuando faltan parámetros de obstáculos/vegetación.

  ~~~python
  export_summary_csv(rows, output) -> int
  ~~~

- **format_summary**: Tabla legible; el redondeo afecta únicamente a la consola.

  ~~~python
  format_summary(rows) -> str
  ~~~

- **main**: Punto de entrada ejecutable; argparse en los módulos CLI.

  ~~~python
  main(argv=None) -> int
  ~~~

**Helpers internos:** _nonnegative_finite, _new_csv_path. Validación/preparación/coordinación de la API.

**Uso:** comando CLI completo en la guía rápida; elegir salida nueva.

### simulator/simulation.py

**Propósito:** Genera experimento secuencial general, sensores sintéticos opcionales y métricas.

**Dependencias internas directas:** simulator.channel → sample_shadowing_db, snr_db, thermal_noise_dbm; simulator.geometry → POSITIONS; simulator.lora_phy → LoRaConfig; simulator.reception → ReceptionThresholds, evaluate_reception, get_position_reception

Packet conserva pérdidas/márgenes. SyntheticSensorConfig exige rangos explícitos: humedad0–100%, temperatura finita y ordenada. Datetime aware avanza en UTC y conserva la zona original. La ventana temporal es semiabierta.

- **run_simulation**: Genera los mensajes ordenados cronológicamente de P1 a P6. La duración corresponde a CADA posición. Si no es múltiplo del intervalo, se incluyen solo transmisiones estrictamente anteriores al fin de ventana. Para fechas con zona, los intervalos se calculan en UTC y los timestamps conservan la zona original: cada día de experimento dura 24 horas reales. La misma configuración y semilla entera reproduce los resultados. Los sensores usan una secuencia separada: activarlos no cambia el canal. Los parámetros científicos pendientes se suministran explícitamente.

  ~~~python
  run_simulation(*, start_time: datetime, node_id: str, thresholds_by_sf: Mapping[int, ReceptionThresholds], sigma_db: float, noise_figure_db: float, tx_gain_dbi: float, rx_gain_dbi: float, extra_loss_db: float, duration_hours: float=24.0, interval_minutes: float=15.0, lora_config: LoRaConfig | None=None, frequency_mhz: float=917.5, seed: int | None=None, sensor_config: SyntheticSensorConfig | None=None, path_loss_model: str='fspl', reference_distance_m: float=1.0, path_loss_exponent: float=3.5) -> list[Packet]
  ~~~

- **calculate_metrics**: Calcula métricas sobre todos los mensajes suministrados, incluidos los perdidos.

  ~~~python
  calculate_metrics(packets: Iterable[Packet]) -> Metrics
  ~~~

- **summarize_simulation**: Devuelve P1–P6 y TOTAL con conteos, PDR (%) y pérdida (%). Admite iteradores de una sola pasada. Una posición sin mensajes tiene conteos cero y porcentajes None; no se inventa un PDR para un denominador cero.

  ~~~python
  summarize_simulation(packets: Iterable[Packet]) -> dict[str, Metrics]
  ~~~

- **meets_loss_target**: Evalúa pérdida < objetivo, estrictamente; no cambia los resultados.

  ~~~python
  meets_loss_target(loss_percent: float, target_percent: float=5.0) -> bool
  ~~~

- **run_simulation_from_yaml**: Carga el escenario YAML explícitamente y genera sus 576 paquetes. La API run_simulation() conserva FSPL por defecto para compatibilidad. Esta entrada usa el modelo indicado en YAML, sin importar parámetros implícitamente al cargar los módulos. PyYAML se necesita solo para leer YAML. Una semilla explícita sustituye random_seed; None utiliza el valor del YAML. La fecha inicial y el identificador del nodo siempre los elige el llamador.

  ~~~python
  run_simulation_from_yaml(*, start_time: datetime, node_id: str, config_path='config/simulation.yaml', seed: int | None=None) -> list[Packet]
  ~~~

**Helpers internos:** _validate_finite_real, _positive_timedelta. Validación/preparación/coordinación de la API.

**Clase SyntheticSensorConfig** (base: sin base explícita). Rangos explícitos para datos de prueba, NO para predicción agronómica. Humedad en porcentaje [0, 100] y temperatura en grados Celsius. Cada rango es (mínimo, máximo). No se asignan rangos predeterminados: el usuario elige valores de prueba adecuados para su flujo de software. El muestreo uniforme no representa procesos del suelo ni del cultivo.

Campos declarados; los heredados conservan el contrato de su base:

- moisture_range_percent: tuple[float, float]
- temperature_range_c: tuple[float, float]


**Clase Packet** (base: sin base explícita). Un mensaje generado, conservado tanto si se recibe como si se pierde. sequence es global; position_sequence reinicia en cada posición. Los campos de enlace adicionales permiten auditar la decisión de recepción. Los sensores, cuando están presentes, son exclusivamente sintéticos.

Campos declarados; los heredados conservan el contrato de su base:

- node_id: str
- position: str
- sequence: int
- position_sequence: int
- timestamp: datetime
- distance_m: float
- spreading_factor: int
- tx_power_dbm: float
- rssi_dbm: float
- snr_db: float
- received: bool
- frequency_mhz: float
- fspl_db: float
- deterministic_power_dbm: float
- shadowing_db: float
- noise_dbm: float
- receiver_sensitivity_dbm: float
- snr_threshold_db: float
- rssi_margin_db: float
- snr_margin_db: float
- soil_moisture_percent: float | None = None
- soil_temperature_c: float | None = None
- path_loss_db: float | None = None
- path_loss_model: str = 'fspl'


**Clase Metrics** (base: sin base explícita). Conteos y porcentajes de 0 a 100; sin mensajes, porcentajes indefinidos (None).

Campos declarados; los heredados conservan el contrato de su base:

- sent: int
- received: int

- **Metrics.lost**: Propiedad entera: sent menos received. Firma: lost(self) -> int.
- **Metrics.pdr_percent**: Propiedad: porcentaje received/sent*100; None si sent es cero. Firma: pdr_percent(self) -> float | None.
- **Metrics.loss_percent**: Propiedad: porcentaje lost/sent*100; None si sent es cero. Firma: loss_percent(self) -> float | None.

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from datetime import datetime
from simulator.simulation import run_simulation_from_yaml
packets = run_simulation_from_yaml(start_time=datetime(2026, 10, 18),
    node_id='NODE-GENERAL-01', seed=42)  # perfil general, NO baseline GUI
~~~

### telemetry/__init__.py

**Propósito:** Validaciones compartidas y conexión Paho _MQTTConnection; inicializador con lógica efectiva.

**Dependencias internas directas:** ninguna.

- **validate_text**: Valida texto no vacío, sin NUL y codificable UTF-8. Devuelve None o lanza excepción.

  ~~~python
  validate_text(name: str, value: str) -> None
  ~~~

- **validate_seconds**: Valida duración numérica finita positiva en segundos; allow_zero permite cero. Devuelve None o lanza excepción.

  ~~~python
  validate_seconds(name: str, value: float, *, allow_zero: bool=False) -> None
  ~~~

- **validate_topic**: Valida texto/límite UTF-8 y comodines según publicación o suscripción. Devuelve None o lanza excepción.

  ~~~python
  validate_topic(topic: str, *, subscription: bool=False) -> None
  ~~~

**Clase _MQTTConnection** (base: sin base explícita). Conexión con loop de Paho, confirmación del broker y cierre en contexto. El cliente puede inyectarse para pruebas sin sockets. Las instancias se controlan desde el hilo principal; los callbacks los ejecuta Paho.

Estado/atributos de instancia detectados: _active, _connected, _connection_error, _ready, client, host, port, qos, timeout_seconds. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **_MQTTConnection.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, *, host, port, qos, timeout_seconds, client=None).
- **_MQTTConnection.connect**: Espera CONNACK; el subscriber espera también SUBACK. Firma: connect(self).
- **_MQTTConnection.disconnect**: Cierra la conexión y detiene el hilo de red, también tras un error. Firma: disconnect(self).
- **_MQTTConnection.__enter__**: Conecta y devuelve la propia conexión lista. Firma: __enter__(self).
- **_MQTTConnection.__exit__**: Desconecta y detiene el loop de red; no suprime excepciones. Firma: __exit__(self, exc_type, exc_value, traceback).


### telemetry/database.py

**Propósito:** Valida eventos, deduplica, conserva SQLite y expone consultas protegidas entre hilos.

**Dependencias internas directas:** ninguna.

Para auditar la base existente se utilizó sqlite3 mode=ro, no el constructor de esta clase, que inicializa tabla/índice.

- **validate_message**: Valida los campos conocidos y devuelve una copia lista para SQLite. Exige los seis campos NOT NULL. Los campos numéricos opcionales ausentes se convierten a NULL. Campos adicionales del JSON se ignoran. timestamp conserva exactamente su texto ISO 8601 para deduplicación.

  ~~~python
  validate_message(message: dict) -> dict
  ~~~

**Helpers internos:** _text. Validación/preparación/coordinación de la API.

**Clase TelemetryDatabase** (base: sin base explícita). Conexión inicializada automáticamente y utilizable como context manager. La ruta por defecto es data/telemetry.db, relativa al directorio de ejecución. Un bloqueo serializa TODO acceso a la conexión compartida con el hilo MQTT. Cada inserción se confirma en su propia transacción antes de devolver éxito.

Estado/atributos de instancia detectados: _closed, _connection, _lock, path. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **TelemetryDatabase.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, path=DEFAULT_DATABASE_PATH).
- **TelemetryDatabase.create_table**: Añade únicamente telemetry y su índice; nunca reconstruye otras tablas. Si una tabla telemetry preexistente tiene esquema incompatible o duplicados históricos, falla sin borrarlos ni migrarlos automáticamente. Firma: create_table(self) -> None.
- **TelemetryDatabase.insert_message**: Inserta y confirma; True indica fila nueva, False indica duplicado. received_at corresponde al procesamiento, no al timestamp simulado. Por defecto se genera en UTC. El caller puede suministrar un datetime. El topic y received_at del JSON no sustituyen estos metadatos locales. Firma: insert_message(self, message: dict, *, mqtt_topic=None, received_at=None) -> bool.
- **TelemetryDatabase.count_records**: Devuelve total de filas. Firma: count_records(self) -> int.
- **TelemetryDatabase.get_records_by_position**: Devuelve diccionarios ordenados por id mediante consulta parametrizada. Firma: get_records_by_position(self, position: str) -> list[dict].
- **TelemetryDatabase.get_last_record**: Devuelve la última fila insertada (por id), no por fecha simulada. Firma: get_last_record(self) -> dict | None.
- **TelemetryDatabase.close**: Cierra recursos de manera idempotente. Firma: close(self) -> None.
- **TelemetryDatabase.__enter__**: Comprueba conexión abierta y devuelve la propia base. Firma: __enter__(self).
- **TelemetryDatabase.__exit__**: Cierra la conexión; no suprime excepciones. Firma: __exit__(self, exc_type, exc_value, traceback).

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from telemetry.database import TelemetryDatabase
# Ejemplo que CREARÍA una base nueva; no ejecutado en esta auditoría.
with TelemetryDatabase('data/ejemplo_documentacion.db') as db:
    count = db.count_records()
~~~

### telemetry/mqtt_publisher.py

**Propósito:** Serializa Packet y publica con Paho; CLI delega a run_simulation.

**Dependencias internas directas:** simulator.lora_phy → LoRaConfig; simulator.reception → ReceptionThresholds; simulator.simulation → Packet, SyntheticSensorConfig, run_simulation; telemetry → _MQTTConnection, validate_seconds, validate_text, validate_topic

- **build_topic**: Construye application/simulation/device/{device_id}/event/up.

  ~~~python
  build_topic(device_id: str='0000000000000001') -> str
  ~~~

- **serialize_packet**: Serializa todos los campos de Packet en JSON estricto UTF-8. timestamp usa ISO 8601, preservando la zona si existe. Los sensores ausentes se expresan como null. Rechaza NaN, infinito y objetos no serializables.

  ~~~python
  serialize_packet(packet: Packet) -> bytes
  ~~~

- **main**: Punto de entrada ejecutable; argparse en los módulos CLI.

  ~~~python
  main(argv=None) -> int
  ~~~

**Clase MQTTPublisher** (base: _MQTTConnection). Serializa Packet y publica con Paho; CLI delega a run_simulation.

Estado/atributos de instancia detectados: topic. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **MQTTPublisher.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, *, host='127.0.0.1', port=1883, device_id='0000000000000001', topic=None, qos=0, timeout_seconds=10.0, client=None).
- **MQTTPublisher.publish_packet**: Publica sin retain y espera el envío; devuelve el ID de mensaje MQTT. Con QoS 0, completar el envío no confirma recepción por el subscriber. Un error MQTT se propaga y nunca cambia Packet.received. Firma: publish_packet(self, packet: Packet) -> int.
- **MQTTPublisher.publish_packets**: Publica en orden y devuelve el número de envíos completados. delay_seconds solo separa publicaciones reales; por defecto no espera. Ante un error se detiene y lo propaga; los envíos previos ya realizados no se revierten ni se oculta el fallo como una pérdida de radio. Firma: publish_packets(self, packets: Iterable[Packet], *, delay_seconds=0) -> int.

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from telemetry.mqtt_publisher import build_topic
print(build_topic('0000000000000001'))
~~~

### telemetry/mqtt_subscriber.py

**Propósito:** Recibe JSON UTF-8 y entrega callback; SQLite/límite de mensajes opcionales.

**Dependencias internas directas:** telemetry → _MQTTConnection, validate_topic; telemetry.database → DEFAULT_DATABASE_PATH, TelemetryDatabase

- **decode_payload**: Exige UTF-8 válido y un objeto JSON, no listas ni valores escalares. Rechaza JSON corrupto, claves duplicadas y valores NaN/infinito incluso dentro de estructuras anidadas. No exige el esquema Packet para admitir otros objetos JSON compatibles con el topic de suscripción.

  ~~~python
  decode_payload(payload: bytes) -> dict
  ~~~

- **main**: Punto de entrada ejecutable; argparse en los módulos CLI.

  ~~~python
  main(argv=None) -> int
  ~~~

**Helpers internos:** _reject_constant, _unique_object. Validación/preparación/coordinación de la API.

**Clase MQTTSubscriber** (base: _MQTTConnection). Recibe JSON UTF-8 y entrega callback; SQLite/límite de mensajes opcionales.

Estado/atributos de instancia detectados: _processing_lock, callback, completed, database, last_error, max_messages, processed_count, topic. Recursos, entradas, resultados o coordinación según el propósito de la clase.

- **MQTTSubscriber.__init__**: Construye el objeto, sus entradas y recursos. Firma: __init__(self, callback: Callable[[dict], None], *, host='127.0.0.1', port=1883, topic=DEFAULT_TOPIC, qos=0, timeout_seconds=10.0, client=None, database: TelemetryDatabase | None=None, max_messages: int | None=None).
- **MQTTSubscriber.process_payload**: Decodifica, valida/guarda y confirma mediante callback(dict). Solo los mensajes procesados correctamente cuentan para el límite. Los duplicados válidos cuentan como procesados, aunque no añadan filas. Tras alcanzar el máximo se ignoran eventos adicionales. No es un ACK de radio. Sin SQLite se conserva el comportamiento JSON genérico. Firma: process_payload(self, payload: bytes, *, mqtt_topic=None) -> dict | None.

**Ejemplo ilustrativo** (no ejecutado para generar resultados de esta documentación):

~~~python
from telemetry.mqtt_subscriber import decode_payload
message = decode_payload(b'{"received": true}')  # JSON genérico; insuficiente para SQLite
~~~

## 11. Pruebas: inventario completo

22 archivos test_*.py; parametrizaciones amplían funciones a1512 casos. MQTT usa mocks/inyección, SQLite bases temporales; GUI no automatiza el mainloop completo ni un dashboard externo.

| Archivo | Módulo probado | Qué valida | Tipo |
|---|---|---|---|
| tests/test_au915.py | simulator.au915 | Define canales AU915 válidos y selección aleatoria persistente o round-robin. | Unitaria/validación; reproducibilidad |
| tests/test_channel.py | simulator.channel, simulator.geometry, simulator.lora_phy, simulator.propagation | Genera shadowing independiente general y calcula ruido/SNR; no decide recepción. | Unitaria/validación; integración; reproducibilidad |
| tests/test_database.py | telemetry.database, telemetry, telemetry.mqtt_subscriber | Valida eventos, deduplica, conserva SQLite y expone consultas protegidas entre hilos. | Unitaria/validación; SQLite temporal/MQTT |
| tests/test_environment.py | simulator.environment, simulator.fresnel, simulator.geometry | Asocia obstáculos descriptivos por posición y reutiliza Fresnel. | Unitaria/validación; integración |
| tests/test_excess_loss.py | simulator.environment, simulator.fresnel, simulator.excess_loss | Calcula P.833 o knife-edge con parámetros explícitos y política contra doble conteo. | Unitaria/validación; integración |
| tests/test_fresnel.py | simulator.fresnel | Calcula onda, radio Fresnel, LOS y despeje; no asigna pérdida. | Unitaria/validación |
| tests/test_geometry.py | simulator.geometry | Define parcela, gateway y posiciones inmutables; calcula distancias horizontales en metros. | Unitaria/validación |
| tests/test_gui_lifecycle.py | gui | Cierre, Ctrl+C, timers y callbacks. | Unitaria/validación; integración |
| tests/test_gui_scenarios.py | gui, simulator, simulator.lora_phy, simulator.reception, gui.app | Dos escenarios, separación, comparación y exportación. | Unitaria/validación; integración; CSV |
| tests/test_gui_services.py | gui, simulator.realistic_simulation, simulator.sensitivity_runner | Delegación, entradas, CSV, pytest y cancelación. | Unitaria/validación; integración; reproducibilidad; CSV |
| tests/test_link_geometry.py | simulator.geometry, simulator.link_geometry | Añade alturas y distancia3D sin modificar las distancias2D originales. | Unitaria/validación |
| tests/test_log_distance.py | simulator.channel, simulator.geometry, simulator.propagation, simulator.reception, simulator.simulation, telemetry.mqtt_publisher | n/d0/f, referencia FSPL, integración y YAML. | Unitaria/validación; integración; reproducibilidad |
| tests/test_lora_phy.py | simulator.lora_phy | Valida configuración física y devuelve tiempo de símbolo en segundos/milisegundos; no airtime completo. | Unitaria/validación |
| tests/test_mqtt_publisher.py | simulator.reception, simulator.simulation, telemetry, telemetry.mqtt_publisher, simulator.propagation | Serializa Packet y publica con Paho; CLI delega a run_simulation. | Unitaria/validación; MQTT simulado |
| tests/test_mqtt_subscriber.py | telemetry, telemetry.mqtt_subscriber | Recibe JSON UTF-8 y entrega callback; SQLite/límite de mensajes opcionales. | Unitaria/validación; MQTT simulado |
| tests/test_propagation.py | simulator.geometry, simulator.lora_phy, simulator.propagation | Conserva FSPL y añade log-distance; separa propagación y balance de potencia. | Unitaria/validación |
| tests/test_realistic_runner.py | simulator, simulator.excess_loss, simulator.realistic_simulation | CLI nominal; imprime métricas y exporta paquetes sin aleatoriedad adicional. | Unitaria/validación; integración; reproducibilidad; CSV |
| tests/test_realistic_shadowing.py | simulator.geometry, simulator.realistic_shadowing | Genera componente espacial por posición y series temporales AR(1) independientes por posición. | Unitaria/validación; reproducibilidad |
| tests/test_realistic_simulation.py | simulator, simulator.au915, simulator.environment, simulator.excess_loss, simulator.geometry, simulator.realistic_simulation, simulator.simulation | Integra el perfil realista independiente y genera576 RealisticPacket y métricas auditables. | Unitaria/validación; integración; reproducibilidad |
| tests/test_reception.py | simulator.channel, simulator.lora_phy, simulator.reception | Decide recepción mediante umbrales configurables y calcula márgenes sin pérdida artificial. | Unitaria/validación; integración; reproducibilidad |
| tests/test_sensitivity_runner.py | simulator, simulator.realistic_simulation | Barrido de extra_loss_db con entradas aleatorias comunes; exporta resúmenes. | Unitaria/validación; integración; reproducibilidad; CSV |
| tests/test_simulation.py | simulator.channel, simulator.lora_phy, simulator.reception, simulator.simulation | Genera experimento secuencial general, sensores sintéticos opcionales y métricas. | Unitaria/validación; integración; reproducibilidad |

### tests/__init__.py

Inicializador vacío, sin funciones/clases/casos. Permite organizar importaciones del paquete.

### tests/test_au915.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_initial_block_frequencies_and_bandwidth
- test_associated_500khz_channel_is_separate_and_disabled
- test_configurable_uplink_channels
- test_seed_reproduces_entire_sequence
- test_selector_keeps_rng_state_across_transmissions
- test_round_robin_wraps_in_configured_order
- test_disabled_channels_are_never_selected
- test_one_enabled_channel_and_zero_selections
- test_selector_requires_enabled_channels
- test_builder_rejects_empty_channels
- test_rejects_out_of_range_channel
- test_rejects_invalid_channel_index_type
- test_selector_requires_channel_objects
- test_rejects_duplicates
- test_rejects_invalid_radio_values
- test_rejects_invalid_radio_types
- test_channel_parameters_must_match_au915_index
- test_enabled_must_be_boolean
- test_channels_are_immutable
- test_rejects_unknown_selection_mode
- test_rejects_invalid_seed
- test_rejects_invalid_count
- test_realistic_yaml_contains_explicit_initial_parameters

**Ejecución aislada:** pytest -q tests/test_au915.py --basetemp=.\.pytest_tmp

### tests/test_channel.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_zero_sigma_preserves_exact_deterministic_power
- test_same_seed_reproduces_shadowing_and_rssi
- test_different_seeds_can_produce_different_samples
- test_shadowing_mean_and_standard_deviation_for_large_sample
- test_optional_seed
- test_known_thermal_noise
- test_noise_figure_and_bandwidth_are_configurable
- test_known_snr
- test_integration_with_all_six_positions
- test_integration_reproducibility_and_separate_draws
- test_integration_with_zero_sigma
- test_integration_reuses_configurable_lora_bandwidth_and_power
- test_integration_frequency_is_configurable
- test_rejects_nonpositive_bandwidth
- test_rejects_negative_sigma
- test_rejects_nonfinite_numbers
- test_rejects_invalid_numeric_types
- test_integration_rejects_invalid_parameters
- test_rejects_invalid_seed_types
- test_rejects_negative_seed
- test_rejects_nonpositive_sample_size
- test_rejects_invalid_sample_size_types
- test_rejects_invalid_lora_config

**Ejecución aislada:** pytest -q tests/test_channel.py --basetemp=.\.pytest_tmp

### tests/test_database.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_table_schema_and_empty_queries
- test_insert_read_all_fields_and_processing_metadata
- test_received_is_stored_as_integer
- test_missing_optional_values_become_null
- test_sensor_values_preserved
- test_duplicate_keeps_original_row_and_metadata
- test_distinct_identity_can_be_stored
- test_total_by_position_and_last_inserted
- test_persistence_close_and_reopen
- test_default_path_only_under_temporary_working_directory
- test_existing_unrelated_table_and_rows_preserved
- test_incompatible_existing_telemetry_not_destroyed
- test_historical_duplicates_are_not_deleted_automatically
- test_missing_required_fields_rejected
- test_nonfinite_numeric_payload_rejected
- test_invalid_payload_field_rejected_without_writes
- test_payload_must_be_dictionary
- test_metadata_is_local_not_taken_from_json
- test_parameterized_queries_preserve_sql_looking_values
- test_connection_safe_across_threads_and_duplicate_race
- test_callback_confirms_after_commit_and_keeps_actual_topic
- test_invalid_json_or_schema_does_not_count_and_next_message_works
- test_duplicate_messages_count_toward_limit_without_duplicate_rows
- test_576_messages_are_persisted_and_limit_blocks_extra_event
- test_write_failure_is_not_confirmed
- test_callback_failure_can_retry_idempotently
- test_invalid_max_messages
- test_cli_max_messages_commits_and_closes_mqtt_before_database
- test_cli_connect_error_closes_database
- test_cli_invalid_limit_does_not_create_database

**Fixtures/helpers:** message, database, make_client. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_database.py --basetemp=.\.pytest_tmp

### tests/test_environment.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_supported_types_are_descriptive_only
- test_results_preserve_order_and_include_blocked_obstacle
- test_disabled_obstacles_are_ignored_even_outside_current_link
- test_obstacles_are_independent_per_position
- test_each_position_uses_its_own_distance
- test_configurable_clearance_fraction_passes_through
- test_enabled_obstacle_outside_link_is_rejected
- test_obstacle_rejects_invalid_numeric_values
- test_obstacle_distance_must_be_positive
- test_height_zero_is_valid_negative_height_is_rejected
- test_rejects_invalid_obstacle_metadata
- test_even_empty_paths_validate_link
- test_rejects_invalid_obstacle_collections
- test_rejects_invalid_position_map
- test_realistic_yaml_has_no_invented_obstacles

**Fixtures/helpers:** link. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_environment.py --basetemp=.\.pytest_tmp

### tests/test_excess_loss.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_zero_depth_and_zero_gamma
- test_known_vegetation_attenuation
- test_vegetation_grows_and_saturates_at_am
- test_vegetation_short_path_precision_and_large_finite_values
- test_rejects_invalid_vegetation_ranges
- test_rejects_vegetation_nonfinite_and_invalid_types
- test_direct_vegetation_formula_requires_numbers
- test_known_v_sign_and_fresnel_identity
- test_v_depends_on_frequency_and_distances
- test_known_knife_edge_loss
- test_knife_edge_stable_form_matches_requested_equation
- test_higher_v_increases_loss
- test_sufficient_clearance_returns_zero
- test_very_large_v_remains_finite
- test_rejects_invalid_v_inputs
- test_v_requires_positive_distances_and_frequency
- test_rejects_invalid_v_for_loss
- test_environment_geometry_controls_diffraction_not_type
- test_geometry_based_v_matches_standalone_calculation
- test_vegetation_uses_only_p833_even_when_above_los
- test_missing_vegetation_parameters_stay_pending
- test_explicit_zero_depth_needs_no_invented_coefficients
- test_rejects_accidental_combination_on_same_obstacle
- test_models_can_be_disabled_explicitly
- test_enabled_flags_require_boolean
- test_invalid_integration_types
- test_six_position_environment_results_can_be_evaluated_individually
- test_disabled_obstacles_remain_excluded_by_environment
- test_yaml_keeps_vegetation_coefficients_pending

**Fixtures/helpers:** geometry. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_excess_loss.py --basetemp=.\.pytest_tmp

### tests/test_fresnel.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_known_wavelength
- test_known_fresnel_radius
- test_radius_maximum_at_midpoint_and_symmetry
- test_los_with_equal_heights
- test_los_interpolation_for_sloping_link
- test_clearance_and_los_are_separate_metrics
- test_custom_fraction_preserves_fixed_sixty_percent_metric
- test_obstacle_must_be_strictly_inside_link
- test_rejects_nonpositive_link_inputs
- test_rejects_negative_heights
- test_rejects_nonfinite_or_invalid_types
- test_fraction_must_be_between_zero_and_one
- test_basic_functions_validate_inputs
- test_large_distances_avoid_intermediate_overflow

**Fixtures/helpers:** geometry. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_fresnel.py --basetemp=.\.pytest_tmp

### tests/test_geometry.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_scenario_geometry
- test_distance_to_gateway
- test_get_distances
- test_euclidean_distance
- test_rejects_nonfinite_coordinates
- test_rejects_nonreal_coordinates

**Ejecución aislada:** pytest -q tests/test_geometry.py --basetemp=.\.pytest_tmp

### tests/test_gui_lifecycle.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_close_stops_animation_tests_and_callbacks_before_destroying
- test_close_handles_partially_constructed_interface
- test_destroyed_tk_widgets_and_callbacks_do_not_prevent_cleanup
- test_failed_test_process_cancellation_still_cancels_timers_and_destroys
- test_main_keyboardinterrupt_closes_without_traceback
- test_main_also_cleans_up_after_normal_return
- test_keyboardinterrupt_from_tk_callback_uses_same_close_path
- test_non_interrupt_callback_failure_keeps_error_reporting
- test_callbacks_do_not_touch_closed_interface
- test_initial_lift_is_transient_and_does_not_set_topmost
- test_configuration_callback_releases_timer_and_loads_config
- test_loading_config_prints_success_only_after_loading
- test_failed_construction_closes_partial_root_without_real_tk
- test_closed_app_does_not_launch_new_background_work

**Fixtures/helpers:** fake_app. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_gui_lifecycle.py --basetemp=.\.pytest_tmp

### tests/test_gui_scenarios.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_both_scenarios_generate_576_original_packet_types
- test_ideal_matches_direct_existing_engine_and_uses_general_profile
- test_ideal_wrapper_only_delegates_to_existing_engine
- test_ideal_display_metrics_preserve_counts_and_compute_only_statistics
- test_separate_storage_retains_other_scenario_when_replacing_one
- test_comparison_copies_metrics_without_altering_either_result
- test_comparison_requires_both_scenarios
- test_exports_are_separate_correctly_identified_and_lossless
- test_missing_ideal_presentation_fields_are_none_not_invented
- test_ideal_selection_does_not_modify_profiles_models_or_existing_csv
- test_scenario_dispatch_preserves_each_existing_call
- test_unknown_scenario_and_mixed_export_are_rejected
- test_ideal_export_does_not_overwrite_existing_csv
- test_switching_to_unexecuted_scenario_clears_presentation_only

**Fixtures/helpers:** inputs, pair. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_gui_scenarios.py --basetemp=.\.pytest_tmp

### tests/test_gui_services.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_nominal_produces_576_packets_with_96_at_each_position
- test_summary_contains_all_positions_and_total
- test_service_does_not_alter_direct_simulation_results
- test_service_delegates_inputs_and_summary_to_existing_functions
- test_csv_export_matches_existing_exporter_exactly
- test_export_never_overwrites_an_existing_nominal_csv
- test_sensitivity_is_identical_to_existing_runner
- test_operations_preserve_yaml_simulators_and_existing_exports
- test_input_timezone_and_yaml_seed_mode
- test_empty_seed_preserves_yaml_nominal_exactly
- test_invalid_form_inputs
- test_loss_list_parse_errors
- test_loss_domain_validation_remains_in_existing_runner
- test_pytest_summary_handles_success_failures_and_errors
- test_pytest_command_streaming_and_environment_without_recursive_test_run
- test_cancel_before_tests_start_does_not_spawn_a_process
- test_cancelling_running_tests_terminates_owned_subprocess

**Fixtures/helpers:** inputs, nominal. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_gui_services.py --basetemp=.\.pytest_tmp

### tests/test_link_geometry.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_known_pythagoras
- test_all_positions_reuse_exact_horizontal_distances
- test_equal_heights_preserve_exact_horizontal_distance
- test_height_difference_is_signed_but_distance_is_symmetric
- test_coincident_horizontal_positions
- test_rejects_invalid_heights
- test_rejects_invalid_height_types
- test_heights_have_no_implicit_defaults
- test_rejects_invalid_horizontal_positions
- test_large_finite_geometry_avoids_squared_overflow
- test_rejects_unrepresentable_distances

**Ejecución aislada:** pytest -q tests/test_link_geometry.py --basetemp=.\.pytest_tmp

### tests/test_log_distance.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_reference_distance_matches_fspl_reference
- test_known_analytical_values
- test_loss_increases_with_distance_and_by_ten_n_per_decade
- test_n_two_matches_fspl
- test_n_three_point_five_exceeds_n_two_beyond_reference
- test_frequency_and_reference_distance_are_configurable
- test_invalid_numeric_parameters
- test_invalid_parameter_types
- test_no_extrapolation_below_reference
- test_unknown_model_rejected
- test_invalid_model_type
- test_fspl_remains_default_and_selectable
- test_integration_with_six_positions_keeps_baseline_separate
- test_channel_uses_selected_loss_and_shadowing_exactly_once
- test_reception_passes_model_and_configurable_reference
- test_full_simulation_selects_model_without_changing_random_draws
- test_existing_json_serializer_preserves_model_metadata_without_mqtt_changes
- test_saved_initial_parameters
- test_yaml_reproducible_scenario_matches_explicit_api
- test_yaml_can_select_fspl_and_supplies_seed
- test_explicit_seed_overrides_yaml_seed
- test_no_forced_reception_or_loss_target
- test_yaml_missing_section_does_not_silently_fall_back
- test_yaml_typo_is_not_ignored
- test_yaml_invalid_exponent_reaches_validation

**Fixtures/helpers:** read_config, write_config. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_log_distance.py --basetemp=.\.pytest_tmp

### tests/test_lora_phy.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_initial_config
- test_symbol_duration_in_seconds_and_milliseconds
- test_compare_sf7_through_sf12
- test_bandwidth_is_in_hertz
- test_rejects_sf_below_7
- test_rejects_sf_above_12
- test_rejects_noninteger_sf
- test_rejects_nonpositive_bandwidth
- test_rejects_nonfinite_parameters
- test_rejects_invalid_numeric_types
- test_accepts_finite_power_without_arbitrary_limits
- test_rejects_invalid_label_types
- test_rejects_empty_labels
- test_config_cannot_be_mutated_after_validation

**Ejecución aislada:** pytest -q tests/test_lora_phy.py --basetemp=.\.pytest_tmp

### tests/test_mqtt_publisher.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_default_and_configurable_topic
- test_invalid_device_id
- test_packet_serialization_utf8_iso_and_all_fields
- test_naive_timestamp_preserved
- test_radio_rssi_snr_and_received_preserved
- test_synthetic_sensor_serialization
- test_nonfinite_packet_cannot_be_serialized
- test_nonserializable_packet_rejected
- test_publisher_context_connect_publish_and_clean_disconnect
- test_all_576_are_published_without_timestamp_waiting_or_radio_filter
- test_optional_delay_is_only_between_publications
- test_configurable_host_port_topic_and_qos
- test_invalid_publisher_configuration
- test_invalid_delay
- test_disconnected_publisher_cannot_publish
- test_connect_refusal_cleans_up
- test_connect_timeout_and_loop_error_cleanup
- test_socket_failure_cleanup
- test_unexpected_disconnect_prevents_publish
- test_publish_failure_not_reported_as_radio_loss
- test_default_client_uses_paho_callback_api_v2
- test_cli_reuses_simulation_and_publishes_full_collection
- test_cli_forwards_propagation_parameters
- test_cli_propagation_reaches_real_simulated_packets
- test_cli_rejects_invalid_propagation_numbers
- test_cli_rejects_unknown_path_loss_model

**Fixtures/helpers:** make_client, packets, propagation_cli_args. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_mqtt_publisher.py --basetemp=.\.pytest_tmp

### tests/test_mqtt_subscriber.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_decode_json_utf8_dictionary
- test_invalid_payload_rejected
- test_invalid_payload_types
- test_connect_subscribe_receive_and_disconnect
- test_public_processor_delivers_dictionary_and_propagates_errors
- test_invalid_network_message_does_not_stop_later_messages
- test_callback_error_is_visible_without_escaping_network_loop
- test_resubscribes_on_reconnect
- test_configurable_broker_filter_and_qos
- test_invalid_subscriber_configuration
- test_callback_must_be_callable
- test_suback_rejection_is_not_reported_as_ready
- test_failed_subscription_request_cleans_up
- test_connection_waits_for_suback_not_only_connack
- test_cli_prints_and_closes_on_ctrl_c

**Fixtures/helpers:** make_client. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_mqtt_subscriber.py --basetemp=.\.pytest_tmp

### tests/test_propagation.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_fspl_at_known_distances
- test_initial_frequency
- test_all_positions_reuse_geometry_distances
- test_frequency_is_configurable_for_every_position
- test_doubling_distance_increases_fspl
- test_received_power_arithmetic
- test_default_tx_power_reuses_initial_lora_config
- test_power_budget_parameters_are_configurable
- test_received_power_can_use_fspl_result
- test_rejects_nonpositive_fspl_inputs
- test_rejects_nonfinite_fspl_inputs
- test_rejects_invalid_fspl_types
- test_rejects_nonfinite_power_parameters
- test_rejects_invalid_power_types
- test_position_integration_rejects_invalid_frequency
- test_position_integration_rejects_invalid_frequency_type

**Ejecución aislada:** pytest -q tests/test_propagation.py --basetemp=.\.pytest_tmp

### tests/test_realistic_runner.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_records_have_nominal_scenario_and_exact_position_counts
- test_record_values_match_every_original_packet_without_rounding
- test_csv_headers_and_all_exported_values_match_packets
- test_csv_preserves_unicode_escaping_timezone_and_lost_packets
- test_cli_same_configuration_and_seed_produce_identical_csv
- test_cli_default_config_and_yaml_seeds_preserve_nominal_run
- test_cli_forwards_inputs_and_uses_existing_summary
- test_cli_without_output_writes_no_files
- test_runner_does_not_modify_existing_profiles_or_simulation_modules
- test_console_metrics_are_correct_and_do_not_force_a_pdr
- test_pending_vegetation_is_identified_in_export_and_summary
- test_module_entry_point_runs_against_real_profile
- test_cli_rejects_invalid_inputs
- test_cli_reports_missing_profile
- test_output_cannot_overwrite_yaml
- test_cli_cannot_overwrite_input_profile_even_if_named_csv
- test_invalid_packet_does_not_truncate_existing_csv

**Fixtures/helpers:** packets, cli_args, read_csv. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_realistic_runner.py --basetemp=.\.pytest_tmp

### tests/test_realistic_shadowing.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_counts_position_order_and_local_sequence
- test_spatial_constant_once_per_position_and_total_sum
- test_main_seed_reproduces_exact_results
- test_zero_sigmas
- test_positions_restart_and_are_independent_of_series_length
- test_changing_spatial_sigma_does_not_change_temporal_streams
- test_changing_temporal_parameters_does_not_change_spatial_streams
- test_ar1_recursion_and_stationary_initial_sample
- test_rho_zero_returns_independent_normal_samples
- test_stationary_mean_standard_deviation_and_lag_correlation
- test_high_rho_has_stronger_adjacent_correlation
- test_initial_samples_have_stationary_variance
- test_spatial_distribution_has_configured_sigma
- test_rho_just_below_one_and_zero_sigma
- test_rejects_out_of_range_rho
- test_rejects_negative_sigma
- test_rejects_nonfinite_parameters
- test_rejects_invalid_parameter_types
- test_rejects_invalid_seed
- test_rejects_invalid_sample_counts
- test_requires_explicit_config
- test_does_not_change_global_numpy_rng
- test_yaml_contains_initial_pre_field_shadowing_parameters

**Fixtures/helpers:** config. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_realistic_shadowing.py --basetemp=.\.pytest_tmp

### tests/test_realistic_simulation.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_exact_counts_single_node_and_sequential_positions
- test_timestamps_are_fifteen_minutes_and_six_days
- test_actual_frequencies_and_bw_match_enabled_au915_channels
- test_full_power_noise_snr_and_reception_equations
- test_shadowing_spatial_constant_temporal_changes_by_position
- test_reproducible_packets_and_different_seeds
- test_yaml_master_seed_is_reproducible
- test_explicit_seed_overrides_both_yaml_seeds
- test_changing_selection_does_not_change_shadowing
- test_yaml_physical_values_are_used_without_scientific_fallbacks
- test_wall_excess_uses_current_channel_and_changes_only_its_position
- test_missing_vegetation_parameters_do_not_create_loss
- test_vegetation_requires_depth_even_with_global_coefficients
- test_explicit_vegetation_uses_only_p833
- test_disabled_obstacle_and_disabled_model_produce_no_applied_loss
- test_multiple_losses_require_explicit_combination
- test_reception_is_delegated_for_all_576_packets
- test_all_lost_or_all_received_without_forcing_pdr
- test_metrics_each_position_and_total
- test_controlled_metrics_include_lost_messages
- test_empty_metrics_are_not_invented
- test_real_profile_runs_using_yaml_without_scientific_overrides
- test_explicit_override_takes_priority_over_yaml
- test_required_parameter_missing_from_yaml_and_override
- test_rejects_nonfinite_and_invalid_scientific_overrides
- test_rejects_invalid_yaml_parameters
- test_rejects_invalid_seed
- test_rejects_invalid_execution_arguments
- test_invalid_profile_root_and_sections
- test_unknown_and_duplicate_obstacles_are_rejected
- test_metrics_reject_invalid_data
- test_does_not_mutate_configuration_or_global_rng

**Fixtures/helpers:** profile, run_profile, packets, obstacle. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_realistic_simulation.py --basetemp=.\.pytest_tmp

### tests/test_reception.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_reception_requires_both_inclusive_thresholds
- test_margins_and_preserved_inputs
- test_negative_margins
- test_zero_margins
- test_accepts_sf7_through_sf12
- test_rejects_sf_outside_range
- test_rejects_invalid_sf_types
- test_rejects_nonfinite_inputs
- test_rejects_invalid_numeric_types
- test_threshold_configuration_is_validated
- test_results_cannot_be_changed_after_evaluation
- test_thresholds_must_be_supplied_explicitly
- test_integration_with_six_positions_preserves_channel_data
- test_same_channel_seed_reproduces_reception_results
- test_selects_individual_thresholds_for_each_sf
- test_integration_passes_frequency_bandwidth_and_power_to_channel
- test_missing_sf_has_no_implicit_fallback
- test_rejects_invalid_table_types
- test_rejects_invalid_sf_table_keys
- test_rejects_invalid_table_values
- test_rejects_invalid_lora_config

**Ejecución aislada:** pytest -q tests/test_reception.py --basetemp=.\.pytest_tmp

### tests/test_sensitivity_runner.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_counts_and_scenario_for_every_loss_and_position
- test_zero_db_reproduces_nominal_with_identical_explicit_seed
- test_zero_db_reproduces_nominal_using_unchanged_yaml_seeds
- test_only_extra_loss_argument_varies_and_existing_summarizer_is_used
- test_channels_shadowing_geometry_and_all_unaffected_packet_fields_are_identical
- test_rssi_and_snr_decrease_by_exact_added_db_and_reception_cannot_improve
- test_summary_matches_packet_counts_and_metrics_without_manipulating_pdr
- test_target_boundary_is_inclusive_and_not_rounded
- test_same_seed_produces_same_summary_and_csv
- test_csv_contains_all_headers_and_exact_summary_values
- test_analysis_and_export_preserve_profiles_and_nominal_csv
- test_export_refuses_to_overwrite_any_existing_file_including_nominal
- test_cli_runs_requested_sweep_with_module_entry_point
- test_cli_forwards_config_seed_start_node_and_losses
- test_explicit_seed_controls_calibratable_temporal_shadowing_without_changing_obstacles
- test_invalid_losses_are_rejected_before_running_any_scenario
- test_invalid_seed
- test_invalid_pdr
- test_cli_rejects_invalid_inputs
- test_cli_cannot_overwrite_profile

**Fixtures/helpers:** analyze, sweep, read_csv, cli_args. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_sensitivity_runner.py --basetemp=.\.pytest_tmp

### tests/test_simulation.py

**Propósito y dependencias:** corresponden a la fila de inventario anterior. Entradas mediante fixtures, parametrización o valores controlados. Retorno habitual None: pytest evalúa aserciones/excepciones. Funciones de prueba reales:

- test_exactly_96_per_position_and_576_total
- test_positions_are_sequential_days_without_simultaneous_nodes
- test_intervals_are_exactly_fifteen_minutes
- test_global_and_local_sequences_and_single_node
- test_start_time_and_node_are_configurable
- test_configurable_duration_and_interval
- test_nondivisible_duration_uses_half_open_windows
- test_interval_longer_than_duration_generates_one_per_position
- test_same_seed_reproduces_full_simulation
- test_different_seed_changes_shadowing
- test_shadowing_varies_per_transmission_without_seed_restart
- test_each_packet_reuses_channel_and_reception_models
- test_zero_sigma_and_custom_lora_configuration
- test_sensors_are_optional_and_do_not_change_link_outcomes
- test_sensor_ranges_can_produce_constant_software_test_data
- test_known_pdr_and_loss
- test_summary_per_position_and_total
- test_deterministic_positions_have_expected_counts
- test_total_metrics_use_counts_not_mean_of_position_percentages
- test_empty_metrics_do_not_invent_percentages
- test_loss_target_is_strictly_less_than_five_percent
- test_custom_loss_target
- test_total_loss_is_preserved_without_artificial_success
- test_total_reception_is_preserved_without_artificial_loss
- test_rejects_nonpositive_timing
- test_rejects_nonfinite_parameters
- test_rejects_invalid_timing_types
- test_rejects_time_below_datetime_resolution
- test_rejects_invalid_start_time
- test_rejects_invalid_node_id
- test_rejects_invalid_seed
- test_rejects_missing_thresholds
- test_rejects_invalid_lora_config
- test_rejects_invalid_sensor_config
- test_rejects_invalid_synthetic_sensor_ranges
- test_rejects_invalid_loss_criterion
- test_rejects_dates_outside_datetime_range
- test_rejects_unknown_summary_position
- test_metrics_reject_invalid_reception_state

**Fixtures/helpers:** packets. Preparan entradas o recursos temporales.

**Ejecución aislada:** pytest -q tests/test_simulation.py --basetemp=.\.pytest_tmp

## 12. Archivos de configuración: todas las claves actuales

Se listan todas las hojas YAML, incluidas las informativas. Los mapas padre organizan sus hojas; no agregan ecuaciones. Una misma clave puede tener consumidores distintos en ambos perfiles. Configurable no significa calibrado.

### config/simulation.yaml

| Clave completa | Valor | Unidad | Función/consumidor | Estado |
|---|---|---|---|---|---|
| radio.region | AU915 | — | Región de referencia; LoRaConfig no implementa una pila regional completa. Motor general / valores heredados por ideal GUI. | Configuración del diseño |
| radio.bandwidth_hz | 125000 | Hz | BW usado en ruido y configuración; integración realista BW125. Motor general / valores heredados por ideal GUI. | Configuración inicial |
| radio.coding_rate | 4/5 | razón | Etiqueta CR; no interviene en un cálculo de airtime completo. Motor general / valores heredados por ideal GUI. | Configuración inicial |
| radio.spreading_factor | 7 | — | SF entero7–12; recepción usa umbrales explícitos para ese SF. Motor general / valores heredados por ideal GUI. | Configuración inicial |
| radio.tx_power_dbm | 14.0 | dBm | Potencia TX del balance, no potencia medida en campo. Motor general / valores heredados por ideal GUI. | Configuración inicial |
| propagation.path_loss_model | log_distance | — | Selector fspl/log_distance del motor general. En GUI ideal se sustituye solo en memoria por FSPL/0/0, respectivamente. Motor general / valores heredados por ideal GUI. | Configurable |
| propagation.frequency_mhz | 917.5 | MHz | Frecuencia del enlace general o del canal descrito. Motor general / valores heredados por ideal GUI. | Configurable |
| propagation.reference_distance_m | 1.0 | m | Referencia d0; PL(d0) se obtiene por FSPL. Motor general / valores heredados por ideal GUI. | Configurable |
| propagation.path_loss_exponent | 3.5 | — | n de log-distance, declarado bibliográfico inicial. Motor general / valores heredados por ideal GUI. | Pendiente de calibración |
| channel.shadowing_sigma_db | 4.47 | dB | Desviación estándar del shadowing independiente general. En GUI ideal se sustituye solo en memoria por FSPL/0/0, respectivamente. Motor general / valores heredados por ideal GUI. | Bibliográfico inicial |
| channel.noise_figure_db | 6.0 | dB | Figura de ruido del receptor, afecta ruido térmico. Motor general / valores heredados por ideal GUI. | Inicial, calibrable |
| channel.random_seed | null | — | Semilla entera no negativa o null; ver prioridad y subflujos. Motor general / valores heredados por ideal GUI. | Operativo reproducibilidad |
| reception.receiver_sensitivity_dbm | -125.0 | dBm | Umbral RSSI; referencia de hardware por contrastar. Motor general / valores heredados por ideal GUI. | Inicial, calibrable |
| reception.snr_threshold_db | -7.5 | dB | Umbral SNR explícito, no inferido automáticamente del SF. Motor general / valores heredados por ideal GUI. | Inicial, calibrable |
| link_budget.tx_gain_dbi | 0.0 | dBi | Ganancia antena TX;0 provisional neutro, no ganancia física demostrada. Motor general / valores heredados por ideal GUI. | Pendiente de documentación/medición |
| link_budget.rx_gain_dbi | 0.0 | dBi | Ganancia antena RX utilizada en balance. Motor general / valores heredados por ideal GUI. | Referencia de equipo por contrastar |
| link_budget.extra_loss_db | 0.0 | dB | Pérdidas de cable/conectores/montaje;0 significa no cuantificadas. En GUI ideal se sustituye solo en memoria por FSPL/0/0, respectivamente. Motor general / valores heredados por ideal GUI. | Inicial, calibrable |

### config/simulation_realistic.yaml

| Clave completa | Valor | Unidad | Función/consumidor | Estado |
|---|---|---|---|---|---|
| profile | realistic | — | Tipo de perfil, exigido realistic; etiqueta de salida nominal distinta. Integrador realista. | Selector de estructura |
| radio.region | AU915 | — | Región de referencia; LoRaConfig no implementa una pila regional completa. Integrador realista. | Configuración del diseño |
| radio.spreading_factor | 7 | — | SF entero7–12; recepción usa umbrales explícitos para ese SF. Integrador realista. | Configuración inicial |
| radio.bandwidth_hz | 125000 | Hz | BW usado en ruido y configuración; integración realista BW125. Integrador realista. | Configuración inicial |
| radio.coding_rate | 4/5 | razón | Etiqueta CR; no interviene en un cálculo de airtime completo. Integrador realista. | Configuración inicial |
| radio.tx_power_dbm | 14 | dBm | Potencia TX del balance, no potencia medida en campo. Integrador realista. | Configuración inicial |
| propagation.model | log_distance | — | Identificador validado del modelo de su sección. Integrador realista. | Selector |
| propagation.reference_distance_m | 1.0 | m | Referencia d0; PL(d0) se obtiene por FSPL. Integrador realista. | Configurable |
| propagation.path_loss_exponent | 3.5 | — | n de log-distance, declarado bibliográfico inicial. Integrador realista. | Pendiente de calibración |
| channel.shadowing_sigma_db | 4.47 | dB | Referencia histórica informativa: el integrador NO usa esta sigma; usa realistic_shadowing.spatial_sigma_db y temporal_sigma_db. Integrador realista. | Informativo, no doble shadowing |
| channel.noise_figure_db | 6.0 | dB | Figura de ruido del receptor, afecta ruido térmico. Integrador realista. | Inicial, calibrable |
| geometry.node_height_m | 1.5 | m | Altura inicial antena nodo respecto al plano común. Integrador realista. | Provisional |
| geometry.gateway_height_m | 15.0 | m | Altura efectiva gateway respecto al mismo plano. Integrador realista. | Provisional |
| au915.enabled_channels | [8,9,10,11,12,13,14,15] | índices | Lista configurable AU915 habilitada; se construyen canales válidos. Integrador realista. | Configuración inicial |
| au915.selection_mode | random | — | random o round_robin. Integrador realista. | Operativo |
| au915.random_seed | 42 | — | Semilla entera no negativa o null; ver prioridad y subflujos. Integrador realista. | Operativo reproducibilidad |
| au915.associated_500khz_channel.channel_index | 65 | índice | Identidad del canal descrito. Descripción informativa del canal separado; no leída para seleccionar los BW125. | Configuración regional |
| au915.associated_500khz_channel.frequency_mhz | 917.5 | MHz | Frecuencia del enlace general o del canal descrito. Descripción informativa del canal separado; no leída para seleccionar los BW125. | Configurable |
| au915.associated_500khz_channel.bandwidth_hz | 500000 | Hz | BW usado en ruido y configuración; integración realista BW125. Descripción informativa del canal separado; no leída para seleccionar los BW125. | Configuración inicial |
| au915.associated_500khz_channel.enabled | false | bool | Activa el mecanismo o canal descrito. Descripción informativa del canal separado; no leída para seleccionar los BW125. | Configurable |
| realistic_shadowing.model | spatial_temporal_ar1 | — | Identificador validado del modelo de su sección. Integrador realista. | Selector |
| realistic_shadowing.sigma_total_reference_db | 4.47 | dB | Referencia bibliográfica total, no medida y no repartida automáticamente. Referencia documental; no utilizada para calcular sigmas. | Informativo |
| realistic_shadowing.spatial_sigma_db | 4.47 | dB | Sigma S_p, valor persistente por posición. Integrador realista. | Asignación provisional previa a campo |
| realistic_shadowing.temporal_sigma_db | 0.0 | dB | Sigma estacionaria T[k];0 por falta de mediciones, no ausencia física de variación. Integrador realista. | Pendiente de calibración |
| realistic_shadowing.temporal_rho | 0.0 | — | Correlación AR(1),0<=rho<1; inactiva si sigma temporal0. Integrador realista. | Pendiente de calibración |
| realistic_shadowing.random_seed | 42 | — | Semilla entera no negativa o null; ver prioridad y subflujos. Integrador realista. | Operativo reproducibilidad |
| environment.fresnel_clearance_fraction | 0.6 | fracción | Requisito geométrico; no pérdida fija. El indicador60 % conserva su definición. Integrador realista. | Criterio configurable |
| environment.positions.P1.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| environment.positions.P2.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| environment.positions.P3.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| environment.positions.P4.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| environment.positions.P5.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| environment.positions.P6.obstacles | [] | lista | Objetos observados por posición;[] no inventa obstáculos. Integrador realista. | Inventario pendiente de campo |
| excess_loss.diffraction.enabled | true | bool | Activa el mecanismo o canal descrito. Integrador realista. | Configurable |
| excess_loss.diffraction.model | itu_r_p526_knife_edge | — | Identificador validado del modelo de su sección. Integrador realista. | Selector |
| excess_loss.vegetation.enabled | true | bool | Activa el mecanismo o canal descrito. Integrador realista. | Configurable |
| excess_loss.vegetation.model | itu_r_p833 | — | Identificador validado del modelo de su sección. Integrador realista. | Selector |
| excess_loss.vegetation.gamma_db_per_m | null | dB/m | Coeficiente vegetal global; null significa no configurado. Integrador realista. | Pendiente de bibliografía específica/campo |
| excess_loss.vegetation.max_attenuation_db | null | dB | Saturación vegetal Am; null significa no configurado. Integrador realista. | Pendiente de bibliografía específica/campo |
| reception.receiver_sensitivity_dbm | -125.0 | dBm | Umbral RSSI; referencia de hardware por contrastar. Integrador realista. | Inicial, calibrable |
| reception.snr_threshold_db | -7.5 | dB | Umbral SNR explícito, no inferido automáticamente del SF. Integrador realista. | Inicial, calibrable |
| link_budget.tx_gain_dbi | 0.0 | dBi | Ganancia antena TX;0 provisional neutro, no ganancia física demostrada. Integrador realista. | Pendiente de documentación/medición |
| link_budget.rx_gain_dbi | 3.0 | dBi | Ganancia antena RX utilizada en balance. Integrador realista. | Referencia de equipo por contrastar |
| link_budget.extra_loss_db | 0.0 | dB | Pérdidas de cable/conectores/montaje;0 significa no cuantificadas. Integrador realista. | Inicial, calibrable |

### Procedencia declarada de los valores científicos

n=3.5 y sigma=4.47 se declaran bibliográficos iniciales, pero la referencia concreta que justifica esos números para este diseño no está consignada en los archivos: **no verificado en el código**. NF=6 es inicial/calibrable. Ninguno debe ajustarse para forzar un PDR.

La sensibilidad−125 dBm se comenta como referencia típica SX1302/SX1250, SF7/BW125, bandaUS915; el perfil opera AU915. La adecuación exacta al gateway definitivo requiere documentación/medición: **no verificado en el código**. Umbral−7.5 dB es inicialSF7, no una tabla universal de SF7–SF12.

El YAML identifica Heltec WiFi LoRa32 V3, ESP32-S3/SX1262, y Megatrónica; declara antena incluida sin ganancia publicada. TX0dBi es referencia neutra provisional, no una afirmación física. Identifica IoTeikXgo/ThinkNodeG1, MT7628/SX1302/SX1250,915MHz, ASIN B0G6DWZ8Q7, con antena declarada3dBi. No hay datasheets/ficha comercial archivados que permitan verificar independientemente estas afirmaciones. Extra0dB significa pérdidas de montaje no cuantificadas; no demuestra ausencia de pérdidas.

El modelo P.833 se refiere a vegetación genérica y depende de densidad/tipo/condiciones; no nombra cultivo. El docstring de excess_loss.py referencia P.833-10, anexo1 sección2.1 ecuación1, originalmente un terminal dentro de vegetación extensa, y P.526-8, sección4.1 ecuaciones13/17. Las referencias están en el código, pero no se consultaron externamente en esta auditoría:

- https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.833-10-202109-I!!PDF-E.pdf
- https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.526-8-200304-S!!PDF-E.pdf

### Campos opcionales admitidos por obstáculo

No existen obstáculos configurados actualmente. El parser admite name, obstacle_type, distance_from_node_m, height_m y enabled (Obstacle), además de vegetation_depth_m, vegetation_gamma_db_per_m y vegetation_max_attenuation_db. Distancias/profundidad/alturas:m; gamma:dB/m; Am:dB. Gamma/Am omitidos heredan valores globales; null explícito conserva el estado pendiente. La profundidad nunca se infiere. Posición desconocida y nombres duplicados se rechazan. Estos campos están soportados, no se añadieron al YAML.

### config/mosquitto.conf

| Directiva | Valor | Alcance |
|---|---|---|
| listener |1883 127.0.0.1| Escucha local configurada, puertoTCP1883 |
| allow_anonymous |true| Acceso anónimo en este broker local |
| persistence |false| Persistencia Mosquitto desactivada; no desactiva SQLite |

No se verificó la versión/instalación del ejecutable Mosquitto ni que un proceso esté usando este archivo en este momento. No hay TLS/credenciales configurados en este archivo.

## 13. Parámetros, símbolos y unidades

| Parámetro | Símbolo | Unidad | Descripción | Archivo |
|---|---|---|---|---|
| frequency_mhz / frequency_hz | f | MHz / Hz | Frecuencia; convertir explícitamente entre APIs | propagation.py / fresnel.py |
| distance_m / horizontal_distance_m | d_h | m | Distancia horizontal | geometry.py / link_geometry.py |
| distance_3d_m | d_3 | m | Distancia de propagación realista | link_geometry.py |
| node_height_m / gateway_height_m | h_n / h_g | m | Alturas sobre el mismo plano | link_geometry.py |
| tx_power_dbm | Pt | dBm | Potencia transmisor | lora_phy.py / propagation.py |
| rssi_dbm | RSSI | dBm | Potencia recibida simulada | channel.py / realistic_simulation.py |
| noise_dbm | N | dBm | Ruido integrado en BW | channel.py |
| snr_db | SNR | dB | Diferencia potencia/ruido | channel.py |
| receiver_sensitivity_dbm | S | dBm | Umbral RSSI | reception.py |
| snr_threshold_db | U | dB | Umbral SNR | reception.py |
| rssi_margin_db / snr_margin_db | M_R / M_S | dB | Exceso respecto al umbral | reception.py |
| tx_gain_dbi / rx_gain_dbi | Gt / Gr | dBi | Ganancias relativas a isotrópica | propagation.py |
| fspl_db / path_loss_db | PL | dB | Pérdida de propagación | propagation.py |
| extra_loss_db / excess_loss_db | Lextra / Lexc | dB | Balance adicional / obstáculos calculables | realistic_simulation.py |
| reference_distance_m / path_loss_exponent | d0 / n | m / sin unidad | Referencia y exponente | propagation.py |
| spatial_sigma_db / temporal_sigma_db | σ_s / σ_t | dB | Desviaciones estándar, no varianzas | realistic_shadowing.py |
| spatial_shadowing_db / temporal_shadowing_db | S_p / T_p[k] | dB | Realizaciones de shadowing | realistic_shadowing.py |
| temporal_rho | ρ | sin unidad | Correlación temporal AR(1) | realistic_shadowing.py |
| noise_figure_db | NF | dB | Figura de ruido | channel.py |
| spreading_factor | SF | entero | Factor de ensanchamiento7–12 | lora_phy.py |
| bandwidth_hz | BW | Hz | Ancho de banda | lora_phy.py |
| coding_rate | CR | razón | Etiqueta4/5 | lora_phy.py |
| seconds / milliseconds | Ts | s / ms | Duración de símbolo | lora_phy.py |
| clearance_m / fresnel_radius_m | C / r1 | m | Despeje vertical y radio | fresnel.py |
| depth_m / gamma_db_per_m / max_attenuation_db | d / gamma / Am | m / dB por m / dB | Parámetros vegetales | excess_loss.py |
| diffraction_parameter_v | v | sin unidad | Parámetro knife-edge | excess_loss.py |
| pdr_percent / loss_percent | PDR / Loss | % | Métricas posteriores | simulation.py |
| timestamp / interval_minutes | t / Δt | datetime / min | Tiempo simulado | simulation.py |
| soil_moisture_percent / soil_temperature_c | — | % / °C | Datos sintéticos opcionales | simulation.py |

## 14. Resultados actuales: auditoría de archivos existentes

No son datos experimentales de campo. Se agregan registros ya guardados, sin llamar a los generadores. Redondeo únicamente en estas tablas. No se acredita una medición física por existir un CSV o fila SQLite.

### Ideal

No existe data/ideal.csv en el inventario. Las pruebas verifican la ejecución ideal, pero no constituyen una corrida experimental archivada. No se fabricó un CSV ideal ni se asignó la etiqueta ideal a la base histórica. Resultado numérico actual del ideal exportado: **no verificado en el código/artefactos disponibles**.

### data/realistic_nominal.csv

Registros: 576. Nodo(s): NODE-REALISTIC-01. Etiqueta(s): realistic_nominal.

Intervalo registrado: 2026-10-18T00:00:00 a 2026-10-23T23:45:00. Los timestamps no incluyen zona horaria. El archivo no registra semilla.

| Posición | Enviados | Recibidos | Perdidos | PDR % | Pérdida % | RSSI media/mín/máx (dBm) | SNR media/mín/máx (dB) |
|---|---:|---:|---:|---:|---:|---|---|
| P1 | 96 | 96 | 0 | 100.00 | 0.00 | -104.3744 / -104.3814 / -104.3682 | 12.6565 / 12.6495 / 12.6627 |
| P2 | 96 | 96 | 0 | 100.00 | 0.00 | -102.2837 / -102.2912 / -102.2780 | 14.7472 / 14.7397 / 14.7529 |
| P3 | 96 | 96 | 0 | 100.00 | 0.00 | -100.7302 / -100.7373 / -100.7240 | 16.3007 / 16.2936 / 16.3069 |
| P4 | 96 | 96 | 0 | 100.00 | 0.00 | -96.7219 / -96.7290 / -96.7157 | 20.3090 / 20.3019 / 20.3152 |
| P5 | 96 | 96 | 0 | 100.00 | 0.00 | -99.3394 / -99.3466 / -99.3333 | 17.6915 / 17.6843 / 17.6976 |
| P6 | 96 | 96 | 0 | 100.00 | 0.00 | -94.2435 / -94.2492 / -94.2360 | 22.7874 / 22.7817 / 22.7949 |
| TOTAL | 576 | 576 | 0 | 100.00 | 0.00 | -99.6155 / -104.3814 / -94.2360 | 17.4154 / 12.6495 / 22.7949 |

Campos exactos del CSV:

scenario, node_id, position, sequence, position_sequence, timestamp, horizontal_distance_m, distance_3d_m, channel_index, frequency_mhz, bandwidth_hz, spreading_factor, tx_power_dbm, path_loss_db, spatial_shadowing_db, temporal_shadowing_db, total_shadowing_db, excess_loss_db, rssi_dbm, noise_dbm, snr_db, receiver_sensitivity_dbm, snr_threshold_db, received, node_height_m, gateway_height_m, path_loss_model, deterministic_power_dbm, rssi_margin_db, snr_margin_db, tx_gain_dbi, rx_gain_dbi, extra_loss_db, excess_loss_complete, pending_excess_loss_obstacles.

El archivo conserva extra_loss_db=0, temporal_shadowing_db=0 y excess_loss_db=0 en esta corrida; todos sus balances se marcan completos. Completitud indica ausencia de parámetros pendientes en los obstáculos configurados, no que el entorno físico ya esté calibrado.

### data/sensitivity_analysis.csv

63 filas: nueve niveles × (P1–P6 y TOTAL). Se transcriben los resúmenes TOTAL registrados:

| extra_loss_db | sent | received | lost | pdr_percent | loss_percent | rssi_mean_dbm | rssi_min_dbm | snr_mean_db | snr_min_db | meets_pdr_target |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -99.6155 | -104.3814 | 17.4154 | 12.6495 | True |
| 5.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -104.6155 | -109.3814 | 12.4154 | 7.6495 | True |
| 10.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -109.6155 | -114.3814 | 7.4154 | 2.6495 | True |
| 15.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -114.6155 | -119.3814 | 2.4154 | -2.3505 | True |
| 18.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -117.6155 | -122.3814 | -0.5846 | -5.3505 | True |
| 20.0 | 576 | 576 | 0 | 100.0000 | 0.0000 | -119.6155 | -124.3814 | -2.5846 | -7.3505 | True |
| 22.0 | 576 | 480 | 96 | 83.3333 | 16.6667 | -121.6155 | -126.3814 | -4.5846 | -9.3505 | False |
| 25.0 | 576 | 288 | 288 | 50.0000 | 50.0000 | -124.6155 | -129.3814 | -7.5846 | -12.3505 | False |
| 30.0 | 576 | 96 | 480 | 16.6667 | 83.3333 | -129.6155 | -134.3814 | -12.5846 | -17.3505 | False |

Por posición, PDR registrado:

| Extra (dB) | P1 | P2 | P3 | P4 | P5 | P6 |
|---|---:|---:|---:|---:|---:|---:|
| 0.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 5.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 10.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 15.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 18.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 20.0 | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 22.0 | 0.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % | 100.00 % |
| 25.0 | 0.00 % | 0.00 % | 0.00 % | 100.00 % | 100.00 % | 100.00 % |
| 30.0 | 0.00 % | 0.00 % | 0.00 % | 0.00 % | 0.00 % | 100.00 % |

Campos exactos: scenario, extra_loss_db, position, sent, received, lost, pdr_percent, loss_percent, rssi_mean_dbm, rssi_min_dbm, snr_mean_db, snr_min_db, meets_pdr_target, incomplete_excess_loss_packets.

La primera degradación observada en los niveles muestreados está entre20 y22dB; no se estima un umbral continuo exacto. A22dB cae P1; a25dB caen P1–P3; a30dB solo P6 recibe. El salto100→83.33% se conserva, sin buscar artificialmente pérdidas1–4%. No demuestra obstáculos reales con esas atenuaciones.

### data/telemetry.db: esquema y archivo histórico

| Tabla | Filas | Interpretación |
|---|---:|---|
| telemetry | 576 | Eventos históricos sin columna scenario |
| prueba | 1 | Tabla ajena al flujo documentado; origen no verificado en el código |
| sqlite_sequence | 1 | Tabla interna de AUTOINCREMENT |

Columnas reales de telemetry:

| Campo | Tipo SQLite | NOT NULL | PK |
|---|---|---|---|
| id | INTEGER | False | True |
| node_id | TEXT | True | False |
| position | TEXT | True | False |
| sequence | INTEGER | True | False |
| position_sequence | INTEGER | True | False |
| timestamp | TEXT | True | False |
| distance_m | REAL | False | False |
| spreading_factor | INTEGER | False | False |
| tx_power_dbm | REAL | False | False |
| rssi_dbm | REAL | False | False |
| snr_db | REAL | False | False |
| received | INTEGER | True | False |
| frequency_mhz | REAL | False | False |
| fspl_db | REAL | False | False |
| deterministic_power_dbm | REAL | False | False |
| shadowing_db | REAL | False | False |
| noise_dbm | REAL | False | False |
| receiver_sensitivity_dbm | REAL | False | False |
| snr_threshold_db | REAL | False | False |
| rssi_margin_db | REAL | False | False |
| snr_margin_db | REAL | False | False |
| soil_moisture_percent | REAL | False | False |
| soil_temperature_c | REAL | False | False |
| mqtt_topic | TEXT | False | False |
| received_at | TEXT | False | False |

El id es INTEGER PRIMARY KEY AUTOINCREMENT (implica identidad aunque PRAGMA no marque NOT NULL). received tiene CHECK IN(0,1). Índice único ux_telemetry_packet(node_id,sequence,timestamp). Campos REAL son opcionales. No hay scenario, path_loss_model ni path_loss_db.

| Posición | Filas | Recibidos | RSSI mín/máx (dBm) | SNR mín/máx (dB) |
|---|---:|---:|---|---|
| P1 | 96 | 96 | -65.8971 / -65.8971 | 57.1338 / 57.1338 |
| P2 | 96 | 96 | -65.8823 / -65.8823 | 57.1486 / 57.1486 |
| P3 | 96 | 96 | -65.8971 / -65.8971 | 57.1338 / 57.1338 |
| P4 | 96 | 96 | -66.3087 / -66.3087 | 56.7222 / 56.7222 |
| P5 | 96 | 96 | -66.2952 / -66.2952 | 56.7357 / 56.7357 |
| P6 | 96 | 96 | -66.3087 / -66.3087 | 56.7222 / 56.7222 |

Nodo 0000000000000001: 576 filas, desde 2026-10-17T00:00:00 hasta 2026-10-22T23:45:00.

Los valores almacenados incluyen ruido−123.03089986991944dBm, sensibilidad−120dBm, umbralSNR−7.5dB, shadowing0 y TX14dBm. No coinciden con todos los parámetros actuales de la GUI/perfil nominal. La procedencia exacta de esa corrida histórica y su semilla son no verificadas; no se la etiqueta como resultado nominal actual ni experimento físico. La tabla prueba se conserva intacta y no se infiere su propósito a partir de un nombre.

## 15. Mapa de trazabilidad

Los casos citados existen y forman parte de las 1512 pruebas aprobadas. Aprobado significa conformidad con esos casos, no calibración física.

| Requisito | Módulo / función | Test concreto | Estado |
|---|---|---|---|
| Geometría | geometry.get_distances | test_geometry.py::test_get_distances | Aprobado |
| Símbolos SF7–12 | lora_phy.compare_symbol_durations | test_lora_phy.py::test_compare_sf7_through_sf12 | Aprobado |
| FSPL | propagation.fspl | test_propagation.py::test_fspl_at_known_distances | Aprobado |
| Referencia log-distance | propagation.log_distance_path_loss | test_log_distance.py::test_reference_distance_matches_fspl_reference | Aprobado |
| n=2 | propagation.log_distance_path_loss | test_log_distance.py::test_n_two_matches_fspl | Aprobado |
| Ruido BW125 | channel.thermal_noise_dbm | test_channel.py::test_known_thermal_noise | Aprobado |
| Umbrales inclusivos | reception.evaluate_reception | test_reception.py::test_reception_requires_both_inclusive_thresholds | Aprobado |
| 576 generales | simulation.run_simulation | test_simulation.py::test_exactly_96_per_position_and_576_total | Aprobado |
| Canales reproducibles | au915.select_channels | test_au915.py::test_seed_reproduces_entire_sequence | Aprobado |
| Geometría adicional | link_geometry.get_position_link_geometry | test_link_geometry.py::test_all_positions_reuse_exact_horizontal_distances | Aprobado |
| AR(1) estacionario | realistic_shadowing.sample_temporal_shadowing_db | test_realistic_shadowing.py::test_ar1_recursion_and_stationary_initial_sample | Aprobado |
| Espacial constante | realistic_shadowing.generate_realistic_shadowing | test_realistic_shadowing.py::test_spatial_constant_once_per_position_and_total_sum | Aprobado |
| Fresnel | fresnel.first_fresnel_radius_m | test_fresnel.py::test_known_fresnel_radius | Aprobado |
| Obstáculos independientes | environment.analyze_positions | test_environment.py::test_obstacles_are_independent_per_position | Aprobado |
| Knife-edge | excess_loss.knife_edge_loss_db | test_excess_loss.py::test_known_knife_edge_loss | Aprobado |
| Vegetación pendiente | excess_loss.calculate_obstacle_excess_loss | test_excess_loss.py::test_missing_vegetation_parameters_stay_pending | Aprobado |
| Realista576 | realistic_simulation.run_realistic_simulation | test_realistic_simulation.py::test_exact_counts_single_node_and_sequential_positions | Aprobado |
| Override/YAML | realistic_simulation.run_realistic_simulation | test_realistic_simulation.py::test_explicit_override_takes_priority_over_yaml | Aprobado |
| Métricas | realistic_simulation.summarize_realistic_simulation | test_realistic_simulation.py::test_metrics_each_position_and_total | Aprobado |
| CSV fiel | realistic_runner.export_packets_csv | test_realistic_runner.py::test_csv_headers_and_all_exported_values_match_packets | Aprobado |
| 0dB nominal | sensitivity_runner.run_sensitivity_analysis | test_sensitivity_runner.py::test_zero_db_reproduces_nominal_with_identical_explicit_seed | Aprobado |
| Solo cambia atenuación | sensitivity_runner.run_sensitivity_analysis | test_sensitivity_runner.py::test_channels_shadowing_geometry_and_all_unaffected_packet_fields_are_identical | Aprobado |
| Límite95 % | sensitivity_runner.meets_pdr_target | test_sensitivity_runner.py::test_target_boundary_is_inclusive_and_not_rounded | Aprobado |
| MQTT conserva recepción | mqtt_publisher.serialize_packet | test_mqtt_publisher.py::test_radio_rssi_snr_and_received_preserved | Aprobado |
| JSON corrupto | mqtt_subscriber.decode_payload | test_mqtt_subscriber.py::test_invalid_payload_rejected | Aprobado |
| Deduplicación | database.TelemetryDatabase.insert_message | test_database.py::test_duplicate_keeps_original_row_and_metadata | Aprobado |
| Persistencia | database.TelemetryDatabase.close | test_database.py::test_persistence_close_and_reopen | Aprobado |
| Dos escenarios | simulation_service.run_scenario | test_gui_scenarios.py::test_both_scenarios_generate_576_original_packet_types | Aprobado |
| Comparación sin mutación | simulation_service.compare_scenarios | test_gui_scenarios.py::test_comparison_copies_metrics_without_altering_either_result | Aprobado |
| GUI conserva archivos | simulation_service servicios | test_gui_services.py::test_operations_preserve_yaml_simulators_and_existing_exports | Aprobado |
| Cierre Ctrl+C | app.main / Application.on_close | test_gui_lifecycle.py::test_main_keyboardinterrupt_closes_without_traceback | Aprobado |

## 16. Guía rápida de ejecución

Comandos PowerShell soportados por el código. No se publicaron mensajes ni se generaron nuevos CSV durante esta documentación.

### Entrar, activar, probar y abrir GUI

~~~powershell
cd simulation
# Solo si la política de esta sesión impide activar:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
pytest -q --basetemp=.\.pytest_tmp
python -m gui.app
~~~

Sin activar, usar .\.venv\Scripts\python.exe o pytest.exe. No ejecutar suites simultáneas con el mismo basetemp. gui.app no tiene argparse --help: ese comando abriría la aplicación; sus servicios/cierre se verifican con tests.

### Nominal y sensibilidad

Se eligen nombres nuevos para conservar los CSV históricos:

~~~powershell
python -m simulator.realistic_runner `
  --start-time "2026-10-18T00:00:00" `
  --node-id "NODE-REALISTIC-01" `
  --config "config/simulation_realistic.yaml" `
  --seed 42 --output "data/realistic_nominal_nueva.csv"

python -m simulator.sensitivity_runner `
  --start-time "2026-10-18T00:00:00" `
  --node-id "NODE-SENSITIVITY-01" `
  --config "config/simulation_realistic.yaml" --seed 42 `
  --losses 0 5 10 15 18 20 22 25 30 `
  --output "data/sensitivity_analysis_nueva.csv"
~~~

Omitir output imprime solo resumen. Omitir seed conserva la modalidad YAML; no asumir igualdad con seed explícito42. Sensibilidad rechaza archivo ya existente. Para ideal, usar el selector GUI o run_ideal; no hay CLI ideal independiente que deba inventarse.

### MQTT/SQLite

Mosquitto debe estar instalado. El siguiente comando corresponde al CONF existente; la disponibilidad del ejecutable en PATH es no verificada en el código:

~~~powershell
mosquitto -c .\config\mosquitto.conf -v
~~~

Iniciar primero subscriber en otra consola:

~~~powershell
python -m telemetry.mqtt_subscriber `
  --host 127.0.0.1 --port 1883 --qos 0 `
  --topic "application/+/device/+/event/up" `
  --database "data/telemetry.db" --max-messages 576
~~~

Este comando almacenaría eventos nuevos; no se ejecutó aquí. Sin database observa sin persistir; database sin valor elige la ruta por defecto. Sin max-messages escucha hasta Ctrl+C.

Ejemplo general FSPL, no integrador realista:

~~~powershell
python -m telemetry.mqtt_publisher `
  --host 127.0.0.1 --port 1883 --qos 0 `
  --device-id "0000000000000001" --node-id "NODE-MQTT-DEMO" `
  --start-time "2026-10-18T00:00:00" --seed 42 `
  --sf 7 --bandwidth-hz 125000 --tx-power-dbm 14 `
  --frequency-mhz 917.5 --path-loss-model fspl `
  --reference-distance-m 1.0 --path-loss-exponent 3.5 `
  --sigma-db 0 --noise-figure-db 6 `
  --tx-gain-dbi 0 --rx-gain-dbi 0 --extra-loss-db 0 `
  --receiver-sensitivity-dbm=-125 --snr-threshold-db=-7.5 `
  --delay-seconds 0
~~~

Valores de demostración del baseline general, no mediciones. Seleccionar log_distance no incorpora por sí solo geometría3D/canales/shadowing realista. Los sensores requieren ambos rangos juntos: moisture-range MIN MAX y temperature-range MIN MAX; no se proponen valores agronómicos.

### Ayudas verificadas

Los cuatro comandos devolvieron código0:

~~~powershell
python -m simulator.realistic_runner --help
python -m simulator.sensitivity_runner --help
python -m telemetry.mqtt_publisher --help
python -m telemetry.mqtt_subscriber --help
~~~

## 17. Limitaciones y alcance deliberado

- n, sigmas, NF, alturas, antenas y umbrales necesitan contraste técnico/experimental. Las cifras iniciales no son mediciones de parcela.
- Temporal sigma0 no afirma constancia real; AR(1) existe pero aún no está calibrado. El shadowing espacial no es un campo correlacionado geográfico.
- No hay inventario real de obstáculos. Fresnel es perfil vertical aproximado, no relieve3D. Gamma/Am vegetales siguen null y no se infiere profundidad.
- Knife-edge representa un borde; no materiales ni multiborde. Sumar mecanismos requiere independencia y evitar doble conteo.
- Recepción usa dos umbrales determinísticos; no curva PER probabilística ni demodulación. LoRaConfig/au915 no son una pila LoRaWAN MAC.
- No hay resultados físicos de campo identificables. CSV no registra semilla y SQLite no registra scenario, limitando procedencia.
- No se verificó aquí broker activo, hardware, ChirpStack o dashboard Grafana. MQTT unitario usa clientes simulados.
- Balance completo no significa calibrado; balance incompleto no demuestra atenuación física cero.
- No hay manifiesto de dependencias; versiones futuras pueden requerir una nueva verificación.

No se encontraron implementaciones de múltiples nodos simultáneos, colisiones, Rayleigh/Rician, lluvia, ADR dinámico, retransmisiones/ACK LoRaWAN, downlink, consumo energético ni airtime completo. No confundir CONNACK/SUBACK MQTT con ACK de radio. Sí existe duración de símbolo. No se modela latencia real de red ni se fuerza PDR.

Estas exclusiones responden al experimento de un nodo secuencial; no son errores por sí mismas. La integración realista con MQTT/SQLite tampoco aparece automáticamente por disponer de componentes separados.

## 18. Relación con las fases de la tesis

Correspondencia académica propuesta a partir del software, no cronograma institucional verificado:

| Fase | Apoyo | Pendiente |
|---|---|---|
| 1. Requerimientos y caracterización | Dimensiones, posiciones, frecuencia, periodicidad y volumen | Contrastar terreno, alturas y equipos |
| 2. Diseño de arquitectura | Capas de radio, recepción, ejecución, telemetría y presentación | Validar arquitectura física/ChirpStack |
| 3. Implementación/simulación | Baseline, nominal, estrés, GUI, MQTT/SQLite y tests | Mantener trazabilidad y parámetros calibrables |
| 4. Futura: pruebas físicas y validación | Secuencias, métricas y configuración explícita | Medir canal, antenas y obstáculos; contrastar simulación/experimento |

La defensa debe distinguir verificación del programa, plausibilidad del modelo y validación empírica. Aprobar tests no demuestra exactitud del entorno agrícola.

## 19. Cómo leer el código

| Orden | Archivo/capa | Comprender antes de avanzar |
|---|---|---|
| 1 | geometry.py | Coordenadas, metros y seis posiciones de un nodo |
| 2 | lora_phy.py | SF/BW/CR/TX y símbolo |
| 3 | propagation.py | FSPL, log-distance y balance |
| 4 | channel.py | Shadowing, ruido y SNR |
| 5 | reception.py | Umbrales inclusivos y márgenes |
| 6 | simulation.py | Tiempo, Packet, secuencias y métricas |
| 7 | au915.py | Canal válido y RNG persistente |
| 8 | link_geometry.py | Horizontal frente a3D |
| 9 | realistic_shadowing.py | Persistencia, AR(1), reinicios y semillas |
| 10 | fresnel.py | LOS/despeje y aproximaciones |
| 11 | environment.py | Objetos por posición sin pérdidas fijas |
| 12 | excess_loss.py | P.833/knife-edge, pendientes y doble conteo |
| 13 | realistic_simulation.py | Composición y prioridad de parámetros |
| 14 | realistic_runner.py | Presentación/CSV sin alterar Packet |
| 15 | sensitivity_runner.py | Aleatoriedad común y atenuación controlada |
| 16 | telemetry/ | Transporte, JSON, commit y deduplicación |
| 17 | gui/simulation_service.py y vistas/app | Delegación y resultados separados |
| 18 | tests/ | Casos matemáticos, dominios e invariantes |

Leer cada función junto con sus tests. Las fixtures con valores controlados no constituyen parámetros científicos.

## 20. Glosario de siglas, unidades y términos técnicos

La última columna distingue presencia textual de implementación. La búsqueda se realizó en Python y config, excluyendo este documento. Una mención en comentario/test no acredita hardware ni implementación del fenómeno. Las expansiones son definiciones terminológicas generales.

| Sigla/término | Nombre completo | Explicación dentro del proyecto | Comprobación textual |
|---|---|---|---|
| LoRa | Long Range | Tecnología de radio de referencia; se modelan parámetros y enlace, no forma de onda. | gui/simulation_service.py, simulator/au915.py |
| LoRaWAN | Long Range Wide Area Network | Arquitectura de referencia; no hay pila MAC completa. | gui/app.py, telemetry/database.py |
| LPWAN | Low-Power Wide-Area Network | Categoría conceptual de redes; no representa un módulo adicional. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| IoT | Internet of Things | Contexto conceptual de telemetría; no prueba despliegue físico. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| RSSI | Received Signal Strength Indicator | Potencia recibida simulada en dBm. | gui/comparison_view.py, gui/results_view.py |
| SNR | Signal-to-Noise Ratio | Diferencia RSSI menos ruido, en dB. | gui/comparison_view.py, gui/config_view.py |
| PDR | Packet Delivery Ratio | Porcentaje recibido/enviado, métrica posterior. | gui/comparison_view.py, gui/results_view.py |
| PER | Packet Error Rate | No hay modelo probabilístico PER; no confundir con pérdida empírica de paquetes. | simulator/excess_loss.py, simulator/realistic_shadowing.py |
| SF | Spreading Factor | Entero7–12 validado por LoRaConfig. | gui/simulation_service.py, simulator/lora_phy.py |
| BW | Bandwidth | Ancho de banda en Hz. | simulator/channel.py, simulator/lora_phy.py |
| CR | Coding Rate | Razón/etiqueta4/5; no implementa codificación de bits. | simulator/lora_phy.py |
| FSPL | Free-Space Path Loss | Referencia ideal de pérdida en espacio libre. | gui/config_view.py, gui/simulation_service.py |
| AU915 | Plan regional Australia915 | Canales uplink y configuración regional del diseño. | gui/config_view.py, gui/simulation_view.py |
| US915 | Plan regional Estados Unidos915 | Aparece en comentario de sensibilidad de hardware; no sustituye AU915 del perfil. | config/simulation_realistic.yaml |
| RF | Radio Frequency | Contexto de radiofrecuencia; no un módulo RF físico. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| TX | Transmit / transmitter | Transmisión y potencia/ganancia del nodo. | gui/config_view.py, simulator/channel.py |
| RX | Receive / receiver | Recepción y ganancia del gateway. | gui/config_view.py, simulator/channel.py |
| LOS | Line of Sight | Recta entre antenas y comparación con altura del obstáculo. | gui/app.py, gui/comparison_view.py |
| NLOS | Non-Line of Sight | Concepto de obstrucción; no existe un modelo NLOS independiente calibrado. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| NF | Noise Figure | Figura de ruido del receptor, en dB. | gui/simulation_service.py, simulator/channel.py |
| PHY | Physical layer | Configuración física simplificada, no demodulador. | gui/simulation_service.py, simulator/channel.py |
| MAC | Medium Access Control | No hay simulación MAC completa, acceso competitivo o colisiones. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| MQTT | Message Queuing Telemetry Transport | Protocolo de publicación/suscripción mediante Paho. | simulator/realistic_simulation.py, telemetry/database.py |
| QoS | Quality of Service | Nivel MQTT0/1/2; no PDR de radio. | telemetry/mqtt_publisher.py, telemetry/mqtt_subscriber.py |
| CSV | Comma-Separated Values | Exportación tabular de paquetes o resúmenes. | gui/app.py, gui/results_view.py |
| YAML | YAML Ain’t Markup Language | Perfiles leídos con PyYAML. | gui/config_view.py, gui/simulation_service.py |
| SQL | Structured Query Language | Consultas parametrizadas de persistencia. | telemetry/database.py, tests/test_database.py |
| SQLite | SQLite, nombre del motor embebido | Base local mediante biblioteca estándar sqlite3; no sigla expandible. | simulator/realistic_simulation.py, telemetry/database.py |
| GUI | Graphical User Interface | Interfaz Tkinter de ejecución/presentación. | gui/app.py, gui/comparison_view.py |
| API | Application Programming Interface | Funciones/clases reutilizables del proyecto. | simulator/simulation.py, telemetry/__init__.py |
| CLI | Command-Line Interface | Entradas argparse ejecutables con python -m. | simulator/realistic_runner.py, telemetry/mqtt_publisher.py |
| EUI | Extended Unique Identifier | El device_id es texto configurable; no valida ni provisiona un EUI de hardware. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| CSS | Chirp Spread Spectrum | Término de la modulación LoRa; no se sintetiza forma de onda. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| ADR | Adaptive Data Rate | No se implementa ajuste dinámico de tasa/SF/potencia. | simulator/au915.py |
| AR(1) | Autoregressive process of order one | Proceso temporal con rho y varianza estacionaria. | simulator/realistic_shadowing.py |
| dB | Decibel | Razón logarítmica; pérdidas, SNR, NF y márgenes. | gui/comparison_view.py, gui/config_view.py |
| dBm | Decibel relative to one milliwatt | Potencia absoluta referida a1mW; RSSI, TX, ruido y sensibilidad. | gui/comparison_view.py, gui/config_view.py |
| dBi | Decibel relative to isotropic antenna | Ganancia respecto a antena isotrópica, no potencia absoluta. | gui/config_view.py, simulator/channel.py |
| Hz | Hertz | Frecuencia o ancho de banda en ciclos por segundo. | gui/config_view.py, simulator/au915.py |
| kHz | Kilohertz | 1000Hz; BW125kHz=125000Hz. | simulator/au915.py, config/simulation_realistic.yaml |
| MHz | Megahertz | 1000000Hz; frecuencia de canales/propagación. | gui/config_view.py, gui/simulation_service.py |
| ms | Millisecond | 0.001s; presentación del tiempo de símbolo. | gui/simulation_view.py, simulator/lora_phy.py |
| m | Metre | Metros para posiciones, distancias, alturas y profundidad. | gui/app.py, gui/config_view.py |
| P1–P6 | Posiciones uno a seis | Ubicaciones secuenciales del mismo nodo. | gui/results_view.py, gui/simulation_view.py |
| JSON | JavaScript Object Notation | Payload UTF-8 y nombres de obstáculos pendientes en CSV. | simulator/realistic_runner.py, telemetry/database.py |
| UTF-8 | Unicode Transformation Format,8-bit | Codificación de texto/JSON/CSV. | gui/app.py, gui/simulation_service.py |
| ISO8601 | Formato de fecha/hora ISO8601 | Timestamp conservado por isoformat; puede incluir zona si entrada la contiene. | gui/config_view.py, gui/simulation_service.py |
| UTC | Coordinated Universal Time | Procesamiento SQLite y avance temporal con datetime aware. | simulator/realistic_simulation.py, simulator/simulation.py |
| RNG | Random Number Generator | Generadores locales de NumPy y ramas SeedSequence. | simulator/au915.py, simulator/channel.py |
| AST | Abstract Syntax Tree | Estructura usada para inventariar firmas en esta auditoría; no modelo físico. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| TCP | Transmission Control Protocol | Transporte subyacente del broker MQTT local configurado. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| ACK | Acknowledgement | No hay ACK LoRaWAN en el modelo. | telemetry/mqtt_subscriber.py |
| CONNACK | Connection acknowledgement | Confirmación MQTT de conexión usada por Paho. | telemetry/__init__.py, tests/test_mqtt_subscriber.py |
| SUBACK | Subscription acknowledgement | Confirmación MQTT de suscripción antes de estado listo. | telemetry/__init__.py, tests/test_mqtt_subscriber.py |
| ITU-R | International Telecommunication Union, Radiocommunication Sector | Referencias P.833/P.526 declaradas en excess_loss.py. | simulator/excess_loss.py |
| SF7 | Spreading Factor7 | Configuración inicial del experimento. | simulator/lora_phy.py, simulator/reception.py |
| BW125 | Bandwidth125kHz | Atajo de documentación para125000Hz. | simulator/au915.py, simulator/realistic_simulation.py |
| d0 | Reference distance | Distancia de referencia de log-distance. | simulator/propagation.py, simulator/realistic_simulation.py |
| rho | Coeficiente autorregresivo | Adimensional entre0 inclusivo y1 exclusivo. | gui/config_view.py, simulator/realistic_shadowing.py |
| sigma | Desviación estándar | En dB; no debe confundirse con varianza en dB². | gui/config_view.py, gui/simulation_service.py |
| Am | Maximum vegetation attenuation | Atenuación de saturación vegetal, dB. | simulator/excess_loss.py, simulator/realistic_simulation.py |
| gamma | Specific vegetation attenuation | Atenuación por unidad de profundidad, dB/m. | simulator/excess_loss.py, simulator/realistic_simulation.py |
| uplink | Enlace ascendente | Mensaje del nodo hacia gateway. | gui/simulation_view.py, simulator/au915.py |
| baseline | Línea base | Referencia ideal para comparación. | gui/config_view.py, gui/simulation_service.py |
| shadowing | Sombreado estadístico | Variación gaussiana en dB; no asignación fija por material. | gui/config_view.py, gui/simulation_service.py |
| fading | Desvanecimiento | No se implementan modelos Rayleigh/Rician. | Sin aparición literal localizada: no verificado en el código como término; inclusión explicativa. |
| Fresnel | Zona de Fresnel | Región geométrica de propagación analizada por su primera zona. | simulator/environment.py, simulator/excess_loss.py |
| P.833 | Recomendación ITU-RP.833 | Ley de atenuación vegetal con parámetros explícitos. | simulator/excess_loss.py, config/simulation_realistic.yaml |
| P.526 | Recomendación ITU-RP.526 | Aproximación de difracción por borde idealizado. | simulator/excess_loss.py |
| SX1262 | Identificador de circuito de radio | Nodo mencionado en comentarios YAML; hardware no operado por Python. | config/simulation_realistic.yaml |
| SX1302 | Identificador de concentrador | Gateway mencionado en comentarios; caracterización no verificada. | config/simulation_realistic.yaml |
| SX1250 | Identificador de front-end RF | Gateway mencionado en referencia de sensibilidad. | config/simulation_realistic.yaml |

**dB, dBm y dBi no son intercambiables:** restar dos potencias en dBm produce diferencia en dB; una ganancia en dBi se combina con la potencia TX para el balance, pero no es una potencia emitida por sí misma. Las pérdidas se expresan como dB y se restan del balance; shadowing es una perturbación firmada que se suma según la convención implementada.

## 21. Estadísticas y validación final

Las líneas incluyen comentarios y blancos, excluyen .venv/cachés/temporales. Las funciones se cuentan por definición AST, no por invocaciones. No se confunde función de test con caso parametrizado.

| Indicador | Conteo |
|---|---:|
| Archivos Python | 53 |
| Archivos test_*.py en tests | 22 |
| Funciones públicas de nivel módulo fuera de tests (funciones principales) | 77 |
| Funciones de nivel módulo, incluidos helpers y tests | 585 |
| Todas las definiciones de funciones/métodos/nested | 723 |
| Clases, incluidos auxiliares de tests | 42 |
| Definiciones test_* en tests | 444 |
| Líneas Python | 9731 |
| Casos aprobados actuales | 1512 |

Distribución: simulator16 archivos, telemetry4, gui10, tests23 (22 tests y su __init__). Total53. Los módulos principales y sus dependencias están en el catálogo y ruta de lectura.

Se ejecutó el equivalente exacto del comando solicitado con el pytest del entorno del proyecto:

~~~powershell
pytest -q --basetemp=.\.pytest_tmp
~~~

Salida final: **1512 passed in 16.58s**. Antes se comprobó que el directorio temporal resolviera dentro de simulation y no fuese un enlace. No se cambiaron pruebas para lograr este resultado.

Se verificaron las cuatro ayudas argparse mediante --help (código0), la cobertura de todos los Python en el catálogo, las referencias a tests y las firmas/clases contra AST. La auditoría de SQLite fue mode=ro. Las dependencias externas en vivo y la precisión experimental no quedan validadas por estas comprobaciones.

### Elementos no verificables y motivo

- Grafana: solo README/enlace localhost; faltan datasource, dashboards y consultas.
- ChirpStack y hardware físico: no hay despliegue, firmware ni mediciones archivadas.
- Calibración/bibliografía concreta de n=3.5/sigma4.47/NF6 y ficha del equipo/antena: comentarios iniciales, sin documentación primaria local que los confirme.
- Resultado ideal CSV: no existe archivo guardado; no se inventó una corrida.
- Procedencia/semilla de CSV y base histórica: metadatos insuficientes; no se adjudica una etiqueta de escenario inexistente.
- Tabla prueba: estructura/fila contabilizadas, propósito de creación no verificado en el código.
- Historia Git/fechas de construcción: la cronología es reconstrucción técnica, no registro de commits.
- Mosquitto instalado/activo y disponibilidad del dashboard: no se hicieron conexiones externas para esta tarea.

Todos los archivos Python del inventario sí tienen subsección. No quedó un módulo existente sin identificar; las reservas anteriores afectan información ausente o externa, no código omitido.

### Integridad del proyecto y extensión documental

La comparación SHA-256 de los 60 archivos originales del inventario no detectó cambios: Python, tests, YAML, CONF, README, CSV y SQLite permanecen iguales. El único archivo documental añadido es docs/DOCUMENTACION_COMPLETA_SIMULADOR_LORAWAN.md. Se excluyen de esta comparación los temporales/cachés de pytest, el entorno y archivos compilados.

Extensión orientativa: unas 48 páginas equivalentes a 450 palabras por página; no es una paginación renderizada. Tablas, firmas y formato de impresión pueden aumentar considerablemente la extensión física.
