"""Construcción de los reportes informativos (datos + maquetación)."""
from collections import Counter, OrderedDict, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import db
from app.blueprints.informes.builders import Report
from app.services.costs import RUBROS, TYPE_LABELS, period_costs, service_conversion
from app.services.money import D, Total, base_code, fmt, to_base

STATUS_WO = {'open': 'Abierta', 'assigned': 'Asignada', 'in_progress': 'En proceso', 'completed': 'Completada',
             'closed': 'Cerrada', 'cancelled': 'Cancelada'}


def _dt(value):
    return datetime.combine(value, datetime.min.time()) if value else None


def _end(value):
    return datetime.combine(value, datetime.max.time()) if value else None


def _in(when, f, t):
    if when is None:
        return False
    d = when.date() if isinstance(when, datetime) else when
    return (f is None or d >= f) and (t is None or d <= t)


def _hours(a, b):
    if not a or not b:
        return None
    return max((b - a).total_seconds() / 3600.0, 0)


def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else 0


def _f(value):
    return float(round(value, 2)) if value is not None else 0.0


def _orders(f, t, equipment_id=None):
    from app.models.work_order import WorkOrder
    q = WorkOrder.query
    if equipment_id:
        q = q.filter(WorkOrder.equipment_id == equipment_id)
    if f:
        q = q.filter(WorkOrder.created_at >= _dt(f))
    if t:
        q = q.filter(WorkOrder.created_at <= _end(t))
    return q.all()


def _eq_label(eq):
    return f'{eq.code} - {eq.name}' if eq else 'Sin equipo'


def _money_notes(sheet, total, label='Total'):
    if total.missing:
        sheet.note(f'⚠ {label}: hay montos SIN tasa de cambio que NO se sumaron: {total.note()}. '
                   f'Registra la tasa en Configuración › Monedas para incluirlos.', warn=True)
    elif total.approximate:
        sheet.note(f'{label}: {total.approximate} monto(s) usaron la tasa más cercana disponible (aproximada).')


def _preventive_compliance(f, t, equipment_id=None):
    """Ejecuciones con fecha programada conocida y si fueron a tiempo (tolerancia del grupo)."""
    from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
    q = ScheduleHistory.query.join(PreventiveSchedule).filter(ScheduleHistory.notes.like('Ejecución registrada%'))
    if equipment_id:
        q = q.filter(PreventiveSchedule.equipment_id == equipment_id)
    rows = []
    for h in q.all():
        executed = h.new_last_execution_date
        if not _in(executed, f, t) or not h.old_next_date:
            continue
        sched = h.schedule
        tol = sched.group.tolerance_days if sched and sched.group and sched.group.tolerance_days is not None else 2
        on_time = executed.date() <= (h.old_next_date.date() + timedelta(days=tol))
        rows.append((sched, executed, h.old_next_date, on_time))
    return rows


# ---------------------------------------------------------------------------
def report_summary(f, t, equipment_id=None, area_id=None):
    from app.blueprints.incidents.models import Incident
    from app.blueprints.safety.models import SafetyLockout
    rep = Report('Resumen general de mantenimiento', f, t)
    sh = rep.sheet('Resumen')
    orders = _orders(f, t, equipment_id)
    active = [o for o in orders if o.status != 'cancelled']
    closed = [o for o in active if o.status in ('completed', 'closed')]
    open_ = [o for o in active if o.status in ('open', 'assigned', 'in_progress')]
    prev = [o for o in active if o.work_type == 'preventive']
    corr = [o for o in active if o.work_type != 'preventive']
    compliance = _preventive_compliance(f, t, equipment_id)
    comp_pct = (sum(1 for c in compliance if c[3]) / len(compliance)) if compliance else 0
    mttr = _avg(_hours(o.start_date, o.completion_date) for o in corr if o.completion_date)
    downtime = sum(D(o.downtime_hours, Decimal(0)) for o in active)
    inc_q = Incident.query.filter(Incident.status.in_(('new', 'review')))
    if equipment_id:
        inc_q = inc_q.filter(Incident.equipment_id == equipment_id)
    lock_q = SafetyLockout.query
    if f:
        lock_q = lock_q.filter(SafetyLockout.applied_at >= _dt(f))
    if t:
        lock_q = lock_q.filter(SafetyLockout.applied_at <= _end(t))
    if equipment_id:
        lock_q = lock_q.filter(SafetyLockout.equipment_id == equipment_id)
    costs = period_costs(f, t, equipment_id)
    sh.kpis([
        ('OTs creadas', len(active), 'int'), ('OTs cerradas', len(closed), 'int'),
        ('OTs abiertas', len(open_), 'int'), ('% preventivo', (len(prev) / len(active)) if active else 0, 'pct'),
        ('Cumplimiento preventivo', comp_pct, 'pct'), ('MTTR correctivo (h)', mttr, 'hours'),
        ('Horas de paro', float(downtime), 'hours'), ('Incidencias abiertas', inc_q.count(), 'int'),
        ('Bloqueos LOTO', lock_q.count(), 'int'), (f'Costo total ({rep.base})', _f(costs.total.amount), 'money'),
    ])
    _money_notes(sh, costs.total, 'Costo total')
    top = sorted(costs.by_equipment.items(), key=lambda kv: kv[1]['total'].amount, reverse=True)[:10]
    sh.table('Top 10 equipos por costo', ['Equipo', f'Costo ({rep.base})', 'OTs/servicios'],
             [(k, _f(v['total'].amount), v['total'].count) for k, v in top], money=(1,), ints=(2,))
    by_status = Counter(STATUS_WO.get(o.status, o.status) for o in orders)
    sh.table('Órdenes por estado', ['Estado', 'Cantidad'], sorted(by_status.items(), key=lambda x: -x[1]), ints=(1,))
    months = OrderedDict()
    for o in active:
        key = o.created_at.strftime('%Y-%m') if o.created_at else 'Sin fecha'
        m = months.setdefault(key, {'corr': 0, 'prev': 0, 'h': Decimal(0)})
        m['prev' if o.work_type == 'preventive' else 'corr'] += 1
        m['h'] += D(o.downtime_hours, Decimal(0))
    sh.table('Por mes', ['Mes', 'Correctivas', 'Preventivas', 'Horas de paro', f'Costo ({rep.base})'],
             [(k, v['corr'], v['prev'], float(v['h']), _f(costs.by_month.get(k, Total(rep.base)).amount))
              for k, v in sorted(months.items())], ints=(1, 2), hours=(3,), money=(4,))
    return rep


def report_costs(f, t, equipment_id=None, area_id=None):
    rep = Report('Costos de mantenimiento', f, t, 'Todos los montos convertidos a la moneda base con la tasa de '
                                                    'su fecha; los que no tienen tasa se listan aparte.')
    costs = period_costs(f, t, equipment_id)
    sh = rep.sheet('Resumen')
    sh.kpis([(f'Costo total ({rep.base})', _f(costs.total.amount), 'money')] +
            [(label, _f(costs.by_rubro[key].amount), 'money') for key, label in RUBROS.items()])
    _money_notes(sh, costs.total, 'Costo total')
    total = costs.total.amount or Decimal(1)
    sh.table('Por rubro', ['Rubro', f'Monto ({rep.base})', '% del total', 'Documentos'],
             [(label, _f(costs.by_rubro[k].amount), float(costs.by_rubro[k].amount / total) if costs.total.amount else 0,
               costs.by_rubro[k].count) for k, label in RUBROS.items()], money=(1,), pct=(2,), ints=(3,))
    from app.services.costs import type_comparison
    sh.table('Preventivo vs correctivo', ['Tipo', 'OTs', f'Costo ({rep.base})', 'Promedio por OT', 'Costo de paro',
                                          '% del costo que fue paro', 'Horas hombre prom.', 'Horas de paro'],
             [(r['label'], r['orders'], r['total'], r['avg'], r['downtime'], r['downtime_share'], r['avg_hours'],
               r['downtime_hours']) for r in type_comparison(costs)],
             ints=(1,), money=(2, 3, 4), pct=(5,), hours=(6, 7))
    sh.table('Por tipo de trabajo', ['Tipo', f'Monto ({rep.base})'],
             [(TYPE_LABELS.get(k, k), _f(v.amount)) for k, v in costs.by_type.items()], money=(1,))
    sh.table('Por mes', ['Mes', f'Monto ({rep.base})'],
             [(k, _f(v.amount)) for k, v in sorted(costs.by_month.items())], money=(1,))
    sh.table('Por equipo', ['Equipo'] + [label for label in RUBROS.values()] + ['Total'],
             [[k] + [_f(v['rubros'][r].amount) for r in RUBROS] + [_f(v['total'].amount)]
              for k, v in sorted(costs.by_equipment.items(), key=lambda kv: -kv[1]['total'].amount)],
             money=tuple(range(1, len(RUBROS) + 2)), max_rows=60)
    sh.table('Tasas de cambio utilizadas', ['Moneda', 'Fecha de la tasa', 'Tasa a ' + rep.base, 'Método'],
             [(code, when or '—', float(rate) if rate else None, method)
              for (code, when, method), rate in sorted(costs.rates.items())])
    missing = costs.total.missing
    if missing:
        sh.table('⚠ Montos sin tasa de cambio (NO incluidos en los totales)', ['Referencia', 'Moneda', 'Monto original'],
                 [(ref, code, float(value)) for value, code, ref in missing])
    det = rep.sheet('Detalle')
    lines = []
    for oc in costs.orders:
        for line in oc.lines:
            c = line.conversion
            lines.append((oc.order.number, _eq_label(oc.order.equipment), RUBROS[line.rubro], line.description,
                          c.from_code, float(c.original), float(c.rate) if c.rate else None,
                          _f(c.amount) if c.ok else None, c.label))
    for svc, c in costs.services_without_order:
        lines.append((svc.code, _eq_label(svc.equipment), RUBROS['external'], f'{svc.title} (sin OT)', c.from_code,
                      float(c.original), float(c.rate) if c.rate else None, _f(c.amount) if c.ok else None, c.label))
    det.table('Movimientos de costo', ['Documento', 'Equipo', 'Rubro', 'Concepto', 'Moneda', 'Monto original',
                                       'Tasa', f'Monto ({rep.base})', 'Tasa usada'], lines, money=(7,), max_rows=500)
    return rep


def report_work_orders(f, t, equipment_id=None, area_id=None):
    rep = Report('Órdenes de trabajo', f, t)
    sh = rep.sheet('Resumen')
    orders = _orders(f, t, equipment_id)
    active = [o for o in orders if o.status != 'cancelled']
    resp = [_hours(o.created_at, o.start_date) for o in active if o.start_date]
    close = [_hours(o.created_at, o.completion_date) for o in active if o.completion_date]
    sh.kpis([('Total', len(orders), 'int'), ('Canceladas', len(orders) - len(active), 'int'),
             ('Respuesta prom. (h)', _avg(resp), 'hours'), ('Cierre prom. (h)', _avg(close), 'hours')])
    sh.table('Por estado', ['Estado', 'Cantidad'],
             sorted(Counter(STATUS_WO.get(o.status, o.status) for o in orders).items(), key=lambda x: -x[1]), ints=(1,))
    sh.table('Por tipo', ['Tipo', 'Cantidad'],
             sorted(Counter('Preventiva' if o.work_type == 'preventive' else 'Correctiva' for o in orders).items()),
             ints=(1,))
    tech = defaultdict(lambda: [0, 0, []])
    for o in active:
        name = (o.assigned_to.full_name or o.assigned_to.username) if o.assigned_to else 'Sin asignar'
        tech[name][0] += 1
        if o.status in ('completed', 'closed'):
            tech[name][1] += 1
        tech[name][2].append(_hours(o.start_date, o.completion_date))
    sh.table('Por técnico', ['Técnico', 'Asignadas', 'Terminadas', 'Horas prom. de ejecución'],
             [(k, v[0], v[1], _avg(v[2])) for k, v in sorted(tech.items(), key=lambda kv: -kv[1][0])],
             ints=(1, 2), hours=(3,))
    det = rep.sheet('Listado')
    det.table('Órdenes', ['Número', 'Fecha', 'Tipo', 'Estado', 'Equipo', 'Técnico', 'Horas de paro', 'Descripción'],
              [(o.number, o.created_at.strftime('%d/%m/%Y') if o.created_at else '',
                'Preventiva' if o.work_type == 'preventive' else 'Correctiva', STATUS_WO.get(o.status, o.status),
                _eq_label(o.equipment), (o.assigned_to.username if o.assigned_to else ''),
                float(o.downtime_hours or 0), (o.problem_description or '').splitlines()[0][:90] if o.problem_description else '')
               for o in sorted(orders, key=lambda x: x.created_at or datetime.min, reverse=True)],
              hours=(6,), max_rows=500)
    return rep


def report_preventive(f, t, equipment_id=None, area_id=None):
    from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
    from app.services import schedule_service
    rep = Report('Mantenimiento preventivo', f, t)
    sh = rep.sheet('Resumen')
    compliance = _preventive_compliance(f, t, equipment_id)
    schedules = schedule_service.active_schedules_query().all()
    if equipment_id:
        schedules = [s for s in schedules if s.equipment_id == equipment_id]
    today = date.today()
    overdue = [s for s in schedules if s.next_due_date.date() < today]
    next30 = [s for s in schedules if today <= s.next_due_date.date() <= today + timedelta(days=30)]
    resched = ScheduleHistory.query.filter(ScheduleHistory.notes.like('Reprogramado%'))
    resched = [h for h in resched.all() if _in(h.changed_at, f, t) and
               (not equipment_id or (h.schedule and h.schedule.equipment_id == equipment_id))]
    on_time = sum(1 for c in compliance if c[3])
    sh.kpis([('Programas activos', len(schedules), 'int'), ('Ejecuciones (con fecha)', len(compliance), 'int'),
             ('A tiempo', on_time, 'int'), ('Cumplimiento', (on_time / len(compliance)) if compliance else 0, 'pct'),
             ('Vencidos hoy', len(overdue), 'int'), ('Próximos 30 días', len(next30), 'int'),
             ('Reprogramaciones', len(resched), 'int')])
    by_group = defaultdict(lambda: [0, 0])
    by_eq = defaultdict(lambda: [0, 0])
    for sched, _, _, ok in compliance:
        g = sched.group.name if sched and sched.group else '—'
        e = _eq_label(sched.equipment if sched else None)
        for bucket in (by_group[g], by_eq[e]):
            bucket[0] += 1
            bucket[1] += 1 if ok else 0
    sh.table('Cumplimiento por grupo', ['Grupo', 'Ejecuciones', 'A tiempo', '%'],
             [(k, v[0], v[1], v[1] / v[0] if v[0] else 0) for k, v in sorted(by_group.items())], ints=(1, 2), pct=(3,))
    sh.table('Cumplimiento por equipo', ['Equipo', 'Ejecuciones', 'A tiempo', '%'],
             [(k, v[0], v[1], v[1] / v[0] if v[0] else 0) for k, v in sorted(by_eq.items())], ints=(1, 2), pct=(3,),
             max_rows=60)
    sh.table('Vencidos', ['Equipo', 'Grupo', 'Fecha programada', 'Días de atraso'],
             [(_eq_label(s.equipment), s.group.name, s.next_due_date.strftime('%d/%m/%Y'),
               (today - s.next_due_date.date()).days) for s in sorted(overdue, key=lambda s: s.next_due_date)],
             ints=(3,), max_rows=100)
    sh.table('Próximos 30 días', ['Equipo', 'Grupo', 'Fecha programada'],
             [(_eq_label(s.equipment), s.group.name, s.next_due_date.strftime('%d/%m/%Y'))
              for s in sorted(next30, key=lambda s: s.next_due_date)], max_rows=100)
    det = rep.sheet('Reprogramaciones')
    det.table('Reprogramaciones del periodo', ['Fecha', 'Equipo', 'Grupo', 'De', 'A', 'Usuario', 'Motivo'],
              [(h.changed_at.strftime('%d/%m/%Y'), _eq_label(h.schedule.equipment if h.schedule else None),
                h.schedule.group.name if h.schedule and h.schedule.group else '',
                h.old_next_date.strftime('%d/%m/%Y') if h.old_next_date else '',
                h.new_next_date.strftime('%d/%m/%Y') if h.new_next_date else '', h.changed_by_name, h.notes)
               for h in resched], max_rows=500)
    return rep


def report_external(f, t, equipment_id=None, area_id=None):
    from app.blueprints.external_services.models import ExternalService
    rep = Report('Servicios externos', f, t)
    q = ExternalService.query.filter(ExternalService.is_deleted.is_(False))
    if equipment_id:
        q = q.filter(ExternalService.equipment_id == equipment_id)
    services = [s for s in q.all() if _in(s.start_date or s.end_date or s.created_at, f, t)]
    total = Total(rep.base)
    rows = []
    by_provider = defaultdict(lambda: Total(rep.base))
    by_eq = defaultdict(lambda: Total(rep.base))
    for s in services:
        c = service_conversion(s)
        total.add(c, s.code)
        by_provider[s.provider_name or 'Sin proveedor'].add(c, s.code)
        by_eq[_eq_label(s.equipment)].add(c, s.code)
        rows.append((s.code, s.title, s.provider_name or '', _eq_label(s.equipment),
                     s.start_date.strftime('%d/%m/%Y') if s.start_date else '', s.status,
                     c.from_code, float(c.original), float(c.rate) if c.rate else None,
                     _f(c.amount) if c.ok else None, c.label, s.work_order.number if s.work_order else 'Sin OT'))
    sh = rep.sheet('Resumen')
    linked = sum(1 for s in services if s.work_order_id)
    sh.kpis([('Servicios', len(services), 'int'), (f'Monto total ({rep.base})', _f(total.amount), 'money'),
             ('Con OT vinculada', linked, 'int'), ('Sin OT', len(services) - linked, 'int')])
    _money_notes(sh, total)
    sh.table('Por proveedor', ['Proveedor', 'Servicios', f'Monto ({rep.base})'],
             [(k, v.count + len(v.missing), _f(v.amount)) for k, v in sorted(by_provider.items(), key=lambda kv: -kv[1].amount)],
             ints=(1,), money=(2,))
    sh.table('Por equipo', ['Equipo', 'Servicios', f'Monto ({rep.base})'],
             [(k, v.count + len(v.missing), _f(v.amount)) for k, v in sorted(by_eq.items(), key=lambda kv: -kv[1].amount)],
             ints=(1,), money=(2,))
    det = rep.sheet('Detalle')
    det.table('Servicios', ['Código', 'Título', 'Proveedor', 'Equipo', 'Inicio', 'Estado', 'Moneda', 'Monto original',
                            'Tasa', f'Monto ({rep.base})', 'Tasa usada', 'OT'], rows, money=(9,), max_rows=500)
    return rep


def report_inventory(f, t, equipment_id=None, area_id=None):
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.services.costs import _part_price, consumption_conversion
    rep = Report('Inventario y consumos', f, t, 'Valor del inventario con la tasa de hoy; consumos con la tasa de su fecha.')
    parts = SparePart.query.filter_by(is_active=True).all()
    value = Total(rep.base)
    inv_rows, low = [], []
    for p in parts:
        stocks = InventoryStock.query.filter_by(spare_part_id=p.id).all()
        qty = sum(D(s.current_stock, Decimal(0)) for s in stocks)
        minimum = sum(D(s.minimum_stock, Decimal(0)) for s in stocks)
        price = _part_price(p) or Decimal(0)
        c = to_base(qty * price, p.currency_code)
        value.add(c, p.code)
        inv_rows.append((p.code, p.name, 'Consumible' if p.item_type == 'consumable' else 'Refacción', float(qty),
                         p.unit or '', p.currency_code or rep.base, float(price), _f(c.amount) if c.ok else None))
        if minimum and qty <= minimum:
            low.append((p.code, p.name, float(qty), float(minimum), p.unit or ''))
    rec_q = ConsumptionRecord.query
    if f:
        rec_q = rec_q.filter(ConsumptionRecord.created_at >= _dt(f))
    if t:
        rec_q = rec_q.filter(ConsumptionRecord.created_at <= _end(t))
    if equipment_id:
        rec_q = rec_q.filter(ConsumptionRecord.equipment_id == equipment_id)
    consumed = Total(rep.base)
    by_part = defaultdict(lambda: [Decimal(0), Total(rep.base), ''])
    for r in rec_q.all():
        c = consumption_conversion(r)
        consumed.add(c, f'consumo {r.id}')
        key = f'{r.spare_part.code} - {r.spare_part.name}' if r.spare_part else str(r.spare_part_id)
        by_part[key][0] += D(r.quantity, Decimal(0))
        by_part[key][1].add(c)
        by_part[key][2] = r.spare_part.unit if r.spare_part else ''
    sh = rep.sheet('Resumen')
    sh.kpis([('Artículos activos', len(parts), 'int'), (f'Valor del inventario ({rep.base})', _f(value.amount), 'money'),
             ('Bajo mínimo', len(low), 'int'), (f'Consumido en el periodo ({rep.base})', _f(consumed.amount), 'money')])
    _money_notes(sh, value, 'Valor del inventario')
    _money_notes(sh, consumed, 'Consumos')
    sh.table('Consumos del periodo por artículo', ['Artículo', 'Cantidad', 'Unidad', f'Costo ({rep.base})'],
             [(k, float(v[0]), v[2], _f(v[1].amount)) for k, v in sorted(by_part.items(), key=lambda kv: -kv[1][1].amount)],
             money=(3,), max_rows=40)
    sh.table('Artículos en o bajo mínimo', ['Código', 'Artículo', 'Existencia', 'Mínimo', 'Unidad'], low, max_rows=100)
    det = rep.sheet('Existencias')
    det.table('Existencias valorizadas', ['Código', 'Artículo', 'Tipo', 'Existencia', 'Unidad', 'Moneda del precio',
                                          'Precio unitario', f'Valor ({rep.base})'], inv_rows, money=(7,), max_rows=1000)
    return rep


def report_incidents(f, t, equipment_id=None, area_id=None):
    from app.blueprints.incidents.models import PRIORITIES, STATUSES, Incident
    from app.blueprints.line_stops.models import LineStop
    rep = Report('Incidencias y paros de línea', f, t)
    q = Incident.query
    if equipment_id:
        q = q.filter(Incident.equipment_id == equipment_id)
    incidents = [i for i in q.all() if _in(i.created_at, f, t)]
    stops_q = LineStop.query
    if area_id:
        stops_q = stops_q.filter(LineStop.area_id == area_id)
    stops = [s for s in stops_q.all() if _in(s.started_at, f, t)]
    hours = [D(s.downtime_hours, Decimal(0)) or Decimal((s.total_duration_seconds or 0) / 3600) for s in stops]
    sh = rep.sheet('Resumen')
    sh.kpis([('Incidencias', len(incidents), 'int'),
             ('Abiertas', sum(1 for i in incidents if i.is_open), 'int'),
             ('Convertidas a OT', sum(1 for i in incidents if i.status == 'converted'), 'int'),
             ('Paros de línea', len(stops), 'int'), ('Horas de paro de línea', float(sum(hours)), 'hours')])
    sh.table('Incidencias por estado', ['Estado', 'Cantidad'],
             [(STATUSES.get(k, (k,))[0], v) for k, v in Counter(i.status for i in incidents).most_common()], ints=(1,))
    sh.table('Incidencias por prioridad', ['Prioridad', 'Cantidad'],
             [(PRIORITIES.get(k, (k,))[0], v) for k, v in Counter(i.priority for i in incidents).most_common()], ints=(1,))
    sh.table('Incidencias por categoría', ['Categoría', 'Cantidad'],
             Counter(i.category or 'Otro' for i in incidents).most_common(), ints=(1,))
    by_area = defaultdict(lambda: [0, Decimal(0)])
    for s, h in zip(stops, hours):
        by_area[s.area or 'Sin área'][0] += 1
        by_area[s.area or 'Sin área'][1] += h
    sh.table('Paros de línea por área', ['Área', 'Paros', 'Horas', 'Horas promedio'],
             [(k, v[0], float(v[1]), float(v[1] / v[0]) if v[0] else 0)
              for k, v in sorted(by_area.items(), key=lambda kv: -kv[1][1])], ints=(1,), hours=(2, 3))
    status_ls = Counter(getattr(s.status, 'value', s.status) for s in stops)
    sh.table('Paros por estado', ['Estado', 'Cantidad'], status_ls.most_common(), ints=(1,))
    return rep


REPORTS = OrderedDict([
    ('resumen', ('Resumen general de mantenimiento', 'fa-tachometer-alt',
                 'KPIs del periodo, top 10 equipos por costo, órdenes por estado y por mes.', report_summary, False)),
    ('costos', ('Costos de mantenimiento', 'fa-coins',
                'Por rubro, equipo, preventivo vs correctivo y mes en moneda base; tasas de cambio usadas y montos sin tasa.', report_costs, False)),
    ('ordenes', ('Órdenes de trabajo', 'fa-clipboard-list',
                 'Conteos por estado, tipo y técnico; tiempos de respuesta y cierre; listado.', report_work_orders, False)),
    ('preventivos', ('Mantenimiento preventivo', 'fa-calendar-check',
                     'Cumplimiento por grupo y equipo, vencidos, próximos 30 días y reprogramaciones.', report_preventive, False)),
    ('externos', ('Servicios externos', 'fa-truck',
                  'Por proveedor y equipo, monto original y en moneda base, vínculo con OT.', report_external, False)),
    ('inventario', ('Inventario y consumos', 'fa-boxes',
                    'Valor del inventario, consumos valuados y artículos bajo mínimo.', report_inventory, False)),
    ('incidencias', ('Incidencias y paros de línea', 'fa-exclamation-triangle',
                     'Incidencias por estado/prioridad/categoría y paros de línea por área.', report_incidents, True)),
])
