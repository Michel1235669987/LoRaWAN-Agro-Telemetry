# Validación del repositorio integrado

Verificación del 9 de diciembre de 2026 en Windows con Python 3.14.4. Se ejecutaron las pruebas en las carpetas centralizadas con entornos virtuales nuevos e independientes instalados desde los respectivos requirements.txt. Ambos entornos pasaron `pip check`.

| Componente | Comprobación | Resultado |
|---|---|---|
| Transmisor | PlatformIO Core, entorno heltec_wifi_lora_32_V3, comando run | SUCCESS en 221.73 s |
| Receptor | PlatformIO Core, mismo entorno, comando run | SUCCESS en 177.00 s |
| Dashboard de campo | Suite pytest con SQLite temporal | 24 aprobadas |
| Simulador | Suite pytest completa, incluida la GUI de escritorio | 1877 aprobadas |
| Dashboards web | HTTP local para /, /_dash-layout y /_dash-dependencies | 200 en ambos proyectos |
| Nominal | Semilla 42, inicio 2026-10-18T00:00:00, un nodo | 576 paquetes, 96 por posición, 576 recibidos |

El servidor arrancó desconectado del hardware. Se verificó el selector de puertos, su callback y la creación de las tablas receivers, tests, packets y events en una base temporal. Las pruebas unitarias ejercitaron la lógica de recepción y persistencia con datos de prueba. La validación de firmware terminó al compilar y enlazar.

## Portabilidad y datos

- Las rutas de los ejemplos se expresan desde el clon. La selección del puerto del receptor y el argumento de puerto del monitor de calibración admiten dispositivos distintos en cada equipo.
- El servidor acepta `LORA_DB_PATH`. El simulador arranca con sus perfiles locales. Su prueba de integridad verifica que una simulación conserve tanto una base previa como la ausencia de base al trabajar desde un clon nuevo.
- Se cotejaron por SHA-256 las fuentes de ambos firmwares, los perfiles, el motor del simulador, las mediciones de calibración y los datos SQLite originales. La copia incluye los dos CSV de resultados **simulados**. Los archivos de campo, copias SQLite y registros de carga con MAC o rutas personales se conservaron en origen.
- En el documento técnico Word se retiraron los campos de autor y último editor y se sustituyó la ruta del equipo por la carpeta del clon. El archivo original sigue en su proyecto.
- El [inventario completo](ARCHIVOS_VERSIONADOS.txt) enumera el contenido del commit inicial. Las compilaciones, entornos y resultados temporales se excluyen mediante el .gitignore de la raíz.
