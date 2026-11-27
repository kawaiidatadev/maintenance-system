"""Botón «+» junto a cada lista desplegable de los formularios.

* Si la lista es de registros (equipo, ubicación, sistema, refacción, moneda, unidad…) el «+» abre en una
  ventana el alta de ese registro; al cerrarla, la lista se actualiza sola y queda elegido lo nuevo.
* Si la lista es de opciones de texto (categoría, tipo de falla, mecanismo, especialidad…) el «+» deja escribir
  una opción personalizada: se guarda en las Listas de valores (``opt:<campo>``) y desde entonces aparece en
  todas las listas con ese nombre.
* Las listas que gobiernan la lógica del sistema (estado, prioridad, tipo de trabajo, rol, frecuencia…) no
  llevan «+»: un valor inventado ahí rompería flujos y cálculos.
"""
from flask import jsonify, request, url_for
from flask_login import current_user, login_required

from app import db

# Campo -> pantalla de alta (o administración) que se abre en ventana
ENTITY = {
    'equipment_id': 'equipment.create_equipment', 'equipo_id': 'equipment.create_equipment',
    'component_id': 'equipment.create_equipment', 'equipment_ids': 'equipment.create_equipment',
    'location_id': 'assets.hierarchy', 'system_id': 'equipment.systems', 'area_id': 'admin.areas',
    'spare_part_id': 'spare_parts.create', 'tool_id': 'tools.create', 'group_id': 'preventive.group_create',
    'currency_code': 'config.exchange_rates', 'base_currency_id': 'config.exchange_rates',
    'measure_unit_id': 'config.units', 'unit': 'config.units', 'procedure_id': 'safety.procedure_create',
    'document_id': 'documents.create', 'activity_id': 'preventive.catalog_create',
    'supplier_id': 'compras.supplier_create',
}
# Listas fijas: el valor tiene significado para el sistema
FIXED = {
    'status', 'state', 'priority', 'min_priority', 'priority_level', 'work_type', 'role', 'base_role', 'module_role',
    'profile', 'section', 'level', 'asset_level', 'freq_type', 'default_freq_type', 'frecuencia', 'type', 'tipo',
    'action', 'target', 'id', 'color', 'timezone', 'thousands_separator', 'decimal_separator', 'magnitude',
    'interval_hours', 'tamano', 'meses', 'escenario', 'group_by', 'operating_time_method', 'responsible_role',
    'maintenance_model_override', 'completion_state', 'movement_type', 'copy_from', 'criticality', 'item_type',
    'usuario', 'approver', 'responsible', 'equipo', 'from_code', 'to_code', 'to_user', 'kind', 'mode', 'lang',
    'per_page', 'sort', 'order', 'condition', 'consequence', 'date_format', 'datetime_format', 'stock_class',
    'part_role', 'supply_type', 'force_currency', 'auto', 'cumplimiento', 'fallas', 'inventario', 'paros', 'backlog',
    'week_start', 'license_type', 'parent_id', 'target_id', 'successor_id', 'order_ids', 'user_ids', 'user_id',
    'assigned_to_id', 'technician_id', 'supervisor_id', 'responsible_id', 'leader_id', 'owner_id', 'month', 'year',
    'destination_location_select', 'equipment_id_display', 'from_warehouse', 'to_warehouse', 'decision', 'result',
    'scope', 'rubro', 'scope_equipment', 'scope_location', 'line_part', 'kit_part', 'task_source', 'accion', 'formato', 'ver',
}


def options_key(field):
    return f'opt:{field}'


def custom_options():
    """{campo: [opciones personalizadas]} para agregarlas a las listas al cargar la pantalla."""
    from app.core.catalogs import CatalogValue
    out = {}
    try:
        for c in CatalogValue.query.filter(CatalogValue.list_key.like('opt:%'), CatalogValue.is_active.is_(True)):
            out.setdefault(c.list_key[4:], []).append(c.value)
    except Exception:       # noqa: BLE001 - tabla aún no creada
        db.session.rollback()
    return out


def client_config():
    entity = {}
    for field, endpoint in ENTITY.items():
        try:
            entity[field] = url_for(endpoint)
        except Exception:   # noqa: BLE001 - módulo ausente
            continue
    return {'entity': entity, 'fixed': sorted(FIXED), 'custom': custom_options(),
            'addUrl': url_for('quickadd_option')}


def install(app):
    @app.context_processor
    def _quickadd():
        if not getattr(current_user, 'is_authenticated', False):
            return {}
        return {'sami_quickadd': client_config}

    @app.route('/listas/opcion', methods=['POST'], endpoint='quickadd_option')
    @login_required
    def quickadd_option():
        from app.core.access import audit
        from app.core.catalogs import CatalogValue, fold
        field = (request.form.get('field') or '').strip()[:35]
        value = ' '.join((request.form.get('value') or '').split())[:200]
        if not field or not value or field in FIXED or field.endswith('_id'):
            return jsonify(ok=False, error='Esta lista no admite opciones personalizadas.'), 400
        key = options_key(field)
        same = [c for c in CatalogValue.query.filter_by(list_key=key) if fold(c.value) == fold(value)]
        if same:
            same[0].is_active = True
            db.session.commit()
            return jsonify(ok=True, value=same[0].value, existed=True)
        db.session.add(CatalogValue(list_key=key, value=value, created_by_id=current_user.id))
        db.session.commit()
        audit('catalogs', f'Opción personalizada en «{field}»', value)
        return jsonify(ok=True, value=value)

    _accept_custom_choices()


def _accept_custom_choices():
    """Los formularios WTForms validan contra sus opciones fijas: se aceptan también las personalizadas."""
    try:
        from wtforms import SelectField
    except ImportError:
        return
    original = SelectField.pre_validate
    if getattr(original, '_sami_quickadd', False):
        return

    def pre_validate(self, form):
        if self.data not in (None, '') and self.name not in FIXED and not self.name.endswith('_id'):
            if str(self.data) in custom_options().get(self.name, []):
                return
        return original(self, form)
    pre_validate._sami_quickadd = True
    SelectField.pre_validate = pre_validate
