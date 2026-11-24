# SAMI · Control de Mantenimiento Ligero

Sistema web de gestión de mantenimiento industrial (Flask). Corre como servidor en una PC de la
planta y se usa desde cualquier navegador de la red, incluidos celulares.

## Módulos

| Área | Funcionalidad |
|---|---|
| Órdenes de trabajo | Correctivos con asignación, inicio, cierre, PDF, consumo de refacciones |
| Preventivos | Grupos (plantilla) con **programa independiente por equipo**, checklist con cronómetros, reprogramación individual y masiva, calendario |
| Incidencias | Reporte rápido con foto (cualquier usuario), priorización, conversión **incidencia ↔ OT** con historial |
| Seguridad (OSHA LOTO) | Procedimientos de bloqueo/etiquetado asociables a grupos, actividades, equipos u OTs; foto obligatoria al bloquear y al retirar |
| QR por equipo | Etiquetas con token, escaneo con la cámara del teléfono como **llave de ejecución**, bitácora de escaneos |
| Documentación | Archivo tipo locker por secciones, versionado, buscador, vínculos a equipos/actividades, carga masiva y **planes de mantenimiento PDF autogenerados** |
| Inventario | Refacciones y **consumibles** (importación desde Excel, descuento automático, reporte de consumo por actividad/equipo/periodo) |
| Herramientas | Catálogo con fotos, vínculo a actividades, confirmación en el checklist, préstamos y devoluciones |
| Otros | Paros de línea, minutas, autónomo, servicios externos, criticidad, dashboard RAM, roadmap auditable |
| Acceso | **LDAP / Active Directory** con perfiles por grupo y administrador local de respaldo |
| Perfiles y permisos | Matriz módulo × acción (ver, crear, editar, eliminar, aprobar, exportar, configurar) aplicada en cada petición y en el menú |
| Centro de configuración | ~70 opciones por segmento: empresa, regional, LDAP, sesiones/bloqueo, incidencias, preventivos, calendario, QR, inventario, herramientas, archivos, LOTO, PDF, respaldos |
| Datos | Respaldos automáticos y manuales, restauración, restablecer a cero (3 niveles con controles), auditoría |
| Flujos de proceso | Guías interactivas paso a paso que muestran en qué paso va cada incidencia, OT, preventivo o equipo |
| Dinero | Conversión por fecha (directa, inversa, cruzada) sin tasas inventadas; costos de OT (refacciones, servicios externos, paro) en moneda base; captura de tasas sin internet |
| Reportes informativos | 7 reportes Excel de sólo lectura (resumen, costos, OTs, preventivos, servicios externos, inventario, incidencias/paros) |
| Paros de línea | Miembros y roles propios del módulo, independientes de los perfiles del sistema |
| Flujos de trabajo | Estatus tipo SAP (CRTD/REL/INPR/TECO/CLSD) y estrategias de liberación por niveles con bandeja de aprobación |
| Entornos | Producción, Pruebas y Capacitación con bases independientes, copia de datos de producción y franja de aviso |
| Tema | Claro, oscuro o automático |
| Planificador | Calendario con línea de tiempo por equipo, mapa de carga, capas, arrastrar para reprogramar y exportación .ics |

## Desarrollo

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
copy sami.env.example .env.local      # ajusta DB_ENGINE/LDAP
.\.venv\Scripts\python run.py
```

Pruebas: `.\.venv\Scripts\python -m pytest tests -q`

## Instalador de Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\build_installer.ps1 -Version 2.0.0
```

Genera `_build\installer\SAMI_Setup_<versión>.exe`: **no requiere administrador, TI, Python ni Docker**. Modo recomendado "Equipo de producción": cada PC ejecuta SAMI en `localhost` y todas comparten la base en `\mercury\Mtto_Prod\SAMI` (folios seguros, PC líder para tareas, arranque coordinado).
Ver [docs/MANUAL_INSTALACION.md](docs/MANUAL_INSTALACION.md) [docs/DINERO_REPORTES_Y_PAROS.md](docs/DINERO_REPORTES_Y_PAROS.md) y [docs/FLUJOS_ENTORNOS_Y_DATOS.md](docs/FLUJOS_ENTORNOS_Y_DATOS.md).

## Estructura

```
app/
  core/            transversal: registro de módulos, perfiles/permisos, configuración, menú, respaldos
  blueprints/      módulos (preventive, work_orders, incidents, safety, qr, documents, tools, consumables, …)
  services/        lógica compartida (schedule_service, ldap_auth, bootstrap, common, pdf…)
  storage.py       rutas de archivos (uploads en %ProgramData%\SAMI\uploads cuando está instalado)
  roadmap/         roadmap auditable
config.py          configuración (SQLite/MySQL, carpeta de datos, sami.env)
sami_server.py     servidor de producción (waitress) → SAMI.exe
sami.spec          PyInstaller
installer/sami.iss Inno Setup (Servidor / Cliente)
docs/              manual de instalación y decisiones
tests/             pruebas automáticas
```

## Correo

Envío por el SMTP de la empresa (Microsoft 365 / Exchange) o Brevo, seleccionable en
Configuración › Correo electrónico; ver `docs/MANUAL_INSTALACION.md` §6.1.

## Gestión integral (método)

Diagramas de decisión con preguntas Sí/No para criticidad y modelo de mantenimiento, prioridad de
averías (7 niveles), causa del fallo, análisis de fallos, clase de repuesto, estrategia por modo de fallo,
ventanas de mantenimiento e indicadores; ver `docs/METODO_GESTION_INTEGRAL.md`.
