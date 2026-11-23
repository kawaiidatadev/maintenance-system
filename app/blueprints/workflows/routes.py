"""Pantallas de flujos de trabajo: bandeja de aprobación, documentos en flujo y estrategias de liberación.

Nombres de funciones pensados para el control de acceso por acción:
'approve' → aprobar, 'config' → configurar, GET → ver.
"""
from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.workflows import engine, workflows_bp
from app.blueprints.workflows.models import (DOC_TYPES, INSTANCE_STATES, PRIORITY_LABELS, WorkflowDefinition,
                                             WorkflowInstance, WorkflowStep)


def _safe_next(default):
    nxt = request.values.get('next') or ''
    return nxt if nxt.startswith('/') and not nxt.startswith('//') else default


# ---------------------------------------------------------------------------
# Bandeja
# ---------------------------------------------------------------------------
@workflows_bp.route('/')
@workflows_bp.route('/inbox')
@login_required
def inbox():
    engine.seed_examples()
    items = engine.pending_for(current_user)
    from app.models.user import User
    users = User.query.filter_by(is_active=True).order_by(User.username).all()
    mine = (WorkflowInstance.query.filter_by(requested_by_id=current_user.id)
            .order_by(WorkflowInstance.created_at.desc()).limit(20).all())
    from app.services.money import base_code
    return render_template('workflows/inbox.html', items=items, mine=mine, users=users, base=base_code(),
                           doc_url=engine.doc_url, doc_types=DOC_TYPES)


@workflows_bp.route('/<int:instance_id>/decision', methods=['POST'])
@login_required
def approve_decision(instance_id):
    instance = WorkflowInstance.query.get_or_404(instance_id)
    decision = request.form.get('decision')
    text = (request.form.get('comment') or '').strip()
    back = _safe_next(url_for('workflows.inbox'))
    try:
        if decision == 'approve':
            engine.approve(instance, current_user, text or None)
            flash(f'Aprobado: {instance.doc_label}.' if instance.state == 'approved'
                  else f'Aprobado tu nivel; pasa al nivel {instance.current_level}.', 'success')
        elif decision == 'reject':
            engine.reject(instance, current_user, text)
            flash(f'Rechazado: {instance.doc_label}.', 'warning')
        elif decision == 'delegate':
            from app.models.user import User
            engine.delegate(instance, current_user, db.session.get(User, request.form.get('user_id', type=int) or 0))
            flash('Aprobación delegada.', 'info')
        elif decision == 'comment':
            engine.comment(instance, current_user, text)
            flash('Comentario agregado.', 'info')
        else:
            flash('Acción no válida.', 'danger')
    except engine.WorkflowError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(back)


@workflows_bp.route('/bulk-approve', methods=['POST'])
@login_required
def bulk_approve():
    ids = [int(x) for x in request.form.getlist('instance_ids') if x.isdigit()]
    done, errors = 0, 0
    for instance in WorkflowInstance.query.filter(WorkflowInstance.id.in_(ids or [0])).all():
        try:
            engine.approve(instance, current_user, request.form.get('comment') or None)
            done += 1
        except engine.WorkflowError:
            db.session.rollback()
            errors += 1
    flash(f'{done} documento(s) aprobados.' + (f' {errors} omitidos (no eres aprobador).' if errors else ''),
          'success' if done else 'warning')
    return redirect(url_for('workflows.inbox'))


@workflows_bp.route('/restart-approve/<doc_type>/<int:doc_id>', methods=['POST'])
@login_required
def restart_approve(doc_type, doc_id):
    """Volver a solicitar la liberación de un documento rechazado."""
    obj = engine.load_doc(doc_type, doc_id)
    if obj is None:
        abort(404)
    inst = engine.restart(doc_type, obj, current_user)
    flash('Se volvió a solicitar la aprobación.' if inst else 'Ya no requiere aprobación; puede continuar.', 'info')
    return redirect(_safe_next(engine.doc_url(doc_type, doc_id) or url_for('workflows.documents')))


# ---------------------------------------------------------------------------
# Documentos en flujo e historial
# ---------------------------------------------------------------------------
@workflows_bp.route('/documents')
@login_required
def documents():
    query = WorkflowInstance.query
    if request.args.get('doc_type') in DOC_TYPES:
        query = query.filter_by(doc_type=request.args['doc_type'])
    if request.args.get('state') in INSTANCE_STATES:
        query = query.filter_by(state=request.args['state'])
    items = query.order_by(WorkflowInstance.created_at.desc()).limit(500).all()
    return render_template('workflows/documents.html', items=items, doc_types=DOC_TYPES, states=INSTANCE_STATES,
                           doc_url=engine.doc_url)


@workflows_bp.route('/instance/<int:instance_id>')
@login_required
def instance_view(instance_id):
    instance = WorkflowInstance.query.get_or_404(instance_id)
    obj = engine.load_doc(instance.doc_type, instance.doc_id)
    approvers = {s.level: engine.step_approvers(s) for s in (instance.definition.steps if instance.definition else [])}
    return render_template('workflows/instance.html', instance=instance, obj=obj, approvers=approvers,
                           badges=engine.status_badges(instance.doc_type, obj) if obj else [],
                           can_act=engine.is_approver(instance, current_user), doc_url=engine.doc_url,
                           doc_types=DOC_TYPES)


# ---------------------------------------------------------------------------
# Estrategias de liberación
# ---------------------------------------------------------------------------
def _profiles():
    from app.core.models import Profile
    return Profile.query.filter_by(is_active=True).order_by(Profile.name).all()


@workflows_bp.route('/definitions')
@login_required
def definitions():
    engine.seed_examples()
    items = WorkflowDefinition.query.order_by(WorkflowDefinition.doc_type, WorkflowDefinition.sequence).all()
    return render_template('workflows/definitions.html', items=items, doc_types=DOC_TYPES,
                           priorities=PRIORITY_LABELS, profiles=_profiles())


def _parse_definition(defn, form):
    defn.name = (form.get('name') or defn.name or 'Estrategia').strip()[:150]
    if form.get('doc_type') in DOC_TYPES:
        defn.doc_type = form.get('doc_type')
    defn.description = (form.get('description') or '').strip()[:300] or None
    try:
        defn.sequence = int(form.get('sequence') or 10)
    except ValueError:
        defn.sequence = 10
    raw = (form.get('min_amount') or '').replace(',', '').strip()
    try:
        defn.min_amount = Decimal(raw) if raw else None
    except InvalidOperation:
        raise ValueError('Monto mínimo inválido.')
    defn.min_priority = form.get('min_priority') if form.get('min_priority') in PRIORITY_LABELS else None
    defn.equipment_criticality = (form.get('equipment_criticality') or '').upper().replace(' ', '')[:20] or None
    defn.work_type = form.get('work_type') if form.get('work_type') in ('corrective', 'preventive') else None


@workflows_bp.route('/definitions/new', methods=['POST'])
@login_required
def definition_config_new():
    defn = WorkflowDefinition(is_active=False)
    try:
        _parse_definition(defn, request.form)
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('workflows.definitions'))
    defn.steps = [WorkflowStep(level=1, name='Nivel 1', approver_profile='supervisor')]
    db.session.add(defn)
    db.session.commit()
    engine._audit('Estrategia creada', defn.name)
    flash('Estrategia creada (inactiva). Configura sus niveles y actívala.', 'success')
    return redirect(url_for('workflows.definition_edit', definition_id=defn.id))


@workflows_bp.route('/definitions/<int:definition_id>', methods=['GET', 'POST'])
@login_required
def definition_edit(definition_id):
    defn = WorkflowDefinition.query.get_or_404(definition_id)
    if request.method == 'POST':
        return definition_config_save(definition_id)
    preview = _preview(defn)
    from app.models.user import User
    return render_template('workflows/definition_edit.html', defn=defn, doc_types=DOC_TYPES,
                           priorities=PRIORITY_LABELS, profiles=_profiles(), preview=preview,
                           users=User.query.filter_by(is_active=True).order_by(User.username).all())


@workflows_bp.route('/definitions/<int:definition_id>/save', methods=['POST'])
@login_required
def definition_config_save(definition_id):
    defn = WorkflowDefinition.query.get_or_404(definition_id)
    try:
        _parse_definition(defn, request.form)
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('workflows.definition_edit', definition_id=definition_id))
    db.session.commit()
    engine._audit('Estrategia modificada', defn.name)
    flash('Estrategia guardada.', 'success')
    return redirect(url_for('workflows.definition_edit', definition_id=definition_id))


@workflows_bp.route('/definitions/<int:definition_id>/toggle', methods=['POST'])
@login_required
def definition_config_toggle(definition_id):
    defn = WorkflowDefinition.query.get_or_404(definition_id)
    if not defn.is_active and not defn.steps:
        flash('Agrega al menos un nivel antes de activarla.', 'danger')
    else:
        defn.is_active = not defn.is_active
        db.session.commit()
        engine._audit('Estrategia activada' if defn.is_active else 'Estrategia desactivada', defn.name)
        flash(f'Estrategia {"activada" if defn.is_active else "desactivada"}.', 'success')
    return redirect(_safe_next(url_for('workflows.definitions')))


@workflows_bp.route('/definitions/<int:definition_id>/steps', methods=['POST'])
@login_required
def step_config_save(definition_id):
    defn = WorkflowDefinition.query.get_or_404(definition_id)
    step_id = request.form.get('step_id', type=int)
    step = WorkflowStep.query.get(step_id) if step_id else None
    if step and step.definition_id != defn.id:
        abort(400)
    if step is None:
        step = WorkflowStep(definition_id=defn.id,
                            level=(max((s.level for s in defn.steps), default=0) + 1))
        db.session.add(step)
    step.name = (request.form.get('name') or f'Nivel {step.level}').strip()[:120]
    approver = request.form.get('approver') or ''
    if approver.startswith('user:'):
        step.approver_user_id, step.approver_profile = int(approver[5:]), None
    elif approver.startswith('profile:'):
        step.approver_profile, step.approver_user_id = approver[8:], None
    step.required_approvals = max(1, request.form.get('required_approvals', 1, type=int) or 1)
    step.escalate_days = request.form.get('escalate_days', type=int) or None
    step.allow_delegation = bool(request.form.get('allow_delegation'))
    db.session.commit()
    engine._audit('Nivel de estrategia', f'{defn.name} · nivel {step.level} · {step.approver_label}')
    flash('Nivel guardado.', 'success')
    return redirect(url_for('workflows.definition_edit', definition_id=defn.id))


@workflows_bp.route('/definitions/steps/<int:step_id>/drop', methods=['POST'])
@login_required
def step_config_drop(step_id):
    step = WorkflowStep.query.get_or_404(step_id)
    defn = step.definition
    if WorkflowInstance.query.filter_by(definition_id=defn.id, state='pending', current_level=step.level).count():
        flash('Hay documentos pendientes en este nivel; resuélvelos antes de quitarlo.', 'danger')
    else:
        db.session.delete(step)
        db.session.commit()
        for idx, s in enumerate(sorted(defn.steps, key=lambda x: x.level), start=1):
            s.level = idx
        if not defn.steps:
            defn.is_active = False
        db.session.commit()
        flash('Nivel quitado.', 'info')
    return redirect(url_for('workflows.definition_edit', definition_id=defn.id))


def _preview(defn, limit=25):
    """Documentos abiertos a los que aplicaría la estrategia (vista previa)."""
    rows = []
    try:
        if defn.doc_type == 'work_order':
            from app.models.work_order import WorkOrder
            docs = (WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned')))
                    .order_by(WorkOrder.created_at.desc()).limit(200).all())
        elif defn.doc_type == 'external_service':
            from app.blueprints.external_services.models import ExternalService
            docs = (ExternalService.query.filter_by(status='en_proceso', is_deleted=False)
                    .order_by(ExternalService.created_at.desc()).limit(200).all())
        else:
            docs = []
        for obj in docs:
            amount, note = engine.doc_amount(defn.doc_type, obj)
            if defn.steps and engine.matches(defn, defn.doc_type, obj, amount):
                rows.append({'label': engine.doc_label(defn.doc_type, obj), 'amount': amount, 'note': note,
                             'url': engine.doc_url(defn.doc_type, obj.id),
                             'priority': engine.doc_priority(defn.doc_type, obj)})
            if len(rows) >= limit:
                break
    except Exception:
        db.session.rollback()
    return rows
