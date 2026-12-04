"""Tableros de dirección, supervisión y técnico."""
from datetime import datetime, timedelta

from flask import abort, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.tableros import kpis, tableros_bp

OPEN = ('open', 'assigned', 'in_progress')


@tableros_bp.route('/')
@login_required
def index():
    if current_user.role in ('admin', 'manager'):
        return redirect(url_for('tableros.direction'))
    if current_user.role in ('supervisor', 'line_leader'):
        return redirect(url_for('tableros.supervision'))
    return redirect(url_for('tableros.technician'))


@tableros_bp.route('/direccion')
@login_required
def direction():
    if not current_user.can('metodo', 'ver'):
        abort(403)
    start, end = kpis.month_bounds(request.args.get('mes'))
    data = kpis.direction(start, end)
    return render_template('tableros/direccion.html', d=data, start=start, end=end, catalog=kpis.BY_KEY,
                           month=start.strftime('%Y-%m'))


@tableros_bp.route('/supervision')
@login_required
def supervision():
    if not current_user.can('work_orders', 'ver'):
        abort(403)
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import active_schedules_query
    now = datetime.utcnow()
    orders = WorkOrder.query.filter(WorkOrder.status.in_(OPEN)).order_by(WorkOrder.created_at).all()
    overdue = [o for o in orders if o.priority_due_at and o.priority_due_at < now]
    waiting = [o for o in orders if o.pending_reason]
    today_end = datetime(now.year, now.month, now.day) + timedelta(days=1)
    today = active_schedules_query().filter(PreventiveSchedule.next_due_date < today_end).order_by(PreventiveSchedule.next_due_date).all()
    load = {}
    for o in orders:
        if o.assigned_to_id:
            load[o.assigned_to_id] = load.get(o.assigned_to_id, 0) + 1
    techs = User.query.filter(User.is_active.is_(True), User.role.in_(('tecnico', 'supervisor'))).order_by(User.username).all()
    backlog, open_count, backlog_limits = kpis.backlog_weeks()
    return render_template('tableros/supervision.html', orders=orders, overdue=overdue, waiting=waiting, today=today,
                           unassigned=[o for o in orders if not o.assigned_to_id], techs=techs, load=load, backlog=backlog,
                           backlog_limits=backlog_limits, catalog=kpis.BY_KEY, now=now)


@tableros_bp.route('/tecnico')
@login_required
def technician():
    from app.models.work_order import WorkOrder
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import active_schedules_query, user_can_see
    mine = WorkOrder.query.filter(WorkOrder.assigned_to_id == current_user.id, WorkOrder.status.in_(OPEN)).order_by(WorkOrder.created_at).all()
    limit = datetime.utcnow() + timedelta(days=14)
    upcoming = [s for s in active_schedules_query().filter(PreventiveSchedule.next_due_date <= limit).order_by(PreventiveSchedule.next_due_date)
                if s.group and (s.group.assigned_to_id == current_user.id or user_can_see(s.group, current_user))][:20]
    no_evidence = [o for o in WorkOrder.query.filter(WorkOrder.assigned_to_id == current_user.id, WorkOrder.status.in_(('in_progress', 'completed')))
                   if not o.attachments]
    history = WorkOrder.query.filter(WorkOrder.assigned_to_id == current_user.id, WorkOrder.status.in_(('completed', 'closed'))).order_by(
        WorkOrder.completion_date.desc().nullslast()).limit(10).all()
    from app.blueprints.spare_parts.reservations import MaterialReservation
    reserved = MaterialReservation.query.filter(MaterialReservation.status == 'reservada',
                                                MaterialReservation.work_order_id.in_([o.id for o in mine] or [0])).all()
    return render_template('tableros/tecnico.html', mine=mine, upcoming=upcoming, no_evidence=no_evidence, history=history, reserved=reserved)


@tableros_bp.route('/indicadores')
@login_required
def catalog():
    from app.blueprints.metodo.services import targets
    return render_template('tableros/catalogo.html', catalog=kpis.CATALOG, targets=targets())


def today_counts(user):
    """Cuántas cosas tiene la persona por hacer hoy (botón «Mi trabajo» del encabezado)."""
    from app.models.preventive_schedule import PreventiveSchedule
    from app.models.work_order import WorkOrder
    from app.services.schedule_service import active_schedules_query, user_can_see
    now = datetime.utcnow()
    end = datetime(now.year, now.month, now.day) + timedelta(days=1)
    prev = [s for s in active_schedules_query().filter(PreventiveSchedule.next_due_date < end).all()
            if s.group and s.equipment and user_can_see(s.group, user) and (not s.group.assigned_to_id or s.group.assigned_to_id == user.id)]
    mine = WorkOrder.query.filter(WorkOrder.assigned_to_id == user.id, WorkOrder.status.in_(OPEN)).count()
    return {'preventives': prev, 'mine': mine, 'total': len(prev) + mine}


@tableros_bp.route('/hoy')
@login_required
def today():
    """Mi trabajo de hoy: todo lo que se ejecuta, con su botón ▶ a la mano (sin buscar en los menús)."""
    from app.models.measurement import SamplingPlan
    from app.models.preventive_schedule import PreventiveSchedule
    from app.models.work_order import WorkOrder
    from app.services.schedule_service import active_schedules_query, status_for, user_can_see
    now = datetime.utcnow()
    today_end = datetime(now.year, now.month, now.day) + timedelta(days=1)
    week_end = today_end + timedelta(days=6)
    visible = [s for s in active_schedules_query().filter(PreventiveSchedule.next_due_date < week_end)
               .order_by(PreventiveSchedule.next_due_date).all() if s.group and s.equipment and user_can_see(s.group, current_user)]
    can_prev = current_user.can('preventive', 'crear') or current_user.can('preventive', 'editar')
    prev_today = [(s, status_for(s)) for s in visible if s.next_due_date < today_end] if can_prev else []
    prev_week = [(s, status_for(s)) for s in visible if s.next_due_date >= today_end] if can_prev else []
    mine = WorkOrder.query.filter(WorkOrder.assigned_to_id == current_user.id, WorkOrder.status.in_(OPEN)) \
        .order_by(WorkOrder.priority_due_at.asc().nullslast(), WorkOrder.created_at).all()
    unassigned = []
    if current_user.can('work_orders', 'aprobar'):
        unassigned = WorkOrder.query.filter(WorkOrder.status.in_(OPEN), WorkOrder.assigned_to_id.is_(None)) \
            .order_by(WorkOrder.created_at).limit(15).all()
    samples, rounds = [], {}
    if current_user.can('measurements', 'crear'):
        samples = [p for p in SamplingPlan.query.filter_by(is_active=True).all() if p.is_due(now)]
        from app.services.variables import due_variables
        rounds = due_variables(now)
    autonomous = []
    if current_user.can('autonomous', 'crear'):
        try:
            from app.blueprints.autonomous.services import get_pending_activities
            autonomous = get_pending_activities()
        except Exception:   # noqa: BLE001
            autonomous = []
    incidents = 0
    if current_user.can('incidents', 'aprobar'):
        try:
            from app.blueprints.incidents.models import OPEN_STATUSES, Incident
            incidents = Incident.query.filter(Incident.status.in_(OPEN_STATUSES)).count()
        except Exception:   # noqa: BLE001
            incidents = 0
    operating_missing = None
    if current_user.can('measurements', 'editar') and now.day <= 10:
        from app.services import operating
        y, m = operating.previous_month()
        missing = operating.months_missing(y, m)
        if missing:
            operating_missing = {'year': y, 'month': m, 'count': len(missing)}
    equipment_todo = None
    if current_user.can('equipment', 'editar'):
        from app.models.equipment import Equipment
        from app.services.equipment_360 import pending_flags
        flags = pending_flags(Equipment.query.filter(Equipment.status != 'Retirado').all())
        n_analysis = sum(1 for f in flags.values() if any(k == 'sin_analisis' for k, *_ in f))
        n_plan = sum(1 for f in flags.values() if any(k == 'sin_plan' for k, *_ in f))
        if n_analysis or n_plan:
            equipment_todo = {'analysis': n_analysis, 'plan': n_plan}
    training = None
    try:
        from app.blueprints.capacitacion import my_training_alerts
        training = my_training_alerts(current_user)
        if not (training['sessions'] or training['due']):
            training = None
    except Exception:   # noqa: BLE001 - base sin tablas de capacitación
        training = None
    return render_template('tableros/hoy.html', prev_today=prev_today, prev_week=prev_week, mine=mine, unassigned=unassigned,
                           samples=samples, rounds=rounds, autonomous=autonomous, incidents=incidents, operating_missing=operating_missing, now=now,
                           equipment_todo=equipment_todo, training=training)


@tableros_bp.route('/capacidad')
@login_required
def capacity():
    """Carga de trabajo contra horas disponibles de cada técnico en la semana."""
    from datetime import date, datetime, timedelta
    from app.services import capacity as cap
    try:
        day = datetime.strptime(request.args.get('semana') or '', '%Y-%m-%d').date()
    except ValueError:
        day = date.today()
    data = cap.capacity(day)
    return render_template('tableros/capacidad.html', d=data, prev=(data['start'] - timedelta(days=7)).isoformat(),
                           next=(data['start'] + timedelta(days=7)).isoformat(), counter=cap.counter_due())


@tableros_bp.route('/sin-responsable')
@login_required
def unassigned_list():
    """Todo lo que espera responsable, con enlace a donde se asigna."""
    from app.services import unassigned
    from app.core.settings_schema import cfg
    rows = unassigned.visible_for(current_user)
    every = cfg('alerts.unassigned_every') or '0'
    return render_template('tableros/sin_responsable.html', rows=rows, every=every)
