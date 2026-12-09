# Calibración del transmisor

La sesión del 24 de noviembre de 2026 usó la misma sonda capacitiva en GPIO2 y el mismo suelo en dos condiciones. La placa promedió 16 conversiones ADC por lectura. En cada condición se descartaron cinco lecturas iniciales y se aceptaron las 30 siguientes. La marca temporal del ordenador se registró en UTC.

| Condición | Suma ADC | Lecturas aceptadas | Media | Mediana | Mín.–máx. | Desv. estándar muestral |
|---|---:|---:|---:|---:|---:|---:|
| Seca | 89631 | 30 | 2987,7 | 2987,5 | 2986–2990 | 0,9523 |
| Húmeda | 39457 | 30 | 1315,2333… | 1315 | 1314–1318 | 1,0726 |

El firmware utiliza ambas medias completas en `100 × (ADC − seco) / (húmedo − seco)` y limita el porcentaje al rango 0–100. Esta medida expresa humedad relativa entre las dos referencias experimentales.

Los seis archivos de [la sesión](20261124_tx_1795564948440/) se copiaron byte por byte. `dry.csv` y `wet.csv` conservan las lecturas originales y su clasificación. Los dos JSON contienen sus estadísticos. `serial.jsonl` registra la adquisición y `field_serial.jsonl` el ciclo del firmware de campo. Los registros de programación que incluyen la MAC de la placa y la ruta del perfil de Windows permanecen en el archivo local del equipo original.

El [listado SHA-256](SHA256SUMS.txt) permite comprobar los seis archivos después de clonar, por ejemplo con `Get-FileHash -Algorithm SHA256 .\calibration\20261124_tx_1795564948440\dry.csv` desde la raíz. El programa de captura archivado en el proyecto del TX acepta `--port` y requiere firmware de adquisición temporal para repetir una calibración.
