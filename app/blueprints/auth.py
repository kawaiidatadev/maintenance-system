from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash

from app import db
from app.models.user import User
from app.services import ldap_auth

auth_bp = Blueprint('auth', __name__)


def _safe_next():
    """Sólo rutas internas: evita redirecciones abiertas a sitios externos."""
    next_page = request.args.get('next') or ''
    if next_page.startswith('/') and not next_page.startswith('//') and '\\' not in next_page:
        return next_page
    return url_for('dashboard.index')


def _finish_login(user, remember):
    login_user(user, remember=remember)
    user.last_login = datetime.utcnow()
    db.session.commit()
    flash(f'¡Bienvenido {user.full_name or user.username}!', 'success')
    return redirect(_safe_next())


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.index'))

    settings = ldap_auth.LdapSettings.load()
    if request.method == 'POST':
        raw_username = request.form.get('username') or ''
        password = request.form.get('password') or ''
        remember = 'remember' in request.form
        username = ldap_auth.normalize_username(raw_username) if settings.enabled else raw_username.strip()

        from app.core.access import login_locked, record_login
        if login_locked(username):
            flash('Cuenta bloqueada temporalmente por demasiados intentos fallidos. Intenta más tarde o '
                  'pide a un administrador que la desbloquee.', 'danger')
            return render_template('login.html', ldap=settings)

        # 1) Directorio de la empresa (LDAP / Active Directory)
        ldap_result = ldap_auth.authenticate(raw_username, password, settings) if settings.enabled else None
        if ldap_result and ldap_result.status == 'ok':
            user = ldap_auth.provision_user(ldap_result, settings)
            if not user:
                flash('Tu cuenta de red es válida pero no está dada de alta en SAMI. Contacta al administrador.',
                      'warning')
                return render_template('login.html', ldap=settings)
            if not user.is_active:
                flash('Esta cuenta está desactivada en SAMI. Contacta al administrador.', 'danger')
                return render_template('login.html', ldap=settings)
            record_login(username, True, 'ldap')
            return _finish_login(user, remember)
        if ldap_result and ldap_result.status == 'forbidden':
            flash(ldap_result.message, 'danger')
            return render_template('login.html', ldap=settings)

        # 2) Cuentas locales (respaldo: admin local o LDAP desactivado)
        user = User.query.filter(func.lower(User.username) == username.lower()).first()
        if (user and ldap_auth.local_login_allowed(user, settings)
                and not ldap_auth.is_ldap_account(user)
                and check_password_hash(user.password_hash, password)):
            if not user.is_active:
                flash('Esta cuenta está desactivada. Contacta al administrador.', 'danger')
                return render_template('login.html', ldap=settings)
            if ldap_result and ldap_result.status == 'unavailable':
                flash('El directorio de la empresa no respondió; entraste con la cuenta local de respaldo.', 'warning')
            record_login(username, True, 'local')
            return _finish_login(user, remember)

        record_login(username, False, 'ldap' if settings.enabled else 'local')

        if ldap_result and ldap_result.status == 'unavailable':
            flash('No se pudo contactar al servidor de dominio. Intenta de nuevo en unos minutos.', 'danger')
        else:
            flash('Usuario o contraseña incorrectos', 'danger')

    return render_template('login.html', ldap=settings)


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Sesión cerrada correctamente', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/ldap-test', methods=['GET', 'POST'])
@login_required
def ldap_test():
    """Diagnóstico para el administrador: prueba credenciales y muestra el rol que se asignaría."""
    if current_user.role != 'admin':
        abort(403)
    settings = ldap_auth.LdapSettings.load()
    result = None
    if request.method == 'POST':
        result = ldap_auth.authenticate(request.form.get('username'), request.form.get('password'), settings)
    return render_template('auth/ldap_test.html', settings=settings, result=result)
