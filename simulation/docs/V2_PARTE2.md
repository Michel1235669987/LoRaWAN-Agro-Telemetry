# Simulador LoRaWAN V2 — Parte 2

Implementación directa en `simulation`. No se utilizó Git ni se creó
otra copia del proyecto. Esta parte añade herramientas de análisis y gestión
sobre los motores ya existentes; no recalibra el entorno ni fuerza pérdidas.

## Ejecutar

```powershell
cd simulation
.\.venv\Scripts\python.exe -m webapp.app
```

URL: **http://127.0.0.1:8050**. La interfaz no calcula RF al arrancar.
Seleccione **Escenarios y exportación → Cargar TESIS_OFICIAL → SIMULAR**.
El servidor es local; MQTT no es obligatorio y Grafana queda excluido.
La cartografía OpenStreetMap es el único componente que necesita Internet.

## Arquitectura y responsabilidades

```text
Motores simulator/ existentes
  geometry / link_geometry / au915 / lora_phy / propagation
  realistic_shadowing / fresnel / environment / excess_loss / channel / reception
       ↓
  simulation.run_simulation (Ideal)
  realistic_simulation.run_realistic_simulation (Realista)
       ↓
  webapp.services: ejecución, resúmenes, snapshots y presentación de paquetes
       ↓
  webapp.analysis: modelos, P1–P6, mallas determinísticas, dimensionamiento
       ↓
  webapp.app + webapp.part2 → Dash + Plotly → navegador
       ↕
  webapp.scenarios: JSON validado y TESIS_OFICIAL
  webapp.exports: CSV / JSON / HTML; Plotly: PNG
  telemetry.run_history: SQLite, tabla nueva simulation_runs_v2
```

Las funciones de radio se reutilizan desde el motor. Los callbacks coordinan
servicios y construyen tablas; no implementan nuevamente las ecuaciones.
Las ecuaciones visibles en Metodología son documentación, no otra implementación.

Se añadieron argumentos **opcionales** de posiciones/nombres en
`link_geometry.py`, `realistic_shadowing.py` y `realistic_simulation.py`.
Su omisión mantiene P1–P6 y exactamente el flujo aleatorio anterior.
`simulator/layouts.py` crea las distribuciones adicionales.
El baseline Ideal no se generaliza ni sustituye con otro motor.

## Escenarios y modelos

Ideal conserva su perfil general original: FSPL horizontal, frecuencia fija,
shadowing cero y pérdidas adicionales cero. Tiene 576 paquetes (96 por posición).
Sus ganancias/umbrales/ruido proceden del perfil general, no del realista.

Realista nominal conserva distancia 3D, canales AU915 reales, log-distance,
shadowing espacial/temporal, efectos explícitos de obstáculos y receptor existente.

**COMPARAR MODELOS** usa el modo realista como escenario geométrico común:
misma distancia 3D, radio, ganancias, umbrales, canales y semilla. Solo cambia la
estrategia elegida; únicamente Log-Distance + Shadowing incorpora shadowing.
No se confunde esta comparación con el baseline Ideal horizontal.

| Modelo | Alcance |
|---|---|
| FSPL/Friis | Referencia ideal determinística reutilizada. |
| Log-Distance | d0 y n existentes; sin componente aleatoria. |
| Log-Distance + Shadowing | Misma ruta nominal de radio, componente espacial y temporal AR(1). |
| Two-Ray Ground | Transición Friis/d⁻⁴ del módulo existente, suelo plano idealizado. |
| Okumura-Hata | Comparación empírica con advertencias de extrapolación. |

Hata está fuera de dominio para la distancia y altura de gateway oficiales.
Su salida se conserva como comparación, no como validación física del sitio.
Two-Ray usa la rama Friis por debajo de su distancia de cruce; la constante
exacta puede producir una diferencia mínima respecto de FSPL histórica.
Ninguno introduce una tasa artificial de pérdida.

Las tablas muestran RSSI/SNR medios y mínimos, PDR, pérdida, ambos márgenes y
advertencias desplegables. Las cuatro gráficas resumen modelo frente a RSSI,
SNR, PDR y pérdida. Cero pérdidas se identifica sin barras ficticias.

## Ideal vs Realista y P1–P6

Se conserva una corrida independiente por cada modo. Ejecutar uno no borra el
otro. La comparación presenta RSSI, SNR, PDR, pérdida y márgenes RSSI/SNR.
Resultados contiene otra tabla P1–P6 con las mismas métricas y distancias 2D/3D.
La distancia 3D mostrada para Ideal es solo referencia geométrica:
su cálculo RF continúa usando distancia horizontal.

Los márgenes son diferencias frente a los umbrales ya calculados, sin volver
a decidir recepción. El PDR proviene del conteo del motor.

## Sensibilidad del margen

Niveles iniciales: 0, 5, 10, 15, 18, 20, 22, 25 y 30 dB.
Cambia únicamente `extra_loss_db`; geometría, canales, shadowing, radio, receptor,
obstáculos y semilla permanecen iguales. No es una calibración ni una atribución
de estas atenuaciones a muros, viviendas o vegetación del sitio.
Los valores históricos se usan en pruebas de regresión, nunca para fabricar
resultados. El criterio se evalúa después:

**pérdida < 5 % ⇔ PDR > 95 %**, estricto; exactamente 95 % no cumple.

## Mapas de calor

Malla de 21 × 21 puntos sobre 40 × 25 m. Cada celda evalúa las funciones
existentes del modelo base, usando el primer canal habilitado como frecuencia
fija de referencia; Ideal conserva su frecuencia fija original.
No se interpola el RSSI de seis muestras aleatorias.

El campo muestra la parte determinística sin un campo continuo de shadowing
ni pérdidas de obstáculos en ubicaciones sin inventario. Los marcadores P1–P6
muestran las medias de la corrida y pueden diferir porque sus paquetes sí
incluyen los efectos configurados. Se muestran límites, coordenadas en metros,
modelo, modo, frecuencia, escala dBm/dB y esta limitación.
El mapa binario se llama **Condición de recepción**, con escala fija 0/1:
no es probabilidad real de recepción ni PER.

## Dimensionamiento 4 / 6 / 8 / 12

Distribuciones de centros de celdas para 4, 8 y 12; para seis se conservan
**exactamente** P1–P6. El gateway sigue siendo el receptor.

| Dispositivos proyectados | Área/nodo (m²) | Eventos/nodo/día | Eventos/día teóricos | Hardware N+gateway |
|---:|---:|---:|---:|---:|
| 4 | 250.00 | 96 | 384 | 5 |
| 6 | 166.67 | 96 | 576 | 7 |
| 8 | 125.00 | 96 | 768 | 9 |
| 12 | 83.33 | 96 | 1152 | 13 |

Cada ubicación se evalúa secuencialmente durante 24 h con 96 eventos, no en
tráfico concurrente. N×96 es la proyección diaria si se desplegaran N equipos,
no una simulación de MAC simultáneo. En ubicaciones nuevas no se trasladan
obstáculos asociados a otras coordenadas: el inventario queda explícitamente
pendiente y se emite un aviso.

Indicadores:
- Separación: media de la distancia al vecino más cercano.
- Resolución geométrica: máxima distancia a una muestra en una malla de
  161 × 101 puntos de la parcela; no radio de sensor ni cobertura calibrada.
- Distancias al gateway: medias 2D/3D y máximo 3D.
- RSSI/SNR, PDR y pérdida: resúmenes de los paquetes realmente evaluados.
- Complejidad relativa: N/6, indicador de cantidad de nodos; no costo medido.

Seis puede defenderse como compromiso entre resolución espacial, cobertura
de sensado que deberá validarse, tráfico, complejidad y recursos disponibles.
El simulador **no demuestra** que seis sea matemáticamente óptimo.
Ni área/nodo ni PDR de 100 % acreditan cobertura agronómica.
Cambiar el número de ubicaciones también cambia el conjunto de realizaciones
espaciales evaluadas: no implica una mejora causal del modelo por añadir nodos.

## JSON, preset e historial

TESIS_OFICIAL carga 40 × 25 m, P1–P6, G=(20,−250.5), AU915, canales 8–15,
SF7/BW125/CR4/5/TX14, Log-Distance + Shadowing y seed42.
Lee los valores científicos actuales del perfil, sin escribirlo.
n=3.5, sigma=4.47 dB y NF=6 dB son provisionales y pendientes de campo.

Guardar configuración no requiere simular primero. El JSON incluye:
schema_version=1, application_version=2.0, nombre, modo, modelo, fecha inicial,
node_id, semilla, dimensiones, posiciones, gateway, región, radio, canales,
sensibilidad, umbral, NF, ganancias, n/d0, sigmas/rho, extra loss, efectos,
inventario y snapshots de ambos perfiles.

La carga valida estructura, versión, tipos, rangos, consistencia y obstáculos
dentro del trayecto. Un archivo inválido muestra un error y conserva el estado.
La carga no ejecuta radio: actualiza controles; SIMULAR aplica esa configuración.
El escenario oficial conserva dimensiones, coordenadas y gateway. Los diseños
alternativos pertenecen al análisis de dimensionamiento, no a una edición libre
del escenario oficial.

Los snapshots permiten reproducir paquetes aunque después cambien los YAML.
Fecha inicial, parámetros y semilla iguales reproducen también canales,
shadowing, recepción y payload sintético.

El historial se escribe solo con **Guardar corrida seleccionada**. Añade
`simulation_runs_v2` en `data/telemetry.db`; no altera `telemetry` ni otras tablas.
Guarda UUID, fecha UTC, modelo/modo, semilla, SF/BW/TX/n/sigma, métricas principales,
configuración y resultado JSON completos. Las lecturas son de solo lectura y
no crean una base o tabla inexistente. Cargar una corrida recupera su
configuración; SIMULAR vuelve a ejecutarla reproduciblemente.
Las pruebas usan bases temporales. La validación de navegador añade únicamente
corridas de prueba a la tabla nueva; el recuento consta en la auditoría.

## Exportaciones

- CSV por corrida: los 576 paquetes con scenario, posición, frecuencia/canal,
  d2D/d3D, RSSI/SNR, recepción, PDR/pérdida por posición y márgenes, además
  de los campos originales. Ideal exporta canal vacío y distance_3d_used=False.
- JSON: configuración versionada + resultados y advertencias.
- PNG: botón de cámara en la barra Plotly de cada gráfica.
- HTML: resumen imprimible con fecha UTC, parámetros, tablas, cuatro gráficas
  y Plotly embebido; no necesita CDN ni generador Word/PDF.

La aplicación descarga archivos al navegador; no sobrescribe CSV históricos.
Los datos de temperatura/humedad del payload están marcados **SINTÉTICO**,
sin atribuirles carácter de medición física.

## Limitaciones y validación

Sin MAC LoRaWAN completo, colisiones multiusuario completas, ADR dinámico,
ACK/retransmisiones completos, PER físico probabilístico, airtime completo,
fading rápido avanzado, latencia E2E real o interferencia simultánea completa.
No se implementan nuevos modelos en esta parte ni se inventan obstáculos.
No hay optimización formal del número de dispositivos ni calibración del sitio.

Pruebas:
```powershell
cd simulation
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.\.pytest_tmp
```

La Parte 1 se verificó primero: 1765 pruebas y revisión de navegador sin errores.
Se añadieron pruebas de comparaciones, dimensionamiento, mapas, criterio estricto,
JSON/snapshots, exportaciones, SQLite temporal y callbacks. No se alteraron pruebas
antiguas. Los resultados y manifiesto final constan en **V2_PARTE2_VALIDACION.md**
y `.v2_part2_validation/final_report.json`.
