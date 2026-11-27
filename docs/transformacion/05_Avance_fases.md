# 05 · Avance de la implementación por fases (trabajo en curso, SIN commit)

Estado al 27/11/2026, al cortarse la sesión por límite de uso. Nada de esto está en la copia de red ni en GitHub.

## Fase 1 · Ficha 360 (a medias)
Hecho en la copia local:
- `Equipment`: responsible_id, specs (JSON), external_code, fixed_asset_code, cost_center, useful_life_years,
  end_of_support_date + migración en `schema_migrations.NEW_COLUMNS` + historial (`assets/models.TRACKED`, incluye puntajes de criticidad).
- Formulario del equipo: sección 6 «Responsable, datos técnicos y ERP» y guardado en `_fill_equipment`.
- `app/services/equipment_360.py`: overview, alerts, timeline, maintenance, orders, failures, parts, costs, measurements, documents, search.
- Rutas: `equipment.equipment_section` (/equipment/<id>/seccion/<name>), `equipment.equipment_dossier_export`, `dashboard.search` (/buscar).
- `equipment/view.html`: encabezado nuevo, 14 pestañas, Resumen y Datos técnicos, cargador de pestañas bajo demanda.

FALTA para que funcione:
- Plantillas `app/templates/equipment/sections/{mantenimiento,ordenes,fallas,refacciones,costos,mediciones,documentos,historial}.html`
  (las pestañas dan error 500 hasta crearlas) y `app/templates/search.html`.
- Caja de búsqueda global en el encabezado de `base.html`; estilos `.eq360*` en theme.css.
- RAM con tiempo operativo en `ram_service.calculate_ram_indicators` (MTBF = horas operativas / fallas cuando hay meses capturados).
- Ayuda (pages.py / fields.py) de las rutas y campos nuevos; pruebas.

## Fases 2 a 6: pendientes
Ver el plan detallado en `04_Auditoria_CMMS_SAP_y_arquitectura.md` (roadmap). Ideas ya decididas:
- Fase 2: series de numeración con `folios.insert_with_folio` (OT y PRE), evidencias con baja lógica, sin borrado definitivo de servicios con costo,
  reverso de movimientos, change log genérico (patrón de `assets._track`), equipo obligatorio al cerrar OT, guardia al borrar áreas.
- Fase 3: el catálogo `supplier` (catalog_values) pasa a tabla `suppliers`; modo de falla como lista de valores ligada a la OT.
- Fases 4–6 según el informe.
