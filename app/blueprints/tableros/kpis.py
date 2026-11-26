"""Catálogo de indicadores: qué miden, con qué fórmula, de dónde salen los datos y cuándo no son confiables.

Cada cálculo devuelve el valor y sus **limitaciones**: si faltan datos, el tablero lo dice en lugar de mostrar un número
engañoso. Las definiciones siguen la práctica común (SMRP, EN 15341) pero adaptadas a los datos que SAMI registra; se
indica cuando es una aproximación.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class Kpi:
    key: str
    name: str
    formula: str
    source: str
    unit: str = ''
    better: str = 'alto'          # alto | bajo
    target_key: str = None
    note: str = ''


CATALOG = [
    Kpi('availability', 'Disponibilidad', '(horas del periodo − horas de paro por falla) ÷ horas del periodo, promedio de equipos A y B',
        'Órdenes correctivas con horas de paro; horario de operación configurado', '%', 'alto', 'availability'),
    Kpi('mtbf', 'Tiempo medio entre fallas (MTBF)', 'horas de operación de equipos A y B ÷ número de fallas', 'Órdenes correctivas', 'h', 'alto'),
    Kpi('mttr', 'Tiempo medio de reparación (MTTR)', 'horas de paro por falla ÷ número de fallas', 'Órdenes correctivas', 'h', 'bajo', 'mttr'),
    Kpi('compliance', 'Cumplimiento de prioridades', 'órdenes terminadas antes de su fecha objetivo ÷ órdenes que vencían en el periodo',
        'Fecha objetivo según la prioridad (P0–P4)', '%', 'alto', 'compliance'),
    Kpi('pm_compliance', 'Cumplimiento preventivo', 'preventivos ejecutados a tiempo (dentro del margen) ÷ preventivos que vencían en el periodo',
        'Programas preventivos y registros de ejecución', '%', 'alto', 'compliance',
        'Concepto similar al cumplimiento de preventivo de SMRP; aquí se mide con la fecha programada vigente, no con la original.'),
    Kpi('backlog', 'Trabajo pendiente (backlog)', 'horas estimadas de órdenes abiertas ÷ horas disponibles del equipo técnico por semana',
        'Órdenes abiertas, horas reales promedio de las cerradas en 90 días, técnicos activos', 'semanas', 'bajo', None,
        'Aproximación: SAMI aún no registra horas estimadas por orden; se usa el promedio real.'),
    Kpi('imc', 'Correctivo frente al total', 'horas de trabajo correctivo ÷ horas totales de trabajo', 'Órdenes terminadas', '%', 'bajo', 'imc'),
    Kpi('recurrence', 'Reincidencia', 'fallas en un equipo que ya había fallado en los 30 días previos ÷ total de fallas', 'Órdenes correctivas', '%', 'bajo'),
    Kpi('downtime', 'Tiempo de paro por falla', 'suma de horas de paro de órdenes correctivas', 'Órdenes correctivas', 'h', 'bajo'),
    Kpi('line_stops', 'Paros de línea', 'número de paros confirmados y sus horas (inicio → resolución)', 'Módulo de paros de línea', '', 'bajo'),
    Kpi('costs', 'Costo de mantenimiento', 'paros + servicios externos + materiales, en moneda base con la tasa de su fecha', 'Costos registrados', '', 'bajo'),
]
BY_KEY = {k.key: k for k in CATALOG}


def month_bounds(month=None):
    today = datetime.utcnow()
    if month:
        try:
            year, mon = (int(x) for x in month.split('-'))
            start = datetime(year, mon, 1)
        except ValueError:
            start = datetime(today.year, today.month, 1)
    else:
        start = datetime(today.year, today.month, 1)
    end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end


def pm_compliance(start, end):
    """(valor, vencían, a tiempo, limitaciones)."""
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_execution_log import PreventiveExecutionLog
    from app.models.preventive_schedule import PreventiveSchedule
    due = PreventiveSchedule.query.join(FrequencyGroup, FrequencyGroup.id == PreventiveSchedule.group_id).filter(
        PreventiveSchedule.equipment_id.isnot(None), PreventiveSchedule.last_execution_date.isnot(None)).all()
    expected = on_time = 0
    for s in due:
        tol = timedelta(days=(s.group.tolerance_days if s.group and s.group.tolerance_days is not None else 2))
        # Ejecución registrada en el periodo: ¿se hizo dentro del margen de la fecha que tocaba?
        if s.last_execution_date and start <= s.last_execution_date < end:
            expected += 1
            prev = (PreventiveExecutionLog.query.filter(PreventiveExecutionLog.group_id == s.group_id,
                                                        PreventiveExecutionLog.equipment_id == s.equipment_id,
                                                        PreventiveExecutionLog.executed_at < s.last_execution_date)
                    .order_by(PreventiveExecutionLog.executed_at.desc()).first())
            on_time += 1 if prev is None or (s.last_execution_date - prev.executed_at) <= _interval(s.group) + tol else 0
    overdue = [s for s in PreventiveSchedule.query.filter(PreventiveSchedule.next_due_date < min(end, datetime.utcnow()),
                                                          PreventiveSchedule.next_due_date >= start,
                                                          PreventiveSchedule.equipment_id.isnot(None))]
    expected += len(overdue)
    limits = [] if expected else ['No hubo preventivos que vencieran en el periodo.']
    return (round(100.0 * on_time / expected, 1) if expected else None), expected, on_time, limits


def _interval(group):
    if not group:
        return timedelta(days=30)
    n = group.freq_value or 1
    return {'days': timedelta(days=n), 'weeks': timedelta(weeks=n), 'months': timedelta(days=30 * n),
            'years': timedelta(days=365 * n)}.get(group.freq_type, timedelta(days=30 * n))


def backlog_weeks():
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.blueprints.metodo.services import _hours
    open_orders = WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned', 'in_progress'))).count()
    recent = WorkOrder.query.filter(WorkOrder.completion_date >= datetime.utcnow() - timedelta(days=90)).all()
    hours = [h for h in (_hours(o) for o in recent) if h > 0]
    techs = User.query.filter(User.is_active.is_(True), User.role == 'tecnico').count()
    limits = []
    if not hours:
        limits.append('No hay órdenes cerradas con horas en los últimos 90 días para estimar.')
    if not techs:
        limits.append('No hay técnicos activos registrados.')
    from app.core.settings_schema import cfg
    try:
        weekly = float(cfg('metodo.operating_hours_day') or 8) * 5 * 0.7
    except Exception:
        weekly = 28.0
    if limits or not open_orders:
        return (0.0 if not open_orders and not limits else None), open_orders, limits
    avg = sum(hours) / len(hours)
    weeks = open_orders * avg / (techs * weekly)
    return round(weeks, 1 if weeks >= 1 else 2), open_orders, limits


def recurrence(start, end):
    from app.models.work_order import WorkOrder
    failures = WorkOrder.query.filter(WorkOrder.work_type != 'preventive', WorkOrder.equipment_id.isnot(None),
                                      WorkOrder.created_at >= start, WorkOrder.created_at < end, WorkOrder.status != 'cancelled').all()
    if not failures:
        return None, 0, ['Sin fallas en el periodo.']
    repeat = 0
    for o in failures:
        if WorkOrder.query.filter(WorkOrder.equipment_id == o.equipment_id, WorkOrder.work_type != 'preventive', WorkOrder.id != o.id,
                                  WorkOrder.created_at < o.created_at, WorkOrder.created_at >= o.created_at - timedelta(days=30)).first():
            repeat += 1
    return round(100.0 * repeat / len(failures), 1), len(failures), []


def line_stops(start, end):
    try:
        from app.blueprints.line_stops.models import LineStop, LineStopStatus
    except Exception:
        return 0, 0.0
    rows = LineStop.query.filter(LineStop.started_at >= start, LineStop.started_at < end,
                                 LineStop.status != LineStopStatus.DISCARDED).all()
    hours = sum(((r.resolved_at or min(end, datetime.utcnow())) - r.started_at).total_seconds() / 3600 for r in rows if r.started_at)
    return len(rows), round(hours, 1)


def direction(start, end):
    from app.blueprints.metodo.services import kpis, targets
    from app.models.equipment import Equipment
    k = kpis(start, end)
    pm, pm_due, pm_ok, pm_limits = pm_compliance(start, end)
    rec, n_fail, rec_limits = recurrence(start, end)
    stops, stop_hours = line_stops(start, end)
    critical = Equipment.query.filter(Equipment.criticality == 'A', Equipment.status != 'Retirado').all()
    from app.core.states import _open_wo_equipment
    limits = {}
    if not k['significant']:
        limits['availability'] = ['No hay equipos con criticidad A o B: se usaron todos los equipos.']
    if not k['failures']:
        limits['mtbf'] = limits['mttr'] = ['Sin fallas en el periodo: no hay base para calcularlo.']
    if not k['due_count']:
        limits['compliance'] = ['Ninguna orden vencía en el periodo.']
    if not k['hours_total']:
        limits['imc'] = ['No hay órdenes terminadas con horas registradas.']
    limits['pm_compliance'] = pm_limits
    limits['recurrence'] = rec_limits
    return {'k': k, 'targets': targets(), 'pm': pm, 'pm_due': pm_due, 'pm_ok': pm_ok, 'recurrence': rec, 'failures': n_fail,
            'stops': stops, 'stop_hours': stop_hours, 'critical': critical, 'critical_open': [e for e in critical if e.id in _open_wo_equipment()],
            'limits': limits}
