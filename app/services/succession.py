"""Sucesión de administradores: que SAMI nunca se quede sin quien lo administre.

Capas, de la más normal a la de emergencia:

1. Primera persona: en una instalación sin usuarios, quien entra (en el equipo donde se instaló) queda
   como administrador.
2. Más de un administrador: SAMI avisa mientras haya uno solo.
3. Grupo del directorio → administrador (``ldap.role_groups``): quien administre el directorio puede dar
   el acceso sin tocar SAMI.
4. Sucesores designados: si ningún administrador sigue disponible (cuenta dada de baja en el directorio,
   desactivada en SAMI o sin entrar en X días), el sucesor puede asumir el cargo desde su sesión.
5. Último recurso: ``SAMI.exe --heredar usuario`` en el equipo que tiene los datos; sólo funciona si no
   hay ningún administrador disponible.

Asumir el cargo nunca le quita el suyo a nadie, y siempre queda en la bitácora y se avisa.
"""
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import func

from app import db
from app.core.models import AdminSuccessor

logger = logging.getLogger(__name__)

STATES_KEY = 'succession.ad_states'


def _usable(user):
    from app.services.ldap_auth import is_ldap_account, local_login_allowed
    return is_ldap_account(user) or local_login_allowed()


def active_admins():
    """Administradores que pueden entrar hoy (cuenta activa en SAMI y validada por el directorio)."""
    from app.models.user import User
    return [u for u in User.query.filter_by(role='admin', is_active=True).order_by(User.username) if _usable(u)]


def is_last_admin(user):
    return user.role == 'admin' and not any(u.id != user.id for u in active_admins())


def can_claim_first_admin():
    """¿La instalación está virgen? (nadie puede entrar todavía)."""
    from app.models.user import User
    return not any(_usable(u) for u in User.query.filter_by(is_active=True))


def first_admin_created(user):
    from app.core.access import audit
    audit('security', 'Primer administrador', f'{user.username}: primera persona en entrar a esta instalación', user)


# ---------------------------------------------------------------------------
# Disponibilidad de los administradores
# ---------------------------------------------------------------------------
def save_states(states):
    """Guarda lo que respondió el directorio sobre las cuentas administradoras."""
    if not states:
        return
    from app.models.setting import Setting
    saved = load_states()
    now = datetime.utcnow().isoformat()
    for name, state in states.items():
        saved[name.lower()] = {'state': state, 'at': now}
    Setting.set(STATES_KEY, json.dumps(saved))


def load_states():
    from app.models.setting import Setting
    try:
        return json.loads(Setting.get(STATES_KEY) or '{}')
    except ValueError:
        return {}


def accounts_to_check():
    """Cuentas cuyo estado conviene preguntar al directorio cuando alguien inicia sesión."""
    return [u.username.lower() for u in active_admins()]


def inactive_days():
    from app.core.settings_schema import cfg
    return cfg('succession.inactive_days')


def admin_status():
    """[{user, available, reason}] de cada administrador."""
    states = load_states()
    limit = inactive_days()
    rows = []
    for user in active_admins():
        known = states.get(user.username.lower()) or {}
        # Si entró después de la última consulta, esa consulta ya no vale
        stale = bool(user.last_login and known.get('at') and user.last_login.isoformat() > known['at'])
        state = None if stale else known.get('state')
        seen = user.last_login or user.created_at
        days = (datetime.utcnow() - seen).days if seen else 0
        if state == 'disabled':
            available, reason = False, 'Su cuenta de red está desactivada en el directorio'
        elif state == 'missing':
            available, reason = False, 'Su cuenta ya no existe en el directorio'
        elif limit and days >= limit:
            available, reason = False, f'No ha entrado en {days} días (límite: {limit})'
        else:
            available, reason = True, f'Último acceso hace {days} día(s)' if user.last_login else 'Aún no ha entrado'
        rows.append({'user': user, 'available': available, 'reason': reason, 'days': days, 'ad_state': state})
    return rows


def has_available_admin():
    return any(r['available'] for r in admin_status())


# ---------------------------------------------------------------------------
# Sucesores
# ---------------------------------------------------------------------------
def successors():
    return AdminSuccessor.query.order_by(AdminSuccessor.position, AdminSuccessor.id).all()


def valid_successors():
    return [s for s in successors() if s.user and s.user.is_active and s.user.role != 'admin']


def may_assume(user):
    """(bool, motivo). Sólo un sucesor designado y sólo cuando no queda administrador disponible.

    Si el primero de la lista tampoco está (inactivo el mismo plazo), puede el siguiente."""
    if not user or user.role == 'admin' or not user.is_active:
        return False, 'No aplica'
    line = valid_successors()
    if not any(s.user_id == user.id for s in line):
        return False, 'No estás en la lista de sucesores'
    if has_available_admin():
        return False, 'Todavía hay un administrador disponible'
    limit = timedelta(days=inactive_days() or 3650)
    for s in line:
        if s.user_id == user.id:
            return True, ''
        seen = s.user.last_login
        states = load_states().get(s.user.username.lower()) or {}
        if seen and datetime.utcnow() - seen < limit and states.get('state') not in ('disabled', 'missing'):
            return False, f'Primero le corresponde a {s.user.full_name or s.user.username}'
    return False, 'No aplica'


def make_admin(user, how, actor=None):
    """Da el perfil de administrador, lo registra y avisa a los demás administradores."""
    from app.core.access import assign_profile, audit
    from app.core.models import Profile
    profile = Profile.query.filter_by(key='admin').first()
    others = [u.id for u in active_admins() if u.id != user.id]
    assign_profile(user, profile, actor.id if actor else None)
    user.is_active = True
    AdminSuccessor.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    audit('security', 'Sucesión: nuevo administrador', f'{user.username} · {how}', actor or user)
    _notify(others, f'{user.full_name or user.username} es ahora administrador',
            f'{how}. Si no lo esperabas, revisa Configuración › Sucesión de administradores.')


def _notify(user_ids, title, message):
    """Aviso dentro de SAMI y por correo (si el correo está configurado)."""
    from app.models.notification import Notification
    from app.models.notification_rule import NotificationRule
    from app.models.user import User
    if not user_ids:
        return
    try:
        rule = NotificationRule.query.filter_by(event_type='admin_succession').first()
        if not rule:
            rule = NotificationRule(name='Sucesión de administradores', event_type='admin_succession', is_active=True,
                                    description='Cuando cambia quién administra SAMI', target_roles='admin')
            db.session.add(rule)
            db.session.flush()
        for uid in user_ids:
            db.session.add(Notification(user_id=uid, rule_id=rule.id, title=title[:200], message=message,
                                        link='/config/succession'))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning('Aviso de sucesión no guardado: %s', exc)
    try:
        from app.services import mailer
        if mailer.mail_enabled():
            from app.email_dispatcher import send_email
            mails = [u.email for u in User.query.filter(User.id.in_(user_ids)) if u.email]
            if mails:
                send_email(mails, f'SAMI: {title}', message)
    except Exception as exc:
        logger.warning('Correo de sucesión no enviado: %s', exc)


# ---------------------------------------------------------------------------
# Línea de comandos (último recurso)
# ---------------------------------------------------------------------------
def inherit_by_command(raw_username):
    """``SAMI.exe --heredar usuario``. Devuelve (ok, mensaje)."""
    import secrets
    from app.models.user import User
    from app.services.ldap_auth import LDAP_HASH_PREFIX, LdapSettings, is_ldap_account, normalize_username
    username = normalize_username(raw_username)
    if not username:
        return False, 'Indica el usuario de red que será administrador.'
    available = [r['user'].username for r in admin_status() if r['available']]
    if available:
        return False, ('Todavía hay administradores disponibles (' + ', '.join(available) + '). Pídeles que te den el '
                       'perfil en Configuración › Usuarios.')
    user = User.query.filter(func.lower(User.username) == username).first()
    if not user:
        suffix = LdapSettings.load().upn_suffix or 'ldap.local'
        user = User(username=username, email=f'{username}@{suffix}', role='tecnico', is_active=True,
                    password_hash=LDAP_HASH_PREFIX + secrets.token_hex(16))
        db.session.add(user)
        db.session.flush()
    elif not is_ldap_account(user):
        user.password_hash = LDAP_HASH_PREFIX + secrets.token_hex(16)
    import getpass
    import socket
    try:
        who = f'{getpass.getuser()} en {socket.gethostname()}'
    except Exception:
        who = 'equipo local'
    make_admin(user, f'Comando --heredar ejecutado por {who}')
    return True, f'{username} es administrador. Ya puede entrar con su cuenta de red.'
