# Auditoría y decisiones de la migración V2 Parte 1

Fecha: 6 de noviembre de 2026. Proyecto trabajado directamente:
simulation. Sin operaciones Git, ramas, commits, tags ni otra copia
del proyecto. El respaldo externo pertenece al usuario.

## Estado previo comprobado

Se inspeccionaron las carpetas simulator, gui, telemetry, tests, config, docs y
data. .v2_validation/baseline.json conserva el inventario/hash de 67 archivos
relevantes, símbolos Python, tablas SQLite y los 576 paquetes de cada escenario
antes de modificar el motor. La suite inicial pasó: **1639 pruebas, 34.24 s**.

- Entrada previa: python -m gui.app, interfaz Tkinter y matplotlib.
- Servicios existentes: gui/simulation_service.py, sin ecuaciones RF.
- Ideal GUI: FSPL forzada en memoria desde simulation.yaml; no se confunde el
  archivo general, que selecciona log_distance, con el baseline de la GUI.
- Realista: realistic_simulation.py; AR(1), geometría 3D y AU915 independientes.
- Propagación, potencia recibida: propagation.py.
- Ruido térmico/SNR: channel.py; recepción booleana: reception.py.
- Métricas y calendario: simulation.py y realistic_simulation.py.
- Fresnel, obstáculos, difracción/vegetación: fresnel, environment, excess_loss.
- Canales: au915.py; shadowing espacio/tiempo: realistic_shadowing.py.
- Barrido: sensitivity_runner.py; atenuación controlada sin PDR artificial.
- Payload regional sintético: telemetry/soil_telemetry.py y soil_telemetry.yaml.
- MQTT: publisher/subscriber opcionales. SQLite: database.py y telemetry.db.
- Grafana: referencia legacy al navegador localhost:3000; aislada de V2.
- Resultados archivados: realistic_nominal.csv, sensitivity_analysis.csv y DB.

## Separación de responsabilidades

webapp/services.py prepara una copia en memoria del perfil, valida entradas y
llama a los motores existentes. realistic_simulation.py recibe opcionalmente un
perfil en memoria y un evaluador de pérdida determinística. Sin estas nuevas
entradas mantiene el cálculo log-distance original. FSPL/log-distance no se
reimplementan.

webapp/app.py conecta controles, botones y resultados. webapp/figures.py usa
Plotly para mapas, gráficas y perfil geométrico. Las ecuaciones de Fresnel se
reutilizan desde fresnel.py. webapp/jobs.py delega las pruebas al subproceso
cancelable existente. La aplicación no usa Tk, broker MQTT, DB ni Grafana.

Las corridas solo se calculan con SIMULAR o con el botón explícito de barrido.
Hover, zoom, navegación y selección no ejecutan RF. Se conservan dos resultados
recientes en memoria del navegador; no es un sistema de historial científico.

## Cambios científicos explícitos

1. FSPL, log-distance, RSSI, ruido, SNR, shadowing, geometría, canales y recepción
   anteriores conservan sus ecuaciones. Los valores del YAML permanecen intactos.
2. Two-Ray es un modelo nuevo comparativo: Friis exacto hasta
   d_cross=4*pi*ht*hr/lambda y aproximación asintótica d^-4 después. Supone suelo
   liso plano y alturas positivas; no estima permitividad ni interferencia
   coherente. Cerca no se utiliza indebidamente la ley d^-4.
3. Hata es la formulación original para ciudad pequeña/mediana con correcciones
   suburbana y abierta. No incorpora COST231. Fuera de su dominio se expone
   una extrapolación mediante advertencias, tanto en la función pública como
   en la web. La parcela oficial está fuera por distancia y altura del gateway.
4. Único cambio legítimo en evaluación: exactamente 95 % de PDR ya no acredita
   el objetivo. acceptance.meets_reception_target centraliza pérdida <5 %,
   equivalente a PDR >95 %. Los wrappers existentes delegan; se corrige también
   la etiqueta legacy. El criterio nunca se usa para modificar received.
5. Las únicas expectativas anteriores actualizadas son la frontera inclusiva
   y su aserción relacionada en test_sensitivity_runner.py, porque el requisito
   actual cambió explícitamente. No se borran ni omiten ensayos.

## Fuentes de los modelos añadidos

- M. Hata, “Empirical Formula for Propagation Loss in Land Mobile Radio Services”,
  IEEE Transactions on Vehicular Technology, 29(3), 317–325, 1980.
  DOI: https://doi.org/10.1109/T-VT.1980.23859
- ns-3 Model Library, TwoRayGroundPropagationLossModel y
  OkumuraHataPropagationLossModel:
  https://www.nsnam.org/docs/release/3.25/models/html/propagation.html
- Código ns-3 de Hata y sus correcciones:
  https://www.nsnam.org/docs/release/3.21/doxygen-old/okumura-hata-propagation-loss-model_8cc_source.html
- Plotly, mapas MapLibre y estilos OpenStreetMap:
  https://plotly.com/python/tile-map-layers/
- Dash, callbacks y State:
  https://dash.plotly.com/advanced-callbacks

Estas fuentes respaldan formulaciones o herramientas, no calibran n=3.5,
sigma=4.47 dB, NF=6 dB, alturas o ganancias de esta parcela.

## Regresión de referencia

Con inicio 2026-10-18T00:00:00, la misma identificación de nodo y seed=42:

| Escenario | Enviados | Recibidos | PDR | RSSI mínimo dBm | SNR mínimo dB |
|---|---:|---:|---:|---:|---:|
| Ideal original | 576 | 576 | 100 % | -66.30869375381488 | 50.72220611610456 |
| Realista nominal original | 576 | 576 | 100 % | -104.38142548859564 | 12.649474381323799 |

La comparación posterior valida todos los campos RF de los 576 paquetes,
además de las métricas. No codifica estos resultados como salida del simulador.
La telemetría se adjunta después y se verifica que no cambia los campos RF.

## Límites y Parte 2

- Cálculos y gráficas son locales; solo las teselas del mapa geográfico necesitan
  Internet. Existe opción de desactivar esas teselas.
- El mapa de Quito es una referencia general aproximada, sin coordenadas
  levantadas de la parcela. El mapa técnico conserva el sistema cartesiano.
- El perfil AU915 multicanal se mantiene en BW125. El canal 65 BW500 sigue
  separado y deshabilitado; no se inventa otro plan regional al editar BW.
- Fresnel vacío no acredita despeje real. No se inventan pérdidas vegetales.
- Umbrales por SF, ganancias y parámetros de entorno requieren referencias o
  calibración. El software permite editarlos; no los infiere.
- Flask/Dash se ejecuta como servidor de desarrollo local; no se implementa un
  servicio de producción multiusuario.
- Grafana no forma parte de V2; el código legacy de GUI puede conservar su
  enlace anterior sin ser una dependencia del nuevo ejecutor.
- Quedan fuera de esta Parte 1 el dimensionamiento 4/6/8/12, el historial
  completo y la exportación avanzada. No se inicia automáticamente Parte 2.

La validación final detallada se registra en .v2_validation/final_report.json
y docs/V2_VALIDACION.md al concluir las comprobaciones.
