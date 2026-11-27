"""Modo sencillo: el uso diario del sistema en una sola página que se recorre con la rueda del ratón o las flechas.

Sólo aparece lo funcional (reportar una falla, dar de alta un equipo, mis órdenes, preventivos de hoy). Cada sección
pide los datos poco a poco: los obligatorios se marcan mientras se llenan y, al completarlos, la sección se guarda
sola. Después se abren las secciones complementarias (ubicación, refacciones, componentes); si se elige «nueva»,
se despliega otra sección para capturarla. El botón grande de arriba cambia entre este modo y el completo.
"""
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db

sencillo_bp = Blueprint('sencillo', __name__, url_prefix='/sencillo')

MODE_KEY = 'ui_mode'


def is_simple():
    try:
        return session.get(MODE_KEY) == 'sencillo'
    except RuntimeError:
        return False


def _can(module, action):
    return bool(getattr(current_user, 'is_authenticated', False) and current_user.can(module, action))


def _fail(message, status=400):
    return jsonify(ok=False, error=message), status


def _text(data, name, size=200):
    return ' '.join(str(data.get(name) or '').split())[:size]


def _num(data, name):
    raw = str(data.get(name) or '').strip().replace(',', '.')
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


@sencillo_bp.route('/modo', methods=['POST'])
@login_required
def toggle():
    wanted = request.form.get('modo')
    session[MODE_KEY] = wanted if wanted in ('sencillo', 'completo') else ('completo' if is_simple() else 'sencillo')
    session.permanent = True
    return redirect(url_for('sencillo.index') if session[MODE_KEY] == 'sencillo' else url_for('dashboard.index'))


@sencillo_bp.route('/')
@login_required
def index():
    from app.blueprints.assets.models import AssetLocation
    from app.blueprints.incidents.models import CATEGORIES, PRIORITIES
    from app.blueprints.spare_parts.models import SparePart
    from app.models.equipment import Equipment
    from app.models.system import System
    from app.models.work_order import WorkOrder
    session[MODE_KEY] = 'sencillo'
    my_orders = []
    if _can('work_orders', 'ver'):
        my_orders = (WorkOrder.query.filter(WorkOrder.assigned_to_id == current_user.id,
                                            WorkOrder.status.in_(('assigned', 'in_progress')))
                     .order_by(WorkOrder.priority_due_at.is_(None), WorkOrder.priority_due_at, WorkOrder.created_at).limit(15).all())
    due = []
    if _can('preventive', 'ver'):
        from app.models.preventive_schedule import PreventiveSchedule
        due = (PreventiveSchedule.query.filter(PreventiveSchedule.next_due_date <= datetime.utcnow() + timedelta(days=2),
                                               PreventiveSchedule.equipment_id.isnot(None))
               .order_by(PreventiveSchedule.next_due_date).limit(12).all())
    equipment = Equipment.query.filter(Equipment.status != 'Retirado').order_by(Equipment.code).limit(2000).all()
    from app.blueprints.metodo.services import LEVELS
    from app.blueprints.sencillo.flows import context
    from app.models.work_order import WorkOrder as _WO
    open_for_links = _WO.query.filter(_WO.status.in_(('open', 'assigned', 'in_progress'))).order_by(_WO.created_at.desc()).limit(200).all()
    return render_template('sencillo/index.html', categories=CATEGORIES, priorities=PRIORITIES, equipment=equipment,
                           levels=[(k, v[0]) for k, v in LEVELS.items() if k.startswith('P')], link_orders=open_for_links,
                           show_orders=_can('work_orders', 'ver') and (bool(my_orders) or current_user.role == 'tecnico'),
                           show_due=_can('preventive', 'ver'), **context(),
                           locations=AssetLocation.query.order_by(AssetLocation.code).all(),
                           systems=System.query.order_by(System.name).all(),
                           parts=SparePart.query.filter_by(is_active=True).order_by(SparePart.name).limit(3000).all(),
                           my_orders=my_orders, due=due,
                           can_report=_can('incidents', 'crear'), can_equipment=_can('equipment', 'crear'),
                           can_parts=_can('spare_parts', 'crear'))


# --- Reportar una falla ----------------------------------------------------------------------------------
@sencillo_bp.route('/aviso', methods=['POST'])
@login_required
def report():
    from app.blueprints.incidents import services
    if not _can('incidents', 'crear'):
        return _fail('No tienes permiso para reportar fallas.', 403)
    try:
        incident = services.create_incident(request.form, request.files.getlist('files'), current_user)
    except services.IncidentError as exc:
        db.session.rollback()
        return _fail(str(exc))
    return jsonify(ok=True, id=incident.id, number=incident.number,
                   message=f'Falla reportada con el folio {incident.number}. Mantenimiento ya la ve.',
                   url=url_for('incidents.view', id=incident.id))


# --- Dar de alta un equipo (y lo que le sigue) -----------------------------------------------------------
@sencillo_bp.route('/equipo', methods=['POST'])
@login_required
def equipment_save():
    """Crea el equipo con lo obligatorio o actualiza lo complementario (autoguardado de cada sección)."""
    from app.models.equipment import Equipment
    from app.services.license_service import LicenseService
    if not _can('equipment', 'crear'):
        return _fail('No tienes permiso para dar de alta equipos.', 403)
    data = request.form
    equipment = db.session.get(Equipment, data.get('id', type=int) or 0)
    created = equipment is None
    if created:
        name, category = _text(data, 'name'), _text(data, 'category', 100)
        if not name or not category:
            return _fail('Faltan el nombre y el tipo de equipo.')
        if not LicenseService.can_create('equipment'):
            return _fail('Se alcanzó el límite de equipos de la licencia.')
        equipment = Equipment(status='Operativo', currency_code='MXN', asset_level='equipo', name=name, category=category)
        try:
            from app.services.money import base_code
            equipment.currency_code = base_code() or 'MXN'
        except Exception:   # noqa: BLE001
            pass
    for field, size in (('name', 200), ('category', 100), ('manufacturer', 100), ('model', 100), ('serial_number', 100),
                        ('plant_section', 100), ('recommended_specialty', 50)):
        if field in data:
            value = _text(data, field, size)
            if value or field not in ('name', 'category'):
                setattr(equipment, field, value or None)
    if data.get('criticality') in ('A', 'B', 'C'):
        equipment.criticality = data.get('criticality')
    if 'location_id' in data:
        from app.blueprints.assets.models import AssetLocation
        loc = db.session.get(AssetLocation, data.get('location_id', type=int) or 0)
        equipment.location_id = loc.id if loc else None
        if loc:
            equipment.location = loc.name
    if 'system_id' in data:
        from app.models.system import System
        system = db.session.get(System, data.get('system_id', type=int) or 0)
        equipment.system_id = system.id if system else None
    code = _text(data, 'code', 50).upper()
    if code and code != (equipment.code or ''):
        clash = Equipment.query.filter(func.lower(Equipment.code) == code.lower(), Equipment.id != (equipment.id or 0)).first()
        if clash:
            return _fail(f'El código {code} ya lo usa «{clash.name}». Escribe otro o déjalo vacío para sugerirlo.')
        equipment.code = code
    if not equipment.code:
        equipment.code = Equipment.generate_code(category=equipment.category, location=equipment.location,
                                                 plant_section=equipment.plant_section)
    if created:
        db.session.add(equipment)
        equipment.update_operating_hours()
    db.session.commit()
    if created:
        LicenseService.increment_count('equipment')
    return jsonify(ok=True, id=equipment.id, code=equipment.code, created=created,
                   message=f'Equipo {equipment.code} guardado.' if created else 'Cambios guardados.',
                   url=url_for('equipment.view_equipment', id=equipment.id))


def _new_part(data, prefix=''):
    """Refacción nueva capturada en la sección que se despliega (unidad estandarizada y existencia inicial)."""
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.core.settings_schema import cfg
    from app.services import units
    from app.services.license_service import LicenseService
    name = _text(data, prefix + 'name')
    if not name:
        raise ValueError('Escribe el nombre de la refacción nueva.')
    if not LicenseService.can_create('spare_parts'):
        raise ValueError('Se alcanzó el límite de refacciones de la licencia.')
    unit = units.canonical(_text(data, prefix + 'unit', 20) or 'pza')
    last = db.session.query(func.max(SparePart.id)).scalar() or 0
    code = f'REF-{last + 1:05d}'
    while SparePart.query.filter_by(code=code).first():
        last += 1
        code = f'REF-{last + 1:05d}'
    part = SparePart(code=code, name=name, unit=unit, item_type='spare', is_active=True,
                     brand=_text(data, prefix + 'brand', 100) or None, supplier=_text(data, prefix + 'supplier') or None)
    price = _num(data, prefix + 'price')
    if price is not None:
        from decimal import Decimal
        part.unit_price = Decimal(str(price))
    try:
        from app.services.money import base_code
        part.currency_code = base_code() or 'MXN'
    except Exception:   # noqa: BLE001
        pass
    db.session.add(part)
    db.session.flush()
    db.session.add(InventoryStock(spare_part_id=part.id, warehouse=cfg('inventory.default_warehouse') or 'General',
                                  current_stock=0, minimum_stock=_num(data, prefix + 'minimum') or 0))
    LicenseService.increment_count('spare_parts')
    stock = _num(data, prefix + 'stock')
    return part, stock


@sencillo_bp.route('/equipo/<int:equipment_id>/refaccion', methods=['POST'])
@login_required
def equipment_part(equipment_id):
    from app.blueprints.spare_parts.models import EquipmentSparePart, SparePart
    from app.models.equipment import Equipment
    if not _can('equipment', 'editar') and not _can('equipment', 'crear'):
        return _fail('No tienes permiso para modificar equipos.', 403)
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        return _fail('Primero guarda el equipo.', 404)
    data = request.form
    stock = None
    try:
        if data.get('spare_part_id') == 'nueva':
            if not _can('spare_parts', 'crear'):
                return _fail('No tienes permiso para dar de alta refacciones.', 403)
            part, stock = _new_part(data, 'new_')
        else:
            part = db.session.get(SparePart, data.get('spare_part_id', type=int) or 0)
            if part is None:
                return _fail('Elige la refacción.')
    except ValueError as exc:
        db.session.rollback()
        return _fail(str(exc))
    qty = _num(data, 'quantity') or 1
    link = EquipmentSparePart.query.filter_by(equipment_id=equipment.id, spare_part_id=part.id).first()
    if link is None:
        db.session.add(EquipmentSparePart(equipment_id=equipment.id, spare_part_id=part.id, quantity_required=qty))
    else:
        link.quantity_required = qty
    db.session.commit()
    if stock:
        from app.blueprints.spare_parts.services import add_stock
        from app.core.settings_schema import cfg
        add_stock(part.id, stock, cfg('inventory.default_warehouse') or 'General', 'INV-INICIAL',
                  'Existencia inicial (modo sencillo)', current_user.id)
    return jsonify(ok=True, part_id=part.id, label=f'{part.code} · {part.name}', quantity=qty, unit=part.unit,
                   message=f'Refacción {part.code} ligada al equipo.')


@sencillo_bp.route('/equipo/<int:equipment_id>/componente', methods=['POST'])
@login_required
def equipment_component(equipment_id):
    from app.models.equipment import Equipment
    if not _can('equipment', 'crear'):
        return _fail('No tienes permiso para dar de alta equipos.', 403)
    parent = db.session.get(Equipment, equipment_id)
    if parent is None:
        return _fail('Primero guarda el equipo.', 404)
    data = request.form
    if data.get('component_id') == 'nuevo':
        name = _text(data, 'new_name')
        if not name:
            return _fail('Escribe el nombre del componente nuevo.')
        comp = Equipment(name=name, category=_text(data, 'new_category', 100) or 'Componente', asset_level='componente',
                         parent_id=parent.id, status='Operativo', currency_code=parent.currency_code or 'MXN',
                         location=parent.location, plant_section=parent.plant_section, location_id=parent.location_id,
                         system_id=parent.system_id, manufacturer=_text(data, 'new_manufacturer', 100) or None,
                         criticality=parent.criticality)
        comp.code = f'{parent.code}-C{Equipment.query.filter_by(parent_id=parent.id).count() + 1}'
        while Equipment.query.filter(func.lower(Equipment.code) == comp.code.lower()).first():
            comp.code += 'X'
        db.session.add(comp)
    else:
        comp = db.session.get(Equipment, data.get('component_id', type=int) or 0)
        if comp is None or comp.id == parent.id:
            return _fail('Elige el componente.')
        comp.parent_id, comp.asset_level = parent.id, 'componente'
    db.session.commit()
    return jsonify(ok=True, id=comp.id, label=f'{comp.code} · {comp.name}', message=f'Componente {comp.code} agregado.')


def install(app):
    """Botón de modo en la cabecera y, en modo sencillo, el inicio lleva a la página sencilla."""
    @app.context_processor
    def _simple_mode():
        return {'sami_simple': is_simple()}

    @app.before_request
    def _simple_home():
        if request.endpoint == 'dashboard.index' and request.method == 'GET' and is_simple() \
                and getattr(current_user, 'is_authenticated', False) and not request.args.get('completo'):
            return redirect(url_for('sencillo.index'))
        return None


from app.blueprints.sencillo import flows  # noqa: E402,F401  (resto de los flujos)
