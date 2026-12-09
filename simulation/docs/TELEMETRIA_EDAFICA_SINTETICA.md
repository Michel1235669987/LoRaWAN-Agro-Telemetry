# Telemetría edáfica sintética

Actualización: 27 de octubre de 2026.

**TELEMETRÍA EDÁFICA SINTÉTICA BASADA EN REFERENCIAS REGIONALES DE QUITO/PICHINCHA**

**NO MEDIDO EN PARCELA.** Durante esta etapa no se dispone de mediciones de humedad
y temperatura obtenidas directamente en la parcela agroecológica del proyecto.
El payload representa la información que posteriormente adquirirán los sensores
físicos, no una caracterización agronómica del sitio.

Se adoptó **32 % como condición nominal sintética basada en referencias regionales
de Quito/Pichincha**. No es una lectura de la parcela ni un umbral óptimo para un
cultivo. Los extremos 20 % y 38 % son decisiones del generador.

Se adopta provisionalmente **13 °C como valor central para la generación de
telemetría sintética, pendiente de validación mediante el sensor físico**.
Clasificación: **ESTIMACIÓN INICIAL PARA SIMULACIÓN / PENDIENTE DE VALIDACIÓN
EXPERIMENTAL**. No se convierte temperatura del aire en temperatura del suelo.

## Inspección e integración

Antes del cambio se revisaron los módulos, perfiles, GUI, exportadores, publisher,
subscriber, esquema SQLite y pruebas:

- ConfigView pedía cuatro límites manuales. SyntheticSensorConfig y el generador
  uniforme siguen disponibles por API para compatibilidad; la GUI normal ya no los pide.
- Packet ya tenía soil_moisture_percent y soil_temperature_c opcionales.
  RealisticPacket no los tenía. SoilRealisticPacket extiende esa dataclass solo
  con ambos campos de payload; conserva todos los atributos radioeléctricos.
- Los servicios de GUI calculan primero la radio y después añaden el payload.
  Se conserva el mismo resumen de recepción y la asociación por timestamp,
  posición y secuencia. Las muestras auxiliares sirven a la reproducción.
- El CSV GUI conserva los campos de radio y añade los sensores, telemetry_type=synthetic
  y telemetry_source=regional_reference_synthetic. No sobrescribe CSV históricos.
- La CLI MQTT utiliza un adaptador que llama al motor existente y luego incorpora
  los valores automáticos. Los rangos explícitos antiguos permanecen como modo
  de compatibilidad para pruebas. El serializador admite Packet y RealisticPacket,
  incluidos los paquetes enriquecidos; no cambia topics, QoS ni received.
- Subscriber y SQLite ya admiten ambos campos numéricos. No se modificaron, no
  se migró ninguna tabla ni se escribió en data/telemetry.db durante las pruebas.
  La columna opcional de procedencia del CSV no se añade al esquema SQLite.
- Los motores y runners radioeléctricos directos mantienen sus contratos anteriores.
  Para añadir el payload desde otra API se utiliza with_soil_telemetry después
  de generar paquetes; no se cambian los valores por defecto del motor.

## Configuración independiente

La fuente de los valores es config/soil_telemetry.yaml. Los perfiles
config/simulation.yaml y config/simulation_realistic.yaml permanecen intactos.

| Parámetro | Valor | Procedencia | Estado |
|---|---:|---|---|
| VWC mínimo C04 | 3 % | EPN [1] | Referencia regional publicada; no límite del generador |
| VWC medio C04 | 27 % | EPN [1] | Referencia regional publicada |
| VWC máximo C04 | 42 % | EPN [1] | Referencia regional publicada |
| VWC saturación C04 | 54 % | EPN [1] | Referencia regional publicada; no objetivo |
| Humedad natural M5028 | ≈31 % | EPN [2] | Referencia regional publicada |
| Humedad nominal | 32 % | Selección basada en referencias | Simulación |
| Humedad normal | 27–38 % | Diseño del generador | Simulación |
| Humedad absoluta | 20–42 % | Diseño + referencia superior | Simulación |
| Temperatura nominal | 13 °C | Estimación inicial | Provisional |
| Temperatura normal | 11–15 °C | Intervalo sintético | Provisional |
| Temperatura absoluta | 9–17 °C | Límites internos del generador | Provisional |
| Temperatura real de parcela | No disponible | Medición futura | Pendiente |

El porcentaje de humedad sintética se interpreta como escala volumétrica de
referencia: 0.27 m³/m³ equivale a 27 %. El dato de humedad natural M5028 se conserva
con la denominación de su fuente; no se deriva una conversión gravimétrica ni
una calibración del sensor de la parcela a partir de ese número.

## Evolución temporal y reproducibilidad

Se evalúan exclusivamente los timestamps ya existentes: 96 por posición,
576 totales, separados 15 minutos. No se crea un reloj ni calendario adicional.

Temperatura: ciclo cosenoidal diario centrado en el valor nominal, amplitud 1.5 °C,
máximo sintético a las 15:00 y mínimo a las 03:00, más perturbación suavizada.
Los puntos de perturbación horarios proceden de una normal con desviación
0.2 °C, truncada a ±3 desviaciones e interpolada mediante una transición cosenoidal.
Por tanto, 0.2 °C describe los puntos de ruido antes de suavizar y limitar; no
es una desviación medida ni la desviación exacta de la serie final.

Humedad: variación alrededor de 32 %, con puntos normales separados 6 horas,
desviación de 1 punto porcentual, truncados a ±3 desviaciones e interpolados
suavemente. Estos parámetros de suavidad son decisiones de software, no
correlaciones o variabilidad estimadas del suelo de Quito.

Ambas salidas se acotan al intervalo normal, incluido dentro de los límites
absolutos. En este modo nominal no se introducen causas para salir del intervalo
normal. No se pretende recorrer todo el intervalo ni reproducir una distribución
estadística regional. No hay riego, precipitación, evapotranspiración ni control
agronómico.

Cada punto pseudoaleatorio utiliza numpy.random.default_rng y SeedSequence con
una rama propia (832), un identificador de variable y su índice temporal absoluto.
No se consume el RNG de radio ni el estado global de NumPy. La función depende
solo de configuración, timestamp y semilla, incluso al procesar un subconjunto
o cambiar el orden de los paquetes. Seed vacío emplea 42 exclusivamente para el
payload, sin sustituir la semilla radioeléctrica.

Los datetime sin zona se interpretan como hora de Quito; los datetime con zona
se convierten a UTC−05 para evaluar el ciclo. Los timestamps originales no se
reescriben. No se asignan diferencias de suelo a P1–P6 sin datos de campo: un mismo
instante, perfil y semilla produce la misma telemetría en Ideal y Realista.

## Flujo y uso

~~~text
timestamp + perfil de suelo + seed independiente
                  ↓
        humedad / temperatura sintéticas
                  ↓
               PAYLOAD

modelo radio existente → RSSI / SNR → recepción → PDR
~~~

La GUI muestra una sección de solo lectura y actualiza sus valores al reproducir
los paquetes. Las gráficas edáficas usan tiempo simulado y están separadas de
MÉTRICAS DEL ENLACE. Pausa y reinicio no regeneran valores.

Para uso programático:

~~~python
from telemetry.soil_telemetry import load_soil_config, with_soil_telemetry
# packets procede de run_simulation() o run_realistic_simulation().
enriched_packets = with_soil_telemetry(packets, load_soil_config(), seed=42)
~~~

El publisher sigue ejecutándose con sus argumentos de radio habituales. Omitir
--moisture-range y --temperature-range activa el perfil edáfico automático.
No se necesita broker para las pruebas: se usa paho con cliente inyectado.

En simulación se almacenan también los payloads de received=False para auditar
el resultado completo. En la red física un paquete perdido por radio no llegará
a MQTT; la pérdida se inferirá posteriormente mediante números de secuencia.

## Referencias y límites de evidencia

1. **Paredes Rivadeneira, Marissa Sofía (2024), Escuela Politécnica Nacional.**
   Calibración de sensores de humedad del suelo y determinación de firmas
   hidrológicas: C04 Rumipamba.
   [Repositorio](https://bibdigital.epn.edu.ec/handle/15000/26032) y
   [PDF institucional, resumen XI](https://bibdigital.epn.edu.ec/bitstream/15000/26032/1/CD%2014559.pdf).
   Reporta VWC mínimo, promedio, máximo y saturación de 0.03, 0.27, 0.42 y
   0.54 m³/m³. Es evidencia regional; C04 no es la parcela del proyecto.

2. **Proaño Ordóñez, Sebastián Ramiro (2025), Escuela Politécnica Nacional.**
   Calibración de sensores de humedad del suelo con validación de campo: M5028.
   [Repositorio institucional](https://bibdigital.epn.edu.ec/handle/15000/26601).
   El resumen reporta aproximadamente 31 % de humedad natural. Se usa únicamente
   como contexto regional de Pichincha, no como medición ni calibración del sitio.

3. **EPMAPS, plataforma CLIMATICA.**
   [Sistema hidrometeorológico](https://paramh2o.aguaquito.gob.ec/) y
   [variables monitorizadas](https://paramh2o.aguaquito.gob.ec/cruce/).
   La plataforma identifica humedad y temperatura de suelo, entre otras, para
   C04 Rumipamba. Justifica la existencia de monitoreo técnico de estas variables;
   no proporciona aquí una serie representativa de nuestra parcela.

4. **INAMHI, Red Nacional de Observación Hidrometeorológica.**
   [Instrumentación y geotermómetros](https://www.inamhi.gob.ec/varios-direccion-red-nacional-de-observacion-hm/).
   Describe temperatura del suelo a profundidades de 5, 10, 15, 20, 30, 50 y
   100 cm. Respaldo metodológico; no justifica atribuir 13 °C a la parcela.

5. **Lloa / suroccidente de Quito.**
   [Cobertura de la inauguración de la estación San Luis, 7 de julio de 2017](https://www.elcomercio.com/actualidad/quito/quito-inamhi-instalacion-estacion-agrometeorologica/).
   Esta crónica presencial registra la inauguración de la estación agrometeorológica
   por INAMHI. Se incluye como evidencia contextual de instrumentación en Lloa,
   no como fuente de una temperatura exacta ni como prueba de operación actual.
   El [catálogo EPMAPS](https://paramh2o.aguaquito.gob.ec/estacion/) también
   permite consultar estaciones del territorio; no se infiere de él un valor térmico.

Consultadas el 27 de octubre de 2026. La revisión verificó los valores C04 en el
PDF institucional y M5028 en el resumen del repositorio. La selección de 32 %,
los rangos operativos y todos los parámetros térmicos y de suavidad siguen
siendo decisiones de simulación que deberán contrastarse con mediciones físicas.

## Verificación

Las pruebas nuevas cubren reproducibilidad, continuidad, límites, timestamps,
interfaz sin entrada manual, paquetes enriquecidos, CSV determinista y el
recorrido publisher → JSON → subscriber → SQLite temporal. Comparan todos los
campos radio originales, además de RSSI, SNR, received y el resumen/PDR, antes y
después de cambiar el perfil edáfico.

~~~powershell
pytest -q --basetemp=.\.pytest_tmp
~~~

No se cambiaron las pruebas antiguas para ocultar diferencias.

Validación final de esta actualización: **1639 pruebas aprobadas** con el comando anterior.
