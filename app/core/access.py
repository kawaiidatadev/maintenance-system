"""Control de acceso por perfiles: permisos módulo×acción aplicados en cada petición."""
from datetime import datetime, timedelta

from flask import abort, current_app, g, redirect, render_template, request, session, url_for
from flask_login import current_user

from app import db
from app.core.models import AuditLog, LoginAttempt, Profile, ProfilePermission, UserProfile
from app.core.registry import (DEFAULT_PROFILES, MODULE_BY_KEY, MODULES, PUBLIC_ENDPOINTS, action_for_request,
                               module_for_endpoint)

PROFILE_COLORS = {'admin': 'danger', 'supervisor': 'primary', 'manager': 'dark', 'line_leader': 'warning',
                  'tecnico': 'success', 'viewer': 'secondary'}


# ---------------------------------------------------------------------------
# Siembra y asignación
# ---------------------------------------------------------------------------
def seed_profiles():
    """Crea los perfiles base con sus permisos por defecto. En perfiles existentes sólo agrega los
    permisos de módulos NUEVOS (que el sistema aún no conocía); no revierte ajustes manuales."""
    from app.models.setting import Setting
    known_raw = Setting.get('profiles.known_modules')
    known = set(filter(None, (known_raw or '').split(',')))
    current_modules = {m.key for m in MODULES}
    if known_raw is not None and current_modules - known:
        for key, (_, _, perms) in DEFAULT_PROFILES.items():
            profile = Profile.query.filter_by(key=key).first()
            if not profile:
                continue
            for module in current_modules - known:
                for action in perms.get(module, ()):
                    if action in MODULE_BY_KEY[module].actions and not ProfilePermission.query.filter_by(
                            profile_id=profile.id, module=module, action=action).first():
                        db.session.add(ProfilePermission(profile_id=profile.id, module=module, action=action))
        db.session.commit()
    if known != current_modules:
        Setting.set('profiles.known_modules', ','.join(sorted(current_modules)))
    created = False
    for key, (name, description, perms) in DEFAULT_PROFILES.items():
        if Profile.query.filter_by(key=key).first():
            continue
        profile = Profile(key=key, name=name, description=description, base_role=key, is_system=True,
                          color=PROFILE_COLORS.get(key, 'secondary'))
        db.session.add(profile)
        db.session.flush()
        for module, actions in perms.items():
            for action in actions:
                if module in MODULE_BY_KEY and action in MODULE_BY_KEY[module].actions:
                    db.session.add(ProfilePermission(profile_id=profile.id, module=module, action=action))
        created = True
    if created:
        db.session.commit()


def assign_profile(user, profile, actor_id=None):
    """Asigna un perfil y sincroniza el rol base que usan las reglas internas."""
    link = UserProfile.query.filter_by(user_id=user.id).first()
    if not link:
        link = UserProfile(user_id=user.id, profile_id=profile.id)
        db.session.add(link)
    link.profile_id = profile.id
    link.assigned_by_id = actor_id
    link.assigned_at = datetime.utcnow()
    user.role = profile.base_role


def _touch_last_seen():
    """Última actividad de la persona (para «Conexiones»): se guarda como mucho una vez por minuto."""
    from datetime import datetime, timedelta
    try:
        now = datetime.utcnow()
        last = getattr(current_user, 'last_seen_at', None)
        if last and now - last < timedelta(minutes=1):
            return
        from app.services.infra import device_kind
        current_user.last_seen_at = now
        current_user.last_seen_ip = (request.headers.get('X-Forwarded-For') or request.remote_addr or '')[:45]
        current_user.last_seen_device = device_kind(request.headers.get('User-Agent'))
        db.session.commit()
    except Exception:   # noqa: BLE001 - nunca impide usar la pantalla
        db.session.rollback()


def profile_of(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    cache = g.setdefault('_sami_profiles', {})
    if user.id in cache:
        return cache[user.id]
    link = UserProfile.query.filter_by(user_id=user.id).first()
    profile = link.profile if link and link.profile and link.profile.is_active else None
    if profile is None:
        profile = Profile.query.filter_by(key=user.role).first()
    cache[user.id] = profile
    return profile


def permissions_of(user):
    cache = g.setdefault('_sami_perms', {})
    if user.id in cache:
        return cache[user.id]
    profile = profile_of(user)
    perms = profile.perm_set() if profile else set()
    cache[user.id] = perms
    return perms


# Acciones por rol del módulo de Paros de línea (independiente de los perfiles del sistema)
LINE_STOP_ACTIONS = {
    'viewer': {'ver', 'exportar'},
    'line_leader': {'ver', 'crear', 'editar', 'exportar'},
    'supervisor': {'ver', 'crear', 'editar', 'aprobar', 'exportar'},
    'manager': {'ver', 'crear', 'editar', 'aprobar', 'eliminar', 'exportar'},
    'admin': {'ver', 'crear', 'editar', 'aprobar', 'eliminar', 'exportar', 'configurar'},
}


def can(user, module, action='ver'):
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if module == 'line_stops':
        from app.blueprints.line_stops.membership import ls_role
        return action in LINE_STOP_ACTIONS.get(ls_role(user), set())
    if user.role == 'admin':
        return True
    if not Profile.query.first():  # sin perfiles sembrados: comportamiento histórico
        return True
    return (module, action) in permissions_of(user)


# ---------------------------------------------------------------------------
# Auditoría e intentos de acceso
# ---------------------------------------------------------------------------
def audit(category, action, details=None, user=None):
    try:
        user = user or (current_user if current_user and current_user.is_authenticated else None)
        ip = request.remote_addr if request else None
    except RuntimeError:
        ip = None
    db.session.add(AuditLog(user_id=user.id if user else None, username=user.username if user else None,
                            category=category, action=action, details=details, ip_address=(ip or '')[:64]))
    db.session.commit()


def login_locked(username):
    from app.core.settings_schema import cfg
    limit = cfg('security.max_login_attempts')
    window = datetime.utcnow() - timedelta(minutes=cfg('security.lockout_minutes'))
    recent = (LoginAttempt.query.filter(LoginAttempt.username == (username or '').lower(),
                                        LoginAttempt.created_at >= window)
              .order_by(LoginAttempt.created_at.desc()).limit(limit).all())
    return len(recent) >= limit and not any(a.success for a in recent)


def record_login(username, success, method):
    db.session.add(LoginAttempt(username=(username or '').lower()[:120], success=success, method=method,
                                ip_address=(request.remote_addr or '')[:64]))
    db.session.commit()


# ---------------------------------------------------------------------------
# Integración con Flask
# ---------------------------------------------------------------------------
def install(app):
    from app.core import offline
    offline.install(app)
    from app.core import data_quality
    data_quality.install(app)
    from app.core import states
    states.install(app)
    from app.blueprints.assets.models import install_tracking
    install_tracking()
    from app.models.change_log import install_tracking as install_change_log
    install_change_log()          # registro de cambios campo por campo
    from app.services.masters import install as install_masters
    install_masters()             # liga refacciones y servicios al maestro de proveedores
    from app.services.capacity import install as install_counter
    install_counter()             # preventivos por horómetro: una lectura que alcanza la meta adelanta el preventivo
    from app.models.user import User
    User.can = lambda self, module, action='ver': can(self, module, action)
    User.profile = property(lambda self: profile_of(self))

    @app.before_request
    def _sami_access_control():
        endpoint = request.endpoint
        if not endpoint or endpoint == 'static' or endpoint in PUBLIC_ENDPOINTS:
            return None
        if not current_user.is_authenticated:
            return None  # login_required de cada vista decide
        _touch_last_seen()
        _apply_session_policy(app)
        module = module_for_endpoint(endpoint)
        if module is None:
            return None
        action = action_for_request(endpoint, request.method)
        if action not in module.actions:
            action = 'ver' if request.method in ('GET', 'HEAD') else 'editar'
        if can(current_user, module.key, action):
            return None
        if request.accept_mimetypes.best == 'application/json' or request.is_json:
            return {'ok': False, 'message': 'No tienes permiso para esta acción.'}, 403
        return render_template('config/access_denied.html', module=module, action=action), 403

    @app.context_processor
    def _sami_access_context():
        def has_perm(module, action='ver'):
            return can(current_user, module, action)
        from app.core.backup import APP_VERSION
        return {'has_perm': has_perm, 'current_profile': profile_of(current_user) if current_user else None,
                'app_version': APP_VERSION, 'admin_alert': _admin_alert()}


def _admin_alert():
    """Aviso, sólo en el tablero del administrador, si nadie más puede administrar SAMI."""
    if request.endpoint != 'dashboard.index' or not current_user.is_authenticated or current_user.role != 'admin':
        return None
    from app.services.succession import active_admins, valid_successors
    if len(active_admins()) == 1 and not valid_successors():
        return 'Eres la única persona que administra SAMI y no hay sucesor. Nombra a alguien por si un día no estás.'


def _apply_session_policy(app):
    """Expiración por inactividad y tamaño máximo de archivos configurables."""
    from app.core.settings_schema import cfg
    try:
        minutes = cfg('security.session_minutes')
        app.permanent_session_lifetime = timedelta(minutes=minutes)
        app.config['REMEMBER_COOKIE_DURATION'] = timedelta(days=cfg('security.remember_days'))
        app.config['MAX_CONTENT_LENGTH'] = cfg('files.max_upload_mb') * 1024 * 1024
    except Exception:
        return
    session.permanent = True
    last = session.get('_sami_last_seen')
    now = datetime.utcnow().timestamp()
    if last and now - last > minutes * 60 and not request.cookies.get(app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')):
        from flask_login import logout_user
        logout_user()
        session.clear()
        return
    session['_sami_last_seen'] = now
