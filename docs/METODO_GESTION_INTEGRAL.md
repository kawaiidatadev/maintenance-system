# Gestión integral del mantenimiento (método García Garrido) — SAMI 2.6

Menú **Mantenimiento › Gestión integral**. Aplica a SAMI la metodología de Santiago García Garrido
(RENOVETEC): libro *Organización y gestión integral de mantenimiento* (análisis de equipos, plan,
correctivo, repuestos, información e indicadores) actualizada con sus planteamientos recientes del canal
*Ingeniería del mantenimiento* (prioridades en 7 niveles asignadas por preguntas, «lo crítico son los
fallos», mantenimiento basado en condición, ventanas de mantenimiento). Los textos son una adaptación.

## Cómo funciona

Cada decisión importante se toma con un **diagrama de flujo con preguntas Sí/No** que se recorre paso a
paso sobre el propio diagrama (el camino se ilumina). Al terminar, el resultado se **aplica al registro**
(equipo, OT, incidencia o refacción) y queda una **traza** (respuestas, camino, usuario, fecha). Cuando el
sistema tiene datos, **sugiere** la respuesta (p. ej. «3 correctivos en 90 días»); la persona decide.

| Diagrama | Se aplica a | Resultado que guarda | Fuente |
|---|---|---|---|
| Criticidad y modelo | Equipo | A/B/C (la más alta de seguridad, producción, calidad, mantenimiento) → modelo correctivo / condicional / sistemático / alta disponibilidad + legal + subcontratado | Libro 2.6–2.7 |
| Prioridad | OT / incidencia | P0 Emergencia · P1 Urgente · P2 Corto plazo · P3 Medio plazo · P4 Parada/largo plazo · SEG En seguimiento · ESP En espera, con fecha objetivo | Libro 4.2 + video de prioridades |
| ¿Requiere análisis? | OT | Abre el análisis de fallo si es repetitiva, de seguridad, con paro largo o costosa | Libro 4.5 |
| Causa del fallo | OT | Material (desgaste, fatiga, corrosión…) / operación / mantenimiento / condiciones externas + medida sugerida | Libro 4.4–4.5 |
| Clase de repuesto | Refacción | A en stock · B localizado · C no se prevé (+ papel en el equipo y aprovisionamiento) | Libro 5.1–5.3 |
| Estrategia por modo de fallo | Equipo o consulta | Condición · sistemática · prueba de fallo oculto · rediseño · correctivo | Videos (RCM, criticidad) |
| Flujo de la OT (mapa) | OT | Muestra en qué paso está la OT y quién actúa | Libro 9.1 y 4.1 |

## Separación estimación / asignación de prioridad

Quien reporta sólo **estima** la urgencia (campo de la incidencia). Mantenimiento **asigna** la prioridad
con el diagrama. Las dos quedan guardadas por separado, para que no todo termine siendo «urgente».
Las horas objetivo de cada nivel se configuran en **Configuración › Mantenimiento › Gestión integral**.

## Pantallas

- **Mapa del proceso**: las 9 etapas del ciclo, con lo que falta en tu planta (equipos sin criticidad, OT
  sin prioridad, repuestos sin clasificar, análisis abiertos, medidas pendientes…).
- **Tablero de prioridades**: OT abiertas por nivel, ordenadas por fecha objetivo; vencidas en rojo;
  OT e incidencias sin prioridad; pendientes por repuesto / parada / otras causas.
- **Ventanas de mantenimiento**: paradas planificadas a las que se asignan las OT P4.
- **Análisis de fallos**: relato, condiciones, historial precargado (12 meses), causas concurrentes,
  medidas con responsable y fecha; al cerrar puede alimentar la lista de ayuda al diagnóstico.
- **Ayuda al diagnóstico**: síntoma → causa → solución por equipo o familia; aparece en la OT.
- **Indicadores**: disponibilidad por averías, MTBF, MTTR, OT generadas/acabadas/pendientes, emergencias,
  cumplimiento de la planificación, IMC/IMP/IME, causas y costes; con periodo anterior y objetivo.

En las fichas de **OT, incidencia, equipo y refacción** aparece un panel «Gestión integral» con la
prioridad asignada, los accesos a los diagramas y los datos de cierre (pendiente por…, estado al
terminar).

## Datos nuevos (migración automática al arrancar)

`work_orders`: priority_level, priority_estimated, priority_due_at, pending_reason, completion_state,
cause_category, failure_mechanism, detected_at, back_in_service_at, maintenance_window_id.
`incidents`: priority_level, priority_due_at. `spare_parts`: stock_class, part_role, supply_type.
Tablas nuevas: method_decisions, failure_analyses, diagnostic_entries, maintenance_windows.
Permisos: módulo «Gestión integral (método)»; técnicos ver/crear/editar, líderes de línea ver.

## Configuración PDF (restaurada y ampliada en 2.6)

Menú **Centro de configuración › Configuración PDF** (sólo administradores): un acceso por documento y
la página *Todos los documentos* (`/reports/pdf`). Cada documento tiene encabezado y pie en tres zonas
(izquierda, centro, derecha) con texto o imagen y ancho de imagen, igual que el sistema anterior, con
vista previa en vivo.

Documentos personalizables: OT correctiva, OT preventiva, minuta, paro de línea, servicio externo
(los originales) y ahora también **incidencia, bloqueo LOTO, plan de mantenimiento y análisis de fallo**.
Los documentos nuevos heredan una sola vez el encabezado/pie de la OT correctiva; después se editan por
separado. Un documento sin personalización usa el *Formato general* (logo, color y textos).
Las imágenes se guardan en la carpeta de datos compartida (`uploads/pdf_config`), así que todas las PCs
las ven; al quitar una imagen sólo se borra el archivo si ningún otro documento la usa.
