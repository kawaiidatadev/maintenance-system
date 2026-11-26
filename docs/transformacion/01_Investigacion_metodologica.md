# 01 · Investigación metodológica

Consulta: 25/11/2026. Cada afirmación lleva su origen con una etiqueta:

| Etiqueta | Origen |
|---|---|
| **[GG]** | Metodología documentada por Santiago García Garrido / RENOVETEC (páginas consultadas o material ya incorporado al sistema). |
| **[NORMA]** | Requisito o contenido de una norma. Si no se leyó la norma completa, se indica. |
| **[BP]** | Buena práctica de ingeniería reconocida (no es obligatoria). |
| **[TEC]** | Tecnología actual, consolidada o emergente. |
| **[PROP]** | Propuesta propia para SAMI. |

## 1. Alcance real de lo consultado (limitaciones)

- Del trabajo de García Garrido se consultaron hoy las páginas públicas de RENOVETEC (inicio, servicios de ingeniería de
  mantenimiento y software). En versiones anteriores se trabajó con partes de su libro y con dos videos del canal
  @ingenieriadelmantenimiento. **No se ha leído la obra completa**, y el sitio rcm3.org no respondió.
- ISO 55000/55001/55002, ISO 14224, SAE JA1011/JA1012, EN 15341, ISO 9001/45001/14001 y SMRP son documentos de pago. Se
  consultaron sus fichas oficiales y resúmenes de terceros. **Las cláusulas se deben verificar contra el documento comprado.**
- Las páginas de ISO (iso.org) rechazaron la consulta automática (HTTP 403).

## 2. Metodología de García Garrido / RENOVETEC [GG]

| Concepto | Lo que dice la fuente | Cómo está o estará en SAMI |
|---|---|---|
| RCM conforme a SAE | El método RCM POWER PLANT® declara cumplir SAE JA1011 y las indicaciones de SAE JA1012 [GG]. | Análisis de fallos por equipo (existe). RCM por modo de fallo y componente: **fase 10**. |
| RCM3© | Software para hacer RCM «aplicable a toda la instalación», con trabajo en equipo, reutilización de análisis validados y estandarización de fallos, modos de fallo y medidas preventivas [GG]. | Catálogo de modos de fallo y medidas reutilizables: **fase 10**. |
| Plan de mantenimiento | Plan organizado en **gamas** por especialidad y periodicidad; análisis de criticidad de equipos [GG]. | Grupos preventivos con frecuencia y responsable (existe); gama por especialidad: **fase 6**. |
| «Mantenimiento 3.0» | Puntos clave: fin de paradas programadas por horas, mantenimiento basado en condición, ventanas de mantenimiento, investigación de fallos repetitivos, organigrama adaptado, gestión de contratistas, repuestos en kits rotativos, gestión de obsolescencia y nuevos indicadores [GG]. | Ventanas (existe), análisis de fallos (existe), servicios externos (existe); condición, kits y obsolescencia: **fases 6, 9 y 10**. |
| Auditoría | Auditoría de 9 áreas (organigrama, cualificación, plan, correctivo, herramientas, repuestos, procedimientos, informes/indicadores/GMAO y resultados) con un cuestionario de 122 puntos [GG]. | Auditoría de implantación con calificación por área (existe, cuestionario propio, no el de RENOVETEC). |
| Criticidad A/B/C, prioridades P0–P4, modelos (correctivo, condicional, sistemático, alta disponibilidad) | Incorporados en la versión 2.6–2.7 a partir de partes del libro y los videos [GG]. El árbol de selección de estrategia RCM **no** se tomó del autor. | Diagramas de decisión del módulo «Método» (existe). |

## 3. Normas y referencias técnicas [NORMA]

| Documento | Estado verificado | Uso en SAMI |
|---|---|---|
| **ISO 55001:2024** | Segunda edición, julio de 2024. Según fichas y comparativas, pide requisitos más específicos de toma de decisiones, planificación, riesgos y oportunidades, datos y conocimiento; refuerza el plan estratégico de gestión de activos (SAMP) y agrega la cláusula 6.3 «Planificación de los cambios». | Marco de la **fase 4** (activos) y **fase 12** (decisiones con datos). Sin pretender certificación. |
| ISO 55000 / 55002 | No consultadas en detalle. | Vocabulario y guía; pendiente de lectura. |
| **SAE JA1011** | Revisión vigente JA1011_202411 (5 de noviembre de 2024); criterios para evaluar si un proceso puede llamarse RCM. | Lista de verificación del análisis RCM (**fase 10**). |
| SAE JA1012 | Guía que amplía JA1011; última revisión encontrada 2011. | Guía de implantación (**fase 10**). |
| ISO 14224 | No se pudo consultar (403). Se conoce como norma de recolección de datos de confiabilidad con taxonomía de equipos, pero **no se verificaron sus niveles**. | Referencia para la jerarquía y la clasificación de fallos (**fase 4**). Pendiente de verificar. |
| EN 15341:2019+A1:2022 | Indicadores clave de mantenimiento agrupados en técnicos, organizativos y económicos. No se obtuvieron sus fórmulas. | Catálogo de indicadores (**fase 12**). |
| SMRP Best Practices | La métrica 5.4.14 «Cumplimiento de PM y PdM» = órdenes completadas en su fecha / órdenes que vencían. | Indicador de cumplimiento preventivo (**fase 12**). |
| ISO 9001 / 45001 / 14001 | Sistemas de gestión de calidad, seguridad y salud, y ambiental. No consultadas para este informe. | Control documental, LOTO y evidencias (existen); no conformidades: **fase 11**. |

## 4. Buenas prácticas [BP]

- **Cumplimiento de programa ≠ cumplimiento de preventivo**: son métricas distintas y suelen confundirse.
- **Backlog en semanas** = horas de trabajo listo / horas netas disponibles por semana. Un rango de 4 a 6 semanas es una
  suposición común de planeación, no un mandato de SMRP (fuente secundaria).
- Indicadores siempre con su fórmula, su periodo y la advertencia cuando los datos son incompletos.
- Separar estado del proceso, condición calculada y etiqueta informativa (petición del proyecto; coincide con práctica
  común en sistemas de gestión de mantenimiento).

## 5. Tecnologías [TEC]

| Tecnología | Situación | Condición para usarla |
|---|---|---|
| Sistemas de gestión de mantenimiento con órdenes, preventivos e inventario | Consolidada. | Es lo que SAMI ya hace. |
| Mantenimiento basado en condición con mediciones manuales | Consolidada. | Registrar lecturas y umbrales (**fase 6**). |
| Predicción de fallos con IA | Emergente. Las revisiones de 2025–2026 señalan como límite principal la falta de datos de fallo etiquetados y la poca transferencia entre máquinas. | Sólo con historial suficiente o sensores. **No se promete** hasta tener datos. |
| Modelos de lenguaje (búsqueda en manuales, borradores de análisis) | Prometedores pero tempranos. | Siempre como sugerencia con evidencia y validación humana (**fase 13**). |
| Sensores e IIoT | Disponible. | Sólo si hay justificación técnica y económica por equipo crítico. |

## 6. Implantar el mantenimiento desde cero → funciones del sistema [PROP]

| Paso | Qué se hace | Función en SAMI | Estado |
|---|---|---|---|
| 1. Conocer los activos | Inventario, codificación y jerarquía | Equipos, sistemas, códigos sugeridos, QR | Parcial: falta subconjunto/componente (fase 4) |
| 2. Criticidad | Clasificar A/B/C | Evaluación por puntos y diagrama | Existe |
| 3. Analizar fallos | Funciones, modos, causas y efectos | Análisis de fallos por OT/equipo | Parcial: falta RCM/FMEA por componente (fase 10) |
| 4. Estrategia | Modelo por equipo | Correctivo, condicional, sistemático, alta disponibilidad | Existe a nivel equipo |
| 5. Plan | Gamas, frecuencias, recursos | Grupos preventivos, actividades, refacciones, herramientas, LOTO | Existe; falta versión y aprobación (fase 6) |
| 6. Programar | Calendario, ventanas | Calendario, reprogramación con motivo, ventanas | Existe; falta capacidad de técnicos (fase 8) |
| 7. Ejecutar | Avisos, OT, seguridad | Avisos → OT, prioridades, LOTO, evidencias | Existe |
| 8. Documentar | Historial y evidencias | Historial, bitácora, documentos | Existe |
| 9. Medir | Indicadores | MTBF, MTTR, disponibilidad, cumplimiento, costos | Existe; falta catálogo con fórmulas y tableros por nivel (fase 12) |
| 10. Mejorar | Fallos repetitivos, auditoría | Análisis de fallos, ayuda al diagnóstico, auditoría | Existe |

## 7. Referencias consultadas (25/11/2026)

- RENOVETEC, página principal: https://www.renovetec.com/
- RENOVETEC, Servicios de ingeniería de mantenimiento: https://www.renovetec.com/servicios-ingenieria-mantenimiento/
- RENOVETEC, Software: https://www.renovetec.com/software/
- SAE JA1011_202411: https://saemobilus.sae.org/standards/ja1011_202411-evaluation-criteria-reliability-centered-maintenance-rcm-processes
- SAE JA1012_201108: https://saemobilus.sae.org/content/ja1012_201108/
- ISO/TC 251, ISO 55001:2024: https://committee.iso.org/sites/tc251/home/projects/published/iso-55001.html
- BSI, What is BS ISO 55001: https://knowledge.bsigroup.com/products/asset-management-asset-management-system-requirements
- Assetivity, ISO 55001:2024 vs 2014: https://www.assetivity.com.au/articles/asset-management/iso-550012024-vs-iso-550012014-a-comparison/
- UKAS, transición a ISO 55001:2024: https://ukas.com/wp-content/uploads/2024/10/2024.10.24-Technical-Bulletin-Asset-Management-Systems-AMS-Transition-to-ISO-55001-2024.pdf
- ReliaMag, PM compliance (métrica SMRP 5.4.14): https://reliamag.com/guides/pm-compliance-rate-benchmarks/
- CMRP study guide, backlog y programación: https://open-exam-prep.com/study-guides/cmrp-smrp/work-identification-planning-scheduling/schedule-work
- EN 15341:2019+A1:2022 (ficha): https://standards.iteh.ai/catalog/standards/cen/fd8282fc-5fa6-4b32-b7ce-e5e3d6d735ec/en-15341-2019a1-2022
- Ramzan y Recupero (2025), mantenimiento predictivo con IA: https://link.springer.com/article/10.1007/s43069-025-00584-0
- Revisión neuro-simbólica (2026): https://arxiv.org/pdf/2602.00731
