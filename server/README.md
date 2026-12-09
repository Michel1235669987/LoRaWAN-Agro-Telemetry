# Monitor científico de campo LoRa

Servidor Python local para FIELD-RX-01. No configura la radio, no modifica firmware ni simulador y no envía comandos Serial. El proyecto está en la carpeta `server` del repositorio.

## Iniciar y detener

En PowerShell:

```powershell
cd .\server
.\.venv\Scripts\python.exe app.py
```

Abra http://127.0.0.1:8051. Mantenga PowerShell abierto y detenga el servidor con Ctrl+C. También puede abrir `run_server.bat`. Use solo una instancia. Python 3.14 y dependencias figuran en `requirements.txt`; si debe recrear el entorno: `python -m venv .venv` y `.venv\Scripts\python.exe -m pip install -r requirements.txt`.

## Receptor y seguridad del puerto

Cierre PlatformIO Serial Monitor y seleccione el puerto USB del receptor, 115200, Conectar. La conexión no es automática: un controlador USB puede activar brevemente DTR/RTS al abrir y reiniciar una placa, aun cuando se configuran inactivos antes de abrir. Compruebe el comportamiento de su hardware antes de medir. No se garantiza evitar un reset. Documentación: https://pyserial.readthedocs.io/en/latest/pyserial_api.html#serial.Serial.open

Solo un `receiver_ready` o `heartbeat` de FIELD-RX-01 confirma conexión; abrir el puerto o recibir un paquete no la confirma. Heartbeat proporciona los contadores internos del receptor, separados de las métricas de ensayo. Los campos RF se actualizan parcialmente con `receiver_ready` o con `lora_rx` y se identifica su fuente; firmware y OLED requieren `receiver_ready`. Si el servidor se conectó después del arranque de la placa, puede no recibir ese evento y por tanto no conocer firmware u OLED. No se deducen esos datos. Tras 15 s sin señal de presencia, se indica SIN RESPUESTA. Los reintentos son de 5 segundos y Desconectar los detiene.

## Adquisición y datos

USB → hilo de lectura → cola → hilo de parseo/persistencia → SQLite y estado con lock → Dash. La lectura no espera por cálculos de gráficas. Ante fallo de persistencia la aplicación informa el error y reintenta; la cola reside en memoria y una interrupción abrupta puede perder lo que aún no se escribió. `data/field_tests.db` contiene `receivers`, `tests`, `packets` y `events`, con timestamp UTC ISO 8601 y `rx_millis` original. Se usa una conexión SQLite por operación. Las migraciones añaden columnas sin borrar históricos y crean una copia `data/field_tests_before_migration_*.db` antes de migrar.

La tabla en vivo muestra los 100 últimos eventos LoRa de todos los modos, más reciente primero; los datos completos permanecen en SQLite. RSSI/SNR de paquetes con `valid=false` se conservan como diagnóstico de radio, pero sus campos de sensores no se consideran telemetría válida. Los valores originales están en el JSON raw. No se infiere la validez del payload a partir de una secuencia o de RSSI/SNR.

## Ensayo

Seleccione LAB, P1–P6 o CUSTOM; introduzca nombre, distancia 2D medida, alturas, parámetros RF, nodo objetivo y secuencias inicial/final. La distancia 3D se calcula por geometría, no con RSSI. Los parámetros solo se comparan con lo reportado por RX; no configuran el hardware. Cada `lora_rx` del nodo objetivo cuenta como paquete de ensayo, incluso si su payload es inválido; solo secuencias de paquetes válidos cuentan para PDR. Los demás nodos se guardan, sin incrementar esas métricas. La sección de estadísticas indica recibidos, válidos, inválidos, únicos, duplicados y fuera de orden.

Sin secuencias válidas, PDR, pérdida y faltantes quedan pendientes. Mientras está activo: esperados = mayor secuencia observada − secuencia inicial + 1; PDR = únicos / esperados × 100, pérdida = 100 − PDR. Los faltantes son provisionales y se corrigen si llegan fuera de orden. Al finalizar: esperados = secuencia final − inicial + 1; faltantes = esperados − únicos. La racha máxima cuenta faltantes consecutivos dentro del intervalo considerado. Se excluyen duplicados del numerador. Los reinicios y rollover no se identifican inequívocamente: se detectan algunos casos como aparentes y se invalida el PDR; valide las épocas antes de extraer conclusiones. Si se reinicia el servidor con un ensayo activo, se recupera el ensayo pero se marca una interrupción y el PDR queda no concluyente: la adquisición pudo haber perdido paquetes durante ese intervalo. Finalice esa prueba y comience otra para una nueva medición.

Las estadísticas RSSI/SNR del ensayo usan eventos del nodo objetivo, incluso de payload inválido, y desviación estándar poblacional. Las gráficas de sensores usan solo payloads válidos; las gráficas muestran hasta 1000 puntos en una prueba, sin limitar SQLite. No se llama VWC a la humedad.

## Exploración secuencial

La interfaz presenta canales 8–15 y presets de proyecto, AU915 ampliado y rango custom. Todos aparecen No explorado. No existe actualmente exploración real ni comandos de sintonización: la capacidad requiere modificar por separado el firmware RX. SX1262 escucha una frecuencia por vez; se pueden perder emisiones en otras frecuencias. El modo SCAN está reservado en el modelo y no afecta métricas TEST. No se realizan afirmaciones legales absolutas sobre un rango.

## Pruebas y límites

`.venv\Scripts\python.exe -m pytest -q` ejecuta pruebas aisladas sobre bases temporales; puerto ocupado y eventos seriales se prueban con dobles, no con el hardware real. La comparación con simulación está preparada visualmente sin importación automática. PDR requiere un rango contiguo y una época. El servidor es local de desarrollo, no diseñado para exposición pública.
