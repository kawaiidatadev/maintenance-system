"""Pantallas del análisis RCM / FMEA."""
from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.blueprints.reliability import reliability_bp
from app.blueprints.reliability.models import (CONSEQUENCES, STATUSES, TASK_TYPES, AssetFunction, FailureMode,
                                               FunctionalFailure)
from app.core.access import audit
from app.models.equipment import Equipment


def _need(action):
    if not current_user.can('reliability', action):
        abort(403)


def _score(name):
    try:
        value = int(request.form.get(name) or 0)
    except ValueError:
        return None
    return value if 1 <= value <= 10 else None


@reliability_bp.route('/')
@login_required
def index():
    _need('ver')
    counts = dict(db.session.query(AssetFunction.equipment_id, func.count(AssetFunction.id)).group_by(AssetFunction.equipment_id))
    modes = FailureMode.query.all()
    by_equipment = {}
    for m in modes:
        eq_id = m.failure.function.equipment_id
        row = by_equipment.setdefault(eq_id, {'modes': 0, 'pending': 0, 'high': 0})
        row['modes'] += 1
        row['pending'] += m.status in ('borrador', 'revision')
        row['high'] += m.risk[0] == 'Alto'
    equipment = Equipment.query.filter(Equipment.status != 'Retirado').order_by(Equipment.code).all()
    top = sorted([m for m in modes if m.rpn and m.status != 'descartado'], key=lambda m: -m.rpn)[:10]
    return render_template('reliability/index.html', equipment=equipment, counts=counts, by_equipment=by_equipment, top=top)


@reliability_bp.route('/equipo/<int:equipment_id>')
@login_required
def analysis(equipment_id):
    _need('ver')
    equipment = Equipment.query.get_or_404(equipment_id)
    functions = AssetFunction.query.filter_by(equipment_id=equipment.id).order_by(AssetFunction.id).all()
    from app.models.frequency_group import FrequencyGroup
    groups = FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all()
    components = [equipment] + list(equipment.components)
    return render_template('reliability/analysis.html', equipment=equipment, functions=functions, consequences=CONSEQUENCES,
                           task_types=TASK_TYPES, statuses=STATUSES, groups=groups, components=components,
                           can_edit=current_user.can('reliability', 'editar'), can_approve=current_user.can('reliability', 'aprobar'))


@reliability_bp.route('/equipo/<int:equipment_id>/guardar', methods=['POST'])
@login_required
def save(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    kind = request.form.get('kind')
    back = redirect(url_for('reliability.analysis', equipment_id=equipment.id))
    if kind == 'function':
        _need('crear' if not request.form.get('item_id') else 'editar')
        item = db.session.get(AssetFunction, request.form.get('item_id', type=int) or 0) or AssetFunction(
            equipment_id=equipment.id, created_by_id=current_user.id)
        if item.equipment_id != equipment.id:
            abort(404)
        item.description = (request.form.get('description') or '').strip()
        item.standard = (request.form.get('standard') or '').strip()[:300] or None
        if not item.description:
            flash('Describe la función.', 'danger')
            return back
        db.session.add(item)
    elif kind == 'failure':
        _need('crear' if not request.form.get('item_id') else 'editar')
        function = AssetFunction.query.get_or_404(request.form.get('function_id', type=int) or 0)
        if function.equipment_id != equipment.id:
            abort(404)
        item = db.session.get(FunctionalFailure, request.form.get('item_id', type=int) or 0) or FunctionalFailure(function_id=function.id)
        item.description = (request.form.get('description') or '').strip()
        if not item.description:
            flash('Describe la falla funcional.', 'danger')
            return back
        db.session.add(item)
    elif kind == 'mode':
        _need('crear' if not request.form.get('item_id') else 'editar')
        failure = FunctionalFailure.query.get_or_404(request.form.get('failure_id', type=int) or 0)
        if failure.function.equipment_id != equipment.id:
            abort(404)
        item = db.session.get(FailureMode, request.form.get('item_id', type=int) or 0) or FailureMode(
            failure_id=failure.id, created_by_id=current_user.id)
        item.mode = (request.form.get('mode') or '').strip()[:300]
        if not item.mode:
            flash('Describe el modo de falla.', 'danger')
            return back
        for name in ('cause', 'effect', 'task'):
            setattr(item, name, (request.form.get(name) or '').strip() or None)
        item.detection = (request.form.get('detection') or '').strip()[:300] or None
        item.frequency = (request.form.get('frequency') or '').strip()[:100] or None
        item.specialty = (request.form.get('specialty') or '').strip()[:50] or None
        item.consequence = request.form.get('consequence') if request.form.get('consequence') in CONSEQUENCES else 'operacional'
        item.task_type = request.form.get('task_type') if request.form.get('task_type') in TASK_TYPES else None
        item.severity, item.occurrence, item.detectability = _score('severity'), _score('occurrence'), _score('detectability')
        component = request.form.get('component_id', type=int)
        item.component_id = component if component in [equipment.id] + [c.id for c in equipment.components] else None
        if item.status == 'validado':        # cualquier cambio a un análisis validado lo regresa a revisión
            item.status, item.validated_by_id, item.validated_at = 'revision', None, None
        db.session.add(item)
    else:
        abort(400)
    db.session.commit()
    audit('reliability', f'RCM/FMEA: {kind} guardado', f'{equipment.code}: {(request.form.get("description") or request.form.get("mode") or "")[:120]}')
    flash('Guardado.', 'success')
    return back


@reliability_bp.route('/equipo/<int:equipment_id>/borrar', methods=['POST'])
@login_required
def delete(equipment_id):
    _need('eliminar')
    equipment = Equipment.query.get_or_404(equipment_id)
    model = {'function': AssetFunction, 'failure': FunctionalFailure, 'mode': FailureMode}.get(request.form.get('kind'))
    if not model:
        abort(400)
    item = model.query.get_or_404(request.form.get('item_id', type=int) or 0)
    owner = item.equipment_id if model is AssetFunction else (item.function.equipment_id if model is FunctionalFailure
                                                              else item.failure.function.equipment_id)
    if owner != equipment.id:
        abort(404)
    db.session.delete(item)
    db.session.commit()
    audit('reliability', 'RCM/FMEA: elemento borrado', f'{equipment.code}: {request.form.get("kind")} {item.id}')
    flash('Borrado.', 'success')
    return redirect(url_for('reliability.analysis', equipment_id=equipment.id))


@reliability_bp.route('/modo/<int:mode_id>/estado', methods=['POST'])
@login_required
def mode_status(mode_id):
    mode = FailureMode.query.get_or_404(mode_id)
    target = request.form.get('status')
    if target not in STATUSES:
        abort(400)
    _need('aprobar' if target in ('validado', 'descartado') else 'editar')
    if target == 'validado' and not (mode.task_type and mode.consequence):
        flash('Para validar, indica la consecuencia y qué tipo de tarea se propone.', 'danger')
    else:
        mode.status = target
        if target == 'validado':
            mode.validated_by_id, mode.validated_at = current_user.id, datetime.utcnow()
        db.session.commit()
        audit('reliability', f'RCM/FMEA: {STATUSES[target][0]}', f'{mode.failure.function.equipment.code}: {mode.mode}')
        flash(f'Modo de falla: {STATUSES[target][0].lower()}.', 'success')
    return redirect(url_for('reliability.analysis', equipment_id=mode.failure.function.equipment_id))


@reliability_bp.route('/modo/<int:mode_id>/al-plan', methods=['POST'])
@login_required
def to_plan(mode_id):
    """Convierte la tarea de un modo VALIDADO en actividad de un grupo del plan. Si ya se hizo, no se repite."""
    _need('aprobar')
    if not current_user.can('preventive', 'crear'):
        abort(403)
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_activity import PreventiveActivity
    mode = FailureMode.query.get_or_404(mode_id)
    back = redirect(url_for('reliability.analysis', equipment_id=mode.failure.function.equipment_id))
    if mode.status != 'validado' or not mode.task or mode.task_type in ('correctivo', 'rediseno'):
        flash('Sólo un modo validado, con tarea de mantenimiento, puede pasar al plan.', 'danger')
        return back
    if mode.activity_id:
        flash('Esta tarea ya está en el plan.', 'info')
        return back
    group = FrequencyGroup.query.get_or_404(request.form.get('group_id', type=int) or 0)
    activity = PreventiveActivity(code=f'RCM-{mode.id:05d}', name=mode.task[:200], group_id=group.id, is_active=True,
                                  description=f'Origen: análisis RCM/FMEA. Modo de falla: {mode.mode}',
                                  instructions=mode.detection)
    db.session.add(activity)
    db.session.flush()
    mode.activity_id = activity.id
    db.session.commit()
    audit('reliability', 'RCM/FMEA: tarea agregada al plan', f'{mode.mode} → {group.name}')
    flash(f'Tarea agregada al grupo «{group.name}».', 'success')
    return back
