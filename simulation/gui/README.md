# Interfaz de escritorio LoRaWAN

Desde `simulation`, usando el entorno del proyecto:

```powershell
.\.venv\Scripts\Activate.ps1
python -m gui.app
```

Necesita Tkinter y matplotlib, además de las dependencias ya usadas por el
simulador (numpy, PyYAML y pytest). No utiliza servidor web ni reemplaza Grafana.
GUI = ejecución/visualización del simulador; Grafana = dashboard de
almacenamiento/análisis. El botón abre `http://localhost:3000` en el navegador.

1. **Configuración** muestra los parámetros del escenario seleccionado sin editar el YAML. Ingrese fecha ISO 8601, nodo
   y semilla. Seed comienza en 42; vacío conserva las semillas del YAML. Una
   semilla explícita conserva exactamente la semántica del simulador existente.
2. En **Simulación**, seleccione Ideal o Realista nominal. **Ejecutar escenario seleccionado** genera primero los 576 paquetes. **Simulación**
   reproduce esos resultados, sin recalcular. 1x es un paquete por segundo de
   pantalla, no tiempo físico real; los timestamps conservan 15 minutos entre
   uplinks. Pausa/Reiniciar no cambian el modelo ni vuelven a ejecutarlo.
3. **Resultados** contiene P1–P6/TOTAL y cuatro gráficas. Las tablas redondean
   únicamente la presentación. Exportar guarda todos los paquetes y valores
   originales, con `scenario=ideal` o `scenario=realistic_nominal`. La exportación GUI añade los dos sensores y la procedencia sintética al formato radio existente.
4. **Sensibilidad** usa las entradas actuales de Configuración y el runner
   existente. Solo varía `extra_loss_db`; es una prueba de estrés, no una pérdida
   medida de la parcela. La referencia del 95 % no modifica la recepción. Si
   faltan parámetros de obstáculos, se indica balance incompleto.
5. **Pruebas** ejecuta `pytest -q --basetemp=.\.pytest_tmp` mediante el mismo
   intérprete y muestra la salida en vivo. El directorio temporal se reutiliza;
   evite ejecutar otra suite en ese mismo directorio simultáneamente.

La aplicación abre sin ejecutar simulaciones, reescribir YAML ni tocar CSV
existentes. Las exportaciones requieren un nombre nuevo para conservar corridas
anteriores. Al cerrar se detiene la reproducción y se termina el subproceso de
pruebas, si sigue activo. Los errores se muestran en un diálogo, consola y log.
Los parámetros nominales siguen siendo provisionales, pendientes de campo.


## Dos escenarios independientes

En **Simulación**, seleccione **Ideal** o **Realista nominal** y use
**Ejecutar escenario seleccionado**. Cambiar de opción solo recupera los datos
calculados de esa opción; si todavía no se ejecutó, la pantalla queda vacía.
No se reproducen ni exportan paquetes del otro escenario bajo una etiqueta nueva.

- **IDEAL / BASELINE** llama a `simulator.simulation.run_simulation()` con FSPL,
  shadowing nulo y pérdidas adicionales nulas, sin obstáculos ni geometría 3D.
  Radio, frecuencia, Noise Figure, ganancias y recepción se leen del perfil
  general `config/simulation.yaml`. Aunque ese YAML actualmente selecciona
  log-distance, la GUI selecciona FSPL solo en memoria para esta referencia.
  No se cambia ningún valor persistido ni se importan parámetros desde los tests.
- **REALISTIC_NOMINAL** conserva la llamada y el perfil realista anteriores.

Ambos resultados se conservan en memoria. **Resultados** muestra el escenario
seleccionado. **Comparación Ideal vs Realista** se habilita cuando ambos hayan
terminado: contiene P1–P6/TOTAL y cuatro gráficas de medias RSSI/SNR y PDR/pérdida.
Las estadísticas gráficas no recalculan ni alteran la recepción. Se muestran las
entradas de ambas corridas para identificar comparaciones con fechas o semillas
diferentes.

Los campos que no existen en Packet ideal, como canal individual y distancia
3D, aparecen como **No aplica**. La distancia horizontal y frecuencia fija sí
proceden del paquete original. Las exportaciones propuestas son `ideal.csv` y
`realistic_nominal.csv`, cada una con su etiqueta `scenario`; requieren un archivo
nuevo para conservar CSV existentes. El análisis de sensibilidad sigue usando
exclusivamente el escenario realista y no se modifica al seleccionar Ideal.

## Telemetría edáfica automática

Ya no se introducen rangos de humedad o temperatura en la GUI. El perfil separado
[soil_telemetry.yaml](../config/soil_telemetry.yaml) define la condición sintética
regional (32 % y 13 °C centrales), sus límites y la evolución suave.
Configuración muestra los valores de referencia; Simulación reproduce el payload
de cada paquete y Resultados muestra humedad/temperatura frente al tiempo.

**NO MEDIDO EN PARCELA.** Los 13 °C son una estimación inicial pendiente de validación.
La semilla de payload es independiente de radio; no cambia RSSI, SNR ni PDR.
Los detalles, la tabla de trazabilidad y las fuentes están en
[Telemetría edáfica sintética](../docs/TELEMETRIA_EDAFICA_SINTETICA.md).
