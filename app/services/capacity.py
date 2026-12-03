"""Capacidad del personal y preventivos por horómetro.

Capacidad (por semana): horas disponibles de cada persona (``weekly_hours`` del usuario, 48 si no se indicó) contra
la carga asignada: las OTs abiertas a su nombre (horas estimadas) y los preventivos que vencen en la semana de las
gamas que tiene asignadas (duración estimada de la gama). Sirve para repartir el trabajo, no para medir a nadie.

Horómetro: una gama puede vencer además cada N horas de horómetro (``counter_interval_hours``). Cuando la lectura
del equipo alcanza la meta, el preventivo se adelanta a hoy (nunca se atrasa). Al ejecutarlo, la siguiente meta es la
lectura de ese momento + N.
"""
from datetime import date, datetime, timedelta

from app import db

DEFAULT_WEEKLY_HOURS = 48.0
DEFAULT_ORDER_HOURS = {'corrective': 2.0, 'preventive': 1.0}
OPEN_STATES = ('open', 'assigned', 'in_progress', 'pending', 'on_hold')


def week_bounds(day=None):
    day = day or date.today()
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=7)


def order_estimate(order):
    """(horas estimadas, de dónde salen) de una OT."""
    if order.estimated_hours:
        return float(order.estimated_hours), 'estimada'
    if order.preventive_schedule_id:
        from app.models.preventive_schedule import PreventiveSchedule
        sch = db.session.get(PreventiveSchedule, order.preventive_schedule_id)
        if sch and sch.group and sch.group.estimated_minutes:
            return sch.group.estimated_minutes / 60.0, 'gama'
    return DEFAULT_ORDER_HOURS.get(order.work_type, 2.0), 'supuesta'


def schedule_estimate(schedule):
    g = schedule.group
    return (g.estimated_minutes / 60.0, 'gama') if g and g.estimated_minutes else (DEFAULT_ORDER_HOURS['preventive'], 'supuesta')


def capacity(day=None):
    """Carga contra disponibilidad por persona en la semana de ``day``."""
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.services.schedule_service import active_schedules_query
    from app.models.preventive_schedule import PreventiveSchedule
    start, end = week_bounds(day)
    people = User.query.filter(User.is_active.is_(True), User.role.in_(('tecnico', 'technician', 'supervisor'))).order_by(User.full_name, User.username).all()
    rows = {u.id: {'user': u, 'available': float(u.weekly_hours or DEFAULT_WEEKLY_HOURS), 'orders': [], 'preventives': [], 'load': 0.0,
                   'assumed': 0} for u in people}
    for o in WorkOrder.query.filter(WorkOrder.status.in_(OPEN_STATES), WorkOrder.assigned_to_id.in_(list(rows) or [0])):
        hours, how = order_estimate(o)
        r = rows[o.assigned_to_id]
        r['orders'].append((o, hours, how))
        r['load'] += hours
        r['assumed'] += how == 'supuesta'
    unassigned = []
    for sch in active_schedules_query().filter(PreventiveSchedule.next_due_date < datetime.combine(end, datetime.min.time())):
        hours, how = schedule_estimate(sch)
        owner = sch.group.assigned_to_id if sch.group else None
        if owner in rows:
            rows[owner]['preventives'].append((sch, hours, how))
            rows[owner]['load'] += hours
            rows[owner]['assumed'] += how == 'supuesta'
        else:
            unassigned.append((sch, hours, how))
    out = []
    for r in rows.values():
        r['pct'] = round(100.0 * r['load'] / r['available'], 0) if r['available'] else None
        r['level'] = 'danger' if (r['pct'] or 0) > 100 else 'warning' if (r['pct'] or 0) > 85 else 'success'
        out.append(r)
    total_available = sum(r['available'] for r in out)
    total_load = sum(r['load'] for r in out) + sum(h for _, h, _ in unassigned)
    return {'start': start, 'end': end - timedelta(days=1), 'rows': out, 'unassigned': unassigned,
            'unassigned_hours': sum(h for _, h, _ in unassigned), 'available': total_available, 'load': total_load,
            'pct': round(100.0 * total_load / total_available, 0) if total_available else None}


# ---------------------------------------------------------------------------------------------------------
# Horómetro
# ---------------------------------------------------------------------------------------------------------
def reset_counter(schedule):
    """Tras ejecutar: la meta siguiente = lectura actual + intervalo de la gama."""
    g = schedule.group
    eq = schedule.equipment
    if not g or not g.counter_interval_hours or not eq or eq.last_counter_value is None:
        return
    schedule.last_counter_value = float(eq.last_counter_value)
    schedule.next_due_hours = float(eq.last_counter_value) + float(g.counter_interval_hours)


def counter_status(schedule):
    """None si la gama no es por horómetro; si lo es, {'target', 'current', 'left', 'due'}."""
    g = schedule.group
    eq = schedule.equipment
    if not g or not g.counter_interval_hours or not eq:
        return None
    current = eq.last_counter_value
    target = schedule.next_due_hours
    if target is None and current is not None:
        target = float(schedule.last_counter_value or eq.initial_counter_value or 0) + float(g.counter_interval_hours)
    left = (target - current) if (target is not None and current is not None) else None
    return {'target': target, 'current': current, 'left': left, 'due': left is not None and left <= 0}


def apply_counter_triggers(equipment, session=None):
    """Adelanta a hoy los preventivos por horómetro del equipo cuya meta ya se alcanzó. Devuelve los adelantados."""
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_schedule import PreventiveSchedule
    session = session or db.session
    moved = []
    if equipment is None or equipment.last_counter_value is None:
        return moved
    today = datetime.combine(date.today(), datetime.min.time())
    with session.no_autoflush:
        schedules = (session.query(PreventiveSchedule).join(FrequencyGroup, FrequencyGroup.id == PreventiveSchedule.group_id)
                     .filter(PreventiveSchedule.equipment_id == equipment.id, FrequencyGroup.is_active.is_(True),
                             FrequencyGroup.counter_interval_hours.isnot(None)).all())
        for sch in schedules:
            st = counter_status(sch)
            if st and st['due'] and sch.next_due_date and sch.next_due_date > today:
                sch.next_due_date = today
                if sch.next_due_hours is None:
                    sch.next_due_hours = st['target']
                moved.append(sch)
    return moved


def _on_flush(session, flush_context, instances):
    from app.models.equipment_reading import EquipmentReading
    for obj in list(session.new):
        if isinstance(obj, EquipmentReading):
            eq = obj.equipment
            if eq is None and obj.equipment_id:
                from app.models.equipment import Equipment
                with session.no_autoflush:
                    eq = session.get(Equipment, obj.equipment_id)
            try:
                apply_counter_triggers(eq, session)
            except Exception:   # noqa: BLE001 - nunca impide guardar la lectura
                pass


def install():
    from sqlalchemy import event
    if not event.contains(db.session.__class__, 'before_flush', _on_flush):
        event.listen(db.session.__class__, 'before_flush', _on_flush)


def counter_due():
    """Preventivos por horómetro cuya meta ya se alcanzó o está a menos de 10 % del intervalo."""
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import active_schedules_query
    out = []
    for sch in active_schedules_query().filter(FrequencyGroup.counter_interval_hours.isnot(None)):
        st = counter_status(sch)
        if st and st['left'] is not None and st['left'] <= 0.1 * float(sch.group.counter_interval_hours):
            out.append((sch, st))
    return sorted(out, key=lambda t: t[1]['left'])


# ---------------------------------------------------------------------------------------------------------
# A quién asignar: personas con permiso sobre órdenes, ordenadas por idoneidad
# ---------------------------------------------------------------------------------------------------------
def suggest_assignees(equipment_id=None, specialty=None, day=None):
    """[{'user', 'score', 'reasons', 'load_pct'}] de mayor a menor idoneidad.

    Cuenta: especialidad del usuario contra la del equipo o la OT, órdenes que ya atendió en ese equipo, órdenes del
    mismo tipo de trabajo y su carga de la semana (los más saturados bajan). Incluye a cualquiera con permiso de
    editar órdenes, no sólo a los roles «técnico» o «supervisor» (los perfiles propios o de LDAP también cuentan)."""
    from sqlalchemy import func
    from app.models.equipment import Equipment
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.services.masters import fold
    eq = db.session.get(Equipment, equipment_id) if equipment_id else None
    wanted = fold(specialty or (eq.recommended_specialty if eq is not None else '') or '')
    users = [u for u in User.query.filter(User.is_active.is_(True), User.deleted_at.is_(None)).all()
             if u.role in ('tecnico', 'supervisor', 'admin') or _can(u, 'work_orders', 'editar') or _can(u, 'work_orders', 'crear')]
    loads = {r['user'].id: r for r in capacity(day)['rows']}
    on_equipment = {}
    if eq is not None:
        for uid, n in (db.session.query(WorkOrder.assigned_to_id, func.count(WorkOrder.id))
                       .filter(WorkOrder.equipment_id == eq.id, WorkOrder.status.in_(('completed', 'closed')))
                       .group_by(WorkOrder.assigned_to_id)):
            on_equipment[uid] = n
    out = []
    for u in users:
        score, reasons = 0.0, []
        skills = fold(getattr(u, 'skills', '') or '')
        if wanted and skills and any(w and w in skills for w in wanted.split()):
            score += 3
            reasons.append('especialidad')
        n = on_equipment.get(u.id, 0)
        if n:
            score += min(6, 2 * n)
            reasons.append(f'{n} OT en este equipo')
        load = loads.get(u.id)
        pct = load['pct'] if load else None
        if pct is not None:
            score -= (pct or 0) / 25.0
            if pct > 85:
                reasons.append(f'carga {pct:.0f} %')
        if u.role == 'tecnico':
            score += 1
        out.append({'user': u, 'score': round(score, 1), 'reasons': reasons, 'load_pct': pct})
    return sorted(out, key=lambda r: (-r['score'], (r['user'].full_name or r['user'].username or '').lower()))


def _can(user, module, action):
    try:
        return bool(user.can(module, action))
    except Exception:   # noqa: BLE001
        return False
