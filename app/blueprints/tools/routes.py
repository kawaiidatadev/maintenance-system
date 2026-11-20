from datetime import datetime

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.blueprints.tools import services, tools_bp
from app.blueprints.tools.models import TOOL_CATEGORIES, TOOL_STATUSES, ActivityTool, Tool, ToolUsage
from app.models.preventive_activity import PreventiveActivity
from app.services.common import IMAGE_EXT, UploadError, is_manager, roles_required, save_upload


def _fill(tool, form):
    tool.code = (form.get('code') or '').strip()[:50]
    tool.name = (form.get('name') or '').strip()[:150]
    tool.description = form.get('description') or None
    tool.category = form.get('category') or 'Manual'
    tool.brand = form.get('brand') or None
    tool.model = form.get('model') or None
    tool.serial_number = form.get('serial_number') or None
    tool.location = form.get('location') or None
    try:
        tool.quantity = max(1, int(form.get('quantity') or 1))
    except ValueError:
        tool.quantity = 1
    status = form.get('status')
    if status in TOOL_STATUSES:
        tool.status = status
    tool.requires_calibration = bool(form.get('requires_calibration'))
    due = form.get('calibration_due')
    tool.calibration_due = datetime.strptime(due, '%Y-%m-%d').date() if due else None


def _save_photo(tool):
    photo = request.files.get('photo')
    if photo and photo.filename:
        tool.photo_path = save_upload(photo, 'tools', allowed=IMAGE_EXT)['relative_path']


@tools_bp.route('/')
@login_required
def index():
    query = Tool.query.filter_by(is_active=True)
    q = (request.args.get('q') or '').strip()
    if q:
        like = f'%{q}%'
        query = query.filter(or_(Tool.code.ilike(like), Tool.name.ilike(like), Tool.location.ilike(like),
                                 Tool.brand.ilike(like)))
    if request.args.get('category'):
        query = query.filter_by(category=request.args['category'])
    if request.args.get('status') in TOOL_STATUSES:
        query = query.filter_by(status=request.args['status'])
    tools = query.order_by(Tool.code).all()
    return render_template('tools/list.html', tools=tools, categories=TOOL_CATEGORIES, statuses=TOOL_STATUSES,
                           can_manage=is_manager())


@tools_bp.route('/new', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def create():
    tool = Tool(code=services.suggest_code(), quantity=1, status='available', category='Manual')
    if request.method == 'POST':
        _fill(tool, request.form)
        if not tool.code or not tool.name:
            flash('Código y nombre son obligatorios.', 'danger')
        elif Tool.query.filter_by(code=tool.code).first():
            flash('Ya existe una herramienta con ese código.', 'danger')
        else:
            try:
                _save_photo(tool)
            except UploadError as exc:
                flash(str(exc), 'danger')
                return render_template('tools/form.html', tool=tool, categories=TOOL_CATEGORIES,
                                       statuses=TOOL_STATUSES)
            db.session.add(tool)
            db.session.commit()
            flash(f'Herramienta {tool.code} registrada.', 'success')
            return redirect(url_for('tools.view', id=tool.id))
    return render_template('tools/form.html', tool=tool, categories=TOOL_CATEGORIES, statuses=TOOL_STATUSES)


@tools_bp.route('/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def edit(id):
    tool = Tool.query.get_or_404(id)
    if request.method == 'POST':
        old_code = tool.code
        _fill(tool, request.form)
        duplicate = Tool.query.filter(Tool.code == tool.code, Tool.id != tool.id).first()
        if not tool.code or not tool.name or duplicate:
            db.session.rollback()
            flash('Código duplicado o datos obligatorios vacíos.', 'danger')
            tool = Tool.query.get_or_404(id)
        else:
            try:
                _save_photo(tool)
                db.session.commit()
                flash('Herramienta actualizada.', 'success')
                return redirect(url_for('tools.view', id=tool.id))
            except UploadError as exc:
                db.session.rollback()
                flash(str(exc), 'danger')
                tool.code = old_code
    return render_template('tools/form.html', tool=tool, categories=TOOL_CATEGORIES, statuses=TOOL_STATUSES)


@tools_bp.route('/<int:id>')
@login_required
def view(id):
    tool = Tool.query.get_or_404(id)
    activities = PreventiveActivity.query.filter_by(is_active=True).order_by(PreventiveActivity.name).all()
    return render_template('tools/view.html', tool=tool, activities=activities, can_manage=is_manager())


@tools_bp.route('/<int:id>/retire', methods=['POST'])
@login_required
@roles_required('supervisor')
def retire(id):
    tool = Tool.query.get_or_404(id)
    tool.is_active = False
    tool.status = 'retired'
    db.session.commit()
    flash(f'Herramienta {tool.code} dada de baja.', 'info')
    return redirect(url_for('tools.index'))


@tools_bp.route('/<int:id>/checkout', methods=['POST'])
@login_required
def checkout(id):
    tool = Tool.query.get_or_404(id)
    try:
        services.checkout(tool, current_user.id, request.form.get('quantity', 1), request.form.get('notes'))
        flash(f'Préstamo registrado: {tool.name}.', 'success')
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(request.referrer or url_for('tools.view', id=id))


@tools_bp.route('/usage/<int:usage_id>/checkin', methods=['POST'])
@login_required
def checkin(usage_id):
    usage = ToolUsage.query.get_or_404(usage_id)
    if usage.user_id != current_user.id and not is_manager():
        flash('Sólo quien la tiene o un supervisor puede registrar la devolución.', 'danger')
    elif usage.returned_at:
        flash('Esta herramienta ya fue devuelta.', 'info')
    else:
        services.checkin(usage, request.form.get('condition'))
        flash('Devolución registrada.', 'success')
    return redirect(request.referrer or url_for('tools.view', id=usage.tool_id))


@tools_bp.route('/my-loans')
@login_required
def my_loans():
    from datetime import timedelta
    from app.core.settings_schema import cfg
    loans = ToolUsage.query.filter_by(user_id=current_user.id, usage_type='checkout', returned_at=None).all()
    limit = datetime.utcnow() - timedelta(days=cfg('tools.max_loan_days'))
    return render_template('tools/my_loans.html', loans=loans, overdue_before=limit, max_days=cfg('tools.max_loan_days'))


# ------------------------------------------------------------------
# Vínculo herramienta ↔ actividad preventiva
# ------------------------------------------------------------------
@tools_bp.route('/activity/<int:activity_id>', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def activity_tools(activity_id):
    activity = PreventiveActivity.query.get_or_404(activity_id)
    if request.method == 'POST':
        tool_id = request.form.get('tool_id', type=int)
        tool = Tool.query.get_or_404(tool_id)
        link = ActivityTool.query.filter_by(activity_id=activity.id, tool_id=tool.id).first()
        if not link:
            link = ActivityTool(activity_id=activity.id, tool_id=tool.id)
            db.session.add(link)
        link.quantity = max(1, request.form.get('quantity', 1, type=int) or 1)
        link.notes = (request.form.get('notes') or '')[:200] or None
        db.session.commit()
        flash(f'{tool.name} vinculada a "{activity.name}".', 'success')
        return redirect(request.form.get('next') or url_for('tools.activity_tools', activity_id=activity.id))
    tools = Tool.query.filter_by(is_active=True).order_by(Tool.code).all()
    return render_template('tools/activity_tools.html', activity=activity, tools=tools)


@tools_bp.route('/activity-link/<int:link_id>/delete', methods=['POST'])
@login_required
@roles_required('supervisor')
def unlink(link_id):
    link = ActivityTool.query.get_or_404(link_id)
    activity_id = link.activity_id
    db.session.delete(link)
    db.session.commit()
    flash('Vínculo eliminado.', 'info')
    return redirect(request.form.get('next') or url_for('tools.activity_tools', activity_id=activity_id))
