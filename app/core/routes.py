"""Centro de configuración de SAMI."""
import os
import secrets
import shutil
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, session,
                   url_for)
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from werkzeug.security import check_password_hash

from app import db
from app.core import backup as backup_service
from app.core.access import assign_profile, audit, can, profile_of
from app.core.models import AuditLog, LoginAttempt, Profile, ProfilePermission, UserProfile
from app.core.registry import ACTIONS, MODULES, SEGMENTS as MODULE_SEGMENTS
from app.core.settings_schema import FIELDS, SECTIONS, SEGMENTS, cfg

config_bp = Blueprint('config', __name__, url_prefix='/config')


def require(action='configurar'):
    if not can(current_user, 'settings', action):
        abort(403)


def _one_time_code(purpose):
    code = f'{secrets.randbelow(900000) + 100000}'
    session[f'otc_{purpose}'] = code
    return code


def _check_code(purpose, value):
    expected = session.pop(f'otc_{purpose}', None)
    return bool(expected) and secrets.compare_digest(expected, (value or '').strip())


def _verify_password(user, password):
    from app.services import ldap_auth
    if not password:
        return False
    if ldap_auth.is_ldap_account(user):
        return ldap_auth.authenticate(user.username, password).status == 'ok'
    return ldap_auth.local_login_allowed() and check_password_hash(user.password_hash, password)


# ---------------------------------------------------------------------------
# Portada y secciones genéricas
# ---------------------------------------------------------------------------
@config_bp.route('/')
@login_required
def index():
    require('ver')
    from app.models.user import User
    stats = {
        'users': User.query.filter_by(is_active=True).count(),
        'profiles': Profile.query.filter_by(is_active=True).count(),
        'backups': len(backup_service.list_backups()) if can(current_user, 'settings', 'configurar') else None,
        'last_backup': (backup_service.list_backups() or [{}])[0].get('modified') if can(current_user, 'settings', 'configurar') else None,
    }
    return render_template('config/index.html', segments=SEGMENTS, stats=stats)


def _field_choices(field):
    if field.choices == 'profiles':
        return [(p.key, p.name) for p in Profile.query.filter_by(is_active=True).order_by(Profile.name)]
    return list(field.choices)


@config_bp.route('/section/<key>', methods=['GET', 'POST'])
@login_required
def section(key):
    require('ver')
    if key not in SECTIONS:
        abort(404)
    seg_key, sec = SECTIONS[key]
    if not sec.fields and sec.link:
        return redirect(url_for(sec.link))
    if request.method == 'POST':
        require('configurar')
        from app.models.setting import Setting
        changes = []
        for field in sec.fields:
            if field.type == 'bool':
                value = 'true' if request.form.get(field.key) else 'false'
            else:
                value = (request.form.get(field.key) or '').strip()
                if field.type == 'int':
                    try:
                        number = int(value)
                    except ValueError:
                        flash(f'"{field.label}" debe ser un número.', 'danger')
                        return redirect(request.url)
                    if field.min is not None and number < field.min or field.max is not None and number > field.max:
                        flash(f'"{field.label}" debe estar entre {field.min} y {field.max}.', 'danger')
                        return redirect(request.url)
                    value = str(number)
                if field.type == 'password':
                    if not value:
                        continue  # vacío = conservar la contraseña guardada
                    from app.services.mailer import encrypt_secret
                    value = encrypt_secret(value)
            old = Setting.get(field.key)
            if old != value:
                Setting.set(field.key, value)
                changes.append(field.key if field.type == 'password' else f'{field.key}: {old!r} → {value!r}')
        if changes:
            audit('settings', f'Configuración: {sec.title}', '\n'.join(changes)[:4000])
        if key == 'ldap' and changes:
            from app.services.ldap_auth import LdapSettings, reachable
            bad = [s for s in LdapSettings.load().servers if not reachable(s)]
            if bad:
                flash('No hay respuesta de ' + ', '.join(bad) + '. Corrígelo antes de cerrar tu sesión: si el directorio '
                      'no responde, nadie podrá entrar. Rescate: SAMI.exe --restaurar-acceso.', 'danger')
        flash('Configuración guardada.' if changes else 'Sin cambios.', 'success' if changes else 'info')
        return redirect(request.url)
    values = {f.key: cfg(f.key) for f in sec.fields}
    segment = next(s for s in SEGMENTS if s[0] == seg_key)
    return render_template('config/section.html', segment=segment, section=sec, values=values,
                           choices={f.key: _field_choices(f) for f in sec.fields if f.type == 'select'},
                           can_edit=can(current_user, 'settings', 'configurar'))


@config_bp.route('/denied')
@login_required
def access_denied():
    return render_template('config/access_denied.html', module=None, action=None), 403


# ---------------------------------------------------------------------------
# Usuarios
# ---------------------------------------------------------------------------
@config_bp.route('/users')
@login_required
def users():
    require()
    from app.models.user import User
    from app.services.ldap_auth import is_ldap_account, local_login_allowed
    query = User.query
    q = (request.args.get('q') or '').strip()
    if q:
        like = f'%{q}%'
        query = query.filter(or_(User.username.ilike(like), User.full_name.ilike(like), User.email.ilike(like),
                                 User.department.ilike(like)))
    status = request.args.get('status', 'active')
    query = query.filter(User.deleted_at.isnot(None) if status == 'deleted' else User.deleted_at.is_(None))
    if status == 'active':
        query = query.filter(User.is_active.is_(True))
    elif status == 'inactive':
        query = query.filter(User.is_active.is_(False))
    users_list = query.order_by(User.username).all()
    profile_filter = request.args.get('profile')
    direct_ids = {uid for (uid,) in db.session.query(UserProfile.user_id).all()}
    rows = []
    for u in users_list:
        prof = profile_of(u)
        if profile_filter and (not prof or prof.key != profile_filter):
            continue
        rows.append({'user': u, 'profile': prof, 'ldap': is_ldap_account(u), 'direct': u.id in direct_ids})
    failed = dict(db.session.query(LoginAttempt.username, func.count(LoginAttempt.id))
                  .filter(LoginAttempt.success.is_(False),
                          LoginAttempt.created_at >= datetime.utcnow() - timedelta(days=1))
                  .group_by(LoginAttempt.username).all())
    return render_template('config/users.html', rows=rows, profiles=Profile.query.filter_by(is_active=True)
                           .order_by(Profile.name).all(), failed=failed, last_admin=_last_admin_ids(), local_accounts=local_login_allowed())


def _last_admin_ids():
    """Si sólo hay una persona administradora, su id (no se puede desactivar ni cambiar de perfil)."""
    from app.services.succession import active_admins
    admins = active_admins()
    return {admins[0].id} if len(admins) == 1 else set()


@config_bp.route('/users/new', methods=['POST'])
@login_required
def user_create():
    """Preautoriza una cuenta de red con su perfil. El nombre, correo y demás datos llegan del directorio."""
    require()
    from app.models.user import User
    from app.services.ldap_auth import LDAP_HASH_PREFIX, LdapSettings, normalize_username
    from app.services.ldap_auth import local_login_allowed, local_password_problem
    local_password = request.form.get('local_password') or ''
    use_local = bool(local_password) and local_login_allowed()
    username = (request.form.get('username') or '').strip().lower()[:80] if use_local else normalize_username(request.form.get('username'))
    if not username:
        flash('Indica el usuario.', 'danger')
        return redirect(url_for('config.users'))
    if use_local and local_password_problem(local_password):
        flash(local_password_problem(local_password), 'danger')
        return redirect(url_for('config.users'))
    if User.query.filter(func.lower(User.username) == username).first():
        flash('Ese usuario ya existe.', 'danger')
        return redirect(url_for('config.users'))
    profile = Profile.query.filter_by(key=request.form.get('profile')).first_or_404()
    email = f'{username}@{LdapSettings.load().upn_suffix or "ldap.local"}'
    if User.query.filter(func.lower(User.email) == email.lower()).first():
        email = f'{username}+{secrets.token_hex(3)}@ldap.local'
    if use_local:
        from werkzeug.security import generate_password_hash
        email = f'{username}@sami.local'
        if User.query.filter(func.lower(User.email) == email).first():
            email = f'{username}+{secrets.token_hex(3)}@sami.local'
    user = User(username=username, email=email, role=profile.base_role, is_active=True,
                password_hash=generate_password_hash(local_password) if use_local else LDAP_HASH_PREFIX + secrets.token_hex(16))
    db.session.add(user)
    db.session.flush()
    assign_profile(user, profile, current_user.id)
    db.session.commit()
    try:
        from app.services import seed_data
        seed_data.seed_user_preferences(user.id)
    except Exception:
        db.session.rollback()
    audit('users', 'Alta de usuario', f'{username} (cuenta de red) perfil {profile.key}')
    flash(f'{username} ya puede entrar con su cuenta de red y perfil {profile.name}.', 'success')
    return redirect(url_for('config.users'))


@config_bp.route('/users/<int:user_id>/update', methods=['POST'])
@login_required
def user_update(user_id):
    require()
    from app.models.user import User
    from app.services import succession
    user = User.query.get_or_404(user_id)
    action = request.form.get('action')
    if user.deleted_at and action != 'restore':
        flash('Esa cuenta está eliminada; restáurala primero.', 'warning')
        return redirect(url_for('config.users', status='deleted'))
    if action == 'profile':
        profile = Profile.query.filter_by(key=request.form.get('profile')).first_or_404()
        if user.id == current_user.id and profile.base_role != 'admin':
            flash('No puedes quitarte a ti mismo el perfil de administrador.', 'danger')
            return redirect(url_for('config.users'))
        if profile.base_role != 'admin' and succession.is_last_admin(user):
            flash('Es la única persona administradora: nombra antes a otra.', 'danger')
            return redirect(url_for('config.users'))
        assign_profile(user, profile, current_user.id)
        db.session.commit()
        audit('users', 'Cambio de perfil', f'{user.username} → {profile.key}')
        flash(f'{user.username}: perfil {profile.name}.', 'success')
    elif action == 'toggle':
        if user.id == current_user.id:
            flash('No puedes desactivar tu propia cuenta.', 'danger')
        elif user.is_active and succession.is_last_admin(user):
            flash('Es la única persona administradora: nombra antes a otra.', 'danger')
        else:
            user.is_active = not user.is_active
            db.session.commit()
            audit('users', 'Activar/desactivar usuario', f'{user.username}: {"activo" if user.is_active else "inactivo"}')
            flash(f'{user.username} {"activado" if user.is_active else "desactivado"}.', 'success')
    elif action == 'restore':
        from app.services import user_admin
        try:
            user_admin.restore(user, current_user)
            flash(f'{user.username} restaurado.', 'success')
        except user_admin.UserAdminError as exc:
            flash(str(exc), 'danger')
    elif action == 'unlock':
        LoginAttempt.query.filter_by(username=user.username.lower(), success=False).delete()
        db.session.commit()
        audit('security', 'Desbloquear cuenta', user.username)
        flash(f'{user.username} desbloqueado.', 'success')
    return redirect(request.referrer or url_for('config.users'))


@config_bp.route('/users/<int:user_id>/delete', methods=['GET', 'POST'])
@login_required
def user_delete(user_id):
    require()
    if current_user.role != 'admin':
        abort(403)
    from app.models.user import User
    from app.services import handover as handover_service
    from app.services import user_admin
    user = User.query.get_or_404(user_id)
    if request.method == 'POST':
        if (request.form.get('confirm_username') or '').strip().lower() != user.username.lower():
            flash('El usuario escrito no coincide.', 'danger')
            return redirect(url_for('config.user_delete', user_id=user.id))
        name = user.username
        try:
            result = user_admin.delete(user, current_user)
        except user_admin.UserAdminError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
            return redirect(url_for('config.user_delete', user_id=user_id))
        flash(f'{name}: cuenta {result}.' + (' Su historial se conserva.' if result == 'retirada' else ''), 'success')
        return redirect(url_for('config.users'))
    return render_template('config/user_delete.html', user=user, reason=user_admin.check(user, current_user),
                           pending=user_admin.open_work(user), loans=handover_service.loans(user),
                           history=user_admin.history(user))


# ---------------------------------------------------------------------------
# Perfiles y permisos
# ---------------------------------------------------------------------------
@config_bp.route('/profiles')
@login_required
def profiles():
    require()
    items = Profile.query.order_by(Profile.is_system.desc(), Profile.name).all()
    counts = dict(db.session.query(UserProfile.profile_id, func.count(UserProfile.id)).group_by(UserProfile.profile_id).all())
    return render_template('config/profiles.html', profiles=items, counts=counts)


@config_bp.route('/profiles/new', methods=['POST'])
@login_required
def profile_create():
    require()
    import re
    name = (request.form.get('name') or '').strip()
    key = re.sub(r'[^a-z0-9_]', '_', (request.form.get('key') or name).strip().lower())[:40]
    base = Profile.query.filter_by(key=request.form.get('copy_from') or 'tecnico').first()
    if not name or not key or Profile.query.filter_by(key=key).first():
        flash('Nombre vacío o clave repetida.', 'danger')
        return redirect(url_for('config.profiles'))
    profile = Profile(key=key, name=name, description=request.form.get('description') or None,
                      base_role=request.form.get('base_role') or (base.base_role if base else 'tecnico'),
                      color='info', is_system=False)
    db.session.add(profile)
    db.session.flush()
    if base:
        for perm in base.permissions:
            db.session.add(ProfilePermission(profile_id=profile.id, module=perm.module, action=perm.action))
    db.session.commit()
    audit('security', 'Nuevo perfil', f'{key} (copia de {base.key if base else "—"})')
    return redirect(url_for('config.profile_edit', profile_id=profile.id))


@config_bp.route('/profiles/<int:profile_id>', methods=['GET', 'POST'])
@login_required
def profile_edit(profile_id):
    require()
    profile = Profile.query.get_or_404(profile_id)
    if request.method == 'POST':
        if profile.key == 'admin':
            flash('El perfil Administrador siempre tiene acceso total.', 'info')
            return redirect(request.url)
        wanted = set()
        for module in MODULES:
            if module.key == 'line_stops':
                continue  # roles propios del módulo de paros
            for action in module.actions:
                if request.form.get(f'p_{module.key}_{action}'):
                    wanted.add((module.key, action))
        # "ver" es requisito de cualquier otra acción
        wanted |= {(m, 'ver') for m, a in wanted}
        current = {p for p in profile.perm_set() if p[0] != 'line_stops'}
        for perm in list(profile.permissions):
            if perm.module == 'line_stops' or (perm.module, perm.action) not in wanted:
                db.session.delete(perm)
        for module, action in wanted - current:
            db.session.add(ProfilePermission(profile_id=profile.id, module=module, action=action))
        profile.name = (request.form.get('name') or profile.name)[:100]
        profile.description = request.form.get('description') or None
        if not profile.is_system and request.form.get('base_role') in ('admin', 'supervisor', 'manager', 'line_leader', 'tecnico', 'viewer'):
            profile.base_role = request.form.get('base_role')
        profile.is_active = bool(request.form.get('is_active')) or profile.is_system
        db.session.commit()
        added, removed = wanted - current, current - wanted
        audit('security', f'Permisos del perfil {profile.key}',
              f"+{sorted(added)}\n-{sorted(removed)}"[:4000])
        flash('Permisos actualizados.', 'success')
        return redirect(request.url)
    grouped = {}
    for module in MODULES:
        grouped.setdefault(module.segment, []).append(module)
    from app.core.effective import last_change
    from app.core.status_catalog import ROLE_LABELS
    users_count = UserProfile.query.filter_by(profile_id=profile.id).count()
    if profile.is_system:
        from app.models.user import User
        users_count += User.query.filter(User.role == profile.key, User.deleted_at.is_(None),
                                         ~User.id.in_(db.session.query(UserProfile.user_id))).count()
    return render_template('config/profile_edit.html', profile=profile, perms=profile.perm_set(), grouped=grouped,
                           segments=MODULE_SEGMENTS, actions=ACTIONS, last=last_change(profile), users_count=users_count,
                           role_labels=ROLE_LABELS, others=Profile.query.filter(Profile.id != profile.id).order_by(Profile.name).all())


@config_bp.route('/profiles/compare')
@login_required
def profile_compare():
    """Qué cambia entre dos perfiles (p. ej. al copiar un perfil base)."""
    require()
    from app.core.effective import diff
    items = Profile.query.order_by(Profile.is_system.desc(), Profile.name).all()
    a = Profile.query.get(request.args.get('a', type=int) or 0) or (items[0] if items else None)
    b = Profile.query.get(request.args.get('b', type=int) or 0) or (items[1] if len(items) > 1 else a)
    result = diff(a, b) if a and b else None
    return render_template('config/profile_compare.html', profiles=items, a=a, b=b, result=result, actions=ACTIONS,
                           show_all=bool(request.args.get('todo')))


@config_bp.route('/users/<int:user_id>/permisos')
@login_required
def user_permissions(user_id):
    """Permisos efectivos de una persona y de dónde viene cada uno."""
    require()
    from app.core.effective import effective
    from app.models.user import User
    user = User.query.get_or_404(user_id)
    return render_template('config/user_permissions.html', u=user, eff=effective(user))


@config_bp.route('/profiles/<int:profile_id>/delete', methods=['POST'])
@login_required
def profile_delete(profile_id):
    require()
    profile = Profile.query.get_or_404(profile_id)
    if profile.is_system or UserProfile.query.filter_by(profile_id=profile.id).count():
        flash('No se puede eliminar un perfil del sistema o con usuarios asignados.', 'danger')
    else:
        db.session.delete(profile)
        db.session.commit()
        audit('security', 'Perfil eliminado', profile.key)
        flash('Perfil eliminado.', 'success')
    return redirect(url_for('config.profiles'))


# ---------------------------------------------------------------------------
# Auditoría
# ---------------------------------------------------------------------------
@config_bp.route('/audit')
@login_required
def audit_log():
    require()
    query = AuditLog.query
    if request.args.get('category'):
        query = query.filter_by(category=request.args['category'])
    q = (request.args.get('q') or '').strip()
    if q:
        query = query.filter(or_(AuditLog.action.ilike(f'%{q}%'), AuditLog.details.ilike(f'%{q}%'),
                                 AuditLog.username.ilike(f'%{q}%')))
    logs = query.order_by(AuditLog.created_at.desc()).limit(500).all()
    attempts = LoginAttempt.query.order_by(LoginAttempt.created_at.desc()).limit(100).all()
    categories = [c for (c,) in db.session.query(AuditLog.category).distinct().all() if c]
    return render_template('config/audit.html', logs=logs, attempts=attempts, categories=categories)


# alias con nombre estable para el menú
config_bp.add_url_rule('/audit-log', 'audit', audit_log)


# ---------------------------------------------------------------------------
# Respaldos
# ---------------------------------------------------------------------------
@config_bp.route('/backups')
@login_required
def backups():
    require()
    return render_template('config/backups.html', backups=backup_service.list_backups(),
                           folder=backup_service.backup_dir(), restore_code=_one_time_code('restore'),
                           settings={k: cfg(k) for k in ('backup.enabled', 'backup.hour', 'backup.retention_days',
                                                          'backup.keep_min', 'backup.include_files')})


@config_bp.route('/backups/create', methods=['POST'])
@login_required
def backup_create():
    require()
    try:
        path = backup_service.create_backup('manual', current_user, include_files=bool(request.form.get('include_files')),
                                            notes=(request.form.get('notes') or '')[:200])
        removed = backup_service.cleanup()
        audit('backup', 'Respaldo manual', os.path.basename(path))
        flash(f'Respaldo creado: {os.path.basename(path)}' + (f' ({removed} antiguos depurados)' if removed else ''), 'success')
    except Exception as exc:
        current_app.logger.exception('Error al respaldar')
        flash(f'No se pudo crear el respaldo: {exc}', 'danger')
    return redirect(url_for('config.backups'))


@config_bp.route('/backups/download/<path:filename>')
@login_required
def backup_download(filename):
    require()
    try:
        path = backup_service.safe_backup_path(filename)
    except FileNotFoundError:
        abort(404)
    audit('backup', 'Descarga de respaldo', os.path.basename(path))
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@config_bp.route('/backups/restore', methods=['POST'])
@login_required
def backup_restore():
    require()
    if current_user.role != 'admin':
        abort(403)
    filename = request.form.get('filename')
    if not _check_code('restore', request.form.get('code')) or not _verify_password(current_user, request.form.get('password')):
        flash('Código de confirmación o contraseña incorrectos. No se restauró nada.', 'danger')
        return redirect(url_for('config.backups'))
    try:
        pre = backup_service.restore_backup(filename, current_user, restore_files=bool(request.form.get('restore_files')))
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('Error al restaurar')
        flash(f'No se pudo restaurar: {exc}', 'danger')
        return redirect(url_for('config.backups'))
    from flask_login import logout_user
    logout_user()
    session.clear()
    flash(f'Respaldo restaurado. Se guardó el estado anterior en {os.path.basename(pre)}. Inicia sesión de nuevo.', 'success')
    return redirect(url_for('auth.login'))


@config_bp.route('/backups/delete', methods=['POST'])
@login_required
def backup_delete():
    require()
    try:
        path = backup_service.safe_backup_path(request.form.get('filename'))
        os.remove(path)
        audit('backup', 'Respaldo eliminado', os.path.basename(path))
        flash('Respaldo eliminado.', 'success')
    except (FileNotFoundError, OSError):
        flash('No se encontró el respaldo.', 'danger')
    return redirect(url_for('config.backups'))


# ---------------------------------------------------------------------------
# Restablecer a cero
# ---------------------------------------------------------------------------
CONFIRM_PHRASES = {'transactions': 'RESTABLECER', 'all_data': 'BORRAR DATOS', 'factory': 'BORRAR TODO'}


@config_bp.route('/reset', methods=['GET', 'POST'])
@login_required
def reset():
    require()
    enabled = cfg('reset.enabled')
    is_admin = current_user.role == 'admin'
    if request.method == 'POST':
        scope = request.form.get('scope')
        errors = []
        if not is_admin:
            errors.append('Sólo un administrador puede restablecer.')
        if not enabled:
            errors.append('La función está deshabilitada en Datos › Restablecer a cero.')
        if scope not in backup_service.SCOPES:
            errors.append('Elige qué deseas borrar.')
        if not _check_code('reset', request.form.get('code')):
            errors.append('El código de confirmación no coincide (se generó uno nuevo).')
        if (request.form.get('phrase') or '').strip() != CONFIRM_PHRASES.get(scope, '¿?'):
            errors.append(f'Escribe exactamente la frase de confirmación: {CONFIRM_PHRASES.get(scope, "")}')
        if not request.form.get('ack'):
            errors.append('Marca la casilla de entendimiento.')
        if not _verify_password(current_user, request.form.get('password')):
            errors.append('Contraseña incorrecta.')
        if errors:
            for err in errors:
                flash(err, 'danger')
            audit('reset', 'Intento de restablecimiento rechazado', '; '.join(errors)[:1000])
            return redirect(url_for('config.reset'))
        try:
            path, username = backup_service.reset_data(scope, current_user, zero_stock=bool(request.form.get('zero_stock')))
        except Exception as exc:
            db.session.rollback()
            current_app.logger.exception('Error al restablecer')
            flash(f'No se completó el restablecimiento: {exc}. Puedes restaurar desde Respaldos.', 'danger')
            return redirect(url_for('config.backups'))
        from app.models.setting import Setting
        Setting.set('reset.enabled', 'false')  # control: se deshabilita tras cada uso
        flash(f'Sistema restablecido ({backup_service.SCOPES[scope][0]}). Respaldo previo: {os.path.basename(path)}.', 'success')
        if scope == 'factory':
            from flask_login import logout_user
            logout_user()
            session.clear()
            flash(f'Inicia sesión de nuevo con tu cuenta ({username}).', 'info')
            return redirect(url_for('auth.login'))
        return redirect(url_for('config.index'))
    counts = backup_service._table_counts()
    impact = {scope: sum(counts.get(t, 0) for t in backup_service.tables_for_scope(scope))
              for scope in backup_service.SCOPES}
    return render_template('config/reset.html', enabled=enabled, is_admin=is_admin, scopes=backup_service.SCOPES,
                           phrases=CONFIRM_PHRASES, code=_one_time_code('reset'), impact=impact)


# ---------------------------------------------------------------------------
# Información del sistema
# ---------------------------------------------------------------------------
@config_bp.route('/system')
@login_required
def system_info():
    require('ver')
    import platform
    from config import is_network_path
    data_dir = current_app.config['DATA_DIR']
    uri = current_app.config['SQLALCHEMY_DATABASE_URI']
    try:
        usage = shutil.disk_usage(data_dir)
        disk = {'total': usage.total, 'free': usage.free}
    except OSError:
        disk = None
    upload_bytes = 0
    for base, _, files in os.walk(current_app.config['UPLOAD_FOLDER']):
        for name in files:
            try:
                upload_bytes += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    info = {
        'version': backup_service.APP_VERSION, 'python': platform.python_version(), 'host': platform.node(),
        'engine': db.engine.url.get_backend_name(), 'database': uri.split('@')[-1] if '@' in uri else uri.replace('sqlite:///', ''),
        'data_dir': data_dir, 'network': is_network_path(data_dir), 'local_dir': current_app.config.get('LOCAL_DIR'),
        'uploads': current_app.config['UPLOAD_FOLDER'], 'upload_bytes': upload_bytes, 'disk': disk,
        'journal': os.environ.get('SAMI_SQLITE_JOURNAL'), 'backups': backup_service.backup_dir(),
        'scheduler': bool(getattr(current_app, 'scheduler', None)),
        'tables': backup_service._table_counts(),
        'leader': None, 'integrity': None,
    }
    from app.core.locks import leader_info
    info['leader'] = leader_info()
    if info['engine'] == 'sqlite' and request.args.get('check') == '1':
        try:
            info['integrity'] = db.session.execute(db.text('PRAGMA quick_check')).scalar()
        except Exception as exc:
            info['integrity'] = f'Error: {exc}'
    return render_template('config/system.html', info=info)


from app.core import access_routes  # noqa: E402,F401  (sucesión y entrega)
from app.core import sync_routes  # noqa: E402,F401  (conexión y pendientes)
from app.core import catalog_routes  # noqa: E402,F401  (listas de valores)
from app.core import tag_routes  # noqa: E402,F401  (estados y etiquetas)
from app.core import rates_routes  # noqa: E402,F401  (tasas de cambio)
from app.core import units_routes  # noqa: E402,F401  (unidades de medida)
from app.core import assistant_routes as _assistant  # noqa: E402,F401  (asistente de IA)


@config_bp.route('/email-test', methods=['GET', 'POST'])
@login_required
def email_test():
    """Estado del proveedor de correo y envío de un correo de prueba."""
    require('ver')
    from app.services import mailer
    result = None
    if request.method == 'POST':
        require('configurar')
        to = (request.form.get('to') or '').strip()
        if '@' not in to:
            flash('Escribe un correo válido para la prueba.', 'danger')
        else:
            ok, message = mailer.send_test(to)
            audit('settings', 'Correo de prueba', f'{to}: {"OK" if ok else message}'[:500])
            flash(message, 'success' if ok else 'danger')
            result = ok
    cfg_view = mailer.smtp_settings()
    cfg_view['password'] = '••••••' if cfg_view['password'] else ''
    return render_template('config/email_test.html', provider=mailer.provider(), providers=dict(mailer.PROVIDERS),
                           smtp=cfg_view, sender=mailer.sender_email(), result=result,
                           default_to=current_user.email or '')


# ---------------------------------------------------------------------------
# Punto cero
# ---------------------------------------------------------------------------
ZERO_PHRASE = 'PUNTO CERO'
ZERO_GROUPS = (
    ('Equipos y plan', ('equipment', 'systems', 'frequency_groups', 'preventive_activities', 'preventive_schedules', 'standard_activities')),
    ('Trabajo', ('incidents', 'work_orders', 'line_stops', 'external_services', 'minutes', 'safety_lockouts')),
    ('Almacén y taller', ('spare_parts', 'spare_part_movements', 'tools', 'consumption_records')),
    ('Método y guía', ('failure_analyses', 'diagnostic_entries', 'method_decisions', 'maintenance_windows', 'implementation_steps', 'maintenance_audits')),
    ('Organización', ('areas', 'area_responsibles', 'line_stop_members', 'documents', 'notifications')),
)


@config_bp.route('/punto-cero', methods=['GET', 'POST'])
@login_required
def zero_point():
    require()
    if current_user.role != 'admin':
        abort(403)
    if request.method == 'POST':
        errors = []
        if not _check_code('zero', request.form.get('code')):
            errors.append('El código no coincide (se generó uno nuevo).')
        if (request.form.get('phrase') or '').strip() != ZERO_PHRASE:
            errors.append(f'Escribe exactamente: {ZERO_PHRASE}')
        if not request.form.get('ack'):
            errors.append('Marca la casilla de entendimiento.')
        if not _verify_password(current_user, request.form.get('password')):
            errors.append('Contraseña incorrecta.')
        if errors:
            for err in errors:
                flash(err, 'danger')
            audit('reset', 'Punto cero rechazado', '; '.join(errors)[:1000])
            return redirect(url_for('config.zero_point'))
        keys = set(request.form.getlist('borrar')) & {k for k, _l, _t in backup_service.ZERO_SELECT}
        extras = tuple(set(request.form.getlist('extra')) & {k for k, _l in backup_service.ZERO_EXTRAS})
        if not keys and not extras:
            flash('No elegiste nada que borrar.', 'warning')
            return redirect(url_for('config.zero_point'))
        tables, _groups = backup_service.zero_plan(keys)
        try:
            path, _ = backup_service.reset_data('zero', current_user, tables=tables, extras=extras)
        except Exception as exc:
            db.session.rollback()
            current_app.logger.exception('Error en punto cero')
            flash(f'No se completó: {exc}', 'danger')
            return redirect(url_for('config.zero_point'))
        flash(f'Sistema en punto cero. Respaldo previo: {os.path.basename(path)}. Empieza por el primer paso de la guía.', 'success')
        return redirect(url_for('implantacion.index'))
    counts = backup_service._table_counts()
    all_keys = {k for k, _l, _t in backup_service.ZERO_SELECT}
    _all_tables, by_group = backup_service.zero_plan(all_keys)
    groups = [(key, label, sum(counts.get(t, 0) for t in by_group.get(key, []))) for key, label, _t in backup_service.ZERO_SELECT]
    total = sum(counts.get(t, 0) for t in _all_tables)
    history = sum(counts.get(t, 0) for t in by_group.get('historial', []))
    from config import SAMI_ENV
    return render_template('config/zero_point.html', groups=groups, total=total, phrase=ZERO_PHRASE, code=_one_time_code('zero'),
                           extras=backup_service.ZERO_EXTRAS, history=history,
                           env=SAMI_ENV, data_dir=current_app.config.get('DATA_DIR'), users=counts.get('users', 0))


# ---------------------------------------------------------------------------
# Personalización
# ---------------------------------------------------------------------------
@config_bp.route('/personalizacion', methods=['GET', 'POST'])
@login_required
def branding():
    require()
    from app.core import branding as brand
    from app.models.setting import Setting
    from app.storage import upload_dir
    if request.method == 'POST':
        import re
        changes = []

        def put(key, value):
            if (Setting.get(key) or '') != value:
                Setting.set(key, value)
                changes.append(key)
        name = (request.form.get('company_name') or '').strip()
        if not name:
            flash('El nombre de la empresa es obligatorio.', 'danger')
            return redirect(url_for('config.branding'))
        put('company_name', name[:120])
        for key in ('company.tagline', 'company.plant', 'company.address', 'company.phone', 'company.maintenance_email'):
            put(key, (request.form.get(key) or '').strip()[:250])
        palette = request.form.get('palette')
        if palette in brand.PALETTES or palette == 'propia':
            put('ui.palette', palette)
        color = request.form.get('primary_color') or ''
        if re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            put('ui.primary_color', color)
        for field, key, allowed in (('logo', 'company_logo', ('png', 'jpg', 'jpeg', 'gif', 'svg')), ('favicon', 'ui.favicon', ('png', 'ico', 'svg'))):
            if request.form.get(f'remove_{field}'):
                put(key, '')
            f = request.files.get(field)
            if f and f.filename:
                ext = f.filename.rsplit('.', 1)[-1].lower()
                if ext not in allowed:
                    flash(f'Formato no permitido para {field}: usa {", ".join(allowed).upper()}.', 'danger')
                    continue
                filename = f'{field}_{datetime.now():%Y%m%d_%H%M%S}.{ext}'
                f.save(os.path.join(upload_dir('logo'), filename))
                put(key, f'uploads/logo/{filename}')
        if changes:
            audit('settings', 'Personalización', ', '.join(changes))
        flash('Personalización guardada.' if changes else 'Sin cambios.', 'success' if changes else 'info')
        return redirect(url_for('config.branding'))
    get = lambda k, d='': Setting.get(k) or d  # noqa: E731
    return render_template('config/branding.html', palettes=brand.PALETTES, active=get('ui.palette', brand.DEFAULT), get=get,
                           color=cfg('ui.primary_color') or '#1d5f9e', favicon=get('ui.favicon'))


@config_bp.route('/ayuda')
@login_required
def help_center():
    from app.core import help as help_texts
    from app.core.access import can as allowed
    from app.core.navigation import MENU

    def rows(items):
        out = []
        for i in items:
            if (i.roles and current_user.role not in i.roles) or (i.module and not allowed(current_user, i.module, i.action)):
                continue
            page = help_texts.page_help(i.endpoint) if i.endpoint else None
            if page:
                try:
                    out.append({'label': i.label, 'icon': i.icon, 'url': url_for(i.endpoint, **i.args), 'help': page})
                except Exception:
                    pass
            out.extend(rows(i.children))
        return out
    areas = [{'label': label, 'icon': icon, 'help': help_texts.AREAS[key], 'rows': rows(items)} for key, label, icon, items in MENU]
    return render_template('config/help.html', areas=[a for a in areas if a['rows']],
                           glossary=sorted(help_texts.GLOSSARY.items(), key=lambda x: x[0].lower()))


# ---------------------------------------------------------------------------
# Conexiones e infraestructura
# ---------------------------------------------------------------------------
@config_bp.route('/conexiones')
@login_required
def connections():
    """Monitoreo: servidor, base de datos, carpeta de datos, sincronización, servicios, personas y dispositivos."""
    require('ver')
    from app.services import infra
    worst, parts = infra.overall(quick=False)
    return render_template('config/connections.html', worst=worst, parts=[infra.server()] + parts,
                           online=infra.sessions(), devices=infra.recent_devices(), minutes=infra.ONLINE_MINUTES,
                           now=datetime.utcnow())


@config_bp.route('/conexiones/estado')
@login_required
def connections_status():
    """Estado rápido para el indicador del encabezado (no sale a la red)."""
    from app.services import infra
    worst, parts = infra.overall(quick=True)
    return jsonify(state=worst, online=len(infra.sessions()), parts=[{'name': p['name'], 'state': p['state'], 'detail': p['detail']} for p in parts])
