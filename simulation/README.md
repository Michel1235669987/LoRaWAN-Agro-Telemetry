# Simulador LoRaWAN V2

Aplicación científica local en **Dash + Plotly** sobre el motor Python existente.
Representa **un nodo físico evaluado secuencialmente en P1–P6**: 96 mensajes por
posición, cada 15 minutos simulados durante 24 h; 576 mensajes en seis días.
La interfaz Tkinter anterior permanece disponible como legacy.

## Instalación y ejecución en PowerShell

Desde la raíz del repositorio, cree el entorno como se indica en el README principal:

    cd simulation
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m webapp.app

Abrir **http://127.0.0.1:8050**. Si ya se activó el entorno:

    python -m webapp.app

El ejecutor acepta --host, --port y --config. Por defecto escucha solo en
127.0.0.1:8050 y lee config/simulation_realistic.yaml. No ejecuta RF al arrancar.
Pulse **SIMULAR** para aplicar la configuración. Los cambios de posición, hover,
zoom, inspección de paquetes y comparación utilizan resultados ya calculados.

Las dependencias web verificadas son Dash 4.5.0 y Plotly 6.9.0. El entorno de
validación del proyecto usa Python 3.14.4. requirements_v1_stable.txt se conserva
como registro anterior; requirements.txt es el punto de instalación V2.

## Arquitectura

    simulator/ + telemetry/soil_telemetry.py
                    ↓
             webapp/services.py
                    ↓
               webapp/app.py
                    ↓
             webapp/figures.py
                    ↓
           Dash / Plotly / navegador

Las ecuaciones RF pertenecen al motor, no a los callbacks. La extensión opcional
profile/path_loss_evaluator de run_realistic_simulation permite configurar en
memoria sin escribir YAML. Si esos argumentos se omiten, se conserva la ruta
matemática anterior del nominal. La nueva aplicación no importa Tkinter.

**Grafana NO forma parte del simulador V2.** No se necesita localhost:3000.
MQTT es opcional y está desacoplado: no hace falta un broker para calcular,
visualizar o exportar la simulación. SQLite y los módulos MQTT siguen disponibles
y sus pruebas permanecen en la suite. La web conserva los CSV históricos y perfiles. El historial se guarda explícitamente
en una tabla nueva simulation_runs_v2 dentro de data/telemetry.db; telemetry y las
otras tablas existentes no se alteran.

## Navegación y mapas

- Dashboard: tarjetas RSSI, SNR, PDR, pérdida y ambos márgenes; configuración
  efectiva, mapa técnico y mapa geográfico de referencia.
- Escenario: posiciones oficiales, alturas, distancias 2D/3D y perfil Fresnel.
- Radio: SF, BW, CR, TX, receptor, ganancias y canales habilitados.
- Propagación: modelo base, exponentes, shadowing, efectos opcionales y entorno Hata.
- Resultados: P1–P6 y TOTAL, gráficas, paquete seleccionado y datos sintéticos.
- Análisis: comparación de las últimas corridas Ideal/Realista y barrido de
  atenuación controlada; no es Monte Carlo.
- Metodología: ecuaciones documentales, procedencia, límites y pruebas en proceso secundario.
- Comparar modelos: cinco estrategias con geometría 3D, radio y semilla comunes.
- Mapas de calor: malla determinística RSSI/SNR y condición de recepción, sin interpolar seis muestras.
- Dimensionamiento: 4/6/8/12 ubicaciones, resolución geométrica, enlaces y tráfico teórico.
- Escenarios y exportación: TESIS_OFICIAL, JSON validado, CSV enriquecido y HTML.
- Historial: guardado explícito SQLite y recuperación de configuraciones.

El mapa técnico usa coordenadas locales en metros y conserva:
P1=(5,6.25), P2=(20,6.25), P3=(35,6.25), P4=(5,18.75),
P5=(20,18.75), P6=(35,18.75), G=(20,-250.5).
Dos vistas permiten leer la parcela de 40 × 25 m y el enlace completo al gateway.
La selección de posición actualiza la información del trayecto.

El mapa MapLibre/OpenStreetMap se centra aproximadamente en el sur de Quito;
**no identifica la ubicación exacta de la parcela** y nunca aporta distancias RF.
Permite zoom y desplazamiento sin token propietario. Las teselas necesitan
Internet; el resto de la aplicación y todos los cálculos funcionan localmente.
Puede desactivar la cartografía para evitar sus solicitudes externas.

## Escenarios y modelos

**Ideal / baseline:** reutiliza simulation.py con FSPL, distancia horizontal,
frecuencia fija del perfil general, shadowing cero y pérdidas adicionales cero.
Las ganancias, ruido y umbrales se conservan del perfil general original; Ideal
no significa un receptor sin ruido.

**Realista nominal:** reutiliza run_realistic_simulation() con distancia 3D,
canales reales AU915, log-distance, shadowing espacial/temporal existente y
umbrales explícitos. Los parámetros editados se aplican solo en memoria. La
comparación muestra la última configuración ejecutada, que puede diferir del
preset nominal; revise la tabla de parámetros efectivos.

Modelos seleccionables en el perfil realista:

| Modelo | Implementación y alcance |
|---|---|
| FSPL / Friis | FSPL histórica reutilizada, constante 32.44; comparación determinística. |
| Log-Distance | Implementación existente con d0 y n, sin shadowing. |
| Log-Distance + Shadowing | Ruta nominal existente con componente espacial y AR(1). |
| Two-Ray Ground | Transición continua de Friis exacto a la aproximación d^-4 en d_cross=4*pi*ht*hr/lambda. Suelo plano idealizado; no reflexión coherente exacta. |
| Okumura-Hata | Original para ciudad pequeña/mediana, con correcciones suburbana o abierta/rural. Advertencias visibles fuera del dominio. |

La rama Friis de Two-Ray utiliza c exacta; puede diferir ligeramente de FSPL
histórica por el redondeo de la constante. Esa elección pertenece al modelo nuevo
y no modifica el baseline. Con alturas nominales, el enlace está por debajo de
d_cross y Two-Ray usa su rama Friis.

Hata exige para interpretación dentro de dominio: 150–1500 MHz, 1–20 km,
gateway/base 30–200 m, nodo/móvil 1–10 m. El escenario oficial (~257–270 m y
gateway de 15 m) queda fuera en distancia y altura; se calcula una **extrapolación
comparativa con advertencias**, sin recortar entradas ni presentarla como validada.

## AU915, configuración y procedencia

Preset: AU915, SF7, BW125, CR 4/5 y TX 14 dBm. Canales iniciales 8–15:
916.8, 917.0, 917.2, 917.4, 917.6, 917.8, 918.0 y 918.2 MHz.
Canal 65: 917.5 MHz, BW500, separado y deshabilitado. El perfil multicanal V2
exige BW125; otro BW puede explorarse en Ideal como comparación analítica.
La selección pseudoaleatoria reutilizada no modela MAC completo, colisiones ni
planificación de red. No se cambia a US915.

SF, BW, CR, TX, canales, sensibilidad, umbral SNR, NF, ganancias, n, sigmas,
extra loss, alturas y semilla son editables con validación. Cambiar SF no inventa
otros umbrales: ajuste sensibilidad/SNR con evidencia del receptor. CR se conserva
como configuración; el motor no simula FEC ni airtime completo.

n=3.5, sigma espacial=4.47 dB y NF=6 dB son **supuestos iniciales/provisionales,
pendientes de calibración**; no se acredita aquí una fuente exacta que los convierta
en mediciones o características definitivas del sitio. Alturas y ganancias también
son provisionales. La semilla inicial 42 garantiza reproducibilidad bajo iguales
parámetros; no tiene significado físico.

Fresnel se reutiliza como métrica geométrica. Difracción ITU-R P.526 solo actúa
sobre obstáculos configurados. Vegetación ITU-R P.833 requiere profundidad y
coeficientes explícitos: null no se sustituye por valores inventados. Inventario
vacío implica exceso aplicado cero; no demuestra despeje real.

## Recepción, criterio y telemetría

La recepción sigue dependiendo únicamente de RSSI >= sensibilidad **y**
SNR >= umbral. No se añade pérdida artificial.

El criterio posterior se centraliza en simulator/acceptance.py:

    pérdida < 5 %  ⇔  PDR > 95 %

Exactamente 5 % de pérdida / 95 % PDR **no cumple**. Los helpers anteriores
delegan en esta función. Se actualizaron únicamente las expectativas antiguas
de la frontera inclusiva en test_sensitivity_runner.py; los conteos/paquetes
del nominal y del barrido no cambian. Los CSV históricos no se reescriben.

Los campos soil_temperature_c y soil_moisture_percent son **DATOS SINTÉTICOS**,
generados después de la radio por el adaptador existente. No se presentan como
VWC ni como mediciones del terreno, ni participan en RSSI, SNR o recepción.

La web conserva independientemente la última corrida de cada escenario. El CSV
enriquecido identifica scenario, distancias/canal, métricas por posición y márgenes.
Se puede guardar/cargar configuración JSON versionada y exportar configuración +
resultados JSON, gráficas PNG y HTML autocontenido. El historial es opcional y explícito.
Los snapshots de perfiles permiten reproducir escenarios sin releer un YAML cambiado.

La Parte 2 se documenta en [docs/V2_PARTE2.md](docs/V2_PARTE2.md), con el
informe de resultados y archivos en [docs/V2_PARTE2_VALIDACION.md](docs/V2_PARTE2_VALIDACION.md).

## Pruebas y límites

Ejecutar toda la suite:

    .\.venv\Scripts\python.exe -m pytest -q --basetemp=.\.pytest_tmp

La pestaña Metodología puede ejecutar y cancelar la suite en un subproceso.
Las pruebas verifican software y reproducibilidad, no calibración física de campo.
Consulte docs/V2_PARTE1.md y .v2_validation/ para auditoría, regresión y revisión
de navegador.

La simulación mantiene al **gateway** como receptor. El montaje de campo
Heltec TX → Heltec RX es otra condición experimental y no sustituye ese receptor.
No se implementan MAC completo, ADR, colisiones, retransmisiones, Rayleigh/Rice,
PER físico probabilístico ni latencia E2E real. El dimensionamiento 4/6/8/12 evalúa
enlaces secuenciales independientes; no simula tráfico simultáneo. Área/nodo y
distancia a una muestra no demuestran cobertura agronómica. Seis ubicaciones
pueden ser un compromiso de diseño, sin una afirmación de óptimo matemático.

GUI legacy, sin ser el punto de entrada recomendado:

    .\.venv\Scripts\python.exe -m gui.app
