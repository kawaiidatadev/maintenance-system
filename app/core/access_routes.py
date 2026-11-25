"""Sucesión de administradores y entrega de pendientes."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core.access import audit
from app.core.models import AdminSuccessor, AuditLog
from app.core.routes import config_bp, require
from app.services import handover as handover_service
from app.services import succession as succession_service


def _admin_only():
    require()
    if current_user.role != 'admin':
        abort(403)


@config_bp.route('/succession', methods=['GET', 'POST'])
@login_required
def succession():
    _admin_only()
    from app.models.user import User
    if request.method == 'POST':
        action = request.form.get('action')
        line = succession_service.successors()
        if action == 'add':
            user = User.query.get_or_404(request.form.get('successor_id', type=int) or 0)
            if user.role == 'admin':
                flash('Esa persona ya es administradora.', 'info')
            elif not user.is_active:
                flash('Esa cuenta está desactivada.', 'danger')
            elif any(s.user_id == user.id for s in line):
                flash('Ya está en la lista.', 'info')
            else:
                db.session.add(AdminSuccessor(user_id=user.id, position=len(line) + 1, created_by_id=current_user.id,
                                              notes=(request.form.get('successor_notes') or '').strip()[:200] or None))
                db.session.commit()
                audit('security', 'Sucesor designado', user.username)
                flash(f'{user.full_name or user.username} quedó en la lista de sucesores.', 'success')
        else:
            row = AdminSuccessor.query.get_or_404(request.form.get('row_id', type=int) or 0)
            if action == 'remove':
                name = row.user.username
                db.session.delete(row)
                db.session.flush()
                for i, s in enumerate(succession_service.successors(), 1):
                    s.position = i
                db.session.commit()
                audit('security', 'Sucesor retirado', name)
                flash(f'{name} salió de la lista.', 'success')
            elif action in ('up', 'down'):
                i = [s.id for s in line].index(row.id)
                j = i + (-1 if action == 'up' else 1)
                if 0 <= j < len(line):
                    line[i], line[j] = line[j], line[i]
                    for n, s in enumerate(line, 1):
                        s.position = n
                    db.session.commit()
                    audit('security', 'Orden de sucesión', ' → '.join(s.user.username for s in line))
        return redirect(url_for('config.succession'))
    line = succession_service.successors()
    taken = {s.user_id for s in line}
    candidates = [u for u in User.query.filter_by(is_active=True).order_by(User.username)
                  if u.role != 'admin' and u.id not in taken]
    from app.services.ldap_auth import LdapSettings
    groups = [g for key, g in LdapSettings.load().role_groups if key == 'admin']
    history = (AuditLog.query.filter(AuditLog.category == 'security',
                                     AuditLog.action.in_(['Primer administrador', 'Sucesión: nuevo administrador',
                                                          'Sucesor designado', 'Sucesor retirado', 'Orden de sucesión']))
               .order_by(AuditLog.id.desc()).limit(15).all())
    return render_template('config/succession.html', admins=succession_service.admin_status(), line=line,
                           candidates=candidates, groups=groups, history=history,
                           days=succession_service.inactive_days())


@config_bp.route('/handover', methods=['GET', 'POST'])
@login_required
def handover():
    _admin_only()
    from app.models.user import User
    if request.method == 'POST':
        source = User.query.get_or_404(request.form.get('from_user', type=int) or 0)
        target = User.query.get_or_404(request.form.get('to_user', type=int) or 0)
        keys = request.form.getlist('kinds')
        if source.id == target.id or not target.is_active:
            flash('Elige a otra persona activa para recibir los pendientes.', 'danger')
        elif not keys:
            flash('Marca al menos un tipo de pendiente.', 'danger')
        else:
            moved = handover_service.transfer(source, target, keys)
            labels = {k[0]: k[1] for k in handover_service.KINDS}
            detail = ', '.join(f'{labels[k]}: {n}' for k, n in moved.items() if n)
            audit('users', 'Entrega de pendientes', f'{source.username} → {target.username}. {detail or "Nada que mover"}')
            flash(f'Entregado a {target.full_name or target.username}. {detail or "No había pendientes de esos tipos."}', 'success')
            if request.form.get('deactivate') and source.id != current_user.id and source.is_active:
                if succession_service.is_last_admin(source):
                    flash('No se desactivó: es la única persona administradora.', 'warning')
                else:
                    source.is_active = False
                    db.session.commit()
                    audit('users', 'Activar/desactivar usuario', f'{source.username}: inactivo')
                    flash(f'{source.username} quedó desactivado. Su historial se conserva.', 'success')
        return redirect(url_for('config.handover', usuario=source.id))
    people = User.query.filter(User.deleted_at.is_(None)).order_by(User.is_active, User.username).all()
    source = db.session.get(User, request.args.get('usuario', type=int) or 0)
    return render_template('config/handover.html', people=people, source=source,
                           receivers=[u for u in people if u.is_active and (not source or u.id != source.id)],
                           rows=handover_service.pending(source) if source else [],
                           loans=handover_service.loans(source) if source else [])
