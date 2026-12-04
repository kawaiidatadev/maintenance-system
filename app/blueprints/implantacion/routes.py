from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.implantacion import implantacion_bp, services
from app.blueprints.implantacion.models import ImplStep, MaintenanceAudit
from app.blueprints.implantacion.steps import AUDIT, AUDIT_SCALE, STEP_BY_KEY


@implantacion_bp.route('/')
@login_required
def index():
    data = services.overview(fresh=True)
    selected = request.args.get('fase')
    phase = next((p for p in data['phases'] if p['key'] == selected), None) \
        or next((p for p in data['phases'] if p['state'] == 'current'), data['phases'][-1])
    last = MaintenanceAudit.query.order_by(MaintenanceAudit.created_at.desc()).first()
    return render_template('implantacion/index.html', data=data, phase=phase, last_audit=last)


@implantacion_bp.route('/paso/<key>', methods=['POST'])
@login_required
def step_update(key):
    step = STEP_BY_KEY.get(key) or abort(404)
    track = ImplStep.query.filter_by(step_key=key).first() or ImplStep(step_key=key)
    status = request.form.get('status') or None
    notes = (request.form.get('notes') or '').strip()
    nxt = request.form.get('next') or ''
    back = redirect(nxt if nxt.startswith('/') and not nxt.startswith('//') else
                    url_for('implantacion.index', fase=request.form.get('fase')) + f'#paso-{key}')
    quick = request.form.get('quick')
    if quick in ('done', 'na', 'reopen'):
        # Botones rápidos: «Marcar como completada», «Omitir» y «Reabrir». Quedan registrados con quién y cuándo.
        who = current_user.full_name or current_user.username
        track.status = None if quick == 'reopen' else quick
        if quick == 'done':
            track.notes = notes or track.notes or f'Completada por {who}'
        elif quick == 'na':
            track.notes = notes or f'Omitida por el usuario {who}'
        track.updated_by_id = current_user.id
        track.updated_at = datetime.utcnow()
        db.session.add(track)
        db.session.commit()
        from app.core.access import audit
        audit('implantacion', f'Paso: {step.title}', {'done': 'completada', 'na': 'omitida', 'reopen': 'reabierta'}[quick])
        flash({'done': f'«{step.title}» marcada como completada.', 'na': f'«{step.title}» omitida por {who}.',
               'reopen': f'«{step.title}» vuelve a quedar pendiente.'}[quick], 'success')
        return back
    if status in ('done', 'na') and len(notes) < 5:
        flash('Escribe la evidencia o el motivo antes de cerrar el paso.', 'warning')
        return back
    if status == 'done' and step.check:
        flash('Este paso se marca solo cuando los datos están completos.', 'warning')
        return back
    track.status = status if status in ('done', 'na') else None
    track.responsible = (request.form.get('responsible') or '').strip() or None
    due = request.form.get('due_date')
    try:
        track.due_date = datetime.strptime(due, '%Y-%m-%d').date() if due else None
    except ValueError:
        track.due_date = None
    track.notes = notes or None
    track.updated_by_id = current_user.id
    db.session.add(track)
    db.session.commit()
    from app.core.access import audit
    audit('implantacion', f'Paso: {step.title}', f'estado={track.status or "automático"}')
    flash('Paso actualizado.', 'success')
    return back


@implantacion_bp.route('/auditoria', methods=['GET', 'POST'])
@login_required
def audit():
    if request.method == 'POST':
        answers, missing = {}, 0
        for key, _, questions in AUDIT:
            for i in range(len(questions)):
                value = request.form.get(f'{key}_{i}')
                if value not in ('0', '1', '2', '3'):
                    missing += 1
                else:
                    answers[f'{key}_{i}'] = int(value)
        if missing:
            flash(f'Faltan {missing} respuestas.', 'warning')
            return render_template('implantacion/audit.html', sections=AUDIT, scale=AUDIT_SCALE, answers=answers,
                                   history=_history())
        scores, total = services.score(answers)
        db.session.add(MaintenanceAudit(answers=answers, scores=scores, total=total, baseline=_baseline(),
                                        notes=request.form.get('notes'), user_id=current_user.id))
        db.session.commit()
        from app.core.access import audit as log
        log('implantacion', 'Auditoría de mantenimiento', f'{total} %')
        flash(f'Auditoría guardada: {total} %. Quedó la línea base de hoy.', 'success')
        return redirect(url_for('implantacion.audit'))
    return render_template('implantacion/audit.html', sections=AUDIT, scale=AUDIT_SCALE, answers={}, history=_history())


def _history():
    return MaintenanceAudit.query.order_by(MaintenanceAudit.created_at.desc()).limit(6).all()


def _baseline():
    try:
        from app.blueprints.metodo.services import kpis, month_range
        now = datetime.utcnow()
        data = kpis(*month_range(now.year, now.month), with_costs=False)
        return {k: data[k] for k in ('availability', 'mttr', 'mtbf', 'compliance', 'imc', 'open', 'failures')}
    except Exception:
        return {}
