from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.safety import safety_bp, services
from app.blueprints.safety.models import (PROCEDURE_TYPES, SafetyLockout, SafetyProcedure,
                                          SafetyProcedureLink)
from app.models.equipment import Equipment
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_activity import PreventiveActivity
from app.models.work_order import WorkOrder
from app.services.common import UploadError, is_manager, roles_required


def _safe_next(default):
    nxt = request.values.get('next') or ''
    return nxt if nxt.startswith('/') and not nxt.startswith('//') else default


# ------------------------------------------------------------------
# Catálogo de procedimientos
# ------------------------------------------------------------------
@safety_bp.route('/procedures')
@login_required
def procedures():
    items = SafetyProcedure.query.order_by(SafetyProcedure.is_active.desc(), SafetyProcedure.code).all()
    open_count = SafetyLockout.query.filter_by(status='applied').count()
    return render_template('safety/procedures.html', procedures=items, can_manage=is_manager(), open_count=open_count)


def _fill(proc, form):
    proc.code = (form.get('code') or '').strip()[:50]
    proc.name = (form.get('name') or '').strip()[:200]
    proc.procedure_type = form.get('procedure_type') or PROCEDURE_TYPES[0]
    proc.description = form.get('description') or None
    proc.energy_sources = form.get('energy_sources') or None
    proc.required_ppe = form.get('required_ppe') or None
    proc.steps = form.get('steps') or ''
    proc.release_steps = form.get('release_steps') or None
    proc.requires_photo_before = bool(form.get('requires_photo_before'))
    proc.requires_photo_after = bool(form.get('requires_photo_after'))
    proc.is_active = bool(form.get('is_active'))
    doc_id = form.get('document_id', type=int) if hasattr(form, 'get') else None
    proc.document_id = doc_id or None


def _form(proc):
    from app.blueprints.documents.models import Document
    docs = Document.query.filter_by(is_active=True).order_by(Document.title).all()
    return render_template('safety/procedure_form.html', proc=proc, types=PROCEDURE_TYPES, documents=docs)


@safety_bp.route('/procedures/new', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def procedure_create():
    proc = SafetyProcedure(code=services.next_code(), requires_photo_before=True, requires_photo_after=True,
                           is_active=True)
    if request.method == 'POST':
        _fill(proc, request.form)
        if not proc.code or not proc.name or not proc.step_list:
            flash('Código, nombre y al menos un paso de bloqueo son obligatorios.', 'danger')
        elif SafetyProcedure.query.filter_by(code=proc.code).first():
            flash('Ya existe un procedimiento con ese código.', 'danger')
        else:
            proc.created_by_id = current_user.id
            db.session.add(proc)
            db.session.commit()
            flash('Procedimiento creado.', 'success')
            return redirect(url_for('safety.procedure_view', id=proc.id))
    return _form(proc)


@safety_bp.route('/procedures/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def procedure_edit(id):
    proc = SafetyProcedure.query.get_or_404(id)
    if request.method == 'POST':
        _fill(proc, request.form)
        dup = SafetyProcedure.query.filter(SafetyProcedure.code == proc.code, SafetyProcedure.id != proc.id).first()
        if not proc.code or not proc.name or not proc.step_list or dup:
            db.session.rollback()
            flash('Código duplicado o datos obligatorios vacíos.', 'danger')
            proc = SafetyProcedure.query.get_or_404(id)
        else:
            db.session.commit()
            flash('Procedimiento actualizado.', 'success')
            return redirect(url_for('safety.procedure_view', id=proc.id))
    return _form(proc)


@safety_bp.route('/procedures/<int:id>')
@login_required
def procedure_view(id):
    proc = SafetyProcedure.query.get_or_404(id)
    return render_template('safety/procedure_view.html', proc=proc, can_manage=is_manager(),
                           groups=FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all(),
                           activities=PreventiveActivity.query.filter_by(is_active=True).order_by(PreventiveActivity.name).all(),
                           equipments=Equipment.query.order_by(Equipment.code).all())


@safety_bp.route('/procedures/<int:id>/link', methods=['POST'])
@login_required
@roles_required('supervisor')
def procedure_link(id):
    proc = SafetyProcedure.query.get_or_404(id)
    target = request.form.get('target')
    target_id = request.form.get('target_id', type=int)
    field = {'group': 'group_id', 'activity': 'activity_id', 'equipment': 'equipment_id',
             'work_order': 'work_order_id'}.get(target)
    if not field or not target_id:
        flash('Selecciona a qué se asocia el procedimiento.', 'danger')
    elif SafetyProcedureLink.query.filter_by(procedure_id=proc.id, **{field: target_id}).first():
        flash('Esa asociación ya existe.', 'info')
    else:
        db.session.add(SafetyProcedureLink(procedure_id=proc.id, **{field: target_id}))
        db.session.commit()
        flash('Procedimiento asociado. Será obligatorio antes de iniciar el trabajo.', 'success')
    return redirect(_safe_next(url_for('safety.procedure_view', id=proc.id)))


@safety_bp.route('/links/<int:link_id>/delete', methods=['POST'])
@login_required
@roles_required('supervisor')
def link_delete(link_id):
    link = SafetyProcedureLink.query.get_or_404(link_id)
    proc_id = link.procedure_id
    db.session.delete(link)
    db.session.commit()
    flash('Asociación eliminada.', 'info')
    return redirect(_safe_next(url_for('safety.procedure_view', id=proc_id)))


# ------------------------------------------------------------------
# Bloqueo (antes) y liberación (después)
# ------------------------------------------------------------------
@safety_bp.route('/lockout/<context_type>/<context_key>', methods=['GET', 'POST'])
@login_required
def lockout_start(context_type, context_key):
    if context_type not in ('preventive', 'work_order'):
        abort(404)
    equipment, procs, label = services.resolve_context(context_type, context_key)
    next_url = _safe_next(url_for('safety.lockouts'))
    if not procs:
        flash('Este trabajo no tiene procedimientos de seguridad asociados.', 'info')
        return redirect(next_url)
    existing = services.open_lockout(context_type, context_key, current_user.id)
    if existing:
        return redirect(next_url)
    if request.method == 'POST':
        try:
            services.apply_lockout(context_type, context_key, equipment, procs, current_user, request.form,
                                   request.files)
            flash('Bloqueo registrado con evidencia. Ya puedes iniciar el trabajo.', 'success')
            return redirect(next_url)
        except (services.SafetyError, UploadError) as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
    return render_template('safety/lockout_start.html', procedures=procs, equipment=equipment, label=label,
                           next_url=next_url)


@safety_bp.route('/lockouts')
@login_required
def lockouts():
    query = SafetyLockout.query
    if not is_manager():
        query = query.filter_by(user_id=current_user.id)
    if request.args.get('status') in ('applied', 'released'):
        query = query.filter_by(status=request.args['status'])
    items = query.order_by(SafetyLockout.applied_at.desc()).limit(300).all()
    from app.core.settings_schema import cfg
    return render_template('safety/lockouts.html', lockouts=items, max_minutes=cfg('safety.max_lockout_hours') * 60)


@safety_bp.route('/lockouts/<int:id>')
@login_required
def lockout_view(id):
    lockout = SafetyLockout.query.get_or_404(id)
    if not is_manager() and lockout.user_id != current_user.id:
        abort(403)
    return render_template('safety/lockout_view.html', lockout=lockout)


@safety_bp.route('/lockouts/<int:id>/pdf')
@login_required
def lockout_pdf(id):
    from flask import send_file
    from app.services.sami_pdf import lockout_pdf as build
    lockout = SafetyLockout.query.get_or_404(id)
    if not is_manager() and lockout.user_id != current_user.id:
        abort(403)
    return send_file(build(lockout), mimetype='application/pdf', download_name=f'LOTO-{lockout.id:05d}.pdf')


@safety_bp.route('/lockouts/<int:id>/release', methods=['GET', 'POST'])
@login_required
def lockout_release(id):
    """Liberación manual (p. ej. trabajo cancelado). Sólo quien bloqueó o un supervisor."""
    lockout = SafetyLockout.query.get_or_404(id)
    if lockout.user_id != current_user.id and not is_manager():
        abort(403)
    if lockout.status != 'applied':
        flash('Este bloqueo ya fue liberado.', 'info')
        return redirect(url_for('safety.lockout_view', id=id))
    if request.method == 'POST':
        missing = services.release_requirements_missing(lockout, request.files)
        if missing:
            flash(missing, 'danger')
        else:
            try:
                services.release_lockout(lockout, request.files, current_user.id, request.form.get('release_notes'))
                db.session.commit()
                flash('Bloqueo liberado.', 'success')
                return redirect(_safe_next(url_for('safety.lockout_view', id=id)))
            except UploadError as exc:
                db.session.rollback()
                flash(str(exc), 'danger')
    return render_template('safety/lockout_release.html', lockout=lockout)


@safety_bp.route('/work-order/<int:order_id>/procedures', methods=['POST'])
@login_required
@roles_required('supervisor')
def work_order_procedure(order_id):
    order = WorkOrder.query.get_or_404(order_id)
    proc = SafetyProcedure.query.get_or_404(request.form.get('procedure_id', type=int))
    if not SafetyProcedureLink.query.filter_by(procedure_id=proc.id, work_order_id=order.id).first():
        db.session.add(SafetyProcedureLink(procedure_id=proc.id, work_order_id=order.id))
        db.session.commit()
        flash(f'Procedimiento "{proc.name}" requerido para la OT {order.number}.', 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))
