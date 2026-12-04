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
    # Costos, calibración recurrente y desgaste
    def _num(name):
        raw = (form.get(name) or '').replace(',', '').strip()
        try:
            return float(raw) if raw else None
        except ValueError:
            return None
    if 'purchase_cost' in form:
        tool.purchase_cost = _num('purchase_cost')
        tool.currency_code = form.get('currency_code') or tool.currency_code or 'MXN'
        pd_ = form.get('purchase_date')
        tool.purchase_date = datetime.strptime(pd_, '%Y-%m-%d').date() if pd_ else None
        life = _num('useful_life_months')
        tool.useful_life_months = int(life) if life else None
        interval = _num('calibration_interval_months')
        tool.calibration_interval_months = int(interval) if interval else None
        tool.replace_at_wear_pct = _num('replace_at_wear_pct') or 80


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
        from app.core.record_codes import take
        code, code_error = take('tool', request.form)
        _fill(tool, request.form)
        tool.code = code
        if code_error:
            flash(code_error, 'danger')
        elif not tool.name:
            flash('El nombre es obligatorio.', 'danger')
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
        from app.core.record_codes import take
        code, code_error = take('tool', request.form, tool)
        _fill(tool, request.form)
        tool.code = code or old_code
        if code_error or not tool.name:
            db.session.rollback()
            flash(code_error or 'El nombre es obligatorio.', 'danger')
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
    from app.blueprints.tools.models import CAL_RESULTS, EVENT_KINDS, tool_economics
    tool = Tool.query.get_or_404(id)
    activities = PreventiveActivity.query.filter_by(is_active=True).order_by(PreventiveActivity.name).all()
    return render_template('tools/view.html', tool=tool, activities=activities, can_manage=is_manager(),
                           eco=tool_economics(tool), cal_results=CAL_RESULTS, event_kinds=EVENT_KINDS, today=datetime.utcnow().date())


@tools_bp.route('/<int:id>/calibracion', methods=['POST'])
@login_required
def calibration_add(id):
    """Registra una calibración con su certificado. Si es recurrente, la siguiente fecha se calcula sola."""
    from dateutil.relativedelta import relativedelta
    from app.blueprints.tools.models import CAL_RESULTS, ToolCalibration
    tool = Tool.query.get_or_404(id)
    try:
        done = datetime.strptime(request.form.get('cal_date') or '', '%Y-%m-%d').date()
    except ValueError:
        flash('Indica la fecha de la calibración.', 'danger')
        return redirect(url_for('tools.view', id=tool.id))
    due_raw = request.form.get('cal_due')
    due = datetime.strptime(due_raw, '%Y-%m-%d').date() if due_raw else (
        done + relativedelta(months=tool.calibration_interval_months) if tool.calibration_interval_months else None)
    raw = (request.form.get('cal_cost') or '').replace(',', '').strip()
    cal = ToolCalibration(tool_id=tool.id, performed_on=done, due_on=due, provider=(request.form.get('cal_provider') or '').strip()[:150] or None,
                          cost=float(raw) if raw.replace('.', '', 1).isdigit() else None, currency_code=request.form.get('cal_currency') or tool.currency_code or 'MXN',
                          result=request.form.get('cal_result') if request.form.get('cal_result') in CAL_RESULTS else 'aprobada',
                          notes=(request.form.get('cal_notes') or '').strip()[:300] or None, created_by_id=current_user.id)
    cert = request.files.get('cal_certificate')
    if cert and cert.filename:
        try:
            cal.certificate_path = save_upload(cert, 'tools', allowed={'pdf', 'jpg', 'jpeg', 'png'})['relative_path']
        except UploadError as exc:
            flash(str(exc), 'warning')
    db.session.add(cal)
    tool.requires_calibration = True
    tool.calibration_due = due
    if cal.result == 'rechazada':
        tool.status = 'repair'
    db.session.commit()
    flash('Calibración registrada.' + (f' Próxima: {due:%d/%m/%Y}.' if due else ' Sin próxima fecha (no recurrente).'), 'success')
    return redirect(url_for('tools.view', id=tool.id) + '#calibraciones')


@tools_bp.route('/<int:id>/evento', methods=['POST'])
@login_required
def cost_event_add(id):
    """Registra una reparación, una revisión de desgaste o un reemplazo, con su costo."""
    from app.blueprints.tools.models import EVENT_KINDS, ToolCostEvent
    tool = Tool.query.get_or_404(id)
    kind = request.form.get('ev_kind') if request.form.get('ev_kind') in EVENT_KINDS else 'otro'
    try:
        when = datetime.strptime(request.form.get('ev_date') or '', '%Y-%m-%d').date()
    except ValueError:
        when = datetime.utcnow().date()
    def _num(name):
        raw = (request.form.get(name) or '').replace(',', '').strip()
        try:
            return float(raw) if raw else None
        except ValueError:
            return None
    ev = ToolCostEvent(tool_id=tool.id, kind=kind, occurred_on=when, cost=_num('ev_cost'), currency_code=request.form.get('ev_currency') or tool.currency_code or 'MXN',
                       wear_pct=_num('ev_wear'), notes=(request.form.get('ev_notes') or '').strip()[:300] or None, created_by_id=current_user.id)
    db.session.add(ev)
    if ev.wear_pct is not None:
        tool.wear_pct = max(0.0, min(100.0, ev.wear_pct))
    if kind == 'reemplazo':
        tool.wear_pct = 0.0
        tool.purchase_date = when
    db.session.commit()
    flash(f'{EVENT_KINDS[kind]} registrada.', 'success')
    return redirect(url_for('tools.view', id=tool.id) + '#costos')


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
    from app.core.access import can
    max_days = cfg('tools.max_loan_days')
    loans = ToolUsage.query.filter_by(user_id=current_user.id, usage_type='checkout', returned_at=None).all()
    others = []
    if can(current_user, 'tools', 'editar'):
        others = (ToolUsage.query.filter(ToolUsage.usage_type == 'checkout', ToolUsage.returned_at.is_(None),
                                         ToolUsage.user_id != current_user.id).order_by(ToolUsage.created_at).all())
    limit = datetime.utcnow() - timedelta(days=max_days)
    return render_template('tools/my_loans.html', loans=loans, others=others, overdue_before=limit, max_days=max_days,
                           due_delta=timedelta(days=max_days), now=datetime.utcnow())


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
