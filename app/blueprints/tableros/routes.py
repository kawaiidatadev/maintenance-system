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
