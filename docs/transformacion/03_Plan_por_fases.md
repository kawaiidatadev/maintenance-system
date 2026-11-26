# 03 · Plan de implementación por fases

Principio: conservar lo que funciona, proteger lo que existe, corregir lo que falla y construir lo que falta. Cada fase
termina con pruebas automáticas, revisión en pantalla, respaldo previo si toca datos y documentación.

| Fase | Objetivo | Estado | Criterio de aceptación |
|---|---|---|---|
| 0 | Auditoría y diagnóstico | **Hecha** (documentos 01 y 02) | Inventario, matriz AS-IS/TO-BE, riesgos y decisiones listados. |
| 1 | Protección de datos y disponibilidad de red | **Hecha** | Copia verificada antes de empezar; SAMI arranca sin servidor; usa la IP si el nombre falla; nunca mezcla carpetas; pendientes sin duplicados ni pérdidas (pruebas `test_red.py`). |
| 2 | Usuarios y permisos | **Hecha** | Sólo administradores eliminan; nunca el último administrador; historial conservado (`test_usuarios.py`). |
| 3 | Formularios, validaciones y listados | **Avanzada** | Validación y formato centralizados; listas de valores; listados con búsqueda, orden, columnas y exportación; equipos y refacciones por secciones. **2.12.0:** carga masiva desde Excel (plantilla con listas, vista previa con errores por fila, relaciones por código, respaldo previo) para ubicaciones, sistemas, equipos, refacciones, refacciones por equipo, herramientas y actividades estándar; ventanas emergentes apiladas para detalle, alta y edición (`test_carga.py`). Pendiente: reordenar el resto de formularios con el mismo patrón. |
| 4 | Activos y jerarquía | **Hecha** | Ubicaciones técnicas (planta › edificio › área › línea › zona) y equipo › subconjunto › componente; historial de cambios; ubicaciones creadas a partir de los textos existentes con respaldo previo, sin cambiar identificadores (`test_fases.py`). D2 sigue abierta para la codificación definitiva. |
| 5 | Estados y etiquetas | **Hecha** | Historial de cambios de estado; transiciones válidas en OT (saltos sólo administrador con motivo); etiquetas automáticas configurables (vencida, sin evidencia, falta material, con OT abierta, crítico). |
| 6 | Planes y estrategias | **Avanzada** | Versiones automáticas del plan con diferencias; suspender/obsoletar con motivo; estrategias combinables por activo. Pendiente: aprobación formal del cambio y frecuencia por ciclos o condición. |
| 7 | Solicitudes y OT | Pendiente | Ciclo completo con autorización y validación; varios técnicos; tiempos reales. |
| 8 | Calendario y programación | Parcial (calendario existe) | Capacidad por técnico, conflictos y materiales faltantes al arrastrar, con regreso visual si falla. |
| 9 | Inventario y recursos | **Avanzada** | Reservas por OT que respetan antigüedad, consumo que descuenta inventario, faltantes de preventivos próximos. Pendiente: inventario físico, competencias y turnos. |
| 10 | Confiabilidad | **Hecha** | Funciones, fallas funcionales y modos de falla por componente con RPN; nace en borrador y sólo cuenta validado por persona autorizada; tarea validada pasa al plan. |
| 11 | Seguridad y calidad | Parcial (LOTO existe) | Permisos de trabajo, análisis de riesgo, no conformidades. |
| 12 | Indicadores y tableros | **Hecha** | Tableros de dirección, supervisión y técnico; catálogo con fórmula, fuente y meta; tarjetas «Sin datos» con la razón en lugar de cifras engañosas. Backlog marcado como aproximación (no hay horas estimadas por OT). |
| 13 | Automatización e IA | Pendiente (requiere D4) | Sugerencias con evidencia e incertidumbre; nunca decisiones críticas automáticas. |
| 14 | Documentación | **Avanzada** | Manual de usuario 2.11.0 con 21 procesos y capturas reales de datos de ejemplo (DOCX y PDF). Pendiente: regenerarlo al final con las ventanas, la carga por Excel y los datos de ejemplo de 2.12.0; Manual maestro de gestión del mantenimiento. |
| 15 | Pruebas integrales y producción | Por fase | Suite automática completa; migración verificada sobre una copia de la base de producción: sólo agrega tablas/columnas, ninguna fila existente cambia (salvo el registro de módulos conocidos para permisos). 2.12.0: instalación «para todos» da permiso de escritura al grupo Usuarios en ProgramData\SAMI (antes fallaba al abrir con un usuario normal); Pruebas/Capacitación se encienden sin cortar a los 60 s y pueden llenarse con una planta de ejemplo por escenario (`test_sample_data.py`). Falta: instalador 2.12.0 probado en una PC. |

## Siguiente fase recomendada

**Fase 8 (calendario con capacidad)**: ya existen las piezas que necesita (jerarquía, reservas, estados y tableros), así que
falta unirlas en el calendario: carga por técnico, material faltante y ventanas de producción al mover un trabajo. En
paralelo conviene cerrar **D1–D6** (sobre todo D2, codificación de activos) y probar el instalador 2.12.0 en una PC de planta (instalación «para todos» y «sólo para mí»).
