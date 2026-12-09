# Auditoría final — LoRaWAN V2 Parte 2

Fecha UTC: 2026-11-07T00:07:21.956865+00:00. Proyecto: `simulation`.

Trabajo directo, sin Git, ramas, commits, tags ni copia del proyecto.

## Pruebas y revisión de navegador

**1877 aprobadas, 0 fallidas, 0 errores**, 37.70 s. Se conservaron 1765 y se añadieron 112; ningún archivo de pruebas anterior fue modificado.

Comando: `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.\.pytest_tmp`.

La revisión real en Edge/Playwright verificó preset, Ideal, Realista, cinco modelos, P1–P6, mapas, sensibilidad, 4/6/8/12, JSON, historial, CSV/JSON/HTML/PNG y vista móvil. Cero errores JavaScript o de consola. No se automatizó Tkinter.

El CSV después de guardar/cargar es idéntico byte por byte. La carga inválida conserva el estado y muestra un error. Hover y controles visuales no recalculan RF.

## Regresión científica

Igualdad exacta de todos los campos de 576 paquetes Ideal y 576 paquetes Realista frente al estado inicial, así como sus resúmenes. Ambos YAML, CSV históricos, ecuaciones, criterios de recepción y archivos de pruebas antiguos se conservan.

Se comprobaron 75 archivos protegidos sin cambios. Los 576 registros originales de telemetry conservan su hash de contenido.

| Modo | Enviados | Recibidos | Perdidos | PDR % | RSSI medio dBm | RSSI mínimo dBm | SNR medio dB | SNR mínimo dB |
|---|---|---|---|---|---|---|---|---|
| Ideal | 576 | 576 | 0 | 100.00 | -66.10 | -66.31 | 50.93 | 50.72 |
| Realista nominal | 576 | 576 | 0 | 100.00 | -99.62 | -104.38 | 17.42 | 12.65 |

## Comparación de modelos

Mismo escenario realista 3D y radio; Log-Distance + Shadowing incluye su realización estocástica, los otros modelos no. FSPL en esta tabla no es el baseline Ideal horizontal.

| Modelo | RSSI medio dBm | RSSI mínimo dBm | SNR medio dB | SNR mínimo dB | PDR % | Pérdida % | Margen RSSI dB | Margen SNR dB |
|---|---|---|---|---|---|---|---|---|
| fspl | -63.11 | -63.33 | 53.92 | 53.70 | 100.00 | 0.00 | 61.89 | 61.42 |
| log_distance | -99.42 | -99.80 | 17.61 | 17.23 | 100.00 | 0.00 | 25.58 | 25.11 |
| log_distance_shadowing | -99.62 | -104.38 | 17.42 | 12.65 | 100.00 | 0.00 | 25.38 | 24.92 |
| two_ray | -63.12 | -63.33 | 53.91 | 53.70 | 100.00 | 0.00 | 61.88 | 61.41 |
| hata | -92.24 | -92.64 | 24.79 | 24.39 | 100.00 | 0.00 | 32.76 | 32.29 |

Hata es una extrapolación fuera de dominio; Two-Ray usa su rama Friis en el nominal. Estas coincidencias o diferencias no acreditan una calibración del sitio.

## Sensibilidad calculada

Solo cambia extra_loss_db. Los resultados proceden del motor, no de porcentajes codificados para producir pérdidas. PDR >95 % / pérdida <5 % es un criterio posterior estricto.

| Extra dB | Recibidos | Perdidos | PDR % | Pérdida % | RSSI medio dBm | SNR medio dB | Cumple |
|---|---|---|---|---|---|---|---|
| 0 | 576 | 0 | 100.00 | 0.00 | -99.62 | 17.42 | Sí |
| 5 | 576 | 0 | 100.00 | 0.00 | -104.62 | 12.42 | Sí |
| 10 | 576 | 0 | 100.00 | 0.00 | -109.62 | 7.42 | Sí |
| 15 | 576 | 0 | 100.00 | 0.00 | -114.62 | 2.42 | Sí |
| 18 | 576 | 0 | 100.00 | 0.00 | -117.62 | -0.58 | Sí |
| 20 | 576 | 0 | 100.00 | 0.00 | -119.62 | -2.58 | Sí |
| 22 | 480 | 96 | 83.33 | 16.67 | -121.62 | -4.58 | No |
| 25 | 288 | 288 | 50.00 | 50.00 | -124.62 | -7.58 | No |
| 30 | 96 | 480 | 16.67 | 83.33 | -129.62 | -12.58 | No |

## P1–P6 nominal

| Posición | d2D m | d3D m | RSSI medio dBm | SNR medio dB | PDR % | Pérdida % | Margen RSSI dB | Margen SNR dB |
|---|---|---|---|---|---|---|---|---|
| P1 | 257.19 | 257.54 | -104.37 | 12.66 | 100.00 | 0.00 | 20.63 | 20.16 |
| P2 | 256.75 | 257.10 | -102.28 | 14.75 | 100.00 | 0.00 | 22.72 | 22.25 |
| P3 | 257.19 | 257.54 | -100.73 | 16.30 | 100.00 | 0.00 | 24.27 | 23.80 |
| P4 | 269.67 | 270.01 | -96.72 | 20.31 | 100.00 | 0.00 | 28.28 | 27.81 |
| P5 | 269.25 | 269.59 | -99.34 | 17.69 | 100.00 | 0.00 | 25.66 | 25.19 |
| P6 | 269.67 | 270.01 | -94.24 | 22.79 | 100.00 | 0.00 | 30.76 | 30.29 |

## Dimensionamiento

| N | m²/nodo | Separación media m | Distancia máxima a muestra m | d3D media m | RSSI medio dBm | SNR medio dB | PDR % | Eventos/día teóricos | Equipos N+1 | Complejidad N/6 |
|---|---|---|---|---|---|---|---|---|---|---|
| 4 | 250.00 | 12.50 | 11.79 | 263.54 | -101.20 | 15.83 | 100.00 | 384 | 5 | 0.67 |
| 6 | 166.67 | 12.50 | 9.76 | 263.63 | -99.62 | 17.42 | 100.00 | 576 | 7 | 1.00 |
| 8 | 125.00 | 10.00 | 8.00 | 263.58 | -100.21 | 16.82 | 100.00 | 768 | 9 | 1.33 |
| 12 | 83.33 | 8.33 | 6.51 | 263.58 | -99.42 | 17.61 | 100.00 | 1152 | 13 | 2.00 |

Todos los diseños dieron pérdida 0 % con estos parámetros. Cada ubicación recibió 96 evaluaciones, de manera secuencial. N×96 es tráfico diario proyectado, no tráfico simultáneo simulado. Hardware = N nodos + un gateway. Complejidad N/6 es un indicador declarado, no costo medido.

La distancia máxima a una muestra es una métrica geométrica, no cobertura agronómica. Seis conserva las ubicaciones oficiales y puede ser un compromiso entre resolución, tráfico, hardware y recursos; no se demuestra un óptimo matemático.

## Historial y exportación

Se añadió únicamente la tabla simulation_runs_v2. Hay 2 corridas de validación guardadas mediante la interfaz. telemetry conserva exactamente sus 576 filas; las tablas anteriores no se destruyeron ni modificaron.

JSON de escenarios versionado con validación, snapshots y seed; exportación de configuración + resultados JSON; CSV enriquecido; PNG Plotly; HTML imprimible autocontenido. Las descargas verificadas están en .v2_part2_validation/downloads, separadas de los CSV históricos de data.

## Archivos creados

- `simulation\simulator\layouts.py`

- `simulation\webapp\analysis.py`

- `simulation\webapp\analysis_figures.py`

- `simulation\webapp\scenarios.py`

- `simulation\webapp\exports.py`

- `simulation\webapp\part2.py`

- `simulation\telemetry\run_history.py`

- `simulation\tests\test_v2_analysis.py`

- `simulation\tests\test_v2_scenarios.py`

- `simulation\tests\test_v2_part2_app.py`

- `simulation\docs\V2_PARTE2.md`

- `simulation\docs\V2_PARTE2_VALIDACION.md`

## Archivos modificados

- `simulation\README.md`

- `simulation\data\telemetry.db` — solo tabla nueva de historial; telemetry preservada.

- `simulation\simulator\link_geometry.py`

- `simulation\simulator\realistic_shadowing.py`

- `simulation\simulator\realistic_simulation.py`

- `simulation\webapp\app.py`

- `simulation\webapp\assets\style.css`

- `simulation\webapp\figures.py`

- `simulation\webapp\services.py`


Evidencia adicional: .v2_part2_validation/ contiene baseline.json, logs de pruebas, driver de navegador, capturas, descargas, final_report.json y este generador audit_final.py. .v2_validation/server.json solo registra el PID/URL del servidor reiniciado.

## Advertencias y límites

- n=3.5, sigma=4.47 dB y NF=6 dB son provisionales; no calibrados en la parcela.

- Hata: distancia y altura del gateway fuera del dominio; extrapolación comparativa.

- Two-Ray: nominal por debajo de d_cross, rama Friis.

- Inventario vacío no acredita despeje real; coeficientes de vegetación permanecen null.

- Mallas determinísticas sin interpolar shadowing ni obstáculos fuera de ubicaciones inventariadas.

- Dimensionamiento secuencial; N×96 es tráfico proyectado, sin MAC concurrente.


Sin MAC completo, colisiones/interferencia multiusuario completas, ADR dinámico, ACK/retransmisiones completos, PER físico probabilístico, airtime completo, fading rápido avanzado ni latencia E2E real. Se mantiene un gateway receptor. La telemetría del payload está marcada SINTÉTICO. No se usa Grafana ni se requiere MQTT.

## Preset, metodología y ejecución

TESIS_OFICIAL carga la geometría oficial, gateway, AU915 8–15, SF7/BW125/CR4/5/TX14, Log-Distance + Shadowing y seed42. n/sigma/NF permanecen provisionales. Metodología en la web y V2_PARTE2.md documentan ecuaciones y límites sin duplicar cálculos.

```powershell
cd simulation
.\.venv\Scripts\python.exe -m webapp.app
```

URL local: **http://127.0.0.1:8050**. Servidor dejado activo en segundo plano.

Después de esta auditoría no se realizaron cambios de código, configuración o resultados. Se generaron únicamente este informe y final_report.json como evidencia final.
