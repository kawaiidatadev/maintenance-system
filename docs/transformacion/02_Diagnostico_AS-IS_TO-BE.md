# 02 · Diagnóstico del sistema actual (AS-IS / TO-BE)

Fecha: 25/11/2026 · Rama `feature/cmms-integral` · Versión 2.10.0.

## 1. Arquitectura

| Capa | Hoy |
|---|---|
| Aplicación | Flask + SQLAlchemy 2, 33 módulos, 400 rutas, 212 plantillas, ~41 000 líneas de Python. |
| Base de datos | SQLite (94 tablas) en carpeta de red `\\mercury\Mtto_Prod\SAMI`; MySQL soportado pero no usado. |
| Archivos | `uploads` en la carpeta de datos; respaldos ZIP en `respaldos`. |
| Acceso | Sólo LDAP/Active Directory (sin contraseñas propias), perfiles con permisos módulo × acción, bitácora. |
| Distribución | Ejecutable de Windows (PyInstaller) + instalador Inno Setup sin administrador; modo «una PC comparte» con HTTPS o «cada PC». |
| Pruebas | 198 pruebas automáticas. |

## 2. Inventario por módulo

| Módulo | Qué administra | Completo | Incompleto o problema | Falta según la metodología |
|---|---|---|---|---|
| Equipos | Equipos (47 campos), sistemas, lecturas, fotos, QR | Alta/edición por secciones, sistemas (CRUD nuevo), validaciones | Jerarquía de 2 niveles (sistema › equipo) | Planta/área/línea/subconjunto/componente, garantías, historial de cambios (fase 4) |
| Criticidad y método | Criticidad A/B/C, modelos, prioridades, diagramas | Diagramas con resultado guardado | — | RCM/FMEA por modo de fallo (fase 10) |
| Preventivo | Grupos, actividades, programas, calendario, reprogramación | Programa por equipo, historial de cambios de fecha | Sin versiones del plan ni aprobación | Gamas por especialidad, frecuencia por horas/ciclos/condición (fase 6) |
| Avisos | Incidencias con fotos, estados y conversión a OT | Flujo completo | — | Etiquetas automáticas (fase 5) |
| Órdenes de trabajo | Correctivas y preventivas, evidencias, cierre | Ciclo abierta → asignada → en curso → completada → cerrada | Sin técnicos múltiples ni tiempos reales por técnico | Planeación/programación con capacidad (fases 7–8) |
| Seguridad (LOTO) | Procedimientos, bloqueos con evidencias | Existe | — | Permisos de trabajo y análisis de riesgo (fase 11) |
| Paros de línea | Paros con confirmación y alertas | Existe | Estados en inglés en base (PENDING…) | Clasificación planificado/no planificado, relación con OT (fase 7) |
| Almacén | Refacciones, consumibles, existencias, movimientos, ubicaciones | Movimientos auditables, formulario por secciones nuevo | — | Reservas por OT, inventario físico, proveedores como catálogo (fase 9) |
| Herramientas | Catálogo, préstamos, calibración | Existe | — | — |
| Servicios externos | Contratistas, costos, documentos | Existe | — | — |
| Documentos | Archivo técnico con versiones | Existe | — | Control documental formal (fase 11) |
| Indicadores y reportes | MTBF, MTTR, disponibilidad, cumplimiento, costos, Excel | Existe | Sin catálogo de fórmulas visible | Tableros por nivel (fase 12) |
| Aprobaciones | Flujos por niveles | Existe | — | — |
| Usuarios y acceso | LDAP, perfiles, sucesión, entrega de pendientes | Eliminación controlada (nuevo) | — | Competencias, turnos (fase 9) |
| Datos | Respaldos, entornos, punto cero, conexión y pendientes | Rutas alternas y modo sin conexión (nuevo) | — | — |

## 3. Problemas encontrados y corregidos en esta fase

| Problema | Efecto | Corrección |
|---|---|---|
| `WinError 53` al arrancar cuando `\\mercury` no responde | SAMI no arrancaba | Administrador de rutas: prueba nombre e IP, verifica que sea la misma carpeta (`sami_id`), nunca crea carpetas en servidores caídos, arranca en modo consulta con copia local, cola de pendientes con sincronización idempotente y verificada. |
| Contraseña equivocada tratada como «servidor caído» | Se podía adivinar contraseñas sin bloqueo | Corregido en 2.9.0. |
| Borrar equipo y archivos con un enlace (GET) | Borrados accidentales o desde el historial del navegador | Ahora sólo POST; un equipo con historial se marca «Retirado». |
| Editar el código de un equipo sin revisar duplicados | Error 500 | Validación de código único. |
| Lecturas de horómetro menores a la anterior | Horas negativas | Se exige marcar «Se cambió el horómetro». |
| Costos por día en hora UTC | Lo cerrado después de las 18:00 contaba al día siguiente | Se usa la fecha local. |
| Sistemas sin edición ni borrado | Catálogo incompleto | CRUD de sistemas. |
| Script de validación con caracteres invisibles | El navegador no ejecutaba las validaciones | Corregido y protegido con prueba. |
| «estimada por el solicitante: high» | Texto en inglés | Traducido. |
| Encuesta de notificaciones en la pantalla de inicio de sesión | Error en consola | Sólo con sesión iniciada. |

## 4. Riesgos que siguen abiertos

| Riesgo | Por qué importa | Propuesta |
|---|---|---|
| SQLite en carpeta de red con varias PCs escribiendo | Microsoft y SQLite desaconsejan bloqueos sobre SMB con muchos escritores; riesgo de corrupción o lentitud | Usar el modo «una PC comparte» (un solo escritor) o migrar a un servidor de base de datos (decisión D3). |
| LDAP sin cifrar (`ldap://`) | La contraseña viaja legible entre la PC y el dominio | Que TI instale certificado en el controlador para LDAPS. |
| Respaldos `.sql` en el repositorio de GitHub | Pueden contener datos reales | Revisar y, si aplica, quitarlos del historial (decisión D6). |
| Instaladores 2.5–2.7 con datos en `\\mercury\Mtto_Prod\SAMI\instalador` | Datos reales legibles por 18 cuentas | Conservados por indicación del usuario. |
| Estados en inglés y sin transiciones centralizadas | Inconsistencias entre módulos | Motor de estados (fase 5). |

## 5. Catálogo de estados actuales (AS-IS)

| Registro | Estados |
|---|---|
| Orden de trabajo | open (abierta), assigned (asignada), in_progress (en curso), completed (completada), closed (cerrada), cancelled (cancelada) |
| Aviso | new (nueva), review (en revisión), converted (convertida a OT), closed (cerrada), discarded (descartada) |
| Paro de línea | PENDING, CONFIRMED, DISCARDED, RESOLVED |
| Herramienta | available, in_use, repair, retired |
| Ventana | planned, done, cancelled |
| Aprobación | pending, approved, rejected, cancelled |
| Equipo | Operativo, Mantenimiento, Fuera de Servicio, Retirado |
| Pendiente sin conexión | pendiente, sincronizado, conflicto, error, descartado |

TO-BE (fase 5): un motor que distinga **estado del proceso**, **condición calculada** (vencida, bajo mínimo…) y **etiqueta
informativa**, con transiciones válidas e historial (usuario, fecha, antes, después, motivo, origen).

## 6. Matriz AS-IS / TO-BE resumida

| Dominio | AS-IS | TO-BE | Fase |
|---|---|---|---|
| Activos | Sistema › equipo | Planta › área › línea › sistema › equipo › subconjunto › componente, ubicaciones técnicas, garantías | 4 |
| Ingeniería | Criticidad, modelo, análisis de fallos por OT | RCM/FMEA por componente con validación humana | 10 |
| Estrategias | Modelo por equipo | Estrategia por activo o componente (preventivo, predictivo, condición, oportunidad, reglamentario) | 6 |
| Planes | Grupos con frecuencia por tiempo | Gamas versionadas, aprobación, horas/ciclos/condición, generación idempotente | 6 |
| Órdenes | Ciclo de 6 estados | Solicitud → revisión → priorización → autorización → planeación → programación → ejecución → validación → cierre | 7 |
| Calendario | Mes, semana, agenda, línea de tiempo, mapa de carga, arrastrar con motivo | Capacidad por técnico, conflictos, materiales faltantes | 8 |
| Almacén | Existencias, movimientos, ubicaciones | Reservas por OT, inventario físico, proveedores | 9 |
| Personal | Usuarios y perfiles | Especialidades, competencias, turnos, carga | 9 |
| Seguridad y calidad | LOTO, documentos | Permisos de trabajo, no conformidades, calibración | 11 |
| Indicadores | Un tablero y reportes | Tableros por nivel con fórmulas y advertencias de datos | 12 |
| IA | Resumen RAM asistido | Clasificación de fallos, búsqueda en manuales, borradores de RCA con incertidumbre | 13 |

## 7. Decisiones que requieren validación del usuario

| # | Decisión | Por qué no la tomé solo |
|---|---|---|
| D1 | El proyecto pide documentar «las actividades que maneja Santiago García en Mantenimiento». ¿Es el autor (García Garrido) o una persona del departamento? | Si es una persona de IDEAR, necesito sus registros reales; no se inventan responsabilidades. |
| D2 | Niveles exactos de la jerarquía de activos y formato de código | Cambia la estructura de datos de equipos. |
| D3 | Pasar a «una PC comparte» o a un servidor de base de datos | Afecta infraestructura y a TI. |
| D4 | Proveedor de IA y qué datos pueden salir de la planta | Política de datos de la empresa. |
| D5 | Política de borrado de registros operativos (hoy: retirar, no borrar) | Requisitos de auditoría. |
| D6 | Quitar los respaldos `.sql` del historial de GitHub | Reescribir el historial es irreversible. |
