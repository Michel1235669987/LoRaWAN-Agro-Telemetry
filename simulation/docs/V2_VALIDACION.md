# Validación final V2 Parte 1

Fecha: 2026-11-06. Proyecto: simulation.

**1765 pruebas aprobadas, 0 fallidas, en 28.48 s.** Suite inicial: 1639.

## Regresión de los escenarios

Los 576 paquetes de cada escenario, incluidos todos los campos, coinciden exactamente con la captura previa a la migración.
YAML, CSV históricos y SQLite conservan sus hashes.

| Escenario | Enviados | Recibidos | PDR % | RSSI mínimo dBm | SNR mínimo dB |
|---|---:|---:|---:|---:|---:|
| ideal | 576 | 576 | 100.0 | -66.30869375 | 50.72220612 |
| realistic_nominal | 576 | 576 | 100.0 | -104.38142549 | 12.64947438 |

## Interfaz y modelos

Revisión con Microsoft Edge/Chromium mediante Playwright: Dashboard, resultados, comparación, Fresnel, sensibilidad y móvil.
Errores JavaScript: 0. Errores de consola: 0.
Teselas OpenStreetMap recibidas: 6. Hover no volvió a ejecutar RF. Sin desbordamiento horizontal móvil.
Se ejecutaron los cinco modelos por los controles web y mediante servicios; Hata mostró avisos de dominio.
El helper de control de escritorio no pudo iniciar su kernel; se utilizó el navegador real instalado con automatización Playwright.

## Archivos creados

- README.md
- docs/V2_PARTE1.md
- docs/V2_VALIDACION.md
- requirements.txt
- simulator/acceptance.py
- simulator/propagation_models/__init__.py
- simulator/propagation_models/hata.py
- simulator/propagation_models/two_ray.py
- tests/test_v2_app.py
- tests/test_v2_models.py
- tests/test_v2_services.py
- webapp/__init__.py
- webapp/app.py
- webapp/assets/style.css
- webapp/figures.py
- webapp/jobs.py
- webapp/services.py

## Archivos modificados

- simulator/realistic_simulation.py
- simulator/sensitivity_runner.py
- simulator/simulation.py
- gui/sensitivity_view.py
- tests/test_sensitivity_runner.py

## Evidencias y límites

Los detalles de parámetros, advertencias y barrido se conservan en .v2_validation/final_report.json.
Las capturas y registros de prueba permanecen en .v2_validation/. No son otra copia del proyecto.
Se actualizaron dos expectativas del test antiguo de sensibilidad para el requisito explícito PDR >95 %. No se borraron ni omitieron tests.
No se empleó Git. No se inició Parte 2. n, sigma, NF y parámetros de campo siguen pendientes de calibración.
Hata es extrapolación comparativa en la geometría oficial; Two-Ray aplica su rama Friis en esa escala.
El mapa requiere Internet para teselas; RF funciona sin Internet, MQTT o Grafana.
