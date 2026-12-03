"""Lógica del método de gestión integral: aplicar decisiones, sugerencias automáticas, indicadores."""
from collections import OrderedDict
from datetime import date, datetime, timedelta

from app import db
from app.blueprints.metodo import trees as T
from app.blueprints.metodo.models import (CAUSE_CATEGORIES, MECHANISMS, DecisionRecord, DiagnosticEntry,
                                          FailureAnalysis, MaintenanceWindow)

# código -> (etiqueta, color bootstrap, descripción, clave de configuración de horas)
LEVELS = OrderedDict([
    ('P0', ('P0 · Emergencia', 'danger', 'Atención inmediata', 'metodo.due_p0')),
    ('P1', ('P1 · Urgente', 'warning', 'En horas, tras las emergencias', 'metodo.due_p1')),
    ('P2', ('P2 · Corto plazo', 'primary', 'En días', 'metodo.due_p2')),
    ('P3', ('P3 · Medio plazo', 'info', 'En semanas, con fecha', 'metodo.due_p3')),
    ('P4', ('P4 · Parada / largo plazo', 'secondary', 'Próxima parada o ventana', 'metodo.due_p4')),
    ('SEG', ('SEG · En seguimiento', 'dark', 'Vigilar evolución', 'metodo.review_seg')),
    ('ESP', ('ESP · En espera', 'light', 'Cuando haya recursos', None)),
])
LEVEL_RANK = {k: i for i, k in enumerate(LEVELS)}
PENDING_REASONS = OrderedDict([('repuesto', 'Pendiente de repuesto'), ('parada', 'Pendiente de parada del equipo'),
                               ('otras', 'Pendiente por otras causas')])
COMPLETION_STATES = OrderedDict([('total', 'Finalizada totalmente'), ('provisional', 'Finalizada provisionalmente'),
                                 ('pendiente', 'No finalizada')])
OPEN_WO = ('open', 'assigned', 'in_progress')
MODEL_LABELS = {'correctivo': 'Correctivo', 'condicional': 'Condicional', 'sistematico': 'Sistemático',
                'alta_disponibilidad': 'Alta disponibilidad'}
STOCK_CLASSES = {'A': ('A · En stock', 'danger'), 'B': ('B · Localizado', 'warning'), 'C': ('C · No se prevé', 'secondary')}
STOCK_CLASS_HELP = {
    'A': 'Debe haber siempre en el almacén: su falta pararía un equipo crítico o su entrega tarda más de lo que se puede esperar. '
         'SAMI avisa al llegar al mínimo, la sugiere en «Desde faltantes» y la cuenta en el valor del inventario de seguridad.',
    'B': 'No se guarda, pero se sabe dónde conseguirla rápido (proveedor local, otra planta, consignación). Se registra quién la surte y en '
         'cuánto tiempo; no genera alerta de mínimo.',
    'C': 'No se prevé tenerla ni localizarla: su falla es poco probable o el equipo puede esperar. No genera alertas ni compras sugeridas.',
}
STRATEGIES = {'condicion': 'Basado en condición', 'sistematico': 'Sustitución sistemática',
              'prueba_funcional': 'Prueba funcional (fallo oculto)', 'rediseno': 'Rediseño / mejora',
              'correctivo': 'Correctivo + inspección visual'}


def _cfg(key, default=None):
    try:
        from app.core.settings_schema import cfg
        value = cfg(key)
        return default if value is None else value
    except Exception:
        return default


def level_info(code):
    if code not in LEVELS:
        return None
    label, color, desc, _ = LEVELS[code]
    return {'code': code, 'label': label, 'color': color, 'desc': desc}


def due_for(level, base=None):
    """Fecha objetivo de atención según el nivel (configurable)."""
    if level not in LEVELS or not LEVELS[level][3]:
        return None
    hours = int(_cfg(LEVELS[level][3], 0) or 0)
    return (base or datetime.utcnow()) + timedelta(hours=hours)


# ---------------------------------------------------------------------------
# Registros sobre los que se aplican los diagramas
# ---------------------------------------------------------------------------
RECORD_LABELS = {'equipment': 'Equipo', 'work_order': 'Orden de trabajo', 'incident': 'Incidencia',
                 'spare_part': 'Refacción'}


def get_record(record_type, record_id):
    if not record_type or not record_id:
        return None
    if record_type == 'equipment':
        from app.models.equipment import Equipment
        return db.session.get(Equipment, record_id)
    if record_type == 'work_order':
        from app.models.work_order import WorkOrder
        return db.session.get(WorkOrder, record_id)
    if record_type == 'incident':
        from app.blueprints.incidents.models import Incident
        return db.session.get(Incident, record_id)
    if record_type == 'spare_part':
        from app.blueprints.spare_parts.models import SparePart
        return db.session.get(SparePart, record_id)
    return None


def record_title(record_type, record):
    if record is None:
        return ''
    if record_type == 'equipment':
        return f'{record.code} · {record.name}'
    if record_type == 'work_order':
        eq = f' · {record.equipment.code}' if record.equipment else ''
        return f'{record.number}{eq}'
    if record_type == 'incident':
        return f'{record.number} · {record.title}'
    if record_type == 'spare_part':
        return f'{record.code} · {record.name}'
    return str(record)


def record_url(record_type, record):
    from flask import url_for
    endpoints = {'equipment': 'equipment.view_equipment', 'work_order': 'work_orders.view_order',
                 'incident': 'incidents.view', 'spare_part': 'spare_parts.view'}
    try:
        return url_for(endpoints[record_type], id=record.id)
    except Exception:
        return '#'


def recent_records(record_type, limit=80):
    if record_type == 'equipment':
        from app.models.equipment import Equipment
        return Equipment.query.order_by(Equipment.code).limit(400).all()
    if record_type == 'work_order':
        from app.models.work_order import WorkOrder
        return WorkOrder.query.order_by(WorkOrder.created_at.desc()).limit(limit).all()
    if record_type == 'incident':
        from app.blueprints.incidents.models import Incident
        return Incident.query.order_by(Incident.created_at.desc()).limit(limit).all()
    if record_type == 'spare_part':
        from app.blueprints.spare_parts.models import SparePart
        return SparePart.query.order_by(SparePart.code).limit(400).all()
    return []


# ---------------------------------------------------------------------------
# Sugerencias automáticas (el sistema propone; la persona decide)
# ---------------------------------------------------------------------------
def _source_incident(order):
    try:
        from app.blueprints.incidents.models import Incident
        return Incident.query.filter_by(work_order_id=order.id).first()
    except Exception:
        return None


def _corrective_count(equipment_id, days, until=None):
    from app.models.work_order import WorkOrder
    until = until or datetime.utcnow()
    since = until - timedelta(days=days)
    return WorkOrder.query.filter(WorkOrder.equipment_id == equipment_id,
                                  WorkOrder.work_type != 'preventive',
                                  WorkOrder.status != 'cancelled',
                                  WorkOrder.created_at >= since, WorkOrder.created_at <= until).count()


def suggestions(tree, record_type, record):
    """{node_id: (valor, motivo)} para las preguntas con 'auto'."""
    if record is None:
        return {}
    out = {}
    incident = record if record_type == 'incident' else (_source_incident(record) if record_type == 'work_order' else None)
    for node in tree['nodes']:
        auto = node.get('auto')
        if not auto:
            continue
        try:
            if auto == 'safety' and incident is not None:
                out[node['id']] = ('yes' if incident.safety_risk else 'no',
                                   'La incidencia ' + ('marcó' if incident.safety_risk else 'no marcó') + ' riesgo de seguridad')
            elif auto == 'production' and incident is not None:
                out[node['id']] = ('yes' if incident.affects_production else 'no',
                                   'La incidencia ' + ('indica' if incident.affects_production else 'no indica') + ' que afecta a producción')
            elif auto == 'repetitive' and record_type == 'work_order' and record.equipment_id:
                days, limit = int(_cfg('metodo.repeat_days', 90)), int(_cfg('metodo.repeat_count', 3))
                count = _corrective_count(record.equipment_id, days, record.created_at)
                out[node['id']] = ('yes' if count >= limit else 'no',
                                   f'{count} correctivos de este equipo en {days} días (umbral {limit})')
            elif auto == 'long_downtime' and record_type == 'work_order':
                hours, limit = float(record.downtime_hours or 0), float(_cfg('metodo.long_downtime_h', 4))
                out[node['id']] = ('yes' if hours >= limit else 'no', f'{hours:g} h de paro (umbral {limit:g} h)')
            elif auto == 'high_cost' and record_type == 'work_order':
                limit = float(_cfg('metodo.high_cost', 0) or 0)
                if limit > 0:
                    from app.services.costs import order_cost
                    total = float(order_cost(record).total.amount or 0)
                    out[node['id']] = ('yes' if total >= limit else 'no', f'Costo {total:,.2f} (umbral {limit:,.2f})')
        except Exception:
            continue
    return out


# ---------------------------------------------------------------------------
# Aplicar el resultado de un diagrama al registro
# ---------------------------------------------------------------------------
SCORE = {'A': 5, 'B': 3, 'C': 1}


def summarize(result):
    return '\n'.join(f'• {q} → {a}' if a else f'• {q}' for q, a in result['labels'])


def apply_decision(tree, record_type, record, answers, user):
    """Valida el recorrido en el servidor, lo guarda y aplica los valores. Devuelve (DecisionRecord, mensaje, url)."""
    result = T.walk(tree, answers)
    if not result['end']:
        raise ValueError('El diagrama no está completo: faltan respuestas.')
    end = tree['by_id'][result['end']]
    assign = result['assign']
    message = end.get('title', 'Decisión registrada')
    redirect_url = None

    if record is not None and record_type == 'equipment' and tree['key'] == 'analisis_equipo':
        record.safety_score = SCORE.get(assign.get('safety'))
        record.production_score = SCORE.get(assign.get('production'))
        record.quality_score = SCORE.get(assign.get('quality'))
        record.maintenance_score = SCORE.get(assign.get('maintenance'))
        for field in ('criticality', 'availability_level', 'downtime_cost_level', 'repair_cost_level',
                      'maintenance_model', 'has_legal_maintenance', 'has_subcontracted'):
            if field in assign:
                setattr(record, field, assign[field])
        record.last_criticality_review = date.today()
        record.model_justification = 'Diagrama de decisión (método de gestión integral):\n' + summarize(result)
        message = (f'Criticidad {assign.get("criticality")} · modelo '
                   f'{MODEL_LABELS.get(assign.get("maintenance_model"), assign.get("maintenance_model"))}')

    elif record is not None and tree['key'] == 'prioridad' and record_type in ('work_order', 'incident'):
        level = assign.get('priority_level')
        targets = [record]
        if record_type == 'incident' and getattr(record, 'work_order', None) is not None:
            targets.append(record.work_order)
        if record_type == 'work_order':
            inc = _source_incident(record)
            if inc is not None:
                targets.append(inc)
        for obj in targets:
            obj.priority_level = level
            obj.priority_due_at = due_for(level, obj.created_at if level not in ('SEG',) else None)
            if hasattr(obj, 'priority_estimated') and not obj.priority_estimated:
                inc = record if record_type == 'incident' else _source_incident(record)
                if inc is not None:
                    obj.priority_estimated = inc.priority
            if level == 'P4' and hasattr(obj, 'pending_reason') and obj.status in OPEN_WO and not obj.pending_reason:
                obj.pending_reason = 'parada'
        message = LEVELS[level][0]

    elif record is not None and tree['key'] == 'causa_fallo' and record_type == 'work_order':
        record.cause_category = assign.get('cause_category')
        record.failure_mechanism = assign.get('failure_mechanism')
        if not record.failure_type:
            record.failure_type = CAUSE_CATEGORIES.get(record.cause_category, record.cause_category)
        analysis = FailureAnalysis.query.filter_by(work_order_id=record.id).first()
        if analysis is not None:
            causes = set(analysis.causes or [])
            causes.add(record.cause_category)
            analysis.causes = sorted(causes)
            if record.failure_mechanism:
                analysis.failure_mechanism = record.failure_mechanism
            measure = end.get('text')
            if measure and measure not in [m.get('text') for m in (analysis.measures or [])]:
                analysis.measures = (analysis.measures or []) + [{'text': measure, 'owner': '', 'due': '', 'done': False}]
        message = CAUSE_CATEGORIES.get(record.cause_category, '') + (
            f' · {MECHANISMS.get(record.failure_mechanism)}' if record.failure_mechanism else '')

    elif record is not None and tree['key'] == 'repuesto' and record_type == 'spare_part':
        for field in ('stock_class', 'part_role', 'supply_type'):
            if field in assign:
                setattr(record, field, assign[field])
        message = STOCK_CLASSES.get(assign.get('stock_class'), ('',))[0]

    elif record is not None and tree['key'] == 'necesidad_analisis' and record_type == 'work_order':
        if assign.get('analysis') == 'required':
            reasons = [q for q, a in result['labels'] if a == 'Sí']
            analysis = ensure_analysis(record, user, '; '.join(reasons))
            from flask import url_for
            redirect_url = url_for('metodo.analysis', wo_id=record.id)
            message = 'Análisis de fallo requerido: se abrió el formato de análisis.'
            if analysis.status == 'closed':
                message = 'Esta OT ya tiene un análisis cerrado.'

    decision = DecisionRecord(tree_key=tree['key'], record_type=record_type if record is not None else None,
                              record_id=record.id if record is not None else None, answers=answers,
                              path=result['path'], assign={k: v for k, v in assign.items()},
                              outcome=end.get('title'), summary=summarize(result),
                              user_id=getattr(user, 'id', None))
    db.session.add(decision)
    db.session.commit()
    return decision, message, redirect_url


def last_decision(tree_key, record_type, record_id):
    return (DecisionRecord.query.filter_by(tree_key=tree_key, record_type=record_type, record_id=record_id)
            .order_by(DecisionRecord.created_at.desc()).first())


# ---------------------------------------------------------------------------
# Análisis de fallos
# ---------------------------------------------------------------------------
def _fmt_dt(dt):
    try:
        from app.utils import format_datetime
        return format_datetime(dt)
    except Exception:
        return dt.strftime('%d/%m/%Y %H:%M') if dt else ''


def ensure_analysis(order, user, reason=''):
    analysis = FailureAnalysis.query.filter_by(work_order_id=order.id).first()
    if analysis is not None:
        return analysis
    from app.models.work_order import WorkOrder
    history, preventives = [], []
    if order.equipment_id:
        since = (order.created_at or datetime.utcnow()) - timedelta(days=365)
        previous = (WorkOrder.query.filter(WorkOrder.equipment_id == order.equipment_id, WorkOrder.id != order.id,
                                           WorkOrder.created_at >= since)
                    .order_by(WorkOrder.created_at.desc()).limit(25).all())
        for wo in previous:
            line = (f'{wo.number} ({_fmt_dt(wo.created_at)}): '
                    f'{(wo.problem_description or "").strip().splitlines()[0][:140] if wo.problem_description else ""}')
            if wo.root_cause:
                line += f' — causa: {wo.root_cause.strip()[:100]}'
            (preventives if wo.work_type == 'preventive' else history).append(line)
    analysis = FailureAnalysis(work_order_id=order.id, equipment_id=order.equipment_id, trigger_reason=reason[:255],
                               symptoms=order.problem_description,
                               failure_history='\n'.join(history) or 'Sin otros correctivos en los últimos 12 meses.',
                               last_preventives='\n'.join(preventives) or 'Sin preventivos registrados en los últimos 12 meses.',
                               causes=[order.cause_category] if order.cause_category else [],
                               failure_mechanism=order.failure_mechanism, measures=[],
                               created_by_id=getattr(user, 'id', None))
    db.session.add(analysis)
    db.session.commit()
    return analysis


def analysis_suggested(order):
    """True si la OT cumple algún disparador de análisis y aún no tiene uno."""
    if order is None or order.work_type == 'preventive':
        return None
    if FailureAnalysis.query.filter_by(work_order_id=order.id).first():
        return None
    sug = suggestions(T.TREE_BY_KEY['necesidad_analisis'], 'work_order', order)
    reasons = [reason for value, reason in sug.values() if value == 'yes']
    return reasons or None


def diagnostics_for(equipment, limit=6):
    if equipment is None:
        return []
    q = DiagnosticEntry.query.filter(DiagnosticEntry.is_active.is_(True))
    family = (equipment.category or '').strip()
    if family:
        q = q.filter(db.or_(DiagnosticEntry.equipment_id == equipment.id, DiagnosticEntry.family == family))
    else:
        q = q.filter(DiagnosticEntry.equipment_id == equipment.id)
    return q.order_by(DiagnosticEntry.created_at.desc()).limit(limit).all()


# ---------------------------------------------------------------------------
# Panel incrustado en las fichas (OT, incidencia, equipo, refacción)
# ---------------------------------------------------------------------------
def panel(kind, obj):
    if obj is None:
        return None
    data = {'kind': kind, 'obj': obj}
    if kind in ('work_order', 'incident'):
        data['level'] = level_info(getattr(obj, 'priority_level', None))
        due = getattr(obj, 'priority_due_at', None)
        data['due'] = due
        closed = (getattr(obj, 'status', '') in ('completed', 'closed', 'cancelled', 'converted', 'discarded'))
        data['overdue'] = bool(due and due < datetime.utcnow() and not closed)
        data['estimated'] = getattr(obj, 'priority', None) if kind == 'incident' else getattr(obj, 'priority_estimated', None)
    if kind == 'work_order':
        data['analysis'] = FailureAnalysis.query.filter_by(work_order_id=obj.id).first()
        data['analysis_reasons'] = analysis_suggested(obj) if obj.status in ('completed', 'closed') else None
        data['diagnostics'] = diagnostics_for(obj.equipment)
        data['pending_reasons'] = PENDING_REASONS
        data['completion_states'] = COMPLETION_STATES
        data['cause'] = CAUSE_CATEGORIES.get(obj.cause_category)
        data['mechanism'] = MECHANISMS.get(obj.failure_mechanism)
        data['window'] = db.session.get(MaintenanceWindow, obj.maintenance_window_id) if obj.maintenance_window_id else None
    if kind == 'equipment':
        data['model'] = MODEL_LABELS.get(obj.maintenance_model)
        data['decision'] = last_decision('analisis_equipo', 'equipment', obj.id)
        data['strategies'] = (DecisionRecord.query.filter_by(tree_key='estrategia_fallo', record_type='equipment',
                                                             record_id=obj.id)
                              .order_by(DecisionRecord.created_at.desc()).limit(5).all())
        data['strategy_labels'] = STRATEGIES
        data['diagnostics'] = diagnostics_for(obj)
        from app.models.work_order import WorkOrder
        data['p4_orders'] = WorkOrder.query.filter(WorkOrder.equipment_id == obj.id, WorkOrder.priority_level == 'P4',
                                                   WorkOrder.status.in_(OPEN_WO)).all()
    if kind == 'spare_part':
        data['stock_class'] = STOCK_CLASSES.get(getattr(obj, 'stock_class', None))
    return data


# ---------------------------------------------------------------------------
# Mapa del proceso (estado general por etapa)
# ---------------------------------------------------------------------------
def stage_status():
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.blueprints.incidents.models import Incident
    from app.blueprints.spare_parts.models import SparePart
    try:
        from app.models.preventive_schedule import PreventiveSchedule
        planned_eq = {s.equipment_id for s in PreventiveSchedule.query.all() if getattr(s, 'equipment_id', None)}
    except Exception:
        planned_eq = set()
    equipment = Equipment.query.all()
    n_eq = len(equipment)
    no_crit = sum(1 for e in equipment if not e.criticality)
    no_model = sum(1 for e in equipment if not e.maintenance_model)
    ab_no_plan = sum(1 for e in equipment if e.criticality in ('A', 'B') and e.id not in planned_eq
                     and e.maintenance_model != 'correctivo')
    legal = sum(1 for e in equipment if e.has_legal_maintenance)
    open_wo = WorkOrder.query.filter(WorkOrder.status.in_(OPEN_WO)).all()
    no_prio = sum(1 for o in open_wo if not o.priority_level and o.work_type != 'preventive')
    now = datetime.utcnow()
    overdue = sum(1 for o in open_wo if o.priority_due_at and o.priority_due_at < now)
    inc_no_prio = Incident.query.filter(Incident.status.in_(('new', 'review')), Incident.priority_level.is_(None)).count()
    parts = SparePart.query.filter(SparePart.is_active.is_(True)).all()
    no_class = sum(1 for p in parts if not p.stock_class)
    drafts = FailureAnalysis.query.filter_by(status='draft').count()
    open_measures = sum(len(a.open_measures) for a in FailureAnalysis.query.all())
    diag = DiagnosticEntry.query.filter_by(is_active=True).count()
    windows = MaintenanceWindow.query.filter_by(status='planned').count()
    p4 = sum(1 for o in open_wo if o.priority_level == 'P4')
    return [
        {'n': 1, 'key': 'inventario', 'title': 'Inventario de equipos', 'icon': 'fa-sitemap',
         'text': 'Lista codificada de equipos y su ficha.', 'endpoint': 'equipment.list_equipment',
         'metric': f'{n_eq} equipos', 'todo': 0 if n_eq else 1, 'todo_text': 'Registra los equipos'},
        {'n': 2, 'key': 'criticidad', 'title': 'Criticidad y modelo', 'icon': 'fa-microchip',
         'text': 'Diagrama: A/B/C por seguridad, producción, calidad y mantenimiento → modelo.',
         'endpoint': 'metodo.trees', 'metric': f'{n_eq - no_crit}/{n_eq} analizados',
         'todo': no_crit + no_model, 'todo_text': f'{no_crit} sin criticidad · {no_model} sin modelo'},
        {'n': 3, 'key': 'plan', 'title': 'Plan de mantenimiento', 'icon': 'fa-calendar-check',
         'text': 'Gamas y rutas según el modelo; mantenimiento legal; estrategia por modo de fallo.',
         'endpoint': 'preventive.groups_list', 'metric': f'{legal} con mantenimiento legal',
         'todo': ab_no_plan, 'todo_text': f'{ab_no_plan} equipos A/B programados sin plan'},
        {'n': 4, 'key': 'correctivo', 'title': 'Avisos, prioridad y OT', 'icon': 'fa-sort-amount-down',
         'text': 'El solicitante estima; mantenimiento asigna P0…ESP con el diagrama.',
         'endpoint': 'metodo.priorities', 'metric': f'{len(open_wo)} OT abiertas · {overdue} vencidas',
         'todo': no_prio + inc_no_prio, 'todo_text': f'{no_prio} OT y {inc_no_prio} incidencias sin prioridad'},
        {'n': 5, 'key': 'ventanas', 'title': 'Ventanas de mantenimiento', 'icon': 'fa-calendar-week',
         'text': 'Agrupa lo que exige parar el equipo (P4) en paradas planificadas.',
         'endpoint': 'metodo.windows', 'metric': f'{windows} programadas',
         'todo': p4 if not windows else 0, 'todo_text': f'{p4} OT esperan parada sin ventana'},
        {'n': 6, 'key': 'repuestos', 'title': 'Repuestos', 'icon': 'fa-boxes',
         'text': 'Diagrama A (stock) / B (localizado) / C (no se prevé).', 'endpoint': 'spare_parts.index',
         'metric': f'{len(parts) - no_class}/{len(parts)} clasificados',
         'todo': no_class, 'todo_text': f'{no_class} sin clasificar'},
        {'n': 7, 'key': 'fallos', 'title': 'Análisis de fallos', 'icon': 'fa-microscope',
         'text': 'Averías repetitivas, costosas o de seguridad: causa raíz y medidas.',
         'endpoint': 'metodo.analyses', 'metric': f'{diag} ayudas al diagnóstico',
         'todo': drafts, 'todo_text': f'{drafts} análisis abiertos'},
        {'n': 8, 'key': 'indicadores', 'title': 'Indicadores', 'icon': 'fa-tachometer-alt',
         'text': 'Disponibilidad, MTBF, MTTR, gestión de OT, costes; con objetivo y evolución.',
         'endpoint': 'metodo.kpis', 'metric': 'Mes actual vs anterior', 'todo': 0, 'todo_text': ''},
        {'n': 9, 'key': 'mejora', 'title': 'Mejora continua', 'icon': 'fa-sync-alt',
         'text': 'Las medidas de los análisis modifican el plan (vuelve al paso 3).',
         'endpoint': 'metodo.analyses', 'metric': f'{open_measures} medidas abiertas',
         'todo': open_measures, 'todo_text': f'{open_measures} medidas por cumplir'},
    ]


# ---------------------------------------------------------------------------
# Indicadores
# ---------------------------------------------------------------------------
def month_range(year, month):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), (month % 12) + 1, 1)
    return start, end


def _hours(order):
    if order.start_date and order.completion_date and order.completion_date > order.start_date:
        return (order.completion_date - order.start_date).total_seconds() / 3600.0
    return float(order.downtime_hours or 0)


def _pct(num, den):
    return round(100.0 * num / den, 1) if den else None


def kpis(start, end, with_costs=True, orders=None, equipment=None):
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    if orders is None:
        orders = WorkOrder.query.filter(WorkOrder.status != 'cancelled').all()
    created = [o for o in orders if o.created_at and start <= o.created_at < end]
    finished = [o for o in orders if o.completion_date and start <= o.completion_date < end]
    corrective = [o for o in created if o.work_type != 'preventive']
    now = datetime.utcnow()
    open_now = [o for o in orders if o.status in OPEN_WO] if end > now else \
        [o for o in orders if o.created_at and o.created_at < end and (not o.completion_date or o.completion_date >= end)]
    pending = OrderedDict((k, sum(1 for o in open_now if o.pending_reason == k)) for k in PENDING_REASONS)
    pending['sin_motivo'] = sum(1 for o in open_now if not o.pending_reason)

    period_h = (min(end, now) - start).total_seconds() / 3600.0 if start < now else 0
    period_h *= float(_cfg('metodo.operating_hours_day', 24)) / 24.0
    if equipment is None:
        equipment = Equipment.query.all()
    significant = [e for e in equipment if e.criticality in ('A', 'B')] or equipment
    sig_ids = {e.id for e in significant}
    failures = [o for o in corrective if o.equipment_id in sig_ids]
    downtime = {}
    for o in failures:
        downtime[o.equipment_id] = downtime.get(o.equipment_id, 0) + float(o.downtime_hours or 0)
    n_fail = len(failures)
    total_down = sum(downtime.values())
    availability = None
    if significant and period_h > 0:
        # Donde hay tiempo operativo capturado del mes (horómetro, Excel o captura de fin de mes) se usa ése;
        # en los demás equipos se estima con el horario de la planta menos los paros por falla.
        try:
            from app.services.operating import availability_by_equipment
            measured = availability_by_equipment(sig_ids, start, min(end, now))
        except Exception:   # noqa: BLE001
            measured = {}
        availability = round(sum(measured[e.id] if e.id in measured else
                                 100.0 * max(period_h - downtime.get(e.id, 0), 0) / period_h
                                 for e in significant) / len(significant), 2)
    mttr = round(total_down / n_fail, 2) if n_fail else None
    mtbf = round(period_h * len(significant) / n_fail, 1) if n_fail and period_h else None

    due_in = [o for o in orders if o.priority_due_at and start <= o.priority_due_at < end]
    on_time = [o for o in due_in if o.completion_date and o.completion_date <= o.priority_due_at]
    hours_total = sum(_hours(o) for o in finished)
    hours_corr = sum(_hours(o) for o in finished if o.work_type != 'preventive')
    hours_prev = sum(_hours(o) for o in finished if o.work_type == 'preventive')
    hours_emerg = sum(_hours(o) for o in finished if o.priority_level == 'P0')
    by_level = OrderedDict((k, sum(1 for o in created if o.priority_level == k)) for k in LEVELS)
    by_level['—'] = sum(1 for o in created if not o.priority_level and o.work_type != 'preventive')
    by_cause = OrderedDict((k, sum(1 for o in finished if o.cause_category == k)) for k in CAUSE_CATEGORIES)

    costs = None
    try:
        if not with_costs:
            raise LookupError
        from app.services.costs import RUBROS, period_costs
        summary = period_costs(start.date(), (end - timedelta(days=1)).date())
        costs = {'currency': summary.currency, 'total': summary.total,
                 'rubros': [(RUBROS[k], v) for k, v in summary.by_rubro.items()]}
    except Exception:
        costs = None
    return {
        'generated': len(created), 'finished': len(finished), 'open': len(open_now), 'pending': pending,
        'emergencies': by_level.get('P0', 0), 'by_level': by_level, 'by_cause': by_cause,
        'availability': availability, 'mttr': mttr, 'mtbf': mtbf, 'failures': n_fail,
        'downtime': round(total_down, 2), 'significant': len(significant), 'period_hours': round(period_h, 1),
        'compliance': _pct(len(on_time), len(due_in)), 'due_count': len(due_in),
        'imc': _pct(hours_corr, hours_total), 'imp': _pct(hours_prev, hours_total), 'ime': _pct(hours_emerg, hours_total),
        'hours_total': round(hours_total, 1), 'costs': costs,
    }


def targets():
    return {'availability': _cfg('metodo.target_availability', 95), 'mttr': _cfg('metodo.target_mttr', 4),
            'imc': _cfg('metodo.target_imc', 30), 'ime': _cfg('metodo.target_ime', 10),
            'compliance': _cfg('metodo.target_compliance', 90)}
