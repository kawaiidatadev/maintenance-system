# Decisión: agrupación de mantenimientos preventivos

**Tarea del roadmap:** "Análisis de estrategia de agrupación" (épica *Reprogramación de mantenimientos por grupo*).
**Fecha:** 20/11/2026 · **Estado:** implementada.

## Problema

Cada grupo preventivo tenía **un único programa (schedule)** compartido por todos sus equipos.
Al ejecutar el grupo en el equipo B, la fecha se recalculaba para todo el grupo: el equipo A
aparecía como "hecho" sin haberse intervenido, y no era posible reprogramar un solo equipo.

## Opciones evaluadas

| Opción | Ventajas | Desventajas |
|---|---|---|
| A. Mantener un programa por grupo | Simple; todos los equipos se ven juntos | Pierde trazabilidad por equipo; oculta vencimientos reales; no permite reprogramar uno |
| B. Separar cada equipo en su propio grupo | Trazabilidad total | Duplica actividades, refacciones, herramientas y documentos; mantenimiento costoso |
| **C. Grupo como plantilla + programa por equipo** | Una sola definición de actividades; fechas e historial por equipo; reprogramación individual **y** masiva | Más registros de programa (uno por equipo) |

## Decisión

**Opción C.** El grupo (`FrequencyGroup`) conserva actividades, frecuencia, tolerancia,
responsables, documentos y procedimientos de seguridad. Cada equipo del grupo tiene su propio
`PreventiveSchedule` con última ejecución, próxima fecha e historial (`ScheduleHistory`).

- Ejecutar el grupo en un equipo sólo recalcula el programa **de ese equipo**.
- *Preventivos › Administrar actividades › Reprogramar* permite: fechas individuales,
  una fecha única para los equipos seleccionados, o desplazar N días (negativo adelanta).
  El motivo es obligatorio y queda en el histórico; se notifica según la regla
  "Preventivo reprogramado".
- Migración automática: el programa antiguo a nivel grupo se copia a cada equipo la primera vez
  y queda marcado como `legacy` (no se borra, conserva su historial).
- Al quitar un equipo de un grupo su programa queda `removed` (se reactiva si vuelve).

Código: `app/services/schedule_service.py`, `app/blueprints/preventive/reschedule.py`.
Pruebas: `tests/test_roadmap_modules.py` (ejecución independiente, reprogramación masiva/individual,
migración del programa antiguo).
