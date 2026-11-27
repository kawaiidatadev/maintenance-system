"""Flujos del modo sencillo además del alta de equipo: paros, autónomo, avisos, órdenes, almacén, herramientas,
lecturas, planes, servicios externos y consulta rápida de un equipo. Todos responden JSON para la página única y
reutilizan los servicios de cada módulo (mismas reglas, bitácoras y avisos que el modo completo)."""
from datetime import date, datetime, timedelta

from flask import jsonify, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app import db
from app.blueprints.sencillo import _can, _fail, _num, _text, sencillo_bp

OPEN_WO = ('open', 'assigned', 'in_progress', 'completed')


def _get(model, field='id'):
    return db.session.get(model, request.form.get(field, type=int) or 0)


def _technicians():
    from app.models.user import User
    return (User.query.filter(User.is_active.is_(True), User.role.in_(('tecnico', 'supervisor', 'admin')))
            .order_by(User.full_name, User.username).all())


def context():
    """Datos de las secciones (sólo las que el perfil puede usar)."""
    from app.blueprints.incidents.models import Incident
    from app.models.work_order import WorkOrder
    ctx = {'technicians': [], 'pending_incidents': [], 'open_orders': [], 'areas': [], 'autonomous': [], 'tools': [],
           'my_tools': [], 'plans': [], 'currencies': [], 'kpi': {}}
    ctx['can'] = {
        'line_stop': _can('line_stops', 'crear'),
        'autonomous': _can('autonomous', 'crear') or _can('autonomous', 'editar'),
        'attend': _can('incidents', 'aprobar'),          # igual que en el modo completo
        'order_create': _can('work_orders', 'crear'),
        'order_assign': _can('work_orders', 'aprobar'),
        'material': _can('spare_parts', 'editar') or _can('spare_parts', 'crear'),
        'tools': _can('tools', 'editar') or _can('tools', 'crear'),
        'reading': _can('equipment', 'editar') or _can('preventive', 'editar'),
        'plans': _can('preventive', 'editar'),
        'external': _can('external_services', 'crear'),
        'lookup': _can('equipment', 'ver'),
    }
    can = ctx['can']
    if can['attend'] or can['order_assign'] or can['order_create']:
        ctx['technicians'] = _technicians()
    if can['attend']:
        ctx['pending_incidents'] = (Incident.query.filter(Incident.status.in_(('new', 'review')))
                                    .order_by(Incident.created_at.desc()).limit(25).all())
    if can['order_assign']:
        ctx['open_orders'] = (WorkOrder.query.filter(WorkOrder.status.in_(OPEN_WO), WorkOrder.work_type != 'preventive')
                              .order_by(WorkOrder.priority_due_at.is_(None), WorkOrder.priority_due_at, WorkOrder.created_at.desc())
                              .limit(30).all())
    if can['line_stop']:
        from app.models.areas import Area
        ctx['areas'] = Area.query.filter_by(is_active=True).order_by(Area.name).all()
    if can['autonomous']:
        try:
            from app.blueprints.autonomous.services import get_pending_activities
            ctx['autonomous'] = get_pending_activities()[:30]
        except Exception:      # noqa: BLE001 - el módulo puede no estar disponible
            db.session.rollback()
    if can['tools']:
        from app.blueprints.tools.models import Tool, ToolUsage
        ctx['tools'] = [t for t in Tool.query.filter_by(is_active=True).order_by(Tool.name) if t.available_quantity > 0]
        ctx['my_tools'] = (ToolUsage.query.filter_by(user_id=current_user.id, usage_type='checkout', returned_at=None)
                           .order_by(ToolUsage.created_at.desc()).all())
    if can['plans']:
        from app.models.frequency_group import FrequencyGroup
        ctx['plans'] = FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all()
    if can['external']:
        from app.models.currency import Currency
        ctx['currencies'] = Currency.query.filter_by(is_active=True).order_by(Currency.code).all()
        try:
            from app.services.money import base_code
            ctx['base_currency'] = base_code() or 'MXN'
        except Exception:      # noqa: BLE001
            ctx['base_currency'] = 'MXN'
    ctx['kpi'] = _kpis()
    return ctx


def _kpis():
    """Cifras del inicio: cada una lleva a su sección."""
    from app.blueprints.incidents.models import Incident
    from app.models.work_order import WorkOrder
    out = {}
    try:
        out['avisos'] = Incident.query.filter(Incident.status.in_(('new', 'review'))).count()
        out['ordenes'] = WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned', 'in_progress'))).count()
        out['por_cerrar'] = WorkOrder.query.filter_by(status='completed').count()
        from app.models.preventive_schedule import PreventiveSchedule
        out['vencidos'] = PreventiveSchedule.query.filter(PreventiveSchedule.next_due_date < datetime.utcnow(),
                                                          PreventiveSchedule.equipment_id.isnot(None)).count()
        from app.blueprints.spare_parts.models import InventoryStock
        out['bajo_minimo'] = InventoryStock.query.filter(InventoryStock.minimum_stock > 0,
                                                         InventoryStock.current_stock < InventoryStock.minimum_stock).count()
    except Exception:          # noqa: BLE001
        db.session.rollback()
    return out


# --- Producción ---------------------------------------------------------------------------------------
@sencillo_bp.route('/paro', methods=['POST'])
@login_required
def line_stop():
    from app.blueprints.line_stops.services import create_line_stop
    from app.models.areas import Area
    from app.services.license_service import LicenseService
    if not _can('line_stops', 'crear'):
        return _fail('No tienes permiso para avisar paros de línea.', 403)
    area = _get(Area, 'area_id')
    if area is None:
        return _fail('Elige la línea o el área que está parada.')
    if not LicenseService.can_create('line_stops'):
        return _fail('Se alcanzó el límite de paros de la licencia.')
    stop = create_line_stop(current_user.id, area.name, area.id, _text(request.form, 'initial_comment', 1000) or None)
    LicenseService.increment_count('line_stops')
    return jsonify(ok=True, message=f'Paro de {area.name} avisado. Supervisión ya recibió el aviso; el tiempo corre desde ahora.',
                   url=url_for('line_stops.detail', id=stop.id))


def _has_endpoint(name):
    from flask import current_app
    return name in current_app.view_functions


@sencillo_bp.route('/autonomo', methods=['POST'])
@login_required
def autonomous_register():
    from app.blueprints.autonomous.models import AutonomousActivity, AutonomousExecution
    from app.models.work_order import WorkOrder
    if not (_can('autonomous', 'crear') or _can('autonomous', 'editar')):
        return _fail('No tienes permiso para registrar el autónomo.', 403)
    activity = _get(AutonomousActivity, 'activity_id')
    if activity is None:
        return _fail('Actividad no encontrada.', 404)
    ok = request.form.get('compliance') == '1'
    comments = _text(request.form, 'comments', 1000)
    if not ok and not comments:
        return _fail('Describe la anomalía que encontraste.')
    wo_id = None
    if not ok and request.form.get('create_order'):
        from app.services.folios import insert_with_folio
        from app.utils.work_order_utils import generate_work_order_number
        wo = WorkOrder(number=generate_work_order_number(), equipment_id=activity.equipment_id, status='open',
                       work_type='corrective', created_by_id=current_user.id,
                       problem_description=f"Anomalía en autónomo «{activity.name}»: {comments}")
        insert_with_folio(wo, 'number', generate_work_order_number)
        wo_id = wo.id
    db.session.add(AutonomousExecution(activity_id=activity.id, executed_date=date.today(), responsible_id=current_user.id,
                                       verified_by_id=current_user.id, compliance=ok, comments=comments or None,
                                       work_order_id=wo_id))
    db.session.commit()
    return jsonify(ok=True, remove=True, message='Registrado: cumple.' if ok else
                   ('Anomalía registrada y OT creada.' if wo_id else 'Anomalía registrada.'))


# --- Mantenimiento ------------------------------------------------------------------------------------
@sencillo_bp.route('/aviso/<int:incident_id>/convertir', methods=['POST'])
@login_required
def incident_convert(incident_id):
    from app.blueprints.incidents import services
    from app.blueprints.incidents.models import Incident
    if not _can('incidents', 'aprobar'):
        return _fail('No tienes permiso para atender avisos.', 403)
    incident = db.session.get(Incident, incident_id)
    if incident is None:
        return _fail('Aviso no encontrado.', 404)
    try:
        order = services.convert_to_work_order(incident, current_user, request.form.get('assigned_to_id', type=int) or None,
                                               _text(request.form, 'notes', 500) or None)
    except services.IncidentError as exc:
        db.session.rollback()
        return _fail(str(exc))
    level = request.form.get('priority_level')
    if level:
        from app.blueprints.metodo.services import LEVELS, due_for
        if level in LEVELS:
            order.priority_level, order.priority_due_at = level, due_for(level, order.created_at)
            db.session.commit()
    return jsonify(ok=True, remove=True, message=f'{incident.number} convertido en la OT {order.number}.',
                   url=url_for('work_orders.view_order', id=order.id))


@sencillo_bp.route('/aviso/<int:incident_id>/descartar', methods=['POST'])
@login_required
def incident_discard(incident_id):
    from app.blueprints.incidents import services
    from app.blueprints.incidents.models import Incident
    if not _can('incidents', 'aprobar'):
        return _fail('No tienes permiso para atender avisos.', 403)
    incident = db.session.get(Incident, incident_id)
    if incident is None:
        return _fail('Aviso no encontrado.', 404)
    status = 'closed' if request.form.get('how') == 'closed' else 'discarded'
    try:
        services.change_status(incident, status, current_user, _text(request.form, 'notes', 1000))
    except services.IncidentError as exc:
        db.session.rollback()
        return _fail(str(exc))
    return jsonify(ok=True, remove=True, message=f'{incident.number} ' + ('cerrado.' if status == 'closed' else 'descartado.'))


@sencillo_bp.route('/orden', methods=['POST'])
@login_required
def order_create():
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.services.folios import insert_with_folio
    from app.services.license_service import LicenseService
    from app.utils.work_order_utils import generate_work_order_number
    if not _can('work_orders', 'crear'):
        return _fail('No tienes permiso para crear órdenes.', 403)
    description = _text(request.form, 'problem_description', 2000)
    equipment = _get(Equipment, 'equipment_id')
    if not description:
        return _fail('Escribe qué hay que hacer.')
    if not LicenseService.can_create('work_orders'):
        return _fail('Se alcanzó el límite de órdenes de la licencia.')
    order = WorkOrder(number=generate_work_order_number(), equipment_id=equipment.id if equipment else None,
                      problem_description=description, created_by_id=current_user.id, status='open', work_type='corrective',
                      needs_equipment_registration=equipment is None,
                      temporary_location=None if equipment else (_text(request.form, 'temporary_location') or 'Sin ubicación'),
                      failure_type=_text(request.form, 'failure_type', 200) or None)
    level = request.form.get('priority_level')
    from app.blueprints.metodo.services import LEVELS, due_for
    if level in LEVELS:
        order.priority_level, order.priority_due_at = level, due_for(level)
    tech = request.form.get('assigned_to_id', type=int)
    if tech:
        order.assigned_to_id, order.assigned_at, order.status = tech, datetime.utcnow(), 'assigned'
    insert_with_folio(order, 'number', generate_work_order_number, commit=True)
    LicenseService.increment_count('work_orders')
    try:
        from app.blueprints.workflows.engine import start_if_required
        pending = start_if_required('work_order', order, current_user)
    except Exception:          # noqa: BLE001
        db.session.rollback()
        pending = False
    return jsonify(ok=True, message=f'OT {order.number} creada' + (' y asignada.' if tech else '.') +
                   (' Requiere liberación antes de iniciarse.' if pending else ''), url=url_for('work_orders.view_order', id=order.id))


@sencillo_bp.route('/orden/<int:order_id>/asignar', methods=['POST'])
@login_required
def order_assign(order_id):
    from app.models.user import User
    from app.models.work_order import WorkOrder
    if not _can('work_orders', 'aprobar'):
        return _fail('No tienes permiso para asignar órdenes.', 403)
    order = db.session.get(WorkOrder, order_id)
    tech = _get(User, 'assigned_to_id')
    if order is None or tech is None:
        return _fail('Elige a quién se asigna.')
    if order.status not in ('open', 'assigned'):
        return _fail('Sólo se reasignan órdenes que no han iniciado.')
    order.assigned_to_id, order.assigned_at, order.status = tech.id, datetime.utcnow(), 'assigned'
    db.session.commit()
    return jsonify(ok=True, message=f'{order.number} asignada a {tech.full_name or tech.username}.')


# --- Almacén y herramientas ---------------------------------------------------------------------------
@sencillo_bp.route('/material/salida', methods=['POST'])
@login_required
def material_out():
    from app.blueprints.consumables.services import consume_from_any
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.models.work_order import WorkOrder
    if not (_can('spare_parts', 'editar') or _can('spare_parts', 'crear')):
        return _fail('No tienes permiso para mover el almacén.', 403)
    part = _get(SparePart, 'spare_part_id')
    qty = _num(request.form, 'quantity')
    if part is None or not qty or qty <= 0:
        return _fail('Elige la refacción y la cantidad.')
    available = sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=part.id))
    if qty > available:
        return _fail(f'Sólo hay {available:g} {part.unit or ""} de {part.name}.')
    order = _get(WorkOrder, 'work_order_id')
    reference = order.number if order else (_text(request.form, 'reference', 100) or 'Salida (modo sencillo)')
    taken = consume_from_any(part.id, qty, reference, current_user.id, work_order_id=order.id if order else None)
    if order:
        from app.blueprints.consumables.services import record_distributed
        try:
            record_distributed(part.id, taken, [], current_user.id, work_order_id=order.id, equipment_id=order.equipment_id,
                               work_type=order.work_type or 'corrective')
            db.session.commit()
        except Exception:      # noqa: BLE001 - el costo es informativo; la salida ya quedó
            db.session.rollback()
    left = sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=part.id))
    return jsonify(ok=True, message=f'Salida de {float(taken):g} {part.unit or ""} de {part.name}' +
                   (f' para {order.number}' if order else '') + f'. Quedan {left:g}.')


@sencillo_bp.route('/material/entrada', methods=['POST'])
@login_required
def material_in():
    from app.blueprints.sencillo import _new_part
    from app.blueprints.spare_parts.models import SparePart
    from app.blueprints.spare_parts.services import add_stock
    from app.core.settings_schema import cfg
    if not (_can('spare_parts', 'editar') or _can('spare_parts', 'crear')):
        return _fail('No tienes permiso para mover el almacén.', 403)
    qty = _num(request.form, 'quantity')
    try:
        if request.form.get('spare_part_id') == 'nueva':
            part, _ = _new_part(request.form, 'new_')
            db.session.commit()
        else:
            part = _get(SparePart, 'spare_part_id')
    except ValueError as exc:
        db.session.rollback()
        return _fail(str(exc))
    if part is None or not qty or qty <= 0:
        return _fail('Elige la refacción y la cantidad que llegó.')
    add_stock(part.id, qty, cfg('inventory.default_warehouse') or 'General', _text(request.form, 'reference', 100) or 'Entrada',
              _text(request.form, 'description', 300) or 'Entrada por compra (modo sencillo)', current_user.id)
    return jsonify(ok=True, message=f'Entrada de {qty:g} {part.unit or ""} de {part.code} · {part.name}.')


@sencillo_bp.route('/herramienta/prestar', methods=['POST'])
@login_required
def tool_checkout():
    from app.blueprints.tools import services
    from app.blueprints.tools.models import Tool
    from app.models.work_order import WorkOrder
    if not (_can('tools', 'editar') or _can('tools', 'crear')):
        return _fail('No tienes permiso para prestar herramientas.', 403)
    tool = _get(Tool, 'tool_id')
    if tool is None:
        return _fail('Elige la herramienta.')
    order = _get(WorkOrder, 'work_order_id')
    try:
        services.checkout(tool, current_user.id, int(_num(request.form, 'quantity') or 1),
                          _text(request.form, 'notes', 300) or None, order.id if order else None)
    except ValueError as exc:
        db.session.rollback()
        return _fail(str(exc))
    return jsonify(ok=True, message=f'{tool.name} prestada a ti. Devuélvela desde esta misma sección.')


@sencillo_bp.route('/herramienta/<int:usage_id>/devolver', methods=['POST'])
@login_required
def tool_checkin(usage_id):
    from app.blueprints.tools import services
    from app.blueprints.tools.models import ToolUsage
    usage = db.session.get(ToolUsage, usage_id)
    if usage is None or usage.returned_at is not None:
        return _fail('Ese préstamo ya se cerró.', 404)
    if usage.user_id != current_user.id and not _can('tools', 'editar'):
        return _fail('Sólo quien la pidió o el pañol pueden devolverla.', 403)
    services.checkin(usage, request.form.get('returned_condition') or 'OK')
    return jsonify(ok=True, remove=True, message=f'{usage.tool.name} devuelta.')


# --- Activos ------------------------------------------------------------------------------------------
@sencillo_bp.route('/lectura', methods=['POST'])
@login_required
def reading():
    from app.models.equipment import Equipment
    from app.models.equipment_reading import EquipmentReading
    if not (_can('equipment', 'editar') or _can('preventive', 'editar')):
        return _fail('No tienes permiso para registrar lecturas.', 403)
    equipment = _get(Equipment, 'equipment_id')
    value = _num(request.form, 'reading_value')
    if equipment is None or value is None:
        return _fail('Elige el equipo y escribe la lectura.')
    last = (EquipmentReading.query.filter_by(equipment_id=equipment.id).order_by(EquipmentReading.reading_date.desc()).first())
    if last and value < last.reading_value and not request.form.get('confirm_lower'):
        return _fail(f'La lectura anterior fue {last.reading_value:g} h. Si el horómetro se reinició, marca la casilla para confirmar.')
    db.session.add(EquipmentReading(equipment_id=equipment.id, reading_value=value, operator_id=current_user.id,
                                    notes=_text(request.form, 'notes', 500) or None))
    db.session.commit()
    return jsonify(ok=True, message=f'Lectura de {equipment.code}: {value:g} h guardada.')


@sencillo_bp.route('/equipo/<int:equipment_id>/planes', methods=['POST'])
@login_required
def equipment_plans(equipment_id):
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.services import schedule_service
    if not _can('preventive', 'editar'):
        return _fail('No tienes permiso para modificar planes.', 403)
    equipment = db.session.get(Equipment, equipment_id)
    if equipment is None:
        return _fail('Primero guarda el equipo.', 404)
    ids = {int(x) for x in request.form.getlist('group_ids') if str(x).isdigit()}
    added = []
    for group in FrequencyGroup.query.filter(FrequencyGroup.id.in_(ids)).all() if ids else []:
        if equipment not in group.equipments:
            group.equipments.append(equipment)
            schedule_service.sync_group_schedules(group, commit=False)
            added.append(group.name)
    db.session.commit()
    if not added:
        return _fail('Elige al menos un plan (o ya estaba en los elegidos).')
    return jsonify(ok=True, message='Agregado a: ' + ', '.join(added) + '. Ya aparece en el calendario.')


@sencillo_bp.route('/servicio', methods=['POST'])
@login_required
def external_service():
    from app.blueprints.external_services.services import create_external_service
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    if not _can('external_services', 'crear'):
        return _fail('No tienes permiso para registrar servicios externos.', 403)
    title, provider = _text(request.form, 'title'), _text(request.form, 'provider_name')
    if not title or not provider:
        return _fail('Faltan qué servicio es y quién lo da.')
    equipment = _get(Equipment, 'equipment_id')
    order = _get(WorkOrder, 'work_order_id')
    try:
        start = date.fromisoformat(request.form.get('start_date') or '') if request.form.get('start_date') else date.today()
    except ValueError:
        start = date.today()
    service = create_external_service({
        'title': title, 'provider_name': provider, 'provider_contact': _text(request.form, 'provider_contact') or None,
        'description': _text(request.form, 'description', 2000) or None, 'cost': request.form.get('cost') or None,
        'currency_code': request.form.get('currency_code') or None, 'start_date': start, 'end_date': None,
        'affects_ram': bool(request.form.get('affects_ram')), 'equipment_id': equipment.id if equipment else None,
        'link_to_existing_order': bool(order), 'existing_order_id': order.id if order else None})
    extra = ''
    if service.base_amount is not None and service.currency_code:
        extra = f' Equivale a {float(service.base_amount):,.2f} en moneda base.'
    return jsonify(ok=True, message=f'Servicio {service.code} registrado.' + extra,
                   url=url_for('external_services.view_service', id=service.id))


# --- Consulta rápida de un equipo -----------------------------------------------------------------------
@sencillo_bp.route('/equipo/buscar')
@login_required
def equipment_lookup():
    from app.blueprints.spare_parts.models import EquipmentSparePart
    from app.models.equipment import Equipment
    from app.models.preventive_schedule import PreventiveSchedule
    from app.models.work_order import WorkOrder
    if not _can('equipment', 'ver'):
        return _fail('No tienes permiso para consultar equipos.', 403)
    q = _text(request.args, 'q', 100)
    if len(q) < 2:
        return jsonify(ok=True, html='')
    like = f'%{q}%'
    found = (Equipment.query.filter(or_(Equipment.code.ilike(like), Equipment.name.ilike(like), Equipment.serial_number.ilike(like)))
             .order_by(func.length(Equipment.code)).limit(5).all())
    cards = []
    for e in found:
        cards.append({
            'e': e,
            'orders': WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.status.in_(OPEN_WO)).order_by(WorkOrder.created_at.desc()).limit(5).all(),
            'last': WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.status == 'closed').order_by(WorkOrder.closed_at.desc()).limit(3).all(),
            'next': PreventiveSchedule.query.filter_by(equipment_id=e.id).order_by(PreventiveSchedule.next_due_date).limit(3).all(),
            'parts': EquipmentSparePart.query.filter_by(equipment_id=e.id).limit(8).all(),
        })
    return jsonify(ok=True, html=render_template('sencillo/_equipo_card.html', cards=cards, q=q,
                                                 since=datetime.utcnow() - timedelta(days=365)))
