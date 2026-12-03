from datetime import datetime

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash

from app import db
from app.models.user import User
from app.services import ldap_auth, netinfo, succession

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
    if user.role != 'admin' and succession.may_assume(user)[0]:
        return redirect(url_for('auth.assume'))
    return redirect(_safe_next())


def _render_login(settings):
    on_host = netinfo.is_host_request(request.remote_addr)
    return render_template('login.html', ldap=settings, on_host=on_host, first_time=succession.can_claim_first_admin(),
                           share=netinfo.share_urls() if on_host else [], local_accounts=ldap_auth.local_login_allowed())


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
            return _render_login(settings)

        # Directorio de la empresa (LDAP / Active Directory): la única forma de entrar
        ldap_result = None
        if settings.enabled:
            ldap_result = ldap_auth.authenticate(raw_username, password, settings,
                                                 check_accounts=succession.accounts_to_check())
        if ldap_result and ldap_result.status == 'ok':
            claim = False
            if succession.can_claim_first_admin():
                # Instalación sin usuarios: la primera persona queda como administradora, pero sólo si
                # está en el equipo donde se instaló (nadie más de la red puede adelantarse).
                claim = netinfo.is_host_request(request.remote_addr)
                if not claim:
                    flash('SAMI todavía no tiene administrador. La primera persona debe entrar en la computadora '
                          'donde se instaló; después podrás entrar tú.', 'warning')
                    return _render_login(settings)
            succession.save_states(ldap_result.accounts)
            user = ldap_auth.provision_user(ldap_result, settings, claim_admin=claim)
            if not user:
                flash('Tu cuenta de red es válida pero no está dada de alta en SAMI. Contacta al administrador.',
                      'warning')
                return _render_login(settings)
            if user.deleted_at:
                flash('Esta cuenta fue eliminada de SAMI. Contacta al administrador.', 'danger')
                return _render_login(settings)
            if not user.is_active:
                flash('Esta cuenta está desactivada en SAMI. Contacta al administrador.', 'danger')
                return _render_login(settings)
            record_login(username, True, 'ldap')
            if claim:
                flash('Eres la primera persona en entrar: quedaste como administrador de SAMI.', 'info')
            return _finish_login(user, remember)
        if ldap_result and ldap_result.status == 'forbidden':
            flash(ldap_result.message, 'danger')
            return _render_login(settings)

        # Cuentas propias de SAMI: primer administrador de una instalación sin LDAP (sólo en la PC del servidor)
        if (ldap_auth.local_login_allowed() and succession.can_claim_first_admin() and netinfo.is_host_request(request.remote_addr)
                and not (ldap_result and ldap_result.status == 'ok') and username):
            problem = ldap_auth.local_password_problem(password)
            if problem:
                flash('Para crear el primer administrador: ' + problem, 'danger')
                return _render_login(settings)
            from werkzeug.security import generate_password_hash
            user = User.query.filter(func.lower(User.username) == username.lower()).first()
            if user is None:
                user = User(username=username[:80], email=f'{username[:60]}@sami.local', role='admin', is_active=True)
                db.session.add(user)
            user.password_hash = generate_password_hash(password)
            user.role, user.is_active = 'admin', True
            db.session.commit()
            try:
                from app.core.access import assign_profile
                from app.core.models import Profile
                prof = Profile.query.filter_by(key='admin').first()
                if prof:
                    assign_profile(user, prof, user.id)
                    db.session.commit()
            except Exception:   # noqa: BLE001
                db.session.rollback()
            record_login(username, True, 'local')
            flash('Eres la primera persona en entrar: quedaste como administrador de SAMI con una cuenta propia.', 'info')
            return _finish_login(user, remember)

        # Cuentas propias de SAMI (sin LDAP) o código fuente en desarrollo/pruebas
        if ldap_auth.local_login_allowed():
            user = User.query.filter(func.lower(User.username) == username.lower()).first()
            if (user and not ldap_auth.is_ldap_account(user) and user.is_active
                    and check_password_hash(user.password_hash, password)):
                record_login(username, True, 'local')
                return _finish_login(user, remember)

        unavailable = ldap_result and ldap_result.status == 'unavailable'
        if not unavailable:  # si el directorio no responde no es culpa de quien intenta entrar
            record_login(username, False, 'ldap' if settings.enabled else 'local')
        if unavailable:
            flash('No se pudo contactar al servidor de dominio. Revisa que esta computadora esté conectada a la red '
                  'de la empresa e intenta de nuevo en unos minutos.', 'danger')
        elif ldap_result and ldap_result.status == 'disabled':
            flash('Falta indicar el servidor de dominio (LDAP) en la instalación de SAMI.', 'danger')
        else:
            flash((ldap_result.message if ldap_result else '') or ldap_auth.BAD_CREDENTIALS, 'danger')

    return _render_login(settings)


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


@auth_bp.route('/assume', methods=['GET', 'POST'])
@login_required
def assume():
    """Un sucesor designado asume la administración cuando ya no hay administrador disponible."""
    allowed, reason = succession.may_assume(current_user)
    if not allowed:
        flash(f'No puedes asumir la administración: {reason}.', 'info')
        return redirect(url_for('dashboard.index'))
    if request.method == 'POST':
        if not request.form.get('accept'):
            flash('Marca la casilla para confirmar.', 'danger')
            return redirect(url_for('auth.assume'))
        why = '; '.join(f"{r['user'].username}: {r['reason']}" for r in succession.admin_status())
        succession.make_admin(current_user, f'Sucesor designado. {why}'[:900])
        flash('Ahora administras SAMI. Revisa quién será tu suplente y los pendientes por entregar.', 'success')
        return redirect(url_for('config.succession'))
    return render_template('auth/assume.html', admins=succession.admin_status())


@auth_bp.route('/devices', methods=['GET', 'POST'])
@login_required
def devices():
    """Cómo abrir SAMI en otra computadora o en el celular."""
    on_host = netinfo.is_host_request(request.remote_addr)
    can_change = current_user.role == 'admin' and on_host
    if request.method == 'POST':
        if not can_change:
            abort(403)
        new_mode = request.form.get('net_mode')
        if new_mode not in netinfo.MODES:
            abort(400)
        from app.core.access import audit
        try:
            netinfo.save_mode(new_mode)
        except OSError as exc:
            flash(f'No se pudo guardar: {exc}', 'danger')
            return redirect(url_for('auth.devices'))
        audit('settings', 'Acceso desde otros equipos', new_mode)
        restart = current_app.config.get('SAMI_RESTART')
        if restart:
            restart()
            return render_template('auth/restarting.html', new_mode=new_mode, local_url=f'http://localhost:{netinfo.port()}')
        flash('Guardado. Cierra y vuelve a abrir SAMI para que surta efecto.', 'success')
        return redirect(url_for('auth.devices'))
    urls = netinfo.share_urls()
    preview = urls or netinfo.share_urls('red')
    return render_template('auth/devices.html', mode=netinfo.mode(), urls=urls, preview=preview,
                           qr=netinfo.qr_data_uri(urls[0][0]) if urls else None, on_host=on_host,
                           can_change=can_change, host=netinfo.hostname(), port=netinfo.port(),
                           https_port=netinfo.https_port(), opened_as=request.host,
                           firewall=netinfo.firewall_rule_exists() if can_change and urls else None,
                           firewall_command=netinfo.firewall_command())
