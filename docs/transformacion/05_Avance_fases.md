# 05 · Implementación por fases del roadmap (versión 2.15.0)

Estado al 27/11/2026: las seis fases del roadmap de `04_Auditoria_CMMS_SAP_y_arquitectura.md` están implementadas, con pruebas
en `tests/test_v215.py`. Cada tabla nueva tiene su justificación en el docstring del modelo; todas las columnas nuevas son
aditivas (`app/core/schema_migrations.NEW_COLUMNS`) y no se borra ningún dato existente.

## Fase 1 · Ficha 360 del equipo
- `Equipment`: responsable, datos técnicos (JSON), código ERP, activo fijo, centro de costo, vida útil y fin de soporte, con historial.
- `equipment/view.html`: encabezado con alertas y acciones; 14 pestañas, las pesadas se cargan bajo demanda
  (`/equipment/<id>/seccion/<nombre>`); expediente completo en Excel; búsqueda global (`/buscar`).
- `app/services/equipment_360.py`; RAM usa el tiempo operativo capturado cuando existe.

## Fase 2 · Trazabilidad
- `change_log` genérico (OT, refacción, gama, herramienta, servicio externo) y su panel «Registro de cambios».
- Evidencias con baja lógica y bloqueadas al cerrar la OT; servicios con costo u OT no se borran definitivamente.
- Reverso de movimientos de almacén (con el consumo negativo si era salida a OT); series de folio OT/PRE por el número más alto.
- La OT hereda el centro de costo del equipo; no se cierra sin equipo; un área en uso no se borra.

## Fase 3 · Maestros consistentes
- Proveedores (`suppliers`): maestro único para refacciones, servicios y compras; los textos viejos se ligan solos al guardar
  y hay un botón para crear los proveedores a partir de los textos (respalda antes; los textos no se borran).
- Modos de falla: lista de valores `failure_mode` ligada a la OT (`failure_mode_id`); alimenta el Pareto del equipo.
- Conteo físico por almacén con ajustes «Conteo físico dd/mm/aaaa»; kits de refacciones reservables desde la OT.
- Obsolescencia (descontinuada y su reemplazo) y código ERP en la refacción; origen de la tarea en las actividades estándar;
  equivalencia zonas ↔ ubicaciones técnicas (`/activos/zonas`).

## Fase 4 · Capacidad y mano de obra
- `work_order_labor`: horas por técnico, día y tiempo extra; la nómina valúa cada renglón con el costo de esa persona.
- Horas estimadas en la OT y duración estimada en la gama; turno, especialidades y horas semanales en el usuario.
- `/tableros/capacidad`: carga contra disponibilidad por persona y semana.
- Gamas por horómetro (`counter_interval_hours`): una lectura que alcanza la meta adelanta el preventivo a hoy; al ejecutarlo
  la siguiente meta es la lectura de ese momento + el intervalo.

## Fase 5 · Compras ligeras y presupuesto
- Órdenes de compra (borrador → solicitada → ordenada → recibida/parcial, o cancelada con motivo; nunca se borran);
  «desde faltantes» copia lo que piden los preventivos, las reservas que no alcanzan y lo bajo mínimo; la recepción da
  entrada al almacén con el folio de la OC y actualiza el último precio.
- Presupuesto anual por alcance (planta, centro de costo, ubicación, equipo) y rubro contra el costo real de `services/costs`.

## Fase 6 · Integración con SAP Business One
- Ajuste `erp.mode`: sin ERP (SAMI lleva las compras ligeras) o SAP Business One como sistema oficial (la OC exige el folio del ERP).
- Tabla «sistema oficial de cada dato» en `/compras/erp`; prueba de conexión al Service Layer (contraseña cifrada).
- Exportaciones (Excel/CSV/JSON) de consumos por OT, solicitudes de compra y costo por centro de costo con nombres de campo de B1;
  importación de artículos (ItemCode, precio) y proveedores (CardCode) desde una exportación de B1, con respaldo previo.
- SAMI no contabiliza ni duplica información financiera: entrega lo que el ERP necesita y toma de él los códigos.

## Pendiente de decisión del usuario
- D6: purgar del historial de git los respaldos .sql, static_uploads y los secretos de `.env.docker` (requiere reescribir el historial).
- Limpieza de las tablas de SAMI que quedaron en MySQL `sistema_contable` de pruebas antiguas.
