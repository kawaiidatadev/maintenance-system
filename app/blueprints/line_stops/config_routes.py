"""Configuración del módulo de Paros de línea (v2.21): puestos (jerarquía), causas y confirmación.

Cada empresa organiza su jerarquía como trabaja hoy: puede tener dos o tres niveles de supervisión, llamar «Jefe de
turno» a quien supervisa o «Gerente de planta» a quien confirma, y escalar por tiempo a quien corresponda. Los
puestos se apoyan en una función base, así el flujo (iniciar → confirmar → confirmación oficial → resolver) no cambia.
"""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.line_stops import line_stops_bp
from app.blueprints.line_stops.catalog import (FUNCTIONS, TRIGGER_KINDS, LineStopCause, LineStopPosition, causes,
                                               clear_cache, positions, unique_key)
from app.blueprints.line_stops.membership import LineStopMember, can_configure


def _guard():
    if not can_configure(current_user):
        abort(403)
    clear_cache()


def _audit(action, details):
    try:
        from app.core.access import audit
        audit('line_stops', action, details)
    except Exception:   # noqa: BLE001
        db.session.rollback()


def _int(name, default=None, lo=None, hi=None):
    value = request.form.get(name, type=int)
    if value is None:
        return default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


@line_stops_bp.route('/config')
@login_required
def config():
    _guard()
    from app.core.settings_schema import cfg
    from app.models.areas import AreaResponsible
    pos = positions(active_only=False)
    members = {}
    for m in LineStopMember.query.filter_by(is_active=True).all():
        members[m.position_id] = members.get(m.position_id, 0) + 1
    areas = {}
    for r in AreaResponsible.query.filter_by(is_active=True).all():
        areas[r.position_id] = areas.get(r.position_id, 0) + 1
    return render_template('line_stops/config.html', positions=pos, causes=causes(active_only=False),
                           functions=FUNCTIONS, trigger_kinds=TRIGGER_KINDS, members=members, areas=areas,
                           require_confirmation=cfg('line_stops.require_confirmation'),
                           auto_incident=cfg('line_stops.auto_incident'))


@line_stops_bp.route('/config/puesto', methods=['POST'])
@login_required
def config_position():
    _guard()
    action = request.form.get('action')
    if action == 'add':
        name = (request.form.get('name') or '').strip()[:80]
        function = request.form.get('function')
        if not name or function not in FUNCTIONS:
            flash('Escribe el nombre del puesto y elige qué puede hacer.', 'danger')
            return redirect(url_for('line_stops.config'))
        pos = LineStopPosition(key=unique_key(LineStopPosition, name), name=name, function=function,
                               description=(request.form.get('description') or '').strip()[:200] or None,
                               level=_int('level', 10, 0, 999), escalate_minutes=_int('escalate_minutes', None, 1, 10080))
        db.session.add(pos)
        db.session.commit()
        _audit('Puesto de paros agregado', f'{pos.name} ({function})')
        flash(f'Puesto «{pos.name}» agregado.', 'success')
        return redirect(url_for('line_stops.config'))

    pos = db.session.get(LineStopPosition, request.form.get('id', type=int) or 0) or abort(404)
    if action == 'toggle':
        if pos.is_active and LineStopMember.query.filter_by(position_id=pos.id, is_active=True).first():
            flash(f'«{pos.name}» tiene personas asignadas: cámbialas de puesto antes de desactivarlo.', 'warning')
            return redirect(url_for('line_stops.config'))
        pos.is_active = not pos.is_active
        db.session.commit()
        _audit('Puesto de paros activado/desactivado', f'{pos.name}: {pos.is_active}')
        flash(f'«{pos.name}» {"activado" if pos.is_active else "desactivado"}.', 'success')
        return redirect(url_for('line_stops.config'))

    if action == 'save':
        from app.models.areas import AreaResponsible
        name = (request.form.get('name') or '').strip()[:80]
        function = request.form.get('function')
        if not name or function not in FUNCTIONS:
            flash('El puesto necesita nombre y función.', 'danger')
            return redirect(url_for('line_stops.config'))
        if function != pos.function:
            in_areas = AreaResponsible.query.filter_by(position_id=pos.id, is_active=True).count()
            if in_areas and function not in ('line_leader', 'supervisor', 'manager'):
                flash(f'«{pos.name}» es responsable en {in_areas} área(s); esa función no se asigna por área.', 'warning')
                return redirect(url_for('line_stops.config'))
            # quienes tienen el puesto toman la nueva función (lo que pueden hacer en el módulo)
            for m in LineStopMember.query.filter_by(position_id=pos.id).all():
                m.module_role = function
            for r in AreaResponsible.query.filter_by(position_id=pos.id).all():
                r.position = function
        old = f'{pos.name} ({pos.function})'
        pos.name, pos.function = name, function
        pos.description = (request.form.get('description') or '').strip()[:200] or None
        pos.level = _int('level', pos.level, 0, 999)
        pos.escalate_minutes = _int('escalate_minutes', None, 1, 10080)
        db.session.commit()
        _audit('Puesto de paros modificado', f'{old} → {pos.name} ({pos.function})')
        flash(f'Puesto «{pos.name}» guardado.', 'success')
    return redirect(url_for('line_stops.config'))


@line_stops_bp.route('/config/causa', methods=['POST'])
@login_required
def config_cause():
    _guard()
    action = request.form.get('action')
    kinds = ','.join(k for k in request.form.getlist('kinds') if k in TRIGGER_KINDS)
    maint = bool(request.form.get('is_maintenance'))
    if action == 'add':
        name = (request.form.get('name') or '').strip()[:80]
        if not name:
            flash('Escribe el nombre de la causa.', 'danger')
            return redirect(url_for('line_stops.config'))
        last = db.session.query(db.func.max(LineStopCause.sort_order)).scalar() or 0
        cause = LineStopCause(key=unique_key(LineStopCause, name), name=name, is_maintenance=maint,
                              trigger_kinds=kinds if maint else '', needs_trigger=bool(request.form.get('needs_trigger')) and maint,
                              description=(request.form.get('description') or '').strip()[:200] or None,
                              sort_order=last + 10)
        db.session.add(cause)
        db.session.commit()
        _audit('Causa de paro agregada', cause.name)
        flash(f'Causa «{cause.name}» agregada.', 'success')
        return redirect(url_for('line_stops.config'))

    cause = db.session.get(LineStopCause, request.form.get('id', type=int) or 0) or abort(404)
    if action == 'toggle':
        cause.is_active = not cause.is_active
        db.session.commit()
        _audit('Causa de paro activada/desactivada', f'{cause.name}: {cause.is_active}')
        flash(f'«{cause.name}» {"activada" if cause.is_active else "desactivada"}.', 'success')
    elif action == 'save':
        name = (request.form.get('name') or '').strip()[:80]
        if not name:
            flash('La causa necesita nombre.', 'danger')
            return redirect(url_for('line_stops.config'))
        cause.name = name
        cause.description = (request.form.get('description') or '').strip()[:200] or None
        cause.is_maintenance = maint
        cause.trigger_kinds = kinds if maint else ''
        cause.needs_trigger = bool(request.form.get('needs_trigger')) and maint and bool(kinds)
        cause.sort_order = _int('sort_order', cause.sort_order, 0, 9999)
        db.session.commit()
        _audit('Causa de paro modificada', cause.name)
        flash(f'Causa «{cause.name}» guardada.', 'success')
    return redirect(url_for('line_stops.config'))


@line_stops_bp.route('/config/opciones', methods=['POST'])
@login_required
def config_options():
    _guard()
    from app.models.setting import Setting
    for key in ('line_stops.require_confirmation', 'line_stops.auto_incident'):
        Setting.set(key, 'true' if request.form.get(key) else 'false')
    db.session.commit()
    _audit('Opciones del módulo de paros', ', '.join(f'{k}={bool(request.form.get(k))}' for k in
                                                    ('line_stops.require_confirmation', 'line_stops.auto_incident')))
    flash('Opciones guardadas.', 'success')
    return redirect(url_for('line_stops.config'))
