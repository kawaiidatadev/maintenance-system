"""Administración de miembros y roles del módulo de Paros de línea (independiente del sistema)."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from app import db
from app.blueprints.line_stops import line_stops_bp
from app.blueprints.line_stops.membership import (MODULE_ROLES, LineStopMember, can_configure, ls_role,
                                                  set_member)
from app.models.user import User
from app.blueprints.line_stops.catalog import LineStopPosition, positions as ls_positions


def _position_from_form():
    """Puesto elegido (v2.21) o, en formularios anteriores, el rol base."""
    pid = request.form.get('position_id', type=int)
    if pid:
        pos = db.session.get(LineStopPosition, pid)
        if pos is not None and pos.is_active:
            return pos, pos.function
        return None, None
    role = request.form.get('module_role')
    return None, (role if role in MODULE_ROLES else None)


def _audit(action, details):
    try:
        from app.core.access import audit
        audit('line_stops', action, details)
    except Exception:
        db.session.rollback()


@line_stops_bp.route('/members')
@login_required
def members():
    if not can_configure(current_user):
        abort(403)
    from app.models.areas import AreaResponsible
    rows = (LineStopMember.query.join(User, User.id == LineStopMember.user_id)
            .order_by(LineStopMember.is_active.desc(), User.username).all())
    areas_by_user = {}
    for resp in AreaResponsible.query.filter_by(is_active=True).all():
        if resp.area:
            areas_by_user.setdefault(resp.user_id, []).append(f'{resp.area.name} ({resp.position})')
    member_ids = {m.user_id for m in rows}
    q = (request.args.get('q') or '').strip()
    candidates = User.query.filter(User.is_active.is_(True), ~User.id.in_(member_ids or [0]))
    if q:
        like = f'%{q}%'
        candidates = candidates.filter(or_(User.username.ilike(like), User.full_name.ilike(like),
                                           User.department.ilike(like)))
    counts = dict(db.session.query(LineStopMember.module_role, func.count(LineStopMember.id))
                  .filter(LineStopMember.is_active.is_(True)).group_by(LineStopMember.module_role).all())
    pos_list = ls_positions()
    pos_counts = {}
    for m in rows:
        if m.is_active:
            key = m.position_id or next((p.id for p in sorted(pos_list, key=lambda p: (p.level, p.id))
                                         if p.function == m.module_role), None)
            pos_counts[key] = pos_counts.get(key, 0) + 1
    return render_template('line_stops/members.html', rows=rows, roles=MODULE_ROLES, counts=counts,
                           positions=pos_list, pos_counts=pos_counts,
                           candidates=candidates.order_by(User.username).limit(300).all(),
                           areas_by_user=areas_by_user)


@line_stops_bp.route('/members/add', methods=['POST'])
@login_required
def members_add():
    if not can_configure(current_user):
        abort(403)
    pos, role = _position_from_form()
    ids = [int(x) for x in request.form.getlist('user_ids') if x.isdigit()]
    if role not in MODULE_ROLES or not ids:
        flash('Selecciona al menos un usuario y un puesto del módulo.', 'danger')
        return redirect(url_for('line_stops.members'))
    names = []
    for user in User.query.filter(User.id.in_(ids)).all():
        member = set_member(user, role, current_user.id, request.form.get('notes'), position=pos)
        names.append(user.username)
    db.session.commit()
    label = pos.name if pos else MODULE_ROLES[role][0]
    _audit('Miembros agregados al módulo de paros', f'{", ".join(names)} → {label}')
    flash(f'{len(names)} usuario(s) agregado(s) como {label}.', 'success')
    return redirect(url_for('line_stops.members'))


@line_stops_bp.route('/members/<int:member_id>/update', methods=['POST'])
@login_required
def members_update(member_id):
    if not can_configure(current_user):
        abort(403)
    member = LineStopMember.query.get_or_404(member_id)
    action = request.form.get('action')
    if action == 'role':
        pos, role = _position_from_form()
        if role not in MODULE_ROLES:
            abort(400)
        if member.user_id == current_user.id and role != 'admin' and current_user.role != 'admin':
            flash('No puedes quitarte a ti mismo la administración del módulo.', 'danger')
            return redirect(url_for('line_stops.members'))
        old = member.role_label
        set_member(member.user, role, current_user.id, position=pos)
        db.session.commit()
        _audit('Cambio de puesto en paros', f'{member.user.username}: {old} → {member.role_label}')
        flash(f'{member.user.username}: ahora es {member.role_label}.', 'success')
    elif action == 'toggle':
        if member.user_id == current_user.id and current_user.role != 'admin':
            flash('No puedes desactivarte a ti mismo.', 'danger')
            return redirect(url_for('line_stops.members'))
        member.is_active = not member.is_active
        db.session.commit()
        _audit('Miembro de paros activado/desactivado', f'{member.user.username}: {member.is_active}')
        flash(f'{member.user.username} {"reactivado" if member.is_active else "retirado del módulo"}.', 'success')
    return redirect(url_for('line_stops.members'))
