"""Ficha 360 del equipo: todo lo que el sistema sabe de un equipo, reunido desde las tablas que ya existen.

No se copia nada a tablas nuevas (así no se puede desincronizar): cada sección consulta su fuente original.
- overview(): estado, alertas, próximos preventivos, OTs abiertas, costo del año y de la vida, disponibilidad.
- timeline(): línea de tiempo unificada (OTs y sus estados, preventivos ejecutados, consumos, servicios externos,
  cambios de la ficha, lecturas fuera de rango, muestreos, documentos y avisos).
- failures(), parts(), costs(), measurements(), maintenance(): una sección cada una.
"""
from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta

from app import db

OPEN = ('open', 'assigned', 'in_progress')
STATUS = {'open': 'Abierta', 'assigned': 'Asignada', 'in_progress': 'En ejecución', 'completed': 'Por validar',
          'closed': 'Cerrada', 'cancelled': 'Cancelada'}


def _url(endpoint, **kw):
    try:
        from flask import url_for
        return url_for(endpoint, **kw)
    except Exception:   # noqa: BLE001
        return None


def _safe(fn, default):
    try:
        return fn()
    except Exception:   # noqa: BLE001 - un módulo ausente no debe tumbar la ficha
        db.session.rollback()
        return default


# ---------------------------------------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------------------------------------
def alerts(eq):
    """Lo que hay que atender del equipo, de lo más grave a lo menos."""
    from app.models.work_order import WorkOrder
    out = []
    now = datetime.utcnow()
    late = WorkOrder.query.filter(WorkOrder.equipment_id == eq.id, WorkOrder.status.in_(OPEN), WorkOrder.priority_due_at < now).count()
    if late:
        out.append(('danger', 'fa-clock', f'{late} orden(es) atrasada(s)', _url('work_orders.list_orders', q=eq.code)))

    def overdue():
        from app.models.preventive_schedule import PreventiveSchedule
        from app.services.schedule_service import active_schedules_query
        return active_schedules_query().filter(PreventiveSchedule.equipment_id == eq.id, PreventiveSchedule.next_due_date < now).count()
    n = _safe(overdue, 0)
    if n:
        out.append(('danger', 'fa-calendar-xmark', f'{n} preventivo(s) vencido(s)', _url('preventive.tasks')))

    def var_bad():
        from app.models.measurement import ProcessVariable, VariableReading
        return (VariableReading.query.join(ProcessVariable, ProcessVariable.id == VariableReading.variable_id)
                .filter(ProcessVariable.equipment_id == eq.id, VariableReading.out_of_range.is_(True),
                        VariableReading.taken_at >= now - timedelta(days=30)).count())
    n = _safe(var_bad, 0)
    if n:
        out.append(('warning', 'fa-temperature-half', f'{n} lectura(s) fuera de rango en 30 días', _url('mediciones.variables_equipment', equipment_id=eq.id)))

    def sampling_bad():
        from app.models.measurement import SamplingPlan
        return [p for p in SamplingPlan.query.filter_by(equipment_id=eq.id, is_active=True) if p.last_study() and p.last_study().result == 'no_capaz']
    for p in _safe(sampling_bad, []):
        out.append(('warning', 'fa-chart-area', f'Muestreo «{p.name}» no capaz', _url('mediciones.plan_view', plan_id=p.id)))
    if eq.warranty_until and date.today() <= eq.warranty_until <= date.today() + timedelta(days=60):
        out.append(('info', 'fa-shield-halved', f'La garantía vence el {eq.warranty_until:%d/%m/%Y}', None))
    if eq.end_of_support_date:
        if eq.end_of_support_date < date.today():
            out.append(('warning', 'fa-box-archive', f'Sin soporte del fabricante desde {eq.end_of_support_date:%d/%m/%Y}: revisa refacciones', None))
        elif eq.end_of_support_date <= date.today() + timedelta(days=365):
            out.append(('info', 'fa-box-archive', f'El fabricante deja de dar soporte el {eq.end_of_support_date:%d/%m/%Y}', None))

    def low_parts():
        from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart
        rows = []
        for link in EquipmentSparePart.query.filter_by(equipment_id=eq.id):
            part = db.session.get(SparePart, link.spare_part_id)
            if not part or not part.is_active:
                continue
            stocks = InventoryStock.query.filter_by(spare_part_id=part.id).all()
            minimum = sum(float(s.minimum_stock or 0) for s in stocks)
            current = sum(float(s.current_stock or 0) for s in stocks)
            if minimum and current < minimum:
                rows.append(part)
            if getattr(part, 'is_discontinued', False):
                rows.append(part)
        return rows
    parts = _safe(low_parts, [])
    if parts:
        out.append(('warning', 'fa-boxes', f'{len(set(p.id for p in parts))} refacción(es) del equipo bajo mínimo o descontinuada(s)', None))
    return out


def overview(eq):
    from app.models.work_order import WorkOrder
    from app.services.costs import period_costs
    now = datetime.utcnow()
    open_orders = WorkOrder.query.filter(WorkOrder.equipment_id == eq.id, WorkOrder.status.in_(OPEN + ('completed',))) \
        .order_by(WorkOrder.priority_due_at.asc().nullslast(), WorkOrder.created_at.desc()).limit(8).all()

    def schedules():
        from app.models.preventive_schedule import PreventiveSchedule
        from app.services.schedule_service import active_schedules_query, status_for
        rows = active_schedules_query().filter(PreventiveSchedule.equipment_id == eq.id).order_by(PreventiveSchedule.next_due_date).all()
        return [(s, status_for(s)) for s in rows if s.group]
    year_start = date(now.year, 1, 1)
    year = _safe(lambda: period_costs(year_start, now.date(), equipment_id=eq.id), None)
    life = _safe(lambda: period_costs(None, None, equipment_id=eq.id), None)
    fails_12m = WorkOrder.query.filter(WorkOrder.equipment_id == eq.id, WorkOrder.work_type != 'preventive',
                                       WorkOrder.status != 'cancelled', WorkOrder.created_at >= now - timedelta(days=365)).count()
    down_12m = sum(float(o.downtime_hours or 0) for o in WorkOrder.query.filter(
        WorkOrder.equipment_id == eq.id, WorkOrder.work_type != 'preventive', WorkOrder.status != 'cancelled',
        WorkOrder.created_at >= now - timedelta(days=365)))
    return {'alerts': alerts(eq), 'open_orders': open_orders, 'schedules': _safe(schedules, []), 'cost_year': year,
            'cost_life': life, 'fails_12m': fails_12m, 'down_12m': round(down_12m, 1), 'availability': _safe(lambda: availability_12m(eq), None),
            'components': list(eq.components or []), 'ancestors': eq.ancestors}


def availability_12m(eq):
    """Disponibilidad de los últimos 12 meses capturados (tiempo operativo mensual), o None si no hay captura."""
    from app.models.measurement import OperatingMonth
    rows = OperatingMonth.query.filter_by(equipment_id=eq.id).order_by(OperatingMonth.year.desc(), OperatingMonth.month.desc()).limit(12).all()
    op = sum(r.operating or 0 for r in rows if r.operating is not None and r.available_base)
    base = sum(r.available_base for r in rows if r.operating is not None and r.available_base)
    if not base:
        return None
    return {'pct': round(min(100.0, 100.0 * op / base), 1), 'months': len(rows), 'operating': round(op, 1)}


# ---------------------------------------------------------------------------------------------------------
# Línea de tiempo
# ---------------------------------------------------------------------------------------------------------
def timeline(eq, limit=150, kinds=None):
    from app.models.work_order import WorkOrder
    events = []

    def add(when, kind, icon, title, detail='', url=None, color='secondary'):
        if when and (not kinds or kind in kinds):
            events.append({'when': when, 'kind': kind, 'icon': icon, 'title': title, 'detail': detail, 'url': url, 'color': color})

    orders = WorkOrder.query.filter_by(equipment_id=eq.id).order_by(WorkOrder.created_at.desc()).limit(limit).all()
    ids = {o.id: o for o in orders}
    for o in orders:
        prev = o.work_type == 'preventive'
        add(o.created_at, 'ot', 'fa-calendar-check' if prev else 'fa-screwdriver-wrench', f'{o.number} creada · {"preventiva" if prev else "correctiva"}',
            (o.problem_description or '')[:140], _url('work_orders.view_order', id=o.id), 'primary')

    def states():
        from app.core.states import StateChange
        if not ids:
            return []
        return StateChange.query.filter(StateChange.entity == 'work_order', StateChange.record_id.in_(list(ids))).all()
    for c in _safe(states, []):
        if c.from_state is None:
            continue
        o = ids.get(c.record_id)
        color = {'closed': 'success', 'cancelled': 'dark', 'completed': 'warning'}.get(c.to_state, 'secondary')
        add(c.created_at, 'ot', 'fa-arrow-right', f'{o.number if o else "OT"}: {STATUS.get(c.from_state, c.from_state)} → {STATUS.get(c.to_state, c.to_state)}',
            ' · '.join(x for x in (c.username or '', c.reason or '') if x), _url('work_orders.view_order', id=c.record_id), color)

    def executions():
        from app.models.preventive_execution_log import PreventiveExecutionLog
        return PreventiveExecutionLog.query.filter_by(equipment_id=eq.id).order_by(PreventiveExecutionLog.executed_at.desc()).limit(limit).all()
    for log in _safe(executions, []):
        add(log.executed_at, 'preventivo', 'fa-list-check', f'Preventivo ejecutado: {log.group.name if getattr(log, "group", None) else "gama"}',
            f'{log.completed_activities or 0} de {log.total_activities or 0} tareas', _url('work_orders.view_order', id=log.work_order_id) if log.work_order_id else None, 'success')

    def consumption():
        from app.blueprints.consumables.models import ConsumptionRecord
        return ConsumptionRecord.query.filter_by(equipment_id=eq.id).order_by(ConsumptionRecord.created_at.desc()).limit(limit).all()
    for r in _safe(consumption, []):
        part = r.spare_part
        add(r.created_at, 'material', 'fa-box-open', f'Consumo: {part.code if part else ""} {part.name if part else ""} × {float(r.quantity):g}',
            '', _url('work_orders.view_order', id=r.work_order_id) if r.work_order_id else None)

    def services():
        from app.blueprints.external_services.models import ExternalService
        return ExternalService.query.filter(ExternalService.equipment_id == eq.id, ExternalService.is_deleted.is_(False)).all()
    for s in _safe(services, []):
        add(s.start_date and datetime.combine(s.start_date, datetime.min.time()) if isinstance(s.start_date, date) and not isinstance(s.start_date, datetime) else (s.start_date or s.created_at),
            'servicio', 'fa-truck', f'Servicio externo {s.code}: {s.title}', s.provider_name or '', _url('external_services.view_service', id=s.id))

    def changes():
        from app.blueprints.assets.models import AssetChange
        return AssetChange.query.filter_by(equipment_id=eq.id).order_by(AssetChange.created_at.desc()).limit(limit).all()
    for c in _safe(changes, []):
        add(c.created_at, 'cambio', 'fa-pen', f'Cambio: {c.label}', f'{c.old_value or "—"} → {c.new_value or "—"} · {c.username or ""}', None)

    def variables():
        from app.models.measurement import ProcessVariable, VariableReading
        return (VariableReading.query.join(ProcessVariable, ProcessVariable.id == VariableReading.variable_id)
                .filter(ProcessVariable.equipment_id == eq.id, VariableReading.out_of_range.is_(True))
                .order_by(VariableReading.taken_at.desc()).limit(limit).all())
    for r in _safe(variables, []):
        v = r.variable
        add(r.taken_at, 'medicion', 'fa-temperature-half', f'{v.name} fuera de rango: {r.checked:.{v.decimals}f} {v.unit_code}',
            f'rango {v.range_label}', _url('mediciones.variable_view', variable_id=v.id), 'warning')

    def studies():
        from app.models.measurement import SamplingStudy
        return SamplingStudy.query.filter_by(equipment_id=eq.id).order_by(SamplingStudy.taken_at.desc()).limit(limit).all()
    for s in _safe(studies, []):
        add(s.taken_at, 'medicion', 'fa-chart-area', f'Muestreo {s.plan.name}: {s.result_info[0]}' + (f' (Cpk {s.cpk:.2f})' if s.cpk is not None else ''),
            '', _url('mediciones.study_view', study_id=s.id), s.result_info[1])

    def incidents():
        from app.blueprints.incidents.models import Incident
        return Incident.query.filter_by(equipment_id=eq.id).order_by(Incident.created_at.desc()).limit(limit).all()
    for i in _safe(incidents, []):
        add(i.created_at, 'aviso', 'fa-bullhorn', f'Aviso {i.number}: {i.title}', i.status_label if hasattr(i, 'status_label') else '', _url('incidents.view', id=i.id), 'danger')

    def documents():
        from app.blueprints.documents.models import DocumentLink
        return DocumentLink.query.filter_by(equipment_id=eq.id).all()
    for link in _safe(documents, []):
        d = link.document
        add(getattr(d, 'created_at', None), 'documento', 'fa-file-lines', f'Documento: {d.title}' if d else 'Documento', '',
            _url('documents.view', id=d.id) if d else None)
    events.sort(key=lambda e: e['when'], reverse=True)
    return events[:limit]


# ---------------------------------------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------------------------------------
def maintenance(eq):
    from app.models.preventive_execution_log import PreventiveExecutionLog
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import status_for
    schedules = [(s, status_for(s)) for s in PreventiveSchedule.query.filter_by(equipment_id=eq.id).all()
                 if s.group and s.group.is_active and s.next_due_date]
    schedules.sort(key=lambda x: x[0].next_due_date)
    logs = PreventiveExecutionLog.query.filter_by(equipment_id=eq.id).order_by(PreventiveExecutionLog.executed_at.desc()).limit(30).all()
    autonomous = _safe(lambda: list(eq.autonomous_activities), [])
    return {'schedules': schedules, 'logs': logs, 'autonomous': [a for a in autonomous if a.is_active], 'model': eq.maintenance_model}


def orders(eq, status=None):
    from app.models.work_order import WorkOrder
    q = WorkOrder.query.filter(WorkOrder.equipment_id == eq.id)
    if status == 'abiertas':
        q = q.filter(WorkOrder.status.in_(OPEN + ('completed',)))
    elif status == 'cerradas':
        q = q.filter(WorkOrder.status == 'closed')
    return q.order_by(WorkOrder.created_at.desc()).limit(200).all()


def failures(eq):
    from app.models.work_order import WorkOrder
    rows = WorkOrder.query.filter(WorkOrder.equipment_id == eq.id, WorkOrder.work_type != 'preventive', WorkOrder.status != 'cancelled') \
        .order_by(WorkOrder.created_at.desc()).all()
    from app.core.catalogs import CatalogValue
    names = {v.id: v.value for v in CatalogValue.query.filter_by(list_key='failure_mode')}

    def label(o):          # modo de falla del catálogo; si no se clasificó, el tipo de falla escrito
        return names.get(o.failure_mode_id) or o.failure_type or 'Sin clasificar'
    mode = Counter(label(o) for o in rows)
    cause = Counter((o.cause_category or 'Sin causa') for o in rows)
    mech = Counter((o.failure_mechanism or 'Sin mecanismo') for o in rows)
    down = Counter()
    for o in rows:
        down[label(o)] += float(o.downtime_hours or 0)

    def fmodes():
        from app.blueprints.reliability.models import AssetFunction, FailureMode, FunctionalFailure
        q = (FailureMode.query.join(FunctionalFailure, FunctionalFailure.id == FailureMode.failure_id)
             .join(AssetFunction, AssetFunction.id == FunctionalFailure.function_id)
             .filter(AssetFunction.equipment_id == eq.id))
        modes = q.all()
        return sorted(modes, key=lambda m: -((m.severity or 0) * (m.occurrence or 0) * (m.detectability or 0)))[:10]

    def analyses():
        from app.blueprints.metodo.models import FailureAnalysis
        return FailureAnalysis.query.filter_by(equipment_id=eq.id).all()
    return {'orders': rows[:100], 'by_mode': mode.most_common(10), 'by_cause': cause.most_common(), 'by_mechanism': mech.most_common(8),
            'downtime_by_mode': down.most_common(10), 'rcm_modes': _safe(fmodes, []), 'analyses': _safe(analyses, []), 'total': len(rows),
            'mode_names': names}


def parts(eq):
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart
    bom = []
    for link in EquipmentSparePart.query.filter_by(equipment_id=eq.id).all():
        p = db.session.get(SparePart, link.spare_part_id)
        if not p:
            continue
        stock = sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=p.id))
        minimum = sum(float(s.minimum_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=p.id))
        bom.append({'part': p, 'qty': float(link.quantity_required or 1), 'stock': stock, 'minimum': minimum})
    used = OrderedDict()
    for r in ConsumptionRecord.query.filter_by(equipment_id=eq.id).order_by(ConsumptionRecord.created_at.desc()).all():
        e = used.setdefault(r.spare_part_id, {'part': r.spare_part, 'qty': 0.0, 'times': 0, 'last': r.created_at})
        e['qty'] += float(r.quantity or 0)
        e['times'] += 1
    return {'bom': bom, 'used': sorted(used.values(), key=lambda e: -e['qty'])}


def costs(eq):
    from app.services.costs import RUBROS, period_costs
    s = period_costs(None, None, equipment_id=eq.id)
    by_year = OrderedDict()
    for month, total in sorted(s.by_month.items()):
        y = month[:4]
        by_year[y] = by_year.get(y, 0) + float(total.amount)
    life = None
    if eq.equipment_cost and eq.useful_life_years and eq.commissioning_date:
        years_used = max(0.0, (date.today() - eq.commissioning_date).days / 365.25)
        life = {'years_used': round(years_used, 1), 'remaining': round(max(0.0, eq.useful_life_years - years_used), 1),
                'pct': round(min(100.0, 100.0 * years_used / eq.useful_life_years), 0)}
    return {'summary': s, 'rubros': [(RUBROS[k], v) for k, v in s.by_rubro.items()], 'by_year': by_year, 'life': life,
            'orders': sorted(s.orders, key=lambda c: c.total.amount, reverse=True)[:15]}


def measurements(eq):
    from app.models.equipment_reading import EquipmentReading
    from app.models.measurement import OperatingMonth, ProcessVariable, SamplingPlan
    return {'variables': ProcessVariable.query.filter_by(equipment_id=eq.id, is_active=True).all(),
            'plans': SamplingPlan.query.filter_by(equipment_id=eq.id).all(),
            'months': OperatingMonth.query.filter_by(equipment_id=eq.id).order_by(OperatingMonth.year.desc(), OperatingMonth.month.desc()).limit(12).all(),
            'readings': EquipmentReading.query.filter_by(equipment_id=eq.id).order_by(EquipmentReading.reading_date.desc()).limit(10).all()}


def documents(eq):
    from app.blueprints.documents.models import DocumentLink
    links = DocumentLink.query.filter_by(equipment_id=eq.id).all()
    return [l.document for l in links if l.document]


# ---------------------------------------------------------------------------------------------------------
# Búsqueda global
# ---------------------------------------------------------------------------------------------------------
def search(text, user=None, limit=8):
    """Equipos por código, nombre, serie, fabricante o ubicación; además OTs, refacciones y avisos por folio o nombre."""
    from sqlalchemy import or_
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    q = (text or '').strip()
    out = {'equipment': [], 'orders': [], 'parts': [], 'incidents': []}
    if len(q) < 2:
        return out
    like = f'%{q}%'
    can = (lambda m: user is None or user.can(m, 'ver'))
    if can('equipment'):
        from app.blueprints.assets.models import AssetLocation
        loc_ids = [l.id for l in AssetLocation.query.filter(or_(AssetLocation.code.ilike(like), AssetLocation.name.ilike(like))).limit(30)]
        conds = [Equipment.code.ilike(like), Equipment.name.ilike(like), Equipment.serial_number.ilike(like), Equipment.manufacturer.ilike(like),
                 Equipment.model.ilike(like), Equipment.location.ilike(like), Equipment.external_code.ilike(like),
                 Equipment.fixed_asset_code.ilike(like)]
        if loc_ids:
            conds.append(Equipment.location_id.in_(loc_ids))
        rows = Equipment.query.filter(or_(*conds)).limit(limit * 3).all()
        exact = [e for e in rows if e.code.lower() == q.lower()]
        out['equipment'] = (exact + [e for e in rows if e not in exact])[:limit]
    if can('work_orders'):
        out['orders'] = WorkOrder.query.filter(or_(WorkOrder.number.ilike(like), WorkOrder.problem_description.ilike(like))) \
            .order_by(WorkOrder.created_at.desc()).limit(limit).all()
    if can('spare_parts'):
        from app.blueprints.spare_parts.models import SparePart
        out['parts'] = SparePart.query.filter(or_(SparePart.code.ilike(like), SparePart.name.ilike(like),
                                                  SparePart.supplier_part_number.ilike(like))).limit(limit).all()
    if can('incidents'):
        from app.blueprints.incidents.models import Incident
        out['incidents'] = Incident.query.filter(or_(Incident.number.ilike(like), Incident.title.ilike(like))) \
            .order_by(Incident.created_at.desc()).limit(limit).all()
    return out


# ---------------------------------------------------------------------------------------------------------
# Pendientes de alta de cada equipo (lista de equipos, «Mi trabajo»)
# ---------------------------------------------------------------------------------------------------------
def pending_flags(equipments):
    """{equipment_id: [(clave, texto, endpoint, argumentos)]} con lo que le falta a cada equipo para estar completo.

    * sin_analisis — no tiene criticidad (análisis de criticidad y modelo con el diagrama)
    * sin_plan     — ninguna gama activa lo incluye (y no está retirado)
    * sin_responsable, sin_ubicacion — datos de la ficha
    """
    from app.models.frequency_group import FrequencyGroup
    ids = [e.id for e in equipments]
    planned = set()
    if ids:
        table = FrequencyGroup.equipments.property.secondary
        rows = db.session.query(table.c.equipment_id).join(FrequencyGroup, FrequencyGroup.id == table.c.group_id) \
            .filter(FrequencyGroup.is_active.is_(True), table.c.equipment_id.in_(ids)).all()
        planned = {r[0] for r in rows}
    out = {}
    for e in equipments:
        flags = []
        if e.status == 'Retirado':
            out[e.id] = flags
            continue
        if not e.criticality:
            flags.append(('sin_analisis', 'Sin análisis', 'metodo.diagram', {'key': 'analisis_equipo', 'tipo': 'equipment', 'id': e.id}))
        if e.id not in planned and (e.asset_level or 'equipo') == 'equipo':
            flags.append(('sin_plan', 'Sin plan', 'preventive.group_create', {'equipo': e.id}))
        if not e.responsible_id:
            flags.append(('sin_responsable', 'Sin responsable', 'equipment.edit_equipment', {'id': e.id}))
        if not e.location_id:
            flags.append(('sin_ubicacion', 'Sin ubicación técnica', 'equipment.edit_equipment', {'id': e.id}))
        out[e.id] = flags
    return out
