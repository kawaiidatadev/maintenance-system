# 03 · Plan de implementación por fases

Principio: conservar lo que funciona, proteger lo que existe, corregir lo que falla y construir lo que falta. Cada fase
termina con pruebas automáticas, revisión en pantalla, respaldo previo si toca datos y documentación.

| Fase | Objetivo | Estado | Criterio de aceptación |
|---|---|---|---|
| 0 | Auditoría y diagnóstico | **Hecha** (documentos 01 y 02) | Inventario, matriz AS-IS/TO-BE, riesgos y decisiones listados. |
| 1 | Protección de datos y disponibilidad de red | **Hecha** | Copia verificada antes de empezar; SAMI arranca sin servidor; usa la IP si el nombre falla; nunca mezcla carpetas; pendientes sin duplicados ni pérdidas (pruebas `test_red.py`). |
| 2 | Usuarios y permisos | **Hecha** | Sólo administradores eliminan; nunca el último administrador; historial conservado (`test_usuarios.py`). |
| 3 | Formularios, validaciones y listados | **Avanzada** | Validación y formato centralizados; listas de valores; listados con búsqueda, orden, columnas y exportación; equipos y refacciones por secciones. Pendiente: reordenar el resto de formularios con el mismo patrón. |
| 4 | Activos y jerarquía | Pendiente (requiere D2) | Árbol navegable de 6–7 niveles, códigos configurables sin duplicados, migración aditiva de los equipos actuales sin cambiar sus identificadores. |
| 5 | Estados y etiquetas | Pendiente | Motor reutilizable con transiciones válidas e historial; etiquetas automáticas (vencida, prioridad alta, requiere refacción). |
| 6 | Planes y estrategias | Pendiente | Gamas versionadas con aprobación; frecuencia por tiempo, horas, ciclos o condición; generación idempotente. |
| 7 | Solicitudes y OT | Pendiente | Ciclo completo con autorización y validación; varios técnicos; tiempos reales. |
| 8 | Calendario y programación | Parcial (calendario existe) | Capacidad por técnico, conflictos y materiales faltantes al arrastrar, con regreso visual si falla. |
| 9 | Inventario y recursos | Pendiente | Reservas por OT, inventario físico, proveedores; competencias y turnos. |
| 10 | Confiabilidad | Pendiente | RCM/FMEA por componente según SAE JA1011, con validación humana. |
| 11 | Seguridad y calidad | Parcial (LOTO existe) | Permisos de trabajo, análisis de riesgo, no conformidades. |
| 12 | Indicadores y tableros | Parcial | Catálogo de indicadores con fórmula y advertencia de datos incompletos; tableros por nivel. |
| 13 | Automatización e IA | Pendiente (requiere D4) | Sugerencias con evidencia e incertidumbre; nunca decisiones críticas automáticas. |
| 14 | Documentación | **Iniciada** | Manual de usuario (16 procesos, capturas reales). Pendiente: Manual maestro de gestión del mantenimiento. |
| 15 | Pruebas integrales y producción | Por fase | Instalador probado, respaldo previo, verificación en una copia de producción. |

## Siguiente fase recomendada

**Fase 4 (activos y jerarquía)** en cuanto se decida D2, porque las fases 5 a 10 dependen de saber qué es un activo y cómo
se codifica. Mientras tanto se puede avanzar la fase 3 en los demás formularios y la fase 12 (catálogo de indicadores), que
no cambian la estructura de datos.
