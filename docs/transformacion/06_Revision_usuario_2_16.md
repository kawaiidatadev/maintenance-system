# 06 · Revisión de usuario (76 observaciones) y recomendaciones de diseño — estado en 2.20.0

Estado al 03/12/2026. **Hecho** = implementado y con prueba; **Parcial** = mejora aplicada pero falta parte de lo pedido;
**Pendiente** = no se tocó en esta versión. La revisión de diseño se hizo sobre la rama antigua `feature/roadmap-completo`
(2.9.0); varias de sus observaciones ya estaban resueltas en `feature/cmms-integral`.

## 1. Registro y configuración de equipos
| # | Observación | Estado | Qué se hizo |
|---|---|---|---|
| 1 | Zonas y responsables se actualizan sin recargar | Hecho | Al agregar o quitar un responsable, la fila de la tabla se repinta sola. |
| 2 | Editar nombres de áreas y responsables | Hecho | Lápiz junto al nombre del área (renombra sin abrir el formulario, queda en bitácora); en la lista de responsables, botón para editar los datos de la persona. |
| 3 | Catálogos de perfiles de usuario | Pendiente | Los perfiles ya se crean y copian en Perfiles y permisos; falta un catálogo libre de «puestos». |
| 4 | Ubicaciones nuevas no aparecían al volver | Hecho | El botón de ubicaciones abre en ventana y al cerrarla (o al volver de otra pestaña) la lista se recarga. |
| 5 | Ubicación y sección como listas + mapa | Hecho | Ubicación y Sección son listas (con «+»); mapa navegable de ubicaciones técnicas con acercar, alejar, autoajustar y búsqueda; elegir una ubicación propone Ubicación y Sección. |
| 6 | Estrategia y horas como diagramas | Parcial | La ficha muestra el resultado del diagrama con su alcance; el formulario del equipo aún usa casillas para estrategias. |
| 7 | Miles con comas y cantidad en letras | Hecho | `static/js/money.js`: separador de miles mientras se escribe y monto en letras debajo de cada campo de dinero (se envía sin comas). |
| 8 | Vida útil duplicada | Hecho | Una sola «Vida útil» en horas y años ligados (el calculado queda bloqueado). |
| 9 | «Otro dato» no funcionaba; catálogo de datos técnicos | Hecho | Corregido (la ayuda insertaba un texto que rompía el botón). Catálogo `tech_specs` con tipo texto, número o rango (mín./máx.), unidad y tipo de equipo; filtros por tipo. |
| 10 | Autoguardado; criticidad como pendiente | Hecho | Borrador automático en el navegador con opción de recuperarlo; «Mi trabajo» muestra equipos sin análisis y sin plan. |
| 11 | Separar equipos con/sin análisis | Hecho | Filtros «Pendientes de análisis», «Con análisis» y «Sin plan» con contadores. |
| 12 | Mostrar el resultado en lugar del botón | Hecho | La ficha muestra criticidad, modelo, legal/subcontratado, fecha y autor; «Actualizar el análisis» queda como enlace secundario. |
| 13 | Estados y acciones en la lista | Hecho | Etiquetas «Sin análisis», «Sin plan», «Sin responsable», «Sin ubicación técnica» que llevan a resolverlo (Sin plan abre la nueva gama con el equipo marcado). |
| 14 | Opciones según el equipo (horómetro) | Hecho | En la gama, el horómetro sólo se habilita si algún equipo elegido lleva lecturas. |
| 15 | Especialidades del equipo en las gamas | Hecho | Una sola lista de especialidades (`services/specialties.py`); la gama propone la del equipo. |
| 16 | Responsable de gama vs. de actividad | Hecho | Definido y explicado en pantalla: la gama la programa y responde; la actividad la ejecuta su responsable o, si no tiene, el de la gama. |
| 17 | Estrategia por modo de fallo en el expediente | Hecho | Se listan en la ficha del equipo con su resumen. |
| 18 | Mapa estructural | Hecho | `/preventive/mapa-estructural`: equipos → gama → actividades → quién ejecuta. |
| 19 | Alcance de las estrategias | Hecho | Etiquetas «Alcance: equipo / modo de fallo» y nota de qué vive en gama y en actividad. |
| 20 | Ayuda al diagnóstico fuera del registro | Hecho | Pasa a un enlace pequeño; los análisis existentes muestran resultados. |
| 21 | Catálogo y gestión de EPP | Hecho | Módulo `/epp`: catálogo con proveedor, costo, vigencia, tallas, componentes, foto y ficha; exigencias por equipo, gama, actividad o perfil; entregas y devoluciones; confirmación obligatoria al ejecutar preventivos y al terminar OT. |

## 2. Criticidad, cálculos y configuración
| # | Observación | Estado | Qué se hizo |
|---|---|---|---|
| 22 | Formato numérico en criticidad | Hecho | Mismo formato de montos y letras. |
| 23 | Vida remanente bloqueada si ya existe | Hecho | Se calcula de la ficha y queda bloqueada (se puede desbloquear). |
| 24 | Umbral con explicación dinámica | Hecho | Muestra el monto equivalente y qué tan exigente es. |
| 25 | Validar cálculos | Hecho | El umbral no influía en la decisión (sólo en el texto); ahora la define. Se quitó un script duplicado sin uso. |
| 26 | Vida negativa; quitar Ollama | Hecho | Vida negativa = vida superada; Ollama/LM Studio eliminados de textos y configuración. |
| 27 | QR de equipos no abría en el celular | Hecho | Usaba la dirección `localhost` del servidor; ahora usa la IP de red, igual que el QR de acceso. |
| 28 | Mensajes dinámicos de carga | Hecho | Mensajes que avanzan según la operación (guardar, actualizar, sincronizar) y tiempo transcurrido. |
| 29 | Monitoreo de conexiones | Hecho (2.17) | Pantalla «Conexiones e infraestructura»: servidor, base de datos, carpeta de datos, sincronización, LDAP, correo, IA y ERP; personas conectadas y dispositivos de los últimos 30 días. Indicador de color en el encabezado. |
| 30 | PNG conservan transparencia | Hecho | El servidor ya guardaba el original; el fondo blanco era del estilo; ahora sólo los JPG llevan placa blanca. |
| 31 | Envío de correos a varios destinatarios | Hecho (2.17) | Se limpian y validan los destinatarios (se descartan correos de relleno de cuentas sin correo); si el servidor rechaza a uno se reintenta uno por uno y a los demás sí les llega. Los fallos llegan en un solo aviso a los administradores. |
| 32 | Sin LDAP ni rutas de red | Hecho (autenticación) | Cuentas propias de SAMI con contraseña cifrada (ajuste o LDAP apagado), primer administrador local en la PC del servidor, alta y cambio de contraseña. El producto no trae rutas de la empresa (prueba `test_producto`). |
| 33 | Punto cero selectivo | Hecho (2.17) | Se elige qué grupos borrar (equipos, trabajo, almacén, mediciones, personal, método, organización) y, aparte, usuarios, personalización y listas de valores. Lo que depende de algo borrado también se borra para no dejar huérfanos; siempre hay respaldo previo. |
| 34 | Estados en español con explicación | Parcial | Las pantallas nuevas usan etiquetas en español; falta revisar todas las antiguas. |
| 35 | Listas de valores vacías | Hecho | Una búsqueda guardada (p. ej. «DIMA») se aplicaba a todas las listas; ya no se recuerda la búsqueda y se indica si hay columnas ocultas. |
| 36 | IA: Sin IA / GPT / Claude | Hecho | Campos propios por proveedor, se muestran según la opción, con enlaces a la documentación oficial. |

## 3–6. Personal, almacén, herramientas y administración
| # | Observación | Estado | Qué se hizo |
|---|---|---|---|
| 37 | Turnos, funciones, cobertura y formación | Parcial | Turno, especialidades y horas (2.15) + capacitación (2.16); falta una vista de cobertura por zona y turno. |
| 38 | «Sugerir» no funcionaba | Hecho | Sólo respondía a administradores; ahora a quien puede crear refacciones, y un error no bloquea el formulario. |
| 39 | Vida útil horas ↔ años en refacciones | Hecho | El valor calculado queda bloqueado. |
| 40 | Refacciones de emergencia | Hecho (2.17) | Condición de la pieza (usada, reparada, reacondicionada, recuperada) y límites de uso; cada uso pide confirmar que se revisó, queda marcado en el movimiento y en la OT («requiere reemplazo definitivo») y avisa a supervisión. |
| 41 | Órdenes de compra como tarjetas y flujo | Hecho (2.17) | Tarjetas por etapa con etiquetas (estado, atrasada, para OT, en ERP, sin proveedor), responsable, fechas, acción pendiente y avance de recepción; flujo completo visible; historial de cambios con quién y cuándo. Se conserva la vista de tabla. |
| 42 | Registrar movimiento: lista y stock en cero | Hecho | La búsqueda no devolvía existencias; la lista sale bajo el campo, se ve sin escribir y muestra existencia por almacén; el formulario muestra la existencia actual y acepta decimales. |
| 43 | Transferencias: texto encimado | Hecho | Tarjeta más ancha y elección de ubicación con botones. |
| 44 | Clasificación de repuesto en el alta | Hecho | Clase A/B/C en el formulario con enlace al diagrama. |
| 45 | «Descargar» abría ventana en blanco | Hecho | El enlace se abría en una ventana interna; ahora descarga directo y PDF/imágenes tienen «Ver». |
| 46 | Referencias con hipervínculo en movimientos | Hecho (2.17) | La referencia de cada movimiento abre la OT, la orden de compra o el conteo; se muestra quién lo hizo. |
| 47 | Cantidades en letras en reportes | Hecho | Reporte de consumo. |
| 48 | Hipervínculos que abren en otra pestaña | Pendiente | |
| 49 | Filtros en asignar refacciones a actividades | Hecho (2.17) | Segmentadores ligados: especialidad, equipo, grupo, categoría, marca y «sólo con existencia»; cada uno reduce las opciones de los demás y se puede empezar por cualquiera. Contadores de resultados. |
| 50–51 | Fusión de ubicaciones | Hecho (2.17) | «Unir dos ubicaciones» explica qué pasa y muestra el detalle por refacción antes de aplicar. Se suman existencias cuando la refacción ya está en el destino (conservando el mayor mínimo/máximo/punto de pedido), se verifica que el total no cambie y que el origen quede vacío; si no cuadra no se aplica. Queda en la bitácora. |
| 52–53 | Costos, calibración, desgaste y reemplazo de herramientas | Hecho | Costo de compra, vida útil, calibraciones con certificado (recurrentes o no), reparaciones y desgaste; costo total, anual y por uso; recomendación de reemplazo con razones. |
| 54 | Quitar ayuda del almacén | Hecho | |
| 55 | «Mostrar asistente» no funcionaba | Hecho | El menú detenía el clic; ahora se escucha en captura. |
| 56 | Marcar pasos de la guía como completados/omitidos | Hecho (2.17) | Botones «Marcar como completada», «Omitir» y «Reabrir» en cada paso y en la franja de la guía; se muestra «Omitida por el usuario …» / «Completada por …» con fecha. |
| 57 | Aviso recurrente de «falta responsable» | Hecho (2.17) | Indicador en el encabezado y página «Registros sin responsable» (OT sin técnico, gamas y equipos sin responsable); recordatorio con frecuencia configurable (nunca, diario, cada 2/3 días, semanal). |
| 58 | Puesta a punto con incidencias | Pendiente | |

## 7–8. Gamas, actividades, incidencias y OT
| # | Observación | Estado | Qué se hizo |
|---|---|---|---|
| 59 | Editar actividades | Hecho | Además, quitar una actividad la desactiva (conserva su historial). |
| 60 | Varias mediciones estructuradas | Hecho | Puntos de medición por actividad con configuraciones (monofásico, bifásico, trifásico estrella/delta, corriente por fase, vibración, megger…); se captura un valor por punto y cada uno se compara con su rango. |
| 61 | Prioridad al convertir incidencia | Hecho | Se propone según el aviso, con enlace al diagrama, y queda en la OT. |
| 62 | Sólo aparecía el administrador | Hecho | Se listan todos los que pueden trabajar órdenes (incluye perfiles propios/LDAP). |
| 63 | Sugerir personal adecuado | Hecho | Orden por especialidad, experiencia con el equipo y carga de la semana (también al editar la OT). |
| 64 | Costo total y paro en la OT | Hecho | Tarjeta con total y desglose (refacciones, servicios, mano de obra, paro, uso de herramientas); botones de inicio y fin del paro; paro por actividad en las gamas. |
| 65–68 | Repuestos, ciclo de vida, horas y cierre de OT | Parcial | Costos y horas consolidados en la tarjeta de costo y la mano de obra por técnico (2.15); falta unificar cierre/complemento en un solo formato. |

## 9–10. Formación, documentación e integraciones
| # | Observación | Estado | Qué se hizo |
|---|---|---|---|
| 69 | Descripción de clasificaciones de repuestos | Hecho | Texto de cada clase al elegirla y en la ficha. |
| 70 | Cursos y programas de formación | Hecho | Módulo `/capacitacion`: cursos (obligatorios por perfil, recurrencia, examen, formato), sesiones, convocatoria obligatoria/opcional con aviso, asistencia, calificaciones, evidencia, vigencia, cumplimiento y historial por persona; aparece en «Mi trabajo». |
| 71 | Archivo documental con trazabilidad | Pendiente | |
| 72 | Vincular OT con servicios | Pendiente | |
| 73 | Sistema integral de notificaciones | Pendiente | |
| 74 | Validar afección RAM | Pendiente | |
| 75 | QR por usuario para app sin conexión | Pendiente | Requiere una app móvil propia. |
| 76 | Componentes y jerarquía | Pendiente | |

## Recomendaciones de diseño (2.18.0)
Aplicado antes (2.15–2.17): pendientes accionables en equipos y «Mi trabajo», carga contra capacidad, indicadores con su
base («n de m»), formularios largos en secciones con autoguardado, foco y etiquetas en controles nuevos.

Aplicado en 2.18.0:

| Recs. | Qué se hizo |
|---|---|
| 1–12 Catálogo y tarjetas | `app/core/status_catalog.py`: un solo vocabulario de estados con texto + icono + significado (pendiente, en curso, en espera, vencido, completado, cancelado), quién actúa y la siguiente acción; prioridad separada del estado y del plazo; puestos traducidos. Tarjeta común (`_record_card.html`) para OT, avisos y paros: folio y equipo, estado, prioridad, plazo, responsable con puesto, tiempo en la etapa, motivo de detención, botón de la siguiente acción y quién actualizó. |
| 13–27 Flujos | Recorrido con carriles por puesto (`app/core/flows.py`, `_swimlanes.html`) en OT, aviso, paro de línea y orden de compra: camino recorrido, paso actual con persona y próxima acción, rombos de decisión con salidas etiquetadas y la tomada marcada, pasos fuera del camino, pasos en paralelo, historial (quién, cuándo, decisión, comentario), «Volver al paso actual», «Sólo el recorrido», búsqueda de paso y versión vertical en celular. Sin porcentajes engañosos. |
| 28–44 Permisos | Permisos efectivos por persona con su origen (cuenta, perfil directo o por rol base, rol propio de Paros, registros compartidos); comparar perfiles; editor con columna de módulo fija, búsqueda, filtros («sólo los que cambié»), contador de cambios pendientes, barra de guardar fija con personas afectadas, confirmación en cambios masivos, última modificación con vínculo al historial y «n/a» explicado; lista de usuarios con cuenta / cómo entra / perfil por separado y motivos visibles de acciones deshabilitadas; sucesión numerada con disponibilidad; aprobaciones con turno, firmas «n de m» y fecha de escalamiento. |
| 61–74 Pantallas | OT: tabla y «tarjetas por etapa» con los mismos filtros. Avisos y paros: vista de tarjetas, tiempo detenido y siguiente decisión en el encabezado. Bloqueos: activos primero con equipo aislado, responsable y hora de liberación. Preventivos: lista por atraso / criticidad / responsable, vencidos aparte, carga por responsable y «próxima» sin color de alerta. Préstamos de herramientas con responsable, fecha límite y estado de devolución. Expediente de documentos por tipo, con «qué falta» y vigencia (más de un año sin actualizar). |
| 75–86 Formularios, correo, accesibilidad | Acciones destructivas separadas y con motivo; estados vacíos con acción; correo con la misma tarjeta (título, estado en texto, responsable, lo que sigue, vencimiento y enlace) y legible en celular; estados con texto + forma además del color; `aria-label` en botones de sólo icono; encabezados con `scope` y `caption`; tablas con desplazamiento y tarjetas en celular. |

Siguiente paso sugerido por la revisión: validar con tareas reales en planta (encontrar una OT vencida, decir quién debe
aprobar y por qué) antes de extender las tarjetas a más pantallas.

## 2.19.0 · Código único en todos los registros
Pedido: «Todos los registros deben generar un código id único; el usuario puede seguir con el registro o escribir uno
único manualmente mediante un botón (quitar el botón de sugerir)».

| Qué | Estado | Detalle |
|---|---|---|
| Código automático al abrir el alta | Hecho | Equipos (normal y modo sencillo), refacciones y consumibles, herramientas, kits, EPP, cursos, proveedores, documentos, procedimientos LOTO, sistemas, ubicaciones técnicas, servicios externos y los folios de OT, incidencias y órdenes de compra. |
| «Escribir mi código» | Hecho | Abre el campo y revisa en vivo, sin distinguir mayúsculas, que nadie más lo use (dice quién lo tiene). Al guardar se revisa otra vez. «Usar el automático» regresa al generado. |
| Choques entre PCs | Hecho | Si el código automático que vio la persona lo tomó otra PC, se guarda con el siguiente libre; si fue escrito a mano, se avisa en lugar de cambiarlo. |
| Al editar | Hecho | Se conserva el código; «Cambiar código» permite otro (no en los folios de OT, incidencias y OC, que otros registros usan como referencia). |
| Botones «Sugerir» | Hecho | Quitados. El nombre de las gamas de preventivo se escribe solo con frecuencia, especialidad y tipo de equipo mientras no se escriba otro. |
| Series que no se rompen | Hecho | Las series (HER-0001, OT-2026-0001…) toman el número más alto y saltan los ocupados; un código escrito a mano fuera de la serie ya no rompe el consecutivo. |

Implementación: `app/core/record_codes.py` (catálogo de series, generación, revisión y rutas `/codigos/...`),
`templates/_code_field.html` y `static/js/codefield.js`. Pruebas: `tests/test_v219.py`.

## 2.20.0 · Documentos ligados, flujo de documentos y preventivo vs correctivo
Pedido: «el sistema debe tener relaciones entre todos los documentos… mapas de proceso como los de SAP para ver origen,
estado, en dónde está, qué falta y cómo terminaría. Todos los documentos deben tener código y una adecuada relación
mediante los mismos. ¿Es correcto generar OT de preventivo? ¿Cuesta lo mismo que una correctiva?».

| Qué | Estado | Detalle |
|---|---|---|
| Folio en los documentos que no tenían | Hecho | Paros de línea (PL-año-####), bloqueos de seguridad (BLQ-), reservas de material (RES-), movimientos de almacén (MOV-) y análisis de falla (ACF-). Se asignan solos al guardar desde cualquier pantalla; los registros anteriores reciben folio por el año de su fecha al arrancar 2.20 (con respaldo previo; nunca se cambia uno ya asignado). |
| Paro de línea → OT | Hecho | En el paro confirmado o resuelto: «Generar OT correctiva» (hereda las horas de paro y queda ligada) o ligar una OT existente por su folio. |
| Hallazgo en un preventivo → OT correctiva ligada | Hecho | Botón «¿Encontraste una falla?» en la OT: abre la correctiva con el mismo equipo y la OT de origen. El preventivo conserva su tiempo y costo planeados. |
| Entradas de almacén ligadas a su OC | Hecho | La entrada que cita el folio de una orden de compra queda ligada a ella (también las anteriores). |
| Flujo de documentos (estilo ERP) | Hecho | En la OT, aviso, paro, compra, servicio externo y bloqueo: mapa del proceso Origen → OT → Preparación → Ejecución → Cierre y análisis → Costo, con la etapa en la que va, el árbol de documentos con código, estado y fecha, «Qué falta» (con quién actúa) y «Cómo terminaría». |
| Buscar por código | Hecho | Guía y método → Flujo de documentos: cualquier código (OT, INC, PL, OC, SX, BLQ, RES, MOV, ACF) abre su cadena completa; incluye la tabla de prefijos. |
| Preventivo vs correctivo | Hecho | Pantalla con los datos de la planta: OT, costo total, promedio por OT, parte del costo que fue paro y horas; también en el reporte de costos en Excel. |
| Guía de buenas prácticas | Hecho | En «Cómo funciona el preventivo» y en Gestión integral: sí se generan OT preventivas (agrupadas por gama), qué es mala práctica y por qué una correctiva cuesta más (paro, urgencia, daño colateral); modelo de mantenimiento por equipo. |

Implementación: `app/core/doc_numbers.py` (folios y respaldo previo), `app/core/doc_flow.py` (cadena por etapas,
pendientes y final), `templates/_doc_flow.html`, `app/services/linked_orders.py` (OT desde paro y por hallazgo),
`app/services/costs.py::type_comparison`, rutas en `processes` (`/processes/documentos`, `/processes/preventivo-vs-correctivo`).
Columnas nuevas (sólo se agregan): `work_orders.origin_work_order_id`, `line_stops.number/work_order_id`,
`safety_lockouts.number`, `material_reservations.number`, `spare_part_movements.number/purchase_order_id`,
`failure_analyses.number`. Pruebas: `tests/test_v220.py`.

## 2.21.0 · Causa y detonante de los paros, jerarquía configurable, avisos y correos, instalador
Pedidos: «los paros de línea deben ligarse a un detonante del sistema de mantenimiento (equipo, componente o
material); la causa puede ser de mantenimiento o de producción; jerarquía configurable por empresa (puestos,
nombres, varios supervisores); más variables al instalar y un desinstalador que borre todo» y «una actualización
grande de la configuración de notificaciones: cada aviso nuevo debe poder elegirse en la campanita y en el correo».

| Qué | Estado | Detalle |
|---|---|---|
| Causa del paro | Hecho | Catálogo configurable (Paros › Puestos y causas). De mantenimiento: falla de equipo, de componente, herramienta, refacción, servicios. De producción: falta de material, calidad, operación, externo, otro. Sólo las de mantenimiento cuentan como atribuibles a mantenimiento. |
| Detonante | Hecho | Equipo, componente, herramienta, refacción, OT abierta o aviso, buscado en el sistema (sin costos). Se valida que el tipo corresponda a la causa. Estado de la máquina: detenida o funcionando con falla. |
| Aviso automático | Hecho | Una causa de mantenimiento genera su aviso (prioridad crítica si la máquina está detenida) y queda ligado; al convertirlo en OT, la OT hereda el paro y sus horas. Si el detonante es una OT abierta, se liga a ella sin aviso nuevo. Configurable. |
| Jerarquía configurable | Hecho | Puestos con nombre propio, función (líder, supervisor, gerencia, administración, consulta), nivel y escalamiento por minutos; varios supervisores por área; los nombres se usan en pantallas, flujos y avisos. Confirmación del supervisor opcional. |
| Notificaciones por módulo | Hecho | Catálogo de ~40 avisos en 10 módulos. La empresa decide por aviso: activo, campanita, correo, correo por defecto, inmediato o resumen diario, obligatorio, umbral, repetición y copias. Cada persona ajusta lo suyo en «Mis notificaciones». Avisos nuevos: OT vencida por prioridad, compra solicitada y recibida, calibración, herramienta sin devolver, respaldo fallido, escalamiento de paro por puesto. Se corrigieron avisos que se generaban sin regla y copias repetidas. |
| Instalador | Hecho | Página «Datos de la planta» (empresa, planta, correo, zona horaria, moneda, puertos, confirmación de paros) y «Respaldos»; también por parámetros en modo desatendido. Desinstalador con opción de borrar la configuración de esta PC o todo, con doble confirmación y aviso de carpeta de red. |

Implementación: `app/blueprints/line_stops/catalog.py`, `causes.py`, `config_routes.py`;
`app/core/notification_catalog.py`, `app/services/notify_prefs.py`, `app/services/extra_alerts.py`;
`app/services/install_settings.py` y `SAMI.exe --init --ajustes`. Columnas nuevas (sólo se agregan) en `line_stops`,
`line_stop_members`, `area_responsibles`, `notification_rules`, `user_notification_preferences` y `notifications`;
tablas nuevas `line_stop_causes`, `line_stop_positions`, `notification_digest_items`. Pruebas: `tests/test_v221.py`.

## 2.22.0 · Instalador que propone las respuestas, listas desplegables y SAMI en su propia ventana
Pedido: «implementar nuestro sistema de forma más autónoma, autorellenable, los campos de instalación y con listas
dinámicas selectivas; técnicas como las de Discord, con una animación central de carga, y que se abra como si no
usara el navegador».

| Qué | Estado | Detalle |
|---|---|---|
| Respuestas propuestas | Hecho | `installer/detectar.ps1` corre en segundo plano al abrir el asistente (sólo lee; tiempo límite de 8 s): empresa, oficina, sitio, ciudad, correo y grupos de la cuenta de red; puertos libres; unidades con espacio libre. Zona horaria, moneda y organización salen del registro de Windows. |
| Listas dinámicas | Hecho | Empresa, planta y correo son listas editables con lo detectado; grupo administrador elegido de los grupos de quien instala; respaldos con lista de unidades, Examinar…, hora 00–23 y días 7–365. El correo sólo se sugiere. |
| Archivo de respuestas | Hecho | `sami_respuestas.ini` junto al instalador (prioridad: parámetro › ini › detectado › valor de siempre); la instalación deja uno en la carpeta de datos para replicarla en otra planta. |
| Ventana propia | Hecho | `sami_launcher.py`: Edge o Chrome en modo aplicación, perfil propio en `%LOCALAPPDATA%\SAMI\ventana`, sin barra ni pestañas. Casilla en el instalador (`VENTANA_APP` en sami.env); sin navegador compatible usa el predeterminado como antes. |
| Pantalla de arranque | Hecho | `app/static/splash/index.html`: logotipo animado al centro, pasos del arranque, consejos que rotan y barra de progreso; cambia sola a SAMI cuando el servidor responde; a los 75 s ofrece Reintentar y la ruta de la bitácora. No usa internet y respeta «reducir movimiento». La animación de carga dentro de SAMI ya existía y se conserva. |

Pruebas: `tests/test_v222.py`.

## 2.23.0 · PDF completos, importes en letra, avisos que abren bien, recorridos que guían, paros con decisión, app del técnico y varias ventanas
Pedido: revisar el formato y el contenido de cada PDF (relaciones y decisiones que ya maneja el sistema), verificar
importes, moneda y conversión, escribir en letra toda cantidad de dinero, corregir los avisos que «mandan a otros
puertos», dar dinamismo a los recorridos, hacer visible el botón para aceptar un paro y avisar al siguiente nivel,
la app para Android de los técnicos (QR de un solo uso, trabajo sin red y sincronización al volver a la red) y abrir
SAMI maximizado y en varias ventanas.

| Qué | Estado | Detalle |
|---|---|---|
| PDF con relaciones y decisiones | Hecho | `app/services/pdf_sections.py` (bloques comunes): recorrido del proceso con la etapa actual, decisiones con quién, cuándo y comentario, firmas por rol. Se aplica a OT correctiva y preventiva, servicio externo, paro de línea, aviso, bloqueo LOTO, análisis de falla y plan de mantenimiento. Nuevo PDF de **orden de compra** (`purchase_pdf.py`, botón en la orden). Acentos y «ñ» correctos (windows-1252). |
| Importes y moneda | Hecho | Cada importe lleva su código de moneda (MXN, USD, EUR…), su equivalente en la moneda base con el tipo de cambio usado y el **importe en letra** («mil dólares 00/100 USD»). IVA configurable (`money.tax_rate`, 16 % por omisión; 0 = sin desglose). El plan de mantenimiento suma el costo estimado de refacciones por grupo y moneda. |
| Importes en letra en pantalla | Hecho | `money.js` escribe en letra, debajo, cualquier importe que se muestre (tarjetas, totales, fichas). En tablas se puede apagar con `money.words_in_tables`. |
| Avisos | Hecho | Al dar clic, el aviso abre `/notifications/abrir/<id>`: se marca leído y lleva a la pantalla correcta del **mismo** SAMI (antes podía llevar a otra dirección o puerto guardado en el enlace). |
| Recorridos dinámicos | Hecho | En los diagramas de flujo, un paso terminado lleva a su dato de origen; el paso actual lleva a la pantalla donde se completa, hace scroll, ilumina el botón o campo y pone el cursor en el primer campo vacío (`static/js/flowguide.js`, `?guia=`). Botones «Completar el paso actual» y «Llévame a lo que falta». |
| Paros de línea | Hecho | Panel «Decisión» visible arriba en el detalle: Aceptar o descartar con comentario y **Avisar al siguiente nivel** de la jerarquía; la lista tiene el botón «Aceptar»/«Confirmar» que lleva directo a ese panel. El siguiente aviso automático se muestra con su hora. |
| App del técnico (Android) | Hecho | App instalable desde el navegador del celular (PWA, `/movil/`). Un supervisor genera en SAMI un **QR de un solo uso** (vence en 10 min, configurable). Funciona **sin red**: órdenes asignadas, preventivos con su lista, mediciones, fotos, consumo de refacciones, EPP y avisos de falla. Al volver a la red de la planta envía solo lo pendiente; cada envío se aplica una sola vez y pasa por las mismas reglas que la pantalla (LOTO, QR en sitio, EPP, mediciones). Lo que ya no aplica queda como «conflicto» para revisarlo. Celulares vinculados y desvinculación en **App del técnico: vincular celular**. |
| Certificado para celulares | Hecho | SAMI crea una autoridad local (`tls/sami-ca.crt`) y con ella firma su certificado; cada celular la instala una vez (QR en la misma página). Si la IP del servidor cambia, el certificado se renueva con la misma autoridad. Los certificados propios de versiones anteriores se regeneran solos al primer arranque. Si la empresa definió `SSL_CERT`/`SSL_KEY`, se usan esos y no se instala nada. |
| Ventana maximizada y varias ventanas | Hecho | La ventana de SAMI abre maximizada; con `VENTANA_APP=completa` abre en pantalla completa, sin bordes (F11 o el botón alterna). Botón «Nueva ventana» (barra superior) abre otra ventana de SAMI; se pueden tener varias a la vez. |

Pruebas: `tests/test_v223.py`, `tests/test_movil.py`.
