"""Flujo de documentos y mapa del proceso de mantenimiento (v2.20).

Todos los documentos de SAMI giran alrededor de la orden de trabajo (OT). Desde cualquiera de ellos (aviso, paro de
línea, OT, orden de compra, servicio externo, bloqueo, reserva, movimiento o análisis de falla) se arma la cadena
completa, por etapas:

    Origen -> Orden de trabajo -> Preparación -> Ejecución -> Cierre y análisis -> Costo

Para cada etapa se listan los documentos ligados (código, estado, fecha y enlace), cuál es la etapa actual, qué falta
para terminar y cómo terminará el proceso. Es la misma idea del «flujo de documentos» de los ERP: ver de un vistazo de
dónde viene, dónde está, qué falta y cómo acaba.
"""
from dataclasses import dataclass, field
from datetime import datetime

from flask import url_for

from app import db
from app.core import status_catalog as sc

STAGES = [
    ('origen', 'Origen', 'Aviso, paro de línea, plan preventivo u OT en la que se detectó', 'fa-flag'),
    ('ot', 'Orden de trabajo', 'El documento que ordena y registra el trabajo', 'fa-clipboard-list'),
    ('recursos', 'Preparación', 'Aprobación, bloqueo de seguridad, material, compras y servicios', 'fa-boxes-stacked'),
    ('ejecucion', 'Ejecución', 'Salidas de almacén, herramientas y horas hombre', 'fa-screwdriver-wrench'),
    ('cierre', 'Cierre y análisis', 'Validación, reporte, análisis de falla y OT derivadas', 'fa-flag-checkered'),
    ('costo', 'Costo', 'Refacciones, mano de obra, servicios externos y costo del paro', 'fa-coins'),
]
STAGE_STATES = {
    'done': 'Hecho', 'current': 'En curso', 'pending': 'Por hacer', 'optional': 'Opcional', 'skip': 'No aplica',
    'cancelled': 'Cancelado',
}
ENTITY_KINDS = {   # entidad de las vistas -> tipo de código (record_codes)
    'work_order': 'work_order', 'incident': 'incident', 'line_stop': 'line_stop', 'purchase': 'purchase_order',
    'external_service': 'external_service', 'lockout': 'lockout', 'reservation': 'reservation',
    'movement': 'movement', 'failure_analysis': 'failure_analysis',
}
OPEN_MEANINGS = ('pendiente', 'en_curso', 'en_espera')


@dataclass
class Doc:
    kind: str
    type_label: str
    code: str
    title: str = ''
    status: str = ''
    meaning: str = 'pendiente'
    when: object = None
    url: str = None
    module: str = None
    level: int = 0
    focus: bool = False
    note: str = ''

    @property
    def is_open(self):
        return self.meaning in OPEN_MEANINGS


@dataclass
class Stage:
    key: str
    title: str
    hint: str
    icon: str
    docs: list = field(default_factory=list)
    state: str = 'pending'
    note: str = ''

    @property
    def state_text(self):
        return STAGE_STATES.get(self.state, self.state)


@dataclass
class Flow:
    stages: list
    root: object = None          # OT alrededor de la cual gira el proceso (si existe)
    focus: tuple = None          # (entidad, id) del documento que se está viendo
    where: str = None            # etapa en la que va el proceso
    pending: list = field(default_factory=list)   # [(texto, quién)]
    ending: str = ''
    finished: bool = False
    cost: dict = None
    work_type: str = None

    @property
    def doc_count(self):
        return sum(len(s.docs) for s in self.stages)

    def stage(self, key):
        return next(s for s in self.stages if s.key == key)


# ---------------------------------------------------------------------------------------------------------
# Documentos -> Doc
# ---------------------------------------------------------------------------------------------------------
def _url(endpoint, **kw):
    try:
        return url_for(endpoint, **kw)
    except Exception:   # noqa: BLE001 - módulo deshabilitado
        return None


def _status(entity, value):
    label, meaning, _who, _next = sc.info(entity, value)
    return label, meaning


def _short(text, n=70):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= n else text[:n - 1] + '…'


def doc_work_order(o, level=0):
    label, meaning = _status('work_order', o.status)
    kind = 'Preventiva' if o.work_type == 'preventive' else 'Correctiva'
    eq = f'{o.equipment.code} · ' if o.equipment else ''
    return Doc('work_order', f'OT {kind.lower()}', o.number, _short(eq + (o.problem_description or '')), label, meaning,
               o.created_at, _url('work_orders.view_order', id=o.id), 'work_orders', level)


def doc_incident(i, level=0):
    label, meaning = _status('incident', i.status)
    return Doc('incident', 'Aviso', i.number, _short(i.title), label, meaning, i.created_at,
               _url('incidents.view', id=i.id), 'incidents', level)


def doc_line_stop(s, level=0):
    label, meaning = _status('line_stop', s.status)
    hours = f' · {s.downtime_hours:g} h de paro' if s.downtime_hours else ''
    return Doc('line_stop', 'Paro de línea', s.number or f'Paro #{s.id}', _short(f'{s.area}{hours}'), label, meaning,
               s.started_at, _url('line_stops.detail', id=s.id), 'line_stops', level)


def doc_purchase(po, level=0):
    label, meaning = _status('purchase', po.status)
    sup = po.supplier.name if getattr(po, 'supplier', None) else 'Sin proveedor'
    return Doc('purchase', 'Orden de compra', po.number, _short(f'{sup} · {len(po.lines)} partida(s)'), label, meaning,
               po.created_at, _url('compras.order_view', po_id=po.id), 'purchasing', level)


def doc_external(svc, level=0):
    done = svc.status == 'finalizado'
    return Doc('external_service', 'Servicio externo', svc.code, _short(svc.title),
               'Finalizado' if done else 'En proceso', 'completado' if done else 'en_curso',
               svc.start_date or svc.created_at, _url('external_services.view_service', id=svc.id),
               'external_services', level)


def doc_lockout(lk, level=0):
    label, meaning = _status('lockout', lk.status)
    who = sc.person(lk.user, with_role=False) if lk.user else ''
    return Doc('lockout', 'Bloqueo de seguridad', lk.number or f'Bloqueo #{lk.id}',
               _short(f'Candado(s) {lk.lock_numbers}' if lk.lock_numbers else f'Aplicó {who}'), label, meaning,
               lk.applied_at, _url('safety.lockout_view', id=lk.id), 'safety', level)


_RES = {'reservada': ('Reservada · por entregar', 'en_espera'), 'consumida': ('Entregada', 'completado'),
        'liberada': ('Liberada sin usar', 'cancelado')}


def doc_reservation(r, level=0):
    label, meaning = _RES.get(r.status, (r.status, 'pendiente'))
    part = f'{r.spare_part.code} {r.spare_part.name}' if r.spare_part else 'Artículo'
    return Doc('reservation', 'Reserva de material', r.number or f'Reserva #{r.id}',
               _short(f'{part} × {float(r.quantity or 0):g}'), label, meaning, r.created_at,
               _url('spare_parts.movements', part_id=r.spare_part_id), 'spare_parts', level)


def doc_movement(m, level=0):
    part = getattr(m, 'spare_part', None)
    if part is None:
        from app.blueprints.spare_parts.models import SparePart
        part = db.session.get(SparePart, m.spare_part_id)
    name = f'{part.code} {part.name}' if part else 'Artículo'
    entry = m.movement_type == 'in'
    return Doc('movement', 'Entrada a almacén' if entry else 'Salida de almacén', m.number or f'Mov. #{m.id}',
               _short(f'{name} × {float(m.quantity or 0):g}'), 'Recibido' if entry else 'Entregado', 'completado',
               m.created_at, _url('spare_parts.movements', part_id=m.spare_part_id), 'spare_parts', level)


_WF = {'pending': ('Pendiente de aprobación', 'en_espera'), 'approved': ('Aprobada / liberada', 'completado'),
       'rejected': ('Rechazada', 'cancelado'), 'cancelled': ('Cancelada', 'cancelado')}


def doc_approval(inst, level=0):
    label, meaning = _WF.get(inst.state, (inst.state, 'pendiente'))
    if inst.state == 'pending':
        label += f' · nivel {inst.current_level}'
    return Doc('approval', 'Aprobación', f'APR-{inst.id:04d}', _short(inst.doc_label or 'Estrategia de liberación'),
               label, meaning, inst.created_at, _url('workflows.instance_view', instance_id=inst.id), 'workflows', level)


def doc_analysis(a, wo, level=0):
    closed = a.status == 'closed'
    return Doc('failure_analysis', 'Análisis de falla', a.number or f'Análisis #{a.id}',
               _short(a.trigger_reason or ', '.join(a.cause_labels) or 'Causa raíz'),
               'Cerrado' if closed else 'En análisis', 'completado' if closed else 'en_curso', a.created_at,
               _url('metodo.analysis', wo_id=wo.id), 'metodo', level)


def doc_tool_usage(u, level=0):
    out = u.usage_type == 'checkout' and not u.returned_at
    tool = u.tool
    return Doc('tool', 'Herramienta', tool.code if tool else f'Uso #{u.id}', _short(tool.name if tool else ''),
               'Prestada · por devolver' if out else 'Usada', 'en_espera' if out else 'completado', u.created_at,
               _url('tools.view', id=u.tool_id), 'tools', level)


def doc_plan(o):
    sch = o.preventive_schedule
    if not sch:
        return None
    group = sch.group
    name = group.name if group else (sch.activity.name if getattr(sch, 'activity', None) else 'Plan preventivo')
    nxt = sch.next_due_date.strftime('%d/%m/%Y') if sch.next_due_date else '—'
    url = _url('preventive.group_details', group_id=group.id) if group else None
    return Doc('plan', 'Plan preventivo', f'PLAN-{group.id:03d}' if group else f'PROG-{sch.id}', _short(name),
               f'Programado · siguiente {nxt}', 'completado', sch.last_execution_date, url, 'preventive')


# ---------------------------------------------------------------------------------------------------------
# Raíz del proceso
# ---------------------------------------------------------------------------------------------------------
def _root(entity, record):
    if entity == 'work_order':
        return record
    if entity == 'failure_analysis':
        return record.work_order
    return getattr(record, 'work_order', None)


def _labor(order):
    try:
        from app.models.personnel import WorkOrderLabor
        rows = WorkOrderLabor.query.filter_by(work_order_id=order.id).all()
    except Exception:   # noqa: BLE001
        rows = []
    hours = sum(r.hours or 0 for r in rows) or (order.labor_hours or 0)
    if not hours:
        return None
    people = len({r.user_id for r in rows}) or 1
    return Doc('labor', 'Horas hombre', f'{hours:g} h', f'{people} persona(s)', 'Registradas', 'completado',
               order.completion_date or order.start_date, None, 'work_orders')


def _cost(order):
    try:
        from app.services.costs import RUBROS, order_cost
        from app.services.money import fmt
        cost = order_cost(order)
    except Exception:   # noqa: BLE001
        return None
    rows = [(RUBROS[k], float(cost.totals[k].amount), fmt(cost.totals[k].amount, cost.currency)) for k in RUBROS]
    total = cost.total.amount
    return {'rows': rows, 'total': float(total), 'total_text': fmt(total, cost.currency), 'currency': cost.currency,
            'missing': len(cost.total.missing), 'downtime': float(cost.totals['downtime'].amount)}


def build(entity, record, user=None):
    """Flujo completo alrededor de ``record``. ``user`` quita el enlace a lo que no puede ver."""
    stages = [Stage(*s) for s in STAGES]
    by = {s.key: s for s in stages}
    wo = _root(entity, record)
    flow = Flow(stages=stages, root=wo, focus=(entity, record.id), work_type=getattr(wo, 'work_type', None))

    if wo is not None:
        _fill_from_order(flow, by, wo)
    else:
        _fill_without_order(flow, by, entity, record)

    # Foco y permisos
    focus_code = _focus_code(entity, record)
    for st in stages:
        for d in st.docs:
            if focus_code and d.code == focus_code and d.kind == entity:
                d.focus = True
            if user is not None and d.module and d.url:
                try:
                    from app.core.access import can
                    if not can(user, d.module, 'ver'):
                        d.url = None
                except Exception:   # noqa: BLE001
                    pass
    return flow


def _focus_code(entity, record):
    for attr in ('number', 'code'):
        value = getattr(record, attr, None)
        if value:
            return value
    return None


def _fill_from_order(flow, by, wo):
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.line_stops.models import LineStop
    from app.blueprints.safety.models import SafetyLockout
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.blueprints.spare_parts.reservations import MaterialReservation
    from app.models.purchasing import PurchaseOrder

    status = wo.status
    closed, cancelled = status == 'closed', status == 'cancelled'

    # 1. Origen
    org = by['origen']
    if wo.origin_work_order_id and wo.origin_work_order:
        d = doc_work_order(wo.origin_work_order)
        d.note = 'Aquí se encontró la falla'
        org.docs.append(d)
    incidents = list(wo.incidents.all()) if hasattr(wo.incidents, 'all') else []
    shown = set()
    for stop in LineStop.query.filter_by(work_order_id=wo.id).order_by(LineStop.id):
        org.docs.append(doc_line_stop(stop))
        inc = next((i for i in incidents if i.id == stop.incident_id), None)
        if inc is not None:          # paro -> aviso a mantenimiento -> OT (v2.21)
            d = doc_incident(inc, level=1)
            d.note = 'Aviso generado por el paro'
            org.docs.append(d)
            shown.add(inc.id)
    for inc in incidents:
        if inc.id not in shown:
            org.docs.append(doc_incident(inc))
    if wo.work_type == 'preventive':
        plan = doc_plan(wo)
        if plan:
            org.docs.append(plan)
    if org.docs:
        org.state = 'done'
    else:
        org.state = 'done'
        org.note = 'Se creó directamente como OT (sin aviso previo).'

    # 2. OT
    ot = by['ot']
    ot.docs.append(doc_work_order(wo))
    ot.state = 'cancelled' if cancelled else 'done' if status in ('completed', 'closed', 'in_progress') else 'current'

    # 3. Preparación
    rec = by['recursos']
    try:
        from app.blueprints.workflows.models import WorkflowInstance
        for inst in WorkflowInstance.query.filter_by(doc_type='work_order', doc_id=wo.id).order_by(WorkflowInstance.id):
            rec.docs.append(doc_approval(inst))
    except Exception:   # noqa: BLE001
        pass
    for lk in SafetyLockout.query.filter_by(work_order_id=wo.id).order_by(SafetyLockout.id):
        rec.docs.append(doc_lockout(lk))
    for r in MaterialReservation.query.filter_by(work_order_id=wo.id).order_by(MaterialReservation.id):
        rec.docs.append(doc_reservation(r))
    for po in PurchaseOrder.query.filter_by(work_order_id=wo.id).order_by(PurchaseOrder.id):
        rec.docs.append(doc_purchase(po))
        for m in SparePartMovement.query.filter_by(purchase_order_id=po.id).order_by(SparePartMovement.id):
            rec.docs.append(doc_movement(m, level=1))
    for svc in ExternalService.query.filter(ExternalService.work_order_id == wo.id,
                                            ExternalService.is_deleted.is_(False)).order_by(ExternalService.id):
        rec.docs.append(doc_external(svc))
    open_res = [d for d in rec.docs if d.is_open and d.level == 0]
    if cancelled:
        rec.state = 'skip'
    elif open_res and not closed:
        rec.state = 'current'
    elif rec.docs:
        rec.state = 'done'
    else:
        rec.state = 'skip' if closed else 'optional'
        rec.note = ('No se necesitó aprobación, material ni compras.' if closed else
                    'Si hace falta: reservar material, pedir compra, servicio externo o bloqueo de seguridad.')

    # 4. Ejecución
    exe = by['ejecucion']
    conds = [SparePartMovement.work_order_id == wo.id]
    log = getattr(wo, 'preventive_execution_log', None)
    if log is not None:
        conds.append(SparePartMovement.preventive_execution_log_id == log.id)
    from sqlalchemy import or_
    for m in SparePartMovement.query.filter(SparePartMovement.movement_type == 'out', or_(*conds)).order_by(
            SparePartMovement.id):
        exe.docs.append(doc_movement(m))
    try:
        from app.blueprints.tools.models import ToolUsage
        for u in ToolUsage.query.filter_by(work_order_id=wo.id).order_by(ToolUsage.id):
            exe.docs.append(doc_tool_usage(u))
    except Exception:   # noqa: BLE001
        pass
    labor = _labor(wo)
    if labor:
        exe.docs.append(labor)
    exe.state = ('skip' if cancelled else 'done' if status in ('completed', 'closed') else
                 'current' if status == 'in_progress' else 'pending')

    # 5. Cierre y análisis
    cie = by['cierre']
    report = getattr(wo, 'report', None)
    if report is not None:
        cie.docs.append(Doc('report', 'Reporte PDF de la OT', wo.number, report.filename, 'Generado', 'completado',
                            report.created_at, _url('reports.download', report_id=report.id), 'reports'))
    analysis = getattr(wo, 'failure_analysis', None)
    if analysis is not None:
        cie.docs.append(doc_analysis(analysis, wo))
    for child in wo.derived_orders.order_by(type(wo).id).all():
        d = doc_work_order(child)
        d.note = 'Falla encontrada en esta OT'
        cie.docs.append(d)
    cie.state = 'skip' if cancelled else 'done' if closed else 'current' if status == 'completed' else 'pending'

    # 6. Costo
    cos = by['costo']
    flow.cost = None if cancelled else _cost(wo)
    cos.state = 'skip' if cancelled else 'done' if closed else 'pending'
    cos.note = ('Costo final de la OT.' if closed else 'Acumulado hasta ahora; queda fijo al cerrar la OT.')

    # Dónde va, qué falta y cómo termina
    flow.finished = closed or cancelled
    if cancelled:
        flow.where = 'ot'
    elif closed:
        flow.where = 'costo'
    elif status == 'completed':
        flow.where = 'cierre'
    elif status == 'in_progress':
        flow.where = 'ejecucion'
    elif rec.state == 'current':
        flow.where = 'recursos'
    else:
        flow.where = 'ot'
    flow.pending = _pending_for_order(wo, flow)
    flow.ending = _ending_for_order(wo, flow)


def _pending_for_order(wo, flow):
    out = []
    if wo.status in ('closed', 'cancelled'):
        if wo.status == 'closed' and wo.work_type != 'preventive' and not (wo.root_cause or wo.cause_category):
            out.append(('Registrar la causa del fallo (para que no se repita)', 'Supervisor'))
        return out
    _label, _meaning, who, nxt = sc.info('work_order', wo.status)
    if nxt:
        out.append((nxt, who))
    for d in flow.stage('recursos').docs:
        if not d.is_open:
            continue
        verb = {'approval': 'Aprobar', 'lockout': 'Liberar el bloqueo', 'reservation': 'Entregar el material de',
                'purchase': 'Recibir la compra', 'external_service': 'Terminar el servicio externo'}.get(d.kind, 'Atender')
        who = {'approval': 'Aprobador', 'lockout': 'Quien lo aplicó', 'reservation': 'Almacén',
               'purchase': 'Compras / almacén', 'external_service': 'Proveedor'}.get(d.kind, '')
        out.append((f'{verb} {d.code} ({d.status.lower()})', who))
    for d in flow.stage('ejecucion').docs:
        if d.kind == 'tool' and d.is_open:
            out.append((f'Devolver la herramienta {d.code}', 'Técnico'))
    return out


def _ending_for_order(wo, flow):
    if wo.status == 'cancelled':
        return 'Terminó cancelada: no genera costo ni historial de reparación.'
    cost = flow.cost['total_text'] if flow.cost else '—'
    if wo.status == 'closed':
        when = wo.closed_at or wo.completion_date
        txt = f'Terminó: OT cerrada{" el " + when.strftime("%d/%m/%Y") if when else ""} con costo total {cost}.'
        derived = flow.stage('cierre').docs
        n = len([d for d in derived if d.kind == 'work_order'])
        if n:
            txt += f' Dejó {n} OT correctiva(s) por fallas encontradas.'
        return txt
    if wo.work_type == 'preventive':
        return ('Terminará cuando el supervisor cierre la OT: el plan programa la siguiente fecha, el costo queda '
                'en el historial del equipo y cada falla encontrada se vuelve una OT correctiva ligada a esta.')
    origin = [d for d in flow.stage('origen').docs if d.kind in ('incident', 'line_stop')]
    tail = ' El aviso / paro de origen queda cerrado con ella.' if origin else ''
    return ('Terminará cuando el supervisor valide y cierre la OT: el equipo vuelve a servicio y queda el costo '
            f'(refacciones + mano de obra + servicios + paro; hoy {cost}) en el historial del equipo.' + tail)


def _fill_without_order(flow, by, entity, record):
    """Documentos que aún no tienen OT (o no la necesitan)."""
    from app.blueprints.spare_parts.models import SparePartMovement
    org, ot = by['origen'], by['ot']
    for key in ('recursos', 'ejecucion', 'cierre', 'costo'):
        by[key].state = 'pending'
    if entity == 'incident':
        from app.blueprints.line_stops.models import LineStop
        stops = LineStop.query.filter_by(incident_id=record.id).order_by(LineStop.id).all()
        for stop in stops:
            org.docs.append(doc_line_stop(stop))
        d = doc_incident(record, level=1 if stops else 0)
        if stops:
            d.note = 'Aviso generado por el paro'
        org.docs.append(d)
        org.state = 'done'
        if record.status in ('new', 'review'):
            ot.state, flow.where = 'current', 'ot'
            ot.note = 'Falta decidir si requiere OT.'
            flow.pending = [(sc.info('incident', record.status)[3] or 'Revisar el aviso', 'Supervisor')]
            flow.ending = ('Si requiere trabajo, se convierte en OT (queda ligada con su código) y termina cuando esa '
                           'OT se cierra; si no, se cierra o descarta con motivo.')
        else:
            _close_without_order(flow, by, 'El aviso se cerró sin OT.')
            flow.where = 'origen'
            flow.ending = 'Terminó sin orden de trabajo: ' + sc.info('incident', record.status)[0].lower() + '.'
    elif entity == 'line_stop':
        org.docs.append(doc_line_stop(record))
        inc = getattr(record, 'incident', None)
        if inc is not None:
            d = doc_incident(inc, level=1)
            d.note = 'Aviso generado por el paro'
            org.docs.append(d)
        st = getattr(record.status, 'value', record.status)
        org.state = 'done'
        if getattr(record, 'cause_key', None) and not getattr(record, 'is_maintenance', None) and st != 'DISCARDED':
            # causa ajena a mantenimiento: sólo se registra; no requiere OT
            ot.state, ot.note = 'skip', 'Causa ajena a mantenimiento: no requiere OT.'
            for key in ('recursos', 'ejecucion', 'cierre', 'costo'):
                by[key].state = 'skip'
            flow.where = 'origen'
            flow.finished = st == 'RESOLVED'
            flow.pending = ([('Confirmar o descartar el paro', 'Supervisor')] if st == 'PENDING' else
                            [('Resolver el paro', 'Líder de línea')] if st == 'CONFIRMED' else [])
            flow.ending = ('Terminó: el paro se resolvió; su tiempo queda en el análisis de paros por causa.' if st == 'RESOLVED'
                           else 'Termina cuando el paro se resuelve; su tiempo queda en el análisis de paros por causa.')
        elif st == 'DISCARDED':
            _close_without_order(flow, by, 'El paro se descartó.')
            flow.where = 'origen'
            flow.ending = 'Terminó descartado: no se confirmó el paro.'
        else:
            ot.state, flow.where = 'current', ('ot' if st != 'PENDING' else 'origen')
            ot.note = 'Aún no hay OT ligada a este paro.'
            flow.pending = [('Confirmar o descartar el paro', 'Supervisor')] if st == 'PENDING' else []
            if inc is not None and inc.status in ('new', 'review'):
                ot.note = f'El aviso {inc.number} espera que mantenimiento lo convierta en OT.'
                flow.pending.append((f'Convertir el aviso {inc.number} en OT correctiva', 'Mantenimiento'))
            elif st != 'PENDING':
                flow.pending.append(('Generar (o ligar) la OT correctiva que atiende el paro', 'Supervisor'))
            if st == 'CONFIRMED':
                flow.pending.append(('Resolver el paro', 'Mantenimiento'))
            flow.ending = ('Termina cuando el paro se resuelve y la OT ligada se cierra: las horas de paro pasan al '
                           'costo de la OT y al historial del equipo.')
    elif entity == 'purchase':
        org.state, org.note = 'skip', 'Compra sin OT (reposición de almacén).'
        ot.state, ot.note = 'skip', 'No está ligada a una OT.'
        rec = by['recursos']
        rec.docs.append(doc_purchase(record))
        for m in SparePartMovement.query.filter_by(purchase_order_id=record.id).order_by(SparePartMovement.id):
            rec.docs.append(doc_movement(m, level=1))
        done = record.status in ('recibida', 'cancelada')
        rec.state = 'done' if done else 'current'
        for key in ('ejecucion', 'cierre', 'costo'):
            by[key].state = 'skip'
        flow.where, flow.finished = 'recursos', done
        _label, _m, who, nxt = sc.info('purchase', record.status)
        flow.pending = [(nxt, who)] if nxt else []
        flow.ending = ('Termina cuando el almacén recibe todo: cada entrada queda ligada a esta OC con su folio MOV-.'
                       if not done else 'Terminó: ' + sc.info('purchase', record.status)[0].lower() + '.')
    else:
        # Servicio externo, bloqueo, reserva, movimiento sin OT
        maker = {'external_service': doc_external, 'lockout': doc_lockout, 'reservation': doc_reservation,
                 'movement': doc_movement}.get(entity)
        org.state, org.note = 'skip', 'Sin OT de origen.'
        ot.state, ot.note = 'skip', 'No está ligado a una OT.'
        rec = by['recursos']
        if maker:
            rec.docs.append(maker(record))
        rec.state = 'current' if rec.docs and rec.docs[0].is_open else 'done'
        for key in ('ejecucion', 'cierre', 'costo'):
            by[key].state = 'skip'
        flow.where = 'recursos'
        flow.finished = rec.state == 'done'
        if entity == 'external_service':
            flow.ending = ('Al finalizar el servicio, SAMI genera la OT que lo registra en el historial del equipo y su '
                           'costo entra al reporte de costos.')
        else:
            flow.ending = 'Documento suelto: no forma parte de una OT.'


def _close_without_order(flow, by, note):
    by['ot'].state, by['ot'].note = 'skip', note
    for key in ('recursos', 'ejecucion', 'cierre', 'costo'):
        by[key].state = 'skip'
    flow.finished = True


# ---------------------------------------------------------------------------------------------------------
# Buscar cualquier documento por su código
# ---------------------------------------------------------------------------------------------------------
SEARCHABLE = [('work_order', 'work_order'), ('incident', 'incident'), ('line_stop', 'line_stop'),
              ('purchase_order', 'purchase'), ('external_service', 'external_service'), ('lockout', 'lockout'),
              ('reservation', 'reservation'), ('movement', 'movement'), ('failure_analysis', 'failure_analysis')]


def find_by_code(code):
    """(entidad, registro) del documento con ese código (sin distinguir mayúsculas), o (None, None)."""
    from sqlalchemy import func
    from app.core.record_codes import SPECS
    code = (code or '').strip()
    if not code:
        return None, None
    for kind, entity in SEARCHABLE:
        spec = SPECS.get(kind)
        if not spec:
            continue
        try:
            row = spec.cls.query.filter(func.lower(spec.column()) == code.lower()).first()
        except Exception:   # noqa: BLE001
            continue
        if row is not None:
            return entity, row
    return None, None


def load(entity, record_id):
    from app.core.record_codes import SPECS
    kind = ENTITY_KINDS.get(entity)
    if not kind or kind not in SPECS:
        return None
    return db.session.get(SPECS[kind].cls, record_id)


def install(app):
    from flask_login import current_user

    def doc_flow_build(entity, record):
        try:
            return build(entity, record, current_user if current_user.is_authenticated else None)
        except Exception as exc:   # noqa: BLE001 - el panel nunca debe tumbar la ficha
            app.logger.warning('doc_flow %s %s: %s', entity, getattr(record, 'id', None), exc)
            return None

    app.jinja_env.globals['doc_flow_build'] = doc_flow_build
    app.jinja_env.globals['doc_flow_stage_states'] = STAGE_STATES
