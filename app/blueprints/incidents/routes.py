from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.blueprints.incidents import incidents_bp
from app.blueprints.incidents import services
from app.blueprints.incidents.models import PRIORITIES, STATUSES, Incident, categories
from app.models.equipment import Equipment
from app.models.user import User
from app.models.work_order import WorkOrder
from app.services.common import UploadError, is_manager, roles_required


@incidents_bp.route('/')
@login_required
def index():
    query = Incident.query
    status = request.args.get('status', 'open')
    if status == 'open':
        query = query.filter(Incident.status.in_(('new', 'review')))
    elif status in STATUSES:
        query = query.filter(Incident.status == status)
    priority = request.args.get('priority')
    if priority in PRIORITIES:
        query = query.filter(Incident.priority == priority)
    equipment_id = request.args.get('equipment_id', type=int)
    if equipment_id:
        query = query.filter(Incident.equipment_id == equipment_id)
    if request.args.get('mine'):
        query = query.filter(Incident.reported_by_id == current_user.id)
    q = (request.args.get('q') or '').strip()
    if q:
        like = f'%{q}%'
        query = query.filter(or_(Incident.number.ilike(like), Incident.title.ilike(like),
                                 Incident.description.ilike(like), Incident.location.ilike(like)))
    incidents = query.order_by(Incident.created_at.desc()).limit(500).all()
    incidents.sort(key=lambda i: (not i.is_open, -i.priority_rank, -(i.created_at.timestamp() if i.created_at else 0)))
    counts = {key: Incident.query.filter_by(status=key).count() for key in STATUSES}
    vista = 'tarjetas' if request.args.get('vista') == 'tarjetas' else 'tabla'
    cards = []
    if vista == 'tarjetas':
        from app.services.cards import incident_cards
        cards = incident_cards(incidents[:120])
    return render_template('incidents/list.html', incidents=incidents, statuses=STATUSES, priorities=PRIORITIES,
                           counts=counts, equipments=Equipment.query.order_by(Equipment.code).all(),
                           current_status=status, vista=vista, cards=cards)


@incidents_bp.route('/new', methods=['GET', 'POST'])
@login_required
def create():
    if request.method == 'POST':
        try:
            incident = services.create_incident(request.form, request.files.getlist('photos'), current_user)
        except (services.IncidentError, UploadError) as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
        else:
            flash(f'Incidencia {incident.number} reportada. ¡Gracias!', 'success')
            return redirect(url_for('incidents.view', id=incident.id))
    from app.core.settings_schema import cfg
    return render_template('incidents/create.html', categories=categories(), priorities=PRIORITIES,
                           default_priority=cfg('incidents.default_priority'), require_photo=cfg('incidents.require_photo'),
                           equipments=Equipment.query.order_by(Equipment.code).all(),
                           selected_equipment=request.args.get('equipment_id', type=int))


@incidents_bp.route('/<int:id>')
@login_required
def view(id):
    incident = Incident.query.get_or_404(id)
    from app.blueprints.metodo.services import LEVELS
    from app.services.capacity import suggest_assignees
    candidates = suggest_assignees(incident.equipment_id)
    technicians = [c['user'] for c in candidates]
    suggested_level = {'critical': 'P0', 'high': 'P1', 'medium': 'P2', 'low': 'P3'}.get(incident.priority, 'P2')
    if incident.safety_risk or incident.affects_production:
        suggested_level = 'P0' if incident.priority in ('critical', 'high') else 'P1'
    return render_template('incidents/view.html', incident=incident, statuses=STATUSES, priorities=PRIORITIES,
                           categories=categories(), technicians=technicians, candidates=candidates, can_manage=is_manager(),
                           levels=LEVELS, suggested_level=suggested_level)


@incidents_bp.route('/<int:id>/pdf')
@login_required
def pdf(id):
    from flask import send_file
    from app.services.sami_pdf import incident_pdf
    incident = Incident.query.get_or_404(id)
    return send_file(incident_pdf(incident), mimetype='application/pdf', download_name=f'{incident.number}.pdf')


@incidents_bp.route('/<int:id>/attach', methods=['POST'])
@login_required
def attach(id):
    incident = Incident.query.get_or_404(id)
    if not (is_manager() or incident.reported_by_id == current_user.id):
        abort(403)
    try:
        added = services.add_attachments(incident, request.files.getlist('photos'), current_user.id)
        if added:
            services.log(incident, current_user.id, 'attachment', notes=f'{added} archivo(s)')
        comment = (request.form.get('comment') or '').strip()
        if comment:
            services.log(incident, current_user.id, 'comment', notes=comment)
        db.session.commit()
        flash('Información agregada.', 'success')
    except UploadError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('incidents.view', id=id))


@incidents_bp.route('/<int:id>/update', methods=['POST'])
@login_required
@roles_required('supervisor')
def update(id):
    incident = Incident.query.get_or_404(id)
    changes = []
    for field, options in (('priority', PRIORITIES), ('category', categories())):
        value = request.form.get(field)
        if value and value in options and getattr(incident, field) != value:
            changes.append(f'{field}: {getattr(incident, field)} → {value}')
            setattr(incident, field, value)
    equipment_id = request.form.get('equipment_id', type=int)
    if equipment_id and equipment_id != incident.equipment_id:
        changes.append(f'equipo → {equipment_id}')
        incident.equipment_id = equipment_id
    if changes:
        services.log(incident, current_user.id, 'updated', notes='; '.join(changes))
        db.session.commit()
        flash('Incidencia actualizada.', 'success')
    return redirect(url_for('incidents.view', id=id))


@incidents_bp.route('/<int:id>/status', methods=['POST'])
@login_required
@roles_required('supervisor')
def change_status(id):
    incident = Incident.query.get_or_404(id)
    try:
        services.change_status(incident, request.form.get('status'), current_user, request.form.get('notes'))
        flash(f'Incidencia en estado "{incident.status_label}".', 'success')
    except services.IncidentError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('incidents.view', id=id))


@incidents_bp.route('/<int:id>/convert', methods=['POST'])
@login_required
@roles_required('supervisor')
def convert(id):
    incident = Incident.query.get_or_404(id)
    assigned_to_id = request.form.get('assigned_to_id', type=int)
    try:
        order = services.convert_to_work_order(incident, current_user, assigned_to_id, request.form.get('notes'),
                                               priority_level=request.form.get('priority_level') or None)
    except services.IncidentError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
        return redirect(url_for('incidents.view', id=id))
    flash(f'Incidencia convertida en la OT {order.number}.', 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))


@incidents_bp.route('/from-work-order/<int:order_id>', methods=['POST'])
@login_required
@roles_required('supervisor')
def from_work_order(order_id):
    order = WorkOrder.query.get_or_404(order_id)
    try:
        incident = services.work_order_to_incident(order, current_user, request.form.get('notes'))
    except services.IncidentError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
        return redirect(url_for('work_orders.view_order', id=order_id))
    flash(f'La OT {order.number} se canceló y regresó a la incidencia {incident.number}.', 'success')
    return redirect(url_for('incidents.view', id=incident.id))
