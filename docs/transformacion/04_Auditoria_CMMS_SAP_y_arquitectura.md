# 04 · Auditoría: benchmark CMMS/EAM, SAP Business One, metodología García Garrido y arquitectura centrada en equipos

Fecha: 27/11/2026 · Versión auditada: SAMI 2.14.0 (rama `feature/cmms-integral`) · 112 tablas, 324 pruebas automáticas.

## Cómo se hizo y qué tan confiable es cada afirmación

- **Código y base de datos:** lectura del modelo (las 112 tablas), de las rutas de alta, edición y baja, y de la ficha del equipo.
- **Pruebas reales:** una sonda contra una base temporal para comprobar qué pasa al crear, editar y borrar. No se tocó ninguna base de producción.
- **Sistemas de referencia:** documentación oficial (help.sap.com, learning.sap.com, ibm.com/docs) y páginas de los fabricantes. Lo de Fiix, MaintainX, UpKeep y Limble viene de sus propias páginas o de directorios como G2 y Capterra: son **afirmaciones del fabricante**, no pruebas.
- **Etiquetas:** en las matrices se marca **(no verificado)** lo que no se pudo confirmar en una fuente.

Etiquetas para la metodología de García Garrido:

| Etiqueta | Significado |
|---|---|
| **[V]** | Verificado hoy en una fuente consultada (con enlace al final). |
| **[S]** | Fuente secundaria (artículo o trabajo que cita al autor). |
| **[P]** | Material del libro y de dos videos del autor que se incorporó en SAMI 2.6–2.7; no se volvió a verificar hoy. |
| **[NV]** | No se encontró evidencia suficiente. No se le atribuye. |

---

## Respuestas directas

1. **¿Está bien diseñado como CMMS?** Sí en lo funcional. Tiene el ciclo completo: aviso → OT → ejecución → cierre, preventivo por gamas, inventario, criticidad, RAM, costos multimoneda, mediciones y documentos. **Fallaba en integridad**: una OT cerrada se podía borrar físicamente y su costo quedaba huérfano. Ya se corrigió.
2. **¿Los equipos son el centro?** **En los datos sí, en la interfaz no.** 23 tablas apuntan al equipo, pero la ficha sólo tiene seis pestañas (General, Técnico, Avanzado, RAM, Criticidad y Foto). No muestra sus órdenes, preventivos, fallas, refacciones, costos, documentos ni mediciones. Para reconstruir la historia de un equipo hay que recorrer módulos.
3. **¿Qué tan completo está?** En mantenimiento, comparable a un CMMS de gama media (Fiix, MaintainX, UpKeep, Limble). Supera a varios en criticidad, metodología, mediciones con Cp/Cpk y costos multimoneda. Faltan **proveedores y compras, presupuesto, capacidad de técnicos, varios técnicos por OT** e **integración con ERP**. Frente a SAP PM o Maximo le falta profundidad en catálogos de fallas, planes por contador o estrategia y liquidación de costos.
4. **Funciones importantes que faltan:** ficha 360 del equipo, búsqueda global, maestro de proveedores, compras ligeras, presupuesto, capacidad y turnos, mano de obra por técnico en la OT, catálogo único de modos de falla ligado a la OT, códigos externos y centro de costo.
5. **Existen pero mal implementadas:**
   - Baja de OT, ya corregida.
   - Guardia de baja de equipos incompleta, ya corregida.
   - Evidencias de OT cerradas que se pueden borrar.
   - Ubicación guardada en tres lugares.
   - Horas de operación guardadas en cuatro lugares.
   - Folios con formatos distintos.
   - Proveedores como texto libre.
   - RAM de la ficha que ignora el tiempo operativo capturado.
   - Costo de reparación «50 % del valor del equipo» guardado como si fuera dato.
6. **Prácticas de SAP Business One a adoptar:**
   - Un maestro con movimientos no se borra: se inactiva.
   - Un documento no se borra: se cancela con rastro.
   - Documentos ligados («copiar de / copiar a»).
   - Registro de cambios con diferencias.
   - Series de numeración.
   - Centros de costo.
   - Campos definidos por el usuario.
7. **Diferencias con SAP PM/EAM:**
   - Ubicaciones técnicas y equipos: SAMI tiene las dos piezas, pero las mezcla con «sistemas» y «áreas».
   - Catálogos de avisos: SAMI los tiene parciales.
   - Puntos de medida: SAMI ya los tiene con lecturas y variables.
   - Planes por estrategia o contador: SAMI sólo los tiene por tiempo, con contador parcial.
   - Operaciones dentro de la OT: SAMI no las tiene.
   - Liquidación de costos a objetos de costo e integración con MM y CO: SAMI no las tiene.
8. **Brechas frente a García Garrido.** En lo verificable están cubiertos: criticidad, modelo por equipo, plan por gamas, repuesto en stock, auditoría y averías repetitivas. Faltan:
   - Historial de evaluaciones de criticidad.
   - Repuesto ligado al modelo del equipo.
   - Criterio documentado de qué guardar en stock.
   - Auditoría con seguimiento de no conformidades.
   - Obsolescencia.
9. **CRUD incompletos o riesgosos:** órdenes de trabajo (corregido), evidencias, áreas, servicios externos (permite el borrado definitivo con costo), movimientos de inventario (se corrigen editando en lugar de con un movimiento inverso), proveedores y compras (no existen) y presupuestos (no existen).
10. **Problemas del modelo de datos:** ubicación triplicada, horas cuadruplicadas, fallas sin entidad propia, proveedores en texto libre, folios heterogéneos, OT sin equipo obligatorio, borrado en cascada en tablas de historial y ningún identificador externo.
11. **Qué hacer primero:** la ficha 360 del equipo y la búsqueda global (fase 1). Después, trazabilidad al estilo SAP B1 (fase 2) y maestros consistentes (fase 3).
12. **Cómo debe evolucionar la arquitectura:** el equipo como agregado raíz. La historia se consulta unificada sin duplicarla, los maestros quedan normalizados y cada dato tiene un sistema fuente definido (SAMI o SAP B1) antes de integrar.

---

## Lo que se hizo hoy (fase 0)

| Cambio | Por qué |
|---|---|
| **La OT ya no se borra físicamente.** Abierta, asignada o en ejecución se **cancela con motivo**, queda en la bitácora de estados y libera sus reservas de material. Terminada o cerrada no se toca. | La sonda comprobó que borrar una OT cerrada la eliminaba y dejaba su consumo de material sin OT, así que el costo perdía su trazabilidad. |
| **La baja de un equipo revisa todo su historial**: OTs, avisos, lecturas, preventivos, ejecuciones, consumos, servicios externos, refacciones ligadas, documentos, RCM, variables, muestreos, tiempo operativo y cambios. Si hay algo, el equipo pasa a «Retirado». | Antes sólo revisaba cuatro tablas. Un equipo con documentos o RCM caía en un error de base de datos, y varias tablas de historial tienen borrado en cascada. |
| Sin mensajes de depuración (`print`) en la ficha del equipo. | Ruido en la bitácora del servidor. |
| **Datos reales fuera del repositorio:** dejan de rastrearse 5 respaldos `.sql` (volcados MySQL con datos) y 14 archivos de `static_uploads` (logos y PDFs de OTs reales). Siguen en disco. | Ya estaban excluidos en `.gitignore`, pero se habían versionado antes. **Siguen en el historial de git y en GitHub**: purgarlo es la decisión D6, que necesita tu autorización. |
| `.env.docker` (con clave secreta y contraseña de MySQL) queda como ejemplo con valores ficticios en `legacy/docker/`. | Mismo motivo. La versión con secretos también sigue en el historial. |
| **Orden del proyecto:** lo de la época Docker/MySQL pasa a `legacy/docker/`, los scripts sueltos a `legacy/scripts/`, las utilidades de licencia a `tools/`, y se borran siete archivos sin uso (logs, `.bat` y `.ps1` viejos). | La raíz tenía 45 archivos mezclados entre producto, legado y respaldos. |
| Pruebas nuevas en `tests/test_integridad.py` (6). | Para que estos huecos no regresen. |

---

## 1. Benchmark contra sistemas CMMS/EAM

Fiix, MaintainX, UpKeep y Limble se agrupan como **«CMMS de gama media»**: coinciden en lo esencial y sus datos son del fabricante. En la columna SAMI, «tiene / funciona / adecuada» indica si existe, si opera bien en las pruebas y si el diseño es el correcto.

| Funcionalidad | SAMI (tiene · funciona · adecuada) | Cómo lo resuelven las referencias | Diferencia | Mejora recomendada (¿aporta valor?) |
|---|---|---|---|---|
| Gestión de equipos | Sí · Sí · Parcial | SAP PM: equipo como objeto técnico. Maximo: aplicación Assets con relaciones. B1: «tarjeta de equipo», orientada a equipos vendidos a clientes con número de serie. Gama media: registro de activo con historial, medidores y QR. | La ficha de SAMI no concentra la información relacionada. | **Ficha 360 (fase 1).** Alto valor. |
| Jerarquía de activos | Sí · Sí · Sí | Fiix: árbol padre-hijo (planta › línea › máquina › motor). Limble: padre-hijo. Maximo: jerarquías y sistemas de ubicaciones. | Equivalente (equipo › subconjunto › componente). | Mantener tres niveles, sin más profundidad. |
| Ubicaciones técnicas | Sí · Sí · Parcial | SAP PM: la ubicación técnica dice *dónde* se hace el trabajo y el equipo *sobre qué*. Maximo: Locations, con historial al mover activos. | SAMI guarda la ubicación en tres sitios: texto libre, `asset_locations` y `systems` (más `areas` para paros). | **Unificar en `asset_locations` (fase 3).** Alto. |
| Fichas técnicas | Parcial · Sí · Parcial | Maximo: clasificaciones y especificaciones. SAP PM: clasificación por características (no verificado en esta consulta). | Sólo campos fijos (fabricante, modelo, serie). Sin especificaciones por tipo de equipo. | Especificaciones clave-valor por categoría. Hay precedente: `technical_data` (JSON) en refacciones. Medio. |
| Historial de mantenimiento | Sí · Sí · Parcial | Maximo: historial de activos y ubicaciones. UpKeep: historial dentro del activo. | En SAMI existe, pero repartido: historial de cambios en otra pantalla, OTs en otra, ejecuciones en otra. | Línea de tiempo unificada en la ficha. Alto. |
| Preventivo | Sí · Sí · Sí | Maximo: PM y Master PM. SAP PM: planes por tiempo, por rendimiento y por estrategia. Gama media: por fecha, uso, evento o condición. | SAMI es fuerte por tiempo: gamas, tolerancia, reprogramación con motivo, versiones y checklist con mediciones y foto. Por contador es parcial; por condición no dispara OT automática. | Disparo por contador o condición (fase 4). Medio. |
| Correctivo | Sí · Sí · Sí | SAP PM: aviso → orden. Maximo: Service Requests → Work Orders. | Equivalente: aviso → OT, prioridades P0–P4, causa y mecanismo, LOTO, validación. | Sin cambios de fondo. |
| Planificación y programación | Parcial · Sí · Parcial | Maximo: Resource Levels y Assignment Manager. SAP PM: gráfico de Gantt y fechas calculadas de los planes. | Hay calendario, ventanas, reservas y faltantes. **No hay horas estimadas ni capacidad por técnico.** | Capacidad y horas estimadas (fase 4). Alto para supervisión. |
| Órdenes de trabajo | Sí · Sí · Parcial | Maximo: la OT lleva tareas, horas de mano de obra, servicios, materiales, herramientas, activos y ubicaciones. SAP PM: operaciones y componentes. | En SAMI una OT tiene **un técnico y una sola descripción**, sin operaciones. Las horas hombre son un total. | Mano de obra por técnico (tabla nueva, justificada por costo real y capacidad). Tareas opcionales. Alto. |
| Criticidad | Sí · Sí · Parcial | Gama media: generalmente sólo un campo de prioridad (no verificado en detalle). Maximo: estrategias de confiabilidad. | SAMI es más rico: cuatro criterios, A/B/C y diagramas de decisión. **No guarda el historial de evaluaciones.** | Historial de evaluaciones con fecha y autor (fase 2). Medio. |
| RAM y confiabilidad | Sí · Sí · Parcial | Maximo: Reliability strategies y Condition Monitoring. Gama media: tiempo caído y MTBF básicos. | SAMI calcula MTBF, MTTR, disponibilidad y R(t) por equipo, más RCM y FMEA. **La RAM de la ficha no usa el tiempo operativo capturado**: sólo las OTs correctivas cerradas. | Usar el tiempo operativo mensual en la RAM por equipo (fase 1). Alto. |
| Gestión de refacciones | Sí · Sí · Parcial | Gama media: refacciones ligadas a la OT y al activo, alertas de mínimo. Maximo: Item Master y Storerooms. | SAMI tiene clase de stock A/B/C, refacciones por equipo y consumibles por actividad. El **proveedor es texto libre**. | Maestro de proveedores (fase 3). Medio. |
| Inventarios | Sí · Sí · Parcial | B1: inventario perpetuo con valuación (promedio móvil, FIFO o estándar); la entrada de mercancía crea una capa FIFO. Maximo: conteos, usos, transferencias y almacenes. | SAMI valúa con el **precio vigente** del artículo, aunque el consumo guarda su costo histórico (bien). No hay conteo físico ni costo promedio. | Conteo cíclico (fase 3). La valuación promedio sólo si SAMI es la fuente del costo; si se integra B1, el costo viene de B1. |
| Costos | Sí · Sí · Parcial | SAP PM: liquidación de órdenes a CO (no verificado en esta consulta). Fiix: costo de refacciones por OT y por activo (según el fabricante). | SAMI suma refacciones, servicios, paro y mano de obra, multimoneda y con tasa por fecha. Se calcula al vuelo. «Costo de reparación = 50 % del valor» es una heurística guardada como dato. | Costo acumulado y TCO en la ficha (fase 1). Quitar o rotular la heurística. Alto. |
| Presupuestos | No | Maximo: el módulo de preventivo ayuda a presupuestar mano de obra, material y servicios. | No existe. | Presupuesto anual por área o equipo contra lo real (fase 5). Medio. |
| Recursos y mano de obra | Parcial · Sí · Parcial | Maximo: Labor Reporting. UpKeep: registro de horas en la OT. | Hay usuarios, nómina con vigencia, horas hombre y herramientas con préstamo y calibración. Faltan turnos, competencias y capacidad. | Junto con la capacidad (fase 4). |
| Compras y proveedores | **No** | Maximo: solicitudes de cotización, compras y recepción. MaintainX y UpKeep: órdenes de compra con aprobación (según el fabricante). B1: solicitud de compra → orden de compra → entrada de mercancía → factura. | No hay proveedores ni compras. La entrada de material lleva una referencia en texto. | Compra ligera: requisición → OC → entrada (fase 5), **sólo si no hay ERP**. Con SAP B1, la compra vive en B1. |
| Indicadores | Sí · Sí · Sí | Gama media: tableros estándar. | SAMI tiene un catálogo con fórmula y fuente, tableros por nivel y advertencias de datos incompletos. | Ninguna urgente. |
| Reportes | Sí · Sí · Sí | Maximo: BIRT. | Excel y PDF por módulo. | Reporte «expediente del equipo» desde la ficha (fase 1). |
| Gestión documental | Sí · Sí · Sí | UpKeep y Maximo: documentos por activo y por tarea. | SAMI tiene archivo con versiones y ligas a equipo y gama. | Mostrarlo en la ficha. |
| Trazabilidad | Parcial · Sí · Parcial | B1: registro de cambios con «mostrar diferencias» y documentos que se cancelan en lugar de borrarse. | SAMI tiene bitácora de estados, cambios de equipo y bitácora general. Huecos: **edición de campos de la OT sin rastro**, evidencias borrables, servicios externos con borrado definitivo y movimientos editables. | Fase 2. Alto. |
| Integración con ERP | No | B1: DI API y Service Layer, con campos y tablas definidos por el usuario. Fiix: intercambio de compras e inventario con el ERP (según el fabricante). | Sólo importación de Excel. | Códigos externos y centro de costo ahora. La integración después (fase 6). |
| Facilidad de uso | Sí · Sí · Parcial | Gama media: fuerte en celular. | SAMI tiene modo sencillo, Mi trabajo, asistente, QR y ayuda por campo. Hay muchas pantallas y la historia está repartida. | La ficha 360 reduce la navegación. |
| Personalización | Sí · Sí · Sí | B1: campos definidos por el usuario. Limble: campos personalizados ilimitados (según el fabricante). | SAMI tiene perfiles por módulo y acción, listas de valores, marca, reglas de aprobación y notificaciones. | Campos personalizados por categoría de equipo. Medio. |
| Escalabilidad | Parcial | Maximo: Db2, Oracle o SQL Server. | SAMI usa SQLite en servidor local o carpeta compartida, con modo sin conexión (MySQL opcional). Bien para una planta. No es multisitio. | Si se suma otra planta: motor de servidor y campo «planta» en los maestros. Por ahora no. |

---

## 2. Metodología de Santiago García Garrido

**Autor y obra (verificado).**
- **Libro:** *Organización y gestión integral de mantenimiento. Manual práctico para la implantación de sistemas de gestión avanzados de mantenimiento industrial*. Díaz de Santos, 2003, 320 páginas. ISBN 84-7978-548-9 (también 978-84-7978-577-2 para una edición posterior). Fuentes: Dialnet y Google Books.
- **Temas del libro, según su ficha:** estudiar los equipos para distinguir los importantes de los que no lo son, diseñar el plan de mantenimiento, seleccionar el repuesto a mantener en stock, auditar el sistema de mantenimiento, gestionar la información, y pasar de la reparación en crisis a la alta disponibilidad con bajo costo.
- **El autor:** es director técnico de RENOVETEC, autor de más de 60 libros técnicos y fue director de planta de una central de ciclo combinado (renovetec.com).
- **Una aclaración:** el PDF de Díaz de Santos que apareció en la búsqueda (ISBN 978-84-7978-798-1) es de **otro autor**: Francisco Javier González Fernández, *Contratación avanzada del mantenimiento*, 2007. No se usó como fuente de García Garrido.

| Principio o práctica | Aplicación en la metodología | Implementación actual en SAMI | Brecha | Mejora recomendada |
|---|---|---|---|---|
| Inventario de equipos | Estudiar los equipos de la planta como punto de partida [V] (temario del libro). La forma exacta de codificar es [NV]. | Equipos con código único sugerido, jerarquía de tres niveles, ubicaciones y QR. | Ubicación triplicada. Sin responsable por equipo. | Unificar ubicaciones y agregar responsable. |
| Clasificación por importancia (criticidad) | Distinguir equipos importantes de los que no lo son [V]. Tres niveles (crítico, importante, prescindible) evaluados en seguridad, producción, calidad y mantenimiento [S][P]. | Puntuación en cuatro criterios → A/B/C, con diagramas de decisión. | No se guarda el **historial** de evaluaciones ni su justificación por criterio. | Historial de evaluaciones (fecha, autor, puntajes, motivo). |
| Criticidad de fallos funcionales | Se reporta que el autor plantea evaluar la criticidad de los fallos funcionales y no sólo la de los equipos [S]. La fuente original (LinkedIn) no se pudo abrir, así que es [NV]. | El análisis RCM por componente tiene funciones, fallas funcionales y modos de falla con riesgo. | No se cruza con la criticidad del equipo. | Mostrar en la ficha los modos de falla más riesgosos junto a la criticidad A/B/C. |
| Modelo de mantenimiento por equipo | Correctivo, condicional, sistemático y alta disponibilidad, asignados según la criticidad [P]. Un artículo que lo cita asigna correctivo a los prescindibles [S]. | Campo «modelo de mantenimiento» con justificación y diagrama. | Bien implementado. | Ninguna; mostrarlo en el resumen de la ficha. |
| Plan de mantenimiento en gamas | Plan organizado en gamas por especialidad y periodicidad, respetando las instrucciones del fabricante [V] (servicio de RENOVETEC). RCM conforme a SAE JA1011 [V]. | Gamas con frecuencia, especialidad y equipos (cada uno con su fecha), catálogo de tareas estándar y versiones del plan. | Las fuentes de cada tarea (fabricante, protocolo, RCM) no se registran. | Campo «origen de la tarea» en las tareas estándar. Bajo costo. |
| Repuesto a mantener en stock | Seleccionar el repuesto que conviene tener [V] (temario). Repuesto en kits rotativos [V] («Mantenimiento 3.0»). El criterio exacto es [NV]. | Clase de stock A/B/C en la refacción, refacciones por equipo y diagrama de clasificación. | El criterio de stock no se liga a la criticidad del equipo que la usa. No hay kits. | Sugerir la clase de stock según la criticidad del equipo ligado. Kits como conjuntos de refacciones (fase 3). |
| Análisis de fallos y averías repetitivas | Investigación de averías repetitivas [V]. Análisis de modos de fallo en RCM [V]. | Análisis de fallos, ayuda al diagnóstico, causa y mecanismo en la OT, y RCM. | La falla no tiene un **catálogo único** ligado a la OT. | Ligar la OT a un modo de falla del catálogo (fase 3). |
| Mantenimiento por condición y ventanas | Pasar de sistemático por horas a mantenimiento por condición; ventanas de mantenimiento [V] («Mantenimiento 3.0»). | Ventanas, variables de proceso, muestreos Cp/Cpk y lecturas. | La condición no genera la OT del preventivo automáticamente. | Disparo por condición o contador (fase 4). |
| Auditoría del mantenimiento | Auditoría de 9 áreas con 122 puntos y no conformidades con plazo y responsable [V] (servicio de RENOVETEC). | Auditoría de implantación con calificación por área (cuestionario propio). | Sin seguimiento de no conformidades con plazo y responsable. | Acciones de la auditoría como tareas con dueño y fecha (reusar las tareas de minutas). |
| Historial de intervenciones | Gestionar la información [V] (temario). | OTs, ejecuciones, cambios y documentos. | Repartido. | Línea de tiempo en la ficha. |
| Indicadores | Disponibilidad objetivo mayor al 93 % según IEEE 762 en su servicio RCM [V]. **Fórmulas de MTBF, MTTR o IMC atribuibles al autor: [NV].** | Catálogo con fórmula y fuente. | Ninguna, salvo no atribuirle fórmulas que no se verificaron. | Mantener las fórmulas citadas a su norma o fuente, no al autor. |
| Costos | Alta disponibilidad con bajo costo [V] (temario). El método de costeo es [NV]. | Costos por OT, equipo y periodo, con mano de obra. | Sin presupuesto. | Presupuesto contra lo real (fase 5). |
| Mejora continua | Auditoría con no conformidades y averías repetitivas [V]. Un ciclo formal tipo PDCA es [NV]. | Análisis de fallos, auditoría y roadmap. | Ver auditoría. | Ver auditoría. |
| Gestión de la información (GMAO) | Un GMAO para activos, OTs, planes preventivos, incidencias, repuestos e indicadores, con estructura jerárquica y acceso por QR [V] (su software). | Cubierto. | Ficha 360. | Fase 1. |
| Organización y personal | Organigrama y cualificación del personal como áreas auditadas [V]. | Perfiles y permisos, nómina. | Sin competencias por técnico. | Competencias junto con la capacidad (fase 4). |
| Obsolescencia | Gestión de la obsolescencia [V] («Mantenimiento 3.0»). | No existe. | Falta. | Fecha de fin de soporte y refacción descontinuada (fase 3). Bajo costo. |

---

## 3. Arquitectura centrada en equipos

**Diagnóstico.** El equipo ya es el **agregado raíz en la base de datos**: 23 tablas lo referencian, entre ellas OTs, avisos, preventivos, ejecuciones, consumos, servicios, documentos, RCM, LOTO, QR, lecturas, variables, muestreos, tiempo operativo y cambios. No lo es en la experiencia de uso.

Así cubre la ficha maestra cada dato pedido:

| Dato de la ficha maestra | ¿Existe? | Dónde está hoy |
|---|---|---|
| Código, nombre, marca, modelo, serie | Sí | `equipment` |
| Ubicación y área | Sí, triplicada | `location` (texto), `plant_section` (texto), `location_id` (jerarquía), `system_id` |
| Responsable | **No** | — |
| Estado operativo | Sí | `status` (texto libre con valores fijos) |
| Fecha de instalación y de puesta en marcha | Sí | `installation_date`, `commissioning_date` |
| Valor de adquisición | Sí | `equipment_cost` + `currency_code` |
| Vida útil | Parcial | Sólo en horas (`estimated_life_hours`). Sin años ni valor residual. |
| Criticidad | Sí | Puntajes y A/B/C. Sin historial. |
| Datos técnicos | Parcial | Campos fijos. Sin especificaciones por tipo. |
| Componentes | Sí | `parent_id` / `asset_level` |
| Documentación | Sí | `document_links`. No se ve en la ficha. |
| Planes de mantenimiento | Sí | Gamas y programas. No se ven en la ficha. |
| Historial de fallas | Sí | OTs correctivas y análisis. No se ve en la ficha. |
| Órdenes de trabajo | Sí | No se ven en la ficha. |
| Refacciones utilizadas | Sí | Consumos y refacciones por equipo. No se ven en la ficha. |
| Costos acumulados | Se calculan (`equipment_costs`) | No se ven en la ficha. |
| Indicadores RAM | Sí | Pestaña RAM. No usa el tiempo operativo. |
| Historial de modificaciones | Sí | `asset_changes`, en otra pantalla. |

**Arquitectura propuesta.** No hacen falta tablas nuevas para la vista 360:

- **Servicio `equipment_overview(equipo)`:** reúne en una sola consulta lo que ya existe (OTs, preventivos, costos, RAM, mediciones y documentos).
- **Servicio `equipment_timeline(equipo)`:** une, ordenados por fecha, los eventos de las tablas existentes: OTs y sus estados, ejecuciones, consumos, servicios, cambios de campos, lecturas fuera de rango, muestreos, documentos y cambios de criticidad. La historia **no se copia** a una tabla nueva, así que no se puede desincronizar.
- **Una sola fuente por dato:**
  - Ubicación: `asset_locations`.
  - Horas de operación: lecturas y meses capturados. Los campos del equipo quedan como caché calculada.
  - Costo: los documentos de consumo, servicio, paro y mano de obra.
- **Campos nuevos mínimos en el equipo**, cada uno justificado:
  - `responsible_id` (usuario): la ficha lo pide y no existe.
  - `specs` (JSON por categoría): datos técnicos sin crear una tabla por tipo.
  - `external_code` y `cost_center`: integración futura.

## 4. Experiencia de usuario basada en equipos

| Idea | ¿Conviene? | Motivo |
|---|---|---|
| **Ficha maestra con pestañas**: Resumen, Datos técnicos, Componentes, Mantenimiento, Órdenes, Fallas, Refacciones, Costos, Criticidad, RAM, Mediciones, Documentos, Historial | **Sí, prioridad 1** | Resuelve directamente que hoy haya que recorrer módulos. Las pestañas se cargan bajo demanda para que la ficha abra rápido. |
| Dashboard individual por activo | **Sí, como pestaña «Resumen»**, no como pantalla aparte | Dos pantallas por equipo duplican navegación. El resumen muestra estado, criticidad, modelo, OTs abiertas, próximo preventivo, alertas (variables fuera de rango, muestreos no capaces, garantía por vencer), RAM de 12 meses y costo del año. |
| Jerarquía de equipos y subequipos | **Ya existe**. Mantener tres niveles. | Más profundidad complica sin aportar a una planta de este tamaño. |
| Árbol de ubicaciones | **Sí, pero unificado** | Hoy conviven ubicaciones, sistemas y áreas. Un solo árbol, con «sistema» como agrupador opcional. |
| Búsqueda global por código, nombre, serie o ubicación | **Sí, prioridad 1** | Barata (una caja en el encabezado) y es la puerta de entrada a la ficha. |
| QR directo a la ficha | **Ya existe** (`qr.equipment_hub`) | Hacer que apunte al resumen de la ficha 360 en versión celular. |
| Navegación «Equipos → Ficha → Información relacionada» | **Sí** | Los módulos se quedan como vistas transversales (todas las OTs, todo el inventario), pero cada registro enlaza a su equipo y cada equipo a todo lo suyo. |

---

## 5. Auditoría CRUD

Leyenda: ✔ correcto · ◐ incompleto o riesgoso · ✖ no existe. «Comprobado» = verificado con una prueba real contra una base temporal; el resto se leyó en el código.

| Entidad | Create | Read | Update | Delete | Observaciones |
|---|---|---|---|---|---|
| Equipos | ✔ código único; duplicado rechazado (comprobado) | ✔ lista, filtros, búsqueda, ficha | ✔ registra campo, valor anterior y nuevo, y quién (comprobado) | ✔ **corregido hoy**: con cualquier historial pasa a «Retirado»; sin historial se borra (comprobado) | Faltan responsable y especificaciones. |
| Ubicaciones técnicas | ✔ | ✔ árbol | ✔ | ✔ no se borra si tiene ubicaciones hijas o equipos | Convive con `areas` y `systems`. |
| Sistemas | ✔ | ✔ | ✔ | ✔ no se borra si tiene equipos | Redundante con ubicaciones. |
| Áreas (paros y responsables) | ✔ | ✔ | ✔ | ◐ **borra sus subáreas y responsables sin revisar el uso** | Unificar con ubicaciones (fase 3). |
| Componentes | ✔ (equipo con padre) | ✔ | ✔ | ✔ el padre con componentes no se borra | — |
| Gamas y planes | ✔ nombre repetido rechazado | ✔ | ✔ versiones automáticas | ✔ baja lógica, conserva programas (comprobado) | — |
| Tareas estándar | ✔ | ✔ | ✔ | ✔ baja lógica | Falta «origen de la tarea». |
| Órdenes de trabajo | ✔ folio y bitácora de estado inicial (comprobado) | ✔ lista, filtros, ficha | ◐ el estado deja bitácora; **los cambios de campos no** | ✔ **corregido hoy**: se cancela con motivo; cerrada no se toca (comprobado) | Un técnico por OT. Equipo opcional. |
| Avisos | ✔ | ✔ | ✔ bitácora de estados | ✔ descartar, no borrar | — |
| Fallas | ◐ campos dentro de la OT y análisis aparte | ◐ | ◐ | — | Sin entidad ni catálogo único de modos de falla. |
| Técnicos y usuarios | ✔ (LDAP) | ✔ | ✔ | ✔ baja lógica (`deleted_at`); nunca el último administrador | — |
| Personal y nómina | ✔ con vigencia | ✔ | ✔ registro nuevo por cambio | ✔ baja lógica | — |
| Herramientas | ✔ | ✔ | ✔ | ✔ «retirar» (baja lógica) | Préstamos con devolución. |
| Refacciones | ✔ código único | ✔ | ◐ el cambio de precio no deja rastro | ◐ se inactiva, pero **quita sus ligas con equipos y actividades** (se pierde la relación) | Proveedor en texto. |
| Inventario y movimientos | ✔ | ✔ historial | ◐ las correcciones son ajustes, sin «reverso» ligado al movimiento original | — | Valuación con precio vigente. |
| Reservas de material | ✔ | ✔ | ✔ consumir o liberar | — | Se liberan al cancelar la OT (hoy). |
| Proveedores | ✖ | ✖ | ✖ | ✖ | Texto libre en refacciones y servicios. |
| Compras | ✖ | ✖ | ✖ | ✖ | — |
| Servicios externos | ✔ multimoneda | ✔ | ✔ historial | ◐ baja lógica y luego **borrado definitivo por el administrador**, aunque tenga costo | Bloquear el definitivo si tiene costo o OT. |
| Costos | — (derivados) | ✔ por OT, equipo y periodo | — | — | Bien: no se capturan a mano. |
| Presupuestos | ✖ | ✖ | ✖ | ✖ | — |
| Documentos | ✔ con versiones | ✔ | ✔ versión nueva | ✔ se quita la liga, no el archivo | — |
| Evidencias de OT | ✔ | ✔ | — | ◐ **se borran físicamente** (archivo y registro), incluso con la OT cerrada | Baja lógica y bloqueo tras el cierre (fase 2). |
| Catálogos (listas de valores) | ✔ | ✔ | ✔ | ✔ se ocultan | — |
| Unidades de medida | ✔ | ✔ | ✔ | ✔ se ocultan | — |
| Criticidad | ✔ | ✔ | ◐ se sobrescribe sin historial de evaluaciones | — | Fase 2. |
| Datos RAM | — (calculados) | ✔ | — | — | Usar el tiempo operativo (fase 1). |
| Mediciones: muestreos, variables, tiempo operativo | ✔ | ✔ | ✔ las tomas guardan los límites del momento | ✔ archivar | — |
| Monedas y tasas | ✔ | ✔ | ✔ | ✔ no se borra una moneda en uso | — |

---

## 6. CRUD de SAMI frente a SAP Business One

Lo que SAP B1 hace con sus datos (fuentes oficiales al final):

- **Datos maestros de artículos.** Cada artículo tiene un código único. Un maestro usado en un documento o en una transacción **no se puede borrar**: se pone inactivo, y sólo se borra después de archivar sus transacciones.
- **Inventario perpetuo.** Cada entrada y salida mueve cantidad y valor y genera su asiento. La valuación es por promedio móvil, FIFO o estándar, y la entrada de mercancía de una OC crea una capa FIFO.
- **Documentos.** Un documento no se borra: se **cancela** con un documento de cancelación que conserva los datos del original, y ambos quedan cerrados. Hay un plazo máximo para cancelar.
- **Tarjeta de equipo.** Sólo se borra si no está ligada a facturas o entregas y no tiene llamadas de servicio ni contratos vigentes. Sólo las tarjetas «Activas» o «Prestadas» pueden usarse en una llamada de servicio.
- **Registro de cambios.** Con «Mostrar diferencias» (verificado para tarjetas de equipo y llamadas de servicio).
- **Activos fijos.** Clases de activo con áreas y métodos de depreciación y vida útil en meses. La clase de un activo activo no se puede cambiar.
- **Costeo.** Centros de costo y reglas de distribución, con hasta cinco dimensiones.
- **Extensión e integración.** Campos y tablas definidos por el usuario, DI API y Service Layer.

| Práctica de SAP B1 | ¿Adoptar en SAMI? | Cómo |
|---|---|---|
| Un maestro con movimientos no se borra, se inactiva | **Sí** (ya casi completo) | Ya pasa en equipos, gamas, tareas, herramientas, usuarios y refacciones. Corregir que la baja de una refacción borre sus ligas con equipos. |
| Un documento no se borra, se cancela | **Sí** | OT (hecho hoy). Pendientes: evidencias tras el cierre, servicios externos con costo, y movimientos de inventario por **movimiento inverso** ligado al original. |
| Documento base y destino («copiar de / copiar a») | **Sí, en lo que ya existe** | Aviso → OT (existe). Reserva → salida (existe). Muestreo, variable o autónomo → OT (existe). Si se hacen compras: requisición → OC → entrada. |
| Registro de cambios con diferencias | **Sí** | Extender el modelo de `asset_changes` a refacciones (precio), OTs (campos), gamas y criticidad. |
| Series de numeración por tipo de documento | **Sí** | Hoy conviven `OT-AAAA-NNNN`, `PRE-Gnnnn`, `MUE-`, `VAR-`. Una serie por tipo, con prefijo configurable. |
| Centros de costo y dimensiones | **Sí, mínimo** | Centro de costo en el equipo, heredable a la OT. Sin reglas de distribución. |
| Campos definidos por el usuario | **Sí, acotado** | Especificaciones por categoría de equipo (JSON). |
| Valuación de inventario (promedio o FIFO) con asientos | **No, si se integra B1** | El costo oficial del inventario debe venir del ERP. Sin ERP, el promedio móvil sería opcional. |
| Contabilidad, depreciación, pagos y MRP | **No** | Excesivo para una aplicación de mantenimiento independiente. |

**SAP B1 no es SAP PM.** B1 no tiene ubicaciones técnicas, planes de mantenimiento preventivo ni órdenes de mantenimiento como SAP PM. Su módulo de servicio gira en torno a equipos **vendidos a clientes** (tarjeta de equipo, llamadas de servicio y contratos). Para el mantenimiento interno de una planta, SAMI cubre lo que B1 no trae, y B1 aporta artículos, almacenes, compras, proveedores, activos fijos y costeo.

## 7. Integración conceptual con SAP Business One

| Dato | Sistema fuente oficial | En SAMI |
|---|---|---|
| Equipo técnico, jerarquía, ubicación técnica, planes, OTs, fallas, horas, mediciones, criticidad, RAM | **SAMI** | Maestro propio. Agregar `external_code` para ligarlo a la tarjeta o al activo fijo de B1. |
| Activo fijo (valor contable, depreciación) | **SAP B1** | Sólo lectura: código de activo fijo en el equipo. SAMI no calcula depreciación. |
| Artículos (código, unidad, costo), almacenes y existencias valuadas | **SAP B1** | `spare_parts.external_code` = código de artículo B1. Almacén con código B1. El costo unitario se lee de B1. |
| Proveedores | **SAP B1** | Maestro de proveedores mínimo con `external_code` = código de socio de negocios. |
| Compras (solicitud, OC, entrada, factura) | **SAP B1** | SAMI genera la **solicitud** desde los faltantes y lee el estado. No duplica la OC. |
| Consumos de material en OT | **SAMI** origina, **B1** registra | SAMI envía una salida de mercancía con centro de costo y OT de referencia. B1 la valúa y la contabiliza. |
| Costos de mantenimiento (mano de obra, paro, servicios) | **SAMI** para el análisis por equipo; **B1** para la contabilidad | No se duplica la contabilidad: SAMI reporta y B1 asienta lo que tiene efecto contable. |
| Centros de costo | **SAP B1** | Catálogo leído de B1 y asignado al equipo y a la OT. |

**Estructura mínima para no rediseñar después** (campos nuevos, todos opcionales):
- `equipment.external_code`, `equipment.fixed_asset_code`, `equipment.cost_center`.
- `spare_parts.external_code`, código de almacén externo en inventario.
- `suppliers` (código, nombre, identificación fiscal, contacto, `external_code`).
- `work_orders.cost_center`.

Una regla: **cada campo tiene un sistema fuente**. Lo que viene de B1 no se edita en SAMI.

---

## 8. Modelo de datos

| Concepto de referencia | En SAMI | Evaluación |
|---|---|---|
| Equipment | `equipment` | Bien como raíz. Le faltan responsable, especificaciones, código externo y centro de costo. |
| EquipmentComponent | `equipment.parent_id` + `asset_level` | Bien: no necesita tabla aparte. |
| Location | `asset_locations` + `systems` + `areas` + 2 textos en `equipment` | **Redundante**: unificar. |
| MaintenancePlan | `frequency_groups` (gamas) + `preventive_activities` + `preventive_schedules` | Bien. `preventive_activities.equipment_id` es un remanente del modelo anterior de un grupo por equipo: documentarlo o retirarlo cuando no tenga datos. |
| WorkOrder | `work_orders` | Bien. Equipo opcional (para OTs sin equipo dado de alta): **obligarlo antes de cerrar**. Un solo técnico. |
| FailureEvent | Campos en `work_orders` + `failure_analyses` + `failure_modes` (RCM) | **Falta el vínculo** OT → modo de falla del catálogo. No hace falta tabla nueva: una llave foránea a `failure_modes` o a una lista de modos. |
| SparePart / InventoryMovement | `spare_parts`, `inventory_stocks`, `spare_part_movements`, `consumption_records` | Bien. El consumo guarda su costo histórico. Falta el reverso ligado. |
| MaintenanceCost | Calculado (`app/services/costs.py`) | **Correcto no tener tabla**: evita desincronización. Sólo hará falta un libro si B1 necesita recibir costos. |
| EquipmentHistory | `asset_changes` + bitácora de estados + bitácora general | Bien como fuentes. Falta la **consulta unificada** (línea de tiempo), sin tabla nueva. |
| EquipmentCriticality | Columnas en `equipment` | **Sin historial**: una tabla de evaluaciones se justifica (fecha, autor, puntajes, motivo). |
| ReliabilityRecord | Calculado (`ram_service`) | Bien. Debe usar `equipment_operating_months`. |

**Otros problemas**
- **Horas de operación en cuatro lugares:** `total_operating_hours`, `last_counter_value`, `equipment_reading` y `equipment_operating_months` (más `preventive_schedules.last_counter_value`). Definir lecturas y meses como fuente y lo demás como caché.
- **Proveedor en texto libre** en `spare_parts.supplier` y `external_services.provider_name`.
- **Borrado en cascada en tablas de historial:** `asset_changes`, `document_links`, `equipment_qr_tokens`, RCM y procedimientos LOTO. La guardia de hoy impide borrar equipos con historia, pero conviene cambiar esas llaves a `RESTRICT` en una migración posterior, con respaldo.
- **`repair_cost` = 50 % de `equipment_cost`**, guardado: es una estimación y debe rotularse así o calcularse al mostrarse.
- **Vida útil sólo en horas:** agregar años y valor residual, o leerlos de B1 si hay integración.
- **Riesgos de migración:**
  - Unificar ubicaciones requiere mapear textos libres (ya existe «crear ubicaciones desde los textos»).
  - Cambiar las cascadas requiere recrear tablas en SQLite: hacerlo con respaldo previo y en una versión dedicada.

---

## Roadmap priorizado

Cada fase conserva lo que existe, agrega pruebas y respalda antes de tocar datos.

| Fase | Objetivo | Contenido | Esfuerzo |
|---|---|---|---|
| **0 · Integridad** (hecho hoy) | No perder historia | La OT se cancela en lugar de borrarse, guardia completa de baja de equipos, repositorio sin datos reales ni secretos, legado ordenado, pruebas de integridad. | — |
| **1 · Ficha 360 del equipo** | El equipo como centro | Pestañas: Resumen, Datos técnicos, Componentes, Mantenimiento, Órdenes, Fallas, Refacciones, Costos, Criticidad, RAM, Mediciones, Documentos e Historial. Servicios `equipment_overview` y `equipment_timeline` (sin tablas nuevas). Búsqueda global en el encabezado. QR a la ficha. Responsable y especificaciones del equipo. RAM con tiempo operativo. Expediente del equipo en PDF o Excel. | 2–3 semanas |
| **2 · Trazabilidad al estilo SAP B1** | Nada se pierde, todo tiene autor | Evidencias con baja lógica y bloqueo tras el cierre. Servicios externos sin borrado definitivo si tienen costo. Movimiento inverso de inventario. Registro de cambios con diferencias en OT, refacciones, gamas y criticidad. Historial de criticidad. Series de numeración. Equipo obligatorio al cerrar la OT. La baja de una refacción conserva sus ligas. | 2 semanas |
| **3 · Maestros consistentes** | Una sola fuente por dato | Ubicación única (áreas y sistemas mapeados). Maestro de proveedores. Catálogo de modos de falla ligado a la OT. Horas de operación con fuente única. Conteo cíclico. Kits de refacciones. Obsolescencia. | 3 semanas |
| **4 · Planificación con capacidad** | Que supervisión planee con datos | Horas estimadas por tarea y por OT. Mano de obra por técnico en la OT. Turnos y competencias. Calendario con carga. Disparo de preventivo por contador o condición. | 3–4 semanas |
| **5 · Presupuesto y compras ligeras** | Control del gasto | Presupuesto anual por área o equipo contra lo real. Requisición → OC → entrada **sólo si no hay ERP**. | 2–3 semanas |
| **6 · Integración con SAP B1** (si aplica) | Un sistema fuente por dato | Códigos externos, centro de costo y sincronización de artículos, almacenes, proveedores y activos fijos. Envío de consumos y solicitudes por Service Layer. | Según alcance |

**Decisiones que necesito de ti**
- **D6:** purgar del historial de git (y de GitHub) los respaldos SQL, los archivos subidos y el `.env.docker` con secretos. Reescribe el historial y no tiene vuelta atrás. Además conviene **cambiar la contraseña de MySQL** que quedó expuesta, si todavía se usa.
- ¿Hay o habrá SAP Business One en la planta? Cambia las fases 5 y 6 (compras y costo de inventario en B1 o en SAMI).

**Organización del código pendiente** (sin urgencia, cuando se toquen esos módulos):
- `equipment.py` y `work_orders.py` (unas 1,000 líneas cada uno) pasan a paquetes como los demás módulos.
- Los modelos de un mismo dominio en un solo lugar: hoy hay modelos en `app/models/` y en `app/blueprints/*/models.py`.

---

## Fuentes consultadas (27/11/2026)

**SAP Business One**
- Customer Equipment Card: https://help.sap.com/saphelp_sbo92/helpdata/en/44/9a5986828360dee10000000a114a6b/content.htm
- Equipment card, borrado y registro de cambios: https://help.sap.com/saphelp_sbo92/helpdata/en/44/9c20e73c6960d6e10000000a114a6b/content.htm
- Proceso de servicio: https://learning.sap.com/courses/managing-logistics-in-sap-business-one/implementing-the-service-process-in-sap-business-one
- Datos maestros de artículos: https://learning.sap.com/courses/managing-logistics-in-sap-business-one/creating-item-master-data-and-item-groups-in-sap-business-one
- Valuación de inventario: https://learning.sap.com/courses/managing-logistics-in-sap-business-one/exploring-the-inventory-valuation-methods-in-sap-business-one
- Proceso de compras: https://learning.sap.com/courses/managing-logistics-in-sap-business-one/running-the-purchasing-process
- Cancelación de documentos: https://help.sap.com/saphelp_sbo92/helpdata/en/e2/8102f43d7f4f7bbe4f3a2082f0ded5/content.htm y https://help.sap.com/doc/saphelp_sbo92/9.2/en-US/ca/080f4f7ad8498b9a39eae01f95764c/content.htm
- Activos fijos y clases de activo: https://help.sap.com/saphelp_sbo900/helpdata/en/26/56e37c26124e1bbb33af8878e81ecf/content.htm y https://help.sap.com/saphelp_sbo900/helpdata/en/6c/ee69f8082844f9a416097324246eb7/content.htm
- Reglas de distribución y centros de costo: https://help.sap.com/saphelp_sbo92/helpdata/en/45/114aec29fc4805e10000000a1553f6/content.htm
- DI API, campos y tablas definidos por el usuario: https://help.sap.com/doc/089315d8d0f8475a9fc84fb919b501a3/10.0/en-US/SDKHelp/SAPbobsCOM~UserFieldsMD.html
- Service Layer: https://help.sap.com/doc/fc2f5477516c404c8bf9ad1315a17238/10.0/en-US/Working_with_SAP_Business_One_Service_Layer.pdf

**SAP Plant Maintenance**
- Maintenance Planning: https://help.sap.com/doc/2194c1536ca9b54ce10000000a174cb4/1610%20002/en-US/16adb853dcfcb44ce10000000a174cb4.html

**IBM Maximo Manage**
- Resumen del producto: https://www.ibm.com/docs/SSLPL8_cd/com.ibm.mam.doc/overview/c_product_overview.html
- Módulos: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_modules.html
- Assets: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_mod_asset.html
- Planning: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_mod_planning.html
- Preventive Maintenance: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_mod_pm.html
- Work Orders: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_mod_workman.html
- Inventory: https://www.ibm.com/docs/en/SSLPL8_cd/com.ibm.mam.doc/mods_apps/c_ctr_mam_mod_inventory.html

**CMMS de gama media** (información del fabricante y de directorios)
- Fiix: https://fiixsoftware.com/cmms/asset-management-software/ y https://www.getapp.com/operations-management-software/a/fiix/
- MaintainX: https://intercom.help/maintainx/en/articles/7943444-maintainx-feature-glossary y https://getmaintainx.com/pricing
- UpKeep: https://upkeep.com/features/
- Limble: https://www.g2.com/products/limble/features

**Santiago García Garrido**
- Dialnet: https://dialnet.unirioja.es/servlet/libro?codigo=38445
- Google Books: https://books.google.com.mx/books/about/Organizaci%C3%B3n_y_gesti%C3%B3n_integral_de_man.html?id=p7ggAxkc6TgC
- RENOVETEC: https://www.renovetec.com/ · https://www.renovetec.com/servicios-ingenieria-mantenimiento/ · https://www.renovetec.com/software/ · https://www.renovetec.com/quienes-somos/
- Fuente secundaria: Flores et al., «Asignación de modelos de mantenimiento basada en la criticidad y disponibilidad del equipo», CienciAmérica 9(4), 2020: https://portal.amelica.org/ameli/journal/367/3671857003/html/
