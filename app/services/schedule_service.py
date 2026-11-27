"""Programación de mantenimiento preventivo POR EQUIPO dentro de un grupo.

Decisión (roadmap 2026, tarea "Análisis de estrategia de agrupación"):
el grupo (FrequencyGroup) es la plantilla — actividades, frecuencia, responsables,
documentos y seguridad — y cada equipo del grupo tiene su propio PreventiveSchedule.
Así la ejecución de un equipo no reprograma a los demás, pero se puede reprogramar
en bloque cuando se quiere mantener la agrupación.

Antes existía un único schedule por grupo (equipment_id = NULL). ``sync_group_schedules``
lo hereda a cada equipo la primera vez y lo marca como ``legacy``.
"""
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from app import db
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory

STATUS_PENDING = 'pending'
STATUS_REMOVED = 'removed'   # el equipo ya no pertenece al grupo
STATUS_LEGACY = 'legacy'     # schedule antiguo a nivel grupo, ya distribuido por equipo
INACTIVE_STATUSES = (STATUS_REMOVED, STATUS_LEGACY)


def _as_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()


def _midnight(value):
    return datetime.combine(_as_date(value), datetime.min.time())


def add_frequency(base, freq_type, freq_value):
    base = _as_date(base)
    freq_value = int(freq_value or 0)
    if freq_type == 'days':
        result = base + timedelta(days=freq_value)
    elif freq_type == 'weeks':
        result = base + timedelta(weeks=freq_value)
    elif freq_type == 'months':
        result = base + relativedelta(months=freq_value)
    elif freq_type == 'years':
        result = base + relativedelta(years=freq_value)
    else:
        result = base + timedelta(days=30)
    return _midnight(result)


def _legacy_schedule(group_id):
    return (PreventiveSchedule.query
            .filter(PreventiveSchedule.group_id == group_id, PreventiveSchedule.equipment_id.is_(None))
            .order_by(PreventiveSchedule.id).first())


def get_schedule(group, equipment_id, create=True):
    """Schedule de (grupo, equipo). Lo crea heredando fechas del schedule de grupo si existe."""
    group = group if isinstance(group, FrequencyGroup) else db.session.get(FrequencyGroup, group)
    schedule = (PreventiveSchedule.query
                .filter_by(group_id=group.id, equipment_id=equipment_id)
                .order_by(PreventiveSchedule.id).first())
    if schedule:
        if schedule.status == STATUS_REMOVED:
            schedule.status = STATUS_PENDING
        return schedule
    if not create:
        return None
    legacy = _legacy_schedule(group.id)
    if legacy and legacy.next_due_date:
        next_due = legacy.next_due_date
        last_exec = legacy.last_execution_date
    else:
        next_due = add_frequency(datetime.utcnow(), group.freq_type, group.freq_value)
        last_exec = None
    schedule = PreventiveSchedule(group_id=group.id, equipment_id=equipment_id, next_due_date=next_due,
                                  last_execution_date=last_exec, status=STATUS_PENDING)
    db.session.add(schedule)
    db.session.flush()
    return schedule


def sync_group_schedules(group, commit=True):
    """Garantiza un schedule por equipo del grupo y desactiva los de equipos retirados."""
    current_ids = {eq.id for eq in group.equipments}
    for eq_id in current_ids:
        get_schedule(group, eq_id)
    for schedule in PreventiveSchedule.query.filter_by(group_id=group.id).all():
        if schedule.equipment_id is None:
            if current_ids and schedule.status != STATUS_LEGACY:
                schedule.status = STATUS_LEGACY
        elif schedule.equipment_id not in current_ids and schedule.status != STATUS_REMOVED:
            schedule.status = STATUS_REMOVED
    if commit:
        db.session.commit()


def sync_all_groups():
    for group in FrequencyGroup.query.all():
        sync_group_schedules(group, commit=False)
    db.session.commit()


def active_schedules_query():
    return (PreventiveSchedule.query
            .join(FrequencyGroup, FrequencyGroup.id == PreventiveSchedule.group_id)
            .filter(FrequencyGroup.is_active.is_(True),
                    PreventiveSchedule.equipment_id.isnot(None),
                    PreventiveSchedule.next_due_date.isnot(None),
                    ~PreventiveSchedule.status.in_(INACTIVE_STATUSES)))


def user_can_see(group, user):
    return (not group.assigned_to_id or group.assigned_to_id == user.id
            or user.role in ('admin', 'supervisor'))


def visible_schedules(user, group_id=None):
    query = active_schedules_query()
    if group_id:
        query = query.filter(PreventiveSchedule.group_id == group_id)
    schedules = query.order_by(PreventiveSchedule.next_due_date.asc()).all()
    return [s for s in schedules if s.group and s.equipment and user_can_see(s.group, user)]


def status_for(schedule, today=None):
    today = today or datetime.utcnow().date()
    days_left = (schedule.next_due_date.date() - today).days
    if schedule.group and schedule.group.tolerance_days is not None:
        tolerance = schedule.group.tolerance_days
    else:
        from app.core.settings_schema import cfg
        tolerance = cfg('preventive.tolerance_default')
    if days_left < 0:
        return days_left, 'danger', 'Vencida'
    if days_left <= tolerance:
        return days_left, 'warning', 'Próxima'
    return days_left, 'success', 'En plazo'


def _history(schedule, user_id, old_next, old_last=None, notes=None):
    entry = ScheduleHistory(schedule_id=schedule.id, changed_by_id=user_id,
                            old_last_execution_date=old_last if old_last is not None else schedule.last_execution_date,
                            new_last_execution_date=schedule.last_execution_date,
                            old_next_date=old_next, new_next_date=schedule.next_due_date, notes=notes)
    db.session.add(entry)
    return entry


def register_execution(schedule, user_id, executed_at=None, notes=None):
    """Registra la ejecución y calcula la próxima fecha a partir de la fecha real."""
    executed_at = executed_at or datetime.utcnow()
    old_next, old_last = schedule.next_due_date, schedule.last_execution_date
    schedule.last_execution_date = executed_at
    if notes:
        schedule.last_execution_notes = notes
    group = schedule.group
    schedule.next_due_date = add_frequency(executed_at, group.freq_type, group.freq_value)
    schedule.status = STATUS_PENDING
    schedule.is_postponed = False
    schedule.postpone_reason = None
    schedule.updated_at = datetime.utcnow()
    from app.services.capacity import reset_counter
    reset_counter(schedule)          # plan por horómetro: el siguiente vence N horas después de esta lectura
    _history(schedule, user_id, old_next, old_last, notes=f'Ejecución registrada. {notes or ""}'.strip())
    return schedule


def reschedule(schedule, user_id, new_date=None, shift_days=None, reason=None):
    """Reprograma un schedule a una fecha fija o desplazándolo N días. Devuelve True si cambió."""
    old_next = schedule.next_due_date
    if new_date:
        target = _midnight(new_date)
    elif shift_days:
        target = _midnight(old_next) + timedelta(days=int(shift_days))
    else:
        return False
    if old_next and target == _midnight(old_next):
        return False
    schedule.next_due_date = target
    schedule.is_postponed = True
    schedule.postpone_reason = reason or 'Reprogramado'
    schedule.postponed_by_id = user_id
    schedule.updated_at = datetime.utcnow()
    detail = f'+{shift_days} días' if shift_days and not new_date else f'a {target:%d/%m/%Y}'
    _history(schedule, user_id, old_next, notes=f'Reprogramado {detail}. Motivo: {reason or "No especificado"}')
    return True


def reschedule_group(group, user_id, new_date=None, shift_days=None, reason=None, equipment_ids=None):
    """Reprogramación masiva de los equipos (todos o una selección) de un grupo."""
    sync_group_schedules(group, commit=False)
    changed = []
    for schedule in active_schedules_query().filter(PreventiveSchedule.group_id == group.id).all():
        if equipment_ids and schedule.equipment_id not in equipment_ids:
            continue
        if reschedule(schedule, user_id, new_date=new_date, shift_days=shift_days, reason=reason):
            changed.append(schedule)
    db.session.commit()
    return changed


def notify_rescheduled(schedules, reason, actor_id=None):
    """Notifica a los roles configurados en la regla 'preventive_rescheduled'."""
    if not schedules:
        return
    from app.services.common import notify_roles, rule_roles
    from app.utils import format_date
    roles = rule_roles('preventive_rescheduled', 'tecnico,supervisor')
    if not roles:
        return
    group = schedules[0].group
    if len(schedules) == 1:
        s = schedules[0]
        msg = (f"'{group.name}' en {s.equipment.code} se reprogramó para {format_date(s.next_due_date)}. "
               f"Motivo: {reason or 'No especificado'}")
    else:
        codes = ', '.join(s.equipment.code for s in schedules[:8])
        more = f' y {len(schedules) - 8} más' if len(schedules) > 8 else ''
        msg = f"'{group.name}' se reprogramó para {len(schedules)} equipos ({codes}{more}). Motivo: {reason or 'No especificado'}"
    notify_roles(roles, '📅 Mantenimiento reprogramado', msg, 'preventive_rescheduled',
                 related_id=group.id, endpoint='preventive.group_reschedule', exclude_user_id=actor_id,
                 group_id=group.id)
