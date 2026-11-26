"""Versiones del plan de mantenimiento y su ciclo de vida (activo, suspendido, obsoleto).

Cada vez que se guarda un grupo o se agregan o quitan actividades, se toma una «foto» del plan. Si nada cambió, no se crea
otra versión (generación idempotente). Las versiones no se pueden editar ni borrar: son el historial del plan.
"""
import json
from datetime import datetime

from flask import abort, flash, g, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.preventive import preventive_bp

PLAN_STATUSES = {'activo': ('Activo', 'success'), 'suspendido': ('Suspendido', 'warning'), 'obsoleto': ('Obsoleto', 'secondary')}


class PlanVersion(db.Model):
    __tablename__ = 'plan_versions'

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id', ondelete='CASCADE'), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    note = db.Column(db.String(300))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_by_name = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('group_id', 'version', name='uq_plan_version'),)

    @property
    def data(self):
        return json.loads(self.snapshot)


def take_snapshot(group):
    acts = sorted([a for a in group.activities if a.is_active], key=lambda a: a.id) if hasattr(group, 'activities') else []
    if not acts:
        from app.models.preventive_activity import PreventiveActivity
        acts = PreventiveActivity.query.filter_by(group_id=group.id, is_active=True).order_by(PreventiveActivity.id).all()
    return {
        'name': group.name, 'description': group.description, 'freq_type': group.freq_type, 'freq_value': group.freq_value,
        'tolerance_days': group.tolerance_days, 'responsible_role': group.responsible_role,
        'assigned_to': group.assigned_to.username if group.assigned_to else None, 'requires_shutdown': bool(group.requires_shutdown),
        'is_legal_requirement': bool(group.is_legal_requirement), 'is_active': bool(group.is_active),
        'status': getattr(group, 'plan_status', None) or ('activo' if group.is_active else 'suspendido'),
        'equipment': sorted(e.code for e in group.equipments),
        'activities': [{'code': a.code, 'name': a.name, 'instructions': a.instructions or ''} for a in acts],
    }


def save_version(group, note=None):
    """Guarda una versión si el plan cambió desde la última. Devuelve la versión nueva o None."""
    data = take_snapshot(group)
    last = PlanVersion.query.filter_by(group_id=group.id).order_by(PlanVersion.version.desc()).first()
    if last and last.data == data:
        return None
    version = PlanVersion(group_id=group.id, version=(last.version + 1) if last else 1, snapshot=json.dumps(data, ensure_ascii=False),
                          note=(note or '')[:300] or None, created_by_id=getattr(current_user, 'id', None),
                          created_by_name=getattr(current_user, 'username', None))
    db.session.add(version)
    db.session.commit()
    return version


def diff(old, new):
    """Lista de cambios legibles entre dos fotos del plan."""
    if not old:
        return ['Versión inicial']
    labels = {'name': 'Nombre', 'freq_value': 'Frecuencia', 'freq_type': 'Unidad de frecuencia', 'tolerance_days': 'Margen (días)',
              'assigned_to': 'Responsable', 'requires_shutdown': 'Requiere paro', 'status': 'Estado', 'description': 'Descripción'}
    out = [f'{label}: {old.get(k)} → {new.get(k)}' for k, label in labels.items() if old.get(k) != new.get(k)]
    a_old = {a['code']: a['name'] for a in old.get('activities', [])}
    a_new = {a['code']: a['name'] for a in new.get('activities', [])}
    out += [f'+ Actividad: {a_new[c]}' for c in a_new if c not in a_old]
    out += [f'− Actividad: {a_old[c]}' for c in a_old if c not in a_new]
    out += [f'Actividad modificada: {a_new[c]}' for c in a_new if c in a_old and a_old[c] != a_new[c]]
    e_old, e_new = set(old.get('equipment', [])), set(new.get('equipment', []))
    out += [f'+ Equipo: {c}' for c in sorted(e_new - e_old)] + [f'− Equipo: {c}' for c in sorted(e_old - e_new)]
    return out or ['Sin cambios visibles']


# Endpoints que modifican un plan: después de un guardado exitoso se toma la foto
_PLAN_ENDPOINTS = {'preventive.group_create', 'preventive.group_edit', 'preventive.group_activity_add',
                   'preventive.group_activity_delete', 'preventive.group_activity_add_from_catalog'}


@preventive_bp.before_app_request
def _remember_group():
    if request.endpoint == 'preventive.group_activity_delete' and request.method == 'POST':
        from app.models.preventive_activity import PreventiveActivity
        act = db.session.get(PreventiveActivity, (request.view_args or {}).get('activity_id') or 0)
        g.plan_group_id = act.group_id if act else None


@preventive_bp.after_app_request
def _version_after_change(response):
    if request.endpoint not in _PLAN_ENDPOINTS or response.status_code not in (200, 302):
        return response
    if request.endpoint != 'preventive.group_activity_add_from_catalog' and request.method != 'POST':
        return response
    try:
        from app.models.frequency_group import FrequencyGroup
        group_id = (request.view_args or {}).get('group_id') or getattr(g, 'plan_group_id', None)
        group = db.session.get(FrequencyGroup, group_id) if group_id else None
        if group is None and request.endpoint == 'preventive.group_create':
            group = FrequencyGroup.query.order_by(FrequencyGroup.id.desc()).first()
        if group is not None:
            save_version(group, {'preventive.group_create': 'Creación del plan'}.get(request.endpoint))
    except Exception:
        db.session.rollback()
    return response


@preventive_bp.route('/plan/<int:group_id>/versiones', methods=['GET', 'POST'])
@login_required
def plan_versions(group_id):
    from app.models.frequency_group import FrequencyGroup
    from app.core.access import audit
    group = FrequencyGroup.query.get_or_404(group_id)
    if request.method == 'POST':
        if not current_user.can('preventive', 'aprobar'):
            abort(403)
        action = request.form.get('action')
        reason = (request.form.get('reason') or '').strip()
        if action in ('suspendido', 'obsoleto', 'activo'):
            if action != 'activo' and not reason:
                flash('Escribe el motivo.', 'danger')
                return redirect(url_for('preventive.plan_versions', group_id=group.id))
            group.plan_status = action
            group.is_active = action == 'activo'
            db.session.commit()
            from app.services import schedule_service
            schedule_service.sync_group_schedules(group)
            save_version(group, f'{PLAN_STATUSES[action][0]}: {reason}' if reason else PLAN_STATUSES[action][0])
            audit('preventive', f'Plan {PLAN_STATUSES[action][0].lower()}', f'{group.name}: {reason}')
            flash(f'Plan {PLAN_STATUSES[action][0].lower()}.', 'success')
        elif action == 'snapshot':
            v = save_version(group, reason or 'Versión guardada a mano')
            flash(f'Versión {v.version} guardada.' if v else 'No hay cambios desde la última versión.', 'info')
        return redirect(url_for('preventive.plan_versions', group_id=group.id))
    versions = PlanVersion.query.filter_by(group_id=group.id).order_by(PlanVersion.version).all()
    rows, prev = [], None
    for v in versions:
        rows.append({'v': v, 'changes': diff(prev, v.data)})
        prev = v.data
    status = getattr(group, 'plan_status', None) or ('activo' if group.is_active else 'suspendido')
    return render_template('preventive/plan_versions.html', group=group, rows=list(reversed(rows)), status=status,
                           statuses=PLAN_STATUSES, can_approve=current_user.can('preventive', 'aprobar'))
