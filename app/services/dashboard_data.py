"""Datos del tablero: lo que hay que atender, mapa de planta, agenda, flujo de trabajo e indicadores."""
from datetime import datetime, timedelta

from app import db
from app.blueprints.metodo import services as S

OPEN = S.OPEN_WO
SEVERITY = {'stop': 4, 'late': 3, 'work': 2, 'plan': 1, 'ok': 0}
STATE_LABEL = {'stop': 'Emergencia o urgencia', 'late': 'Trabajo vencido', 'work': 'Con orden abierta',
               'plan': 'Preventivo vencido', 'ok': 'Sin pendientes'}


def _local_today():
    try:
        from app.utils import localize_datetime
        return localize_datetime(datetime.utcnow()).date()
    except Exception:
        return datetime.now().date()


def build(user):
    from app.blueprints.incidents.models import Incident
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    from app.blueprints.safety.models import SafetyLockout
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.models.equipment import Equipment
    from app.models.preventive_schedule import PreventiveSchedule
    from app.models.system import System
    from app.models.work_order import WorkOrder

    now, today = datetime.utcnow(), _local_today()
    can = user.can
    orders = WorkOrder.query.filter(WorkOrder.status != 'cancelled').all()
    equipment = Equipment.query.order_by(Equipment.code).all()
    schedules = PreventiveSchedule.query.filter(PreventiveSchedule.equipment_id.isnot(None)).all()
    systems = {s.id: s for s in System.query.all()}
    open_orders = [o for o in orders if o.status in OPEN]
    corrective = [o for o in open_orders if o.work_type != 'preventive']
    late = [o for o in open_orders if o.priority_due_at and o.priority_due_at < now]
    urgent = [o for o in open_orders if o.priority_level in ('P0', 'P1')]
    incidents = Incident.query.filter(Incident.status.in_(('new', 'review'))).all() if can('incidents', 'ver') else []
    stops = LineStop.query.filter(LineStop.status.in_((LineStopStatus.PENDING, LineStopStatus.CONFIRMED))).all() if can('line_stops', 'ver') else []
    locks = SafetyLockout.query.filter_by(status='applied').all() if can('safety', 'ver') else []

    # Agenda de 14 días
    def day(s):
        return s.next_due_date.date() if s.next_due_date else None
    overdue_plan = [s for s in schedules if day(s) and day(s) < today]
    agenda = []
    for i in range(14):
        d = today + timedelta(days=i)
        agenda.append({'date': d, 'count': sum(1 for s in schedules if day(s) == d), 'today': i == 0, 'weekend': d.weekday() >= 5})
    peak = max([a['count'] for a in agenda] or [0]) or 1
    for a in agenda:
        a['h'] = int(100 * a['count'] / peak)

    # Mapa de planta
    by_eq, plan_eq = {}, {s.equipment_id for s in overdue_plan}
    for o in corrective:
        by_eq.setdefault(o.equipment_id, []).append(o)
    tiles = {}
    for e in equipment:
        mine = by_eq.get(e.id, [])
        state = 'ok'
        if any(o.priority_level in ('P0', 'P1') for o in mine):
            state = 'stop'
        elif any(o.priority_due_at and o.priority_due_at < now for o in mine):
            state = 'late'
        elif mine:
            state = 'work'
        elif e.id in plan_eq:
            state = 'plan'
        system = systems.get(e.system_id)
        tiles.setdefault(system.name if system else 'Sin sistema', []).append(
            {'id': e.id, 'code': e.code, 'name': e.name, 'state': state, 'crit': e.criticality, 'open': len(mine)})
    plant = [{'name': k, 'tiles': sorted(v, key=lambda t: (-SEVERITY[t['state']], t['code'] or '')),
              'bad': sum(1 for t in v if t['state'] != 'ok')} for k, v in tiles.items()]
    plant.sort(key=lambda p: (-p['bad'], p['name']))
    counts = {k: sum(1 for p in plant for t in p['tiles'] if t['state'] == k) for k in SEVERITY}

    # Flujo del trabajo
    month = datetime(now.year, now.month, 1)
    flow = [
        {'label': 'Avisos', 'n': len(incidents), 'ep': 'incidents.index', 'mod': 'incidents'},
        {'label': 'Sin prioridad', 'n': sum(1 for o in corrective if not o.priority_level), 'ep': 'metodo.priorities', 'mod': 'metodo', 'warn': True},
        {'label': 'Por asignar', 'n': sum(1 for o in open_orders if not o.assigned_to_id), 'ep': 'work_orders.list_orders', 'mod': 'work_orders', 'args': {'status': 'open'}, 'warn': True},
        {'label': 'En curso', 'n': sum(1 for o in open_orders if o.status == 'in_progress'), 'ep': 'work_orders.list_orders', 'mod': 'work_orders', 'args': {'status': 'in_progress'}},
        {'label': 'Por cerrar', 'n': sum(1 for o in orders if o.status == 'completed'), 'ep': 'work_orders.list_orders', 'mod': 'work_orders', 'args': {'status': 'completed'}, 'warn': True},
        {'label': 'Cerradas del mes', 'n': sum(1 for o in orders if o.status == 'closed' and o.closed_at and o.closed_at >= month), 'ep': 'work_orders.list_orders', 'mod': 'work_orders', 'args': {'status': 'closed'}},
    ]
    levels = [{'code': k, 'label': v[0], 'color': v[1], 'n': sum(1 for o in corrective if o.priority_level == k)} for k, v in S.LEVELS.items()]
    top = max([x['n'] for x in levels] or [0]) or 1
    for x in levels:
        x['w'] = int(100 * x['n'] / top)

    # Indicadores: mes actual contra objetivo y seis meses de tendencia
    series, y, m = [], now.year, now.month
    for _ in range(6):
        series.insert(0, ((y, m), S.kpis(*S.month_range(y, m), with_costs=False, orders=orders, equipment=equipment)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    target = S.targets()
    cur, prev = series[-1][1], series[-2][1]
    cards = []
    for key, label, unit, lower, ep in (('availability', 'Disponibilidad', '%', False, None), ('mttr', 'Tiempo medio de reparación', 'h', True, None),
                                        ('compliance', 'Cumplimiento', '%', False, None), ('imc', 'Trabajo correctivo', '%', True, None)):
        values = [k[key] for _, k in series]
        v, goal = cur[key], target[key]
        cards.append({'label': label, 'value': v, 'unit': unit, 'prev': prev[key], 'goal': goal, 'lower': lower,
                      'ok': None if v is None else (v <= goal if lower else v >= goal), 'spark': _spark(values) if v is not None else None})

    people = {}
    for o in open_orders:
        if o.assigned_to:
            p = people.setdefault(o.assigned_to_id, {'name': o.assigned_to.full_name if getattr(o.assigned_to, 'full_name', None) else o.assigned_to.username, 'n': 0, 'late': 0})
            p['n'] += 1
            p['late'] += 1 if o in late else 0
    people = sorted(people.values(), key=lambda p: -p['n'])[:8]
    maxp = max([p['n'] for p in people] or [1])
    for p in people:
        p['w'] = int(100 * p['n'] / maxp)

    low = []
    if can('spare_parts', 'ver'):
        sums = {}
        for st in InventoryStock.query.all():
            cur_s, min_s = sums.get(st.spare_part_id, (0, 0))
            sums[st.spare_part_id] = (cur_s + st.current_stock_float, min_s + st.minimum_stock_float)
        ids = [i for i, (c, mn) in sums.items() if mn > 0 and c <= mn]
        if ids:
            for part in SparePart.query.filter(SparePart.id.in_(ids), SparePart.is_active.is_(True)).all():
                low.append({'id': part.id, 'code': part.code, 'name': part.name, 'cls': part.stock_class, 'stock': sums[part.id][0], 'min': sums[part.id][1]})
        low.sort(key=lambda x: ({'A': 0, 'B': 1, 'C': 2}.get(x['cls'], 3), x['stock']))

    attention = []
    if stops:
        attention.append(('danger', 'fa-stop-circle', len(stops), 'paros de línea activos', 'line_stops.list_stops', {}))
    if urgent:
        attention.append(('danger', 'fa-bolt', len(urgent), 'órdenes de emergencia o urgentes', 'metodo.priorities', {}))
    if late:
        attention.append(('warning', 'fa-clock', len(late), 'órdenes vencidas', 'metodo.priorities', {}))
    if overdue_plan:
        attention.append(('warning', 'fa-calendar-xmark', len(overdue_plan), 'preventivos vencidos', 'preventive.dashboard', {}))
    if incidents:
        attention.append(('info', 'fa-bullhorn', len(incidents), 'avisos por atender', 'incidents.index', {}))
    if locks:
        attention.append(('info', 'fa-lock', len(locks), 'bloqueos de energía activos', 'safety.lockouts', {'status': 'applied'}))
    if low:
        attention.append(('warning', 'fa-box-open', len(low), 'refacciones en el mínimo', 'spare_parts.inventory', {}))
    attention = [dict(zip(('color', 'icon', 'n', 'text', 'ep', 'args'), a)) for a in attention]

    mine = sorted([o for o in open_orders if o.assigned_to_id == user.id],
                  key=lambda o: (S.LEVEL_RANK.get(o.priority_level, 9), o.priority_due_at or datetime.max))
    return {'attention': attention, 'plant': plant, 'plant_counts': counts, 'state_label': STATE_LABEL, 'n_equipment': len(equipment),
            'agenda': agenda, 'overdue_plan': len(overdue_plan), 'upcoming': sorted([s for s in schedules if day(s) and day(s) >= today], key=lambda s: s.next_due_date)[:5],
            'flow': flow, 'levels': levels, 'cards': cards, 'people': people, 'low': low[:6], 'mine': mine[:8], 'late_ids': {o.id for o in late}, 'now': now,
            'levels_info': S.LEVELS, 'today': today, 'has_history': any(o.completion_date for o in orders)}


def _spark(values, w=120, h=34):
    pts = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(pts) < 2:
        return None
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = (hi - lo) or 1
    xy = [(4 + i * (w - 8) / (len(values) - 1), h - 5 - (v - lo) / span * (h - 10)) for i, v in pts]
    return {'line': ' '.join(f'{x:.1f},{y:.1f}' for x, y in xy), 'x': round(xy[-1][0], 1), 'y': round(xy[-1][1], 1)}
