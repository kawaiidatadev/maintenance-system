"""Autenticación contra el LDAP / Active Directory de la empresa.

Configuración (sami.env o variables de entorno):

    LDAP_ENABLED=true
    LDAP_SERVER=ldap://dc01.empresa.local      # varios separados por coma (failover)
    LDAP_BASE_DN=DC=empresa,DC=local
    LDAP_UPN_SUFFIX=empresa.local                  # usuario@empresa.local para el bind
    LDAP_NETBIOS_DOMAIN=EMPRESA                    # acepta EMPRESA\\usuario en el login
    LDAP_USE_SSL=false                           # true para ldaps:// (puerto 636)
    LDAP_TIMEOUT=5
    LDAP_ALLOWED_GROUP=                          # CN de un grupo: sólo sus miembros entran (vacío = todos)
    LDAP_ROLE_GROUPS=admin:SAMI-Admins;supervisor:SAMI-Supervisores;manager:SAMI-Gerentes
    LDAP_DEFAULT_ROLE=tecnico
    LDAP_AUTO_CREATE=true                        # crea el usuario en SAMI al primer inicio de sesión
    LDAP_SYNC_ROLES=true                         # actualiza el rol en cada inicio según los grupos

Sólo se entra con la cuenta de red: no hay contraseñas propias de SAMI. La primera persona que inicia
sesión en una instalación sin usuarios queda como administradora (ver app/services/succession.py).

Las cuentas creadas desde LDAP guardan un hash inutilizable con prefijo ``ldap$``;
su contraseña vive sólo en el directorio.
"""
import logging
import os
import secrets
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

LDAP_HASH_PREFIX = 'ldap$'
VALID_ROLES = ('admin', 'supervisor', 'manager', 'line_leader', 'tecnico', 'viewer')


def _env(name, default=''):
    return (os.environ.get(name) or default).strip()


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'si', 'sí', 'on')


@dataclass
class LdapSettings:
    enabled: bool = False
    servers: list = field(default_factory=list)
    base_dn: str = ''
    upn_suffix: str = ''
    netbios: str = ''
    use_ssl: bool = False
    timeout: int = 5
    allowed_group: str = ''
    role_groups: list = field(default_factory=list)  # [(role, group_cn)]
    default_role: str = 'tecnico'
    auto_create: bool = True
    sync_roles: bool = True

    @classmethod
    def load(cls):
        db_settings = cls._from_database()
        if db_settings is not None:
            return db_settings
        role_groups = cls.parse_role_groups(_env('LDAP_ROLE_GROUPS'))
        default_role = _env('LDAP_DEFAULT_ROLE', 'tecnico')
        return cls(
            enabled=_env_bool('LDAP_ENABLED') or not local_login_allowed(),
            servers=[s.strip() for s in _env('LDAP_SERVER').split(',') if s.strip()],
            base_dn=_env('LDAP_BASE_DN'),
            upn_suffix=_env('LDAP_UPN_SUFFIX').lstrip('@'),
            netbios=_env('LDAP_NETBIOS_DOMAIN'),
            use_ssl=_env_bool('LDAP_USE_SSL'),
            timeout=int(_env('LDAP_TIMEOUT', '5') or 5),
            allowed_group=_env('LDAP_ALLOWED_GROUP'),
            role_groups=role_groups,
            default_role=default_role or 'tecnico',
            auto_create=_env_bool('LDAP_AUTO_CREATE', True),
            sync_roles=_env_bool('LDAP_SYNC_ROLES', True),
        )

    @staticmethod
    def parse_role_groups(text):
        """'perfil:Grupo' separados por ';' o salto de línea. El perfil puede ser personalizado."""
        result = []
        for chunk in (text or '').replace(';', chr(10)).splitlines():
            if ':' in chunk:
                key, group = (x.strip() for x in chunk.split(':', 1))
                if key and group:
                    result.append((key, group))
        return result

    @classmethod
    def _from_database(cls):
        """Si se configuró LDAP desde el Centro de configuración, esos valores mandan."""
        try:
            from app.core.settings_schema import cfg, is_set
            if not is_set('ldap.enabled'):
                return None
            return cls(
                enabled=cfg('ldap.enabled') or not local_login_allowed(),
                servers=[x.strip() for x in (cfg('ldap.server') or '').split(',') if x.strip()],
                base_dn=cfg('ldap.base_dn') or '',
                upn_suffix=(cfg('ldap.upn_suffix') or '').lstrip('@'),
                netbios=cfg('ldap.netbios') or '',
                use_ssl=cfg('ldap.use_ssl'),
                timeout=cfg('ldap.timeout'),
                allowed_group=cfg('ldap.allowed_group') or '',
                role_groups=cls.parse_role_groups(cfg('ldap.role_groups')),
                default_role=cfg('ldap.default_profile') or 'tecnico',
                auto_create=cfg('ldap.auto_create'),
                sync_roles=cfg('ldap.sync_roles'),
            )
        except Exception:
            return None


@dataclass
class LdapResult:
    status: str                 # ok | invalid | unavailable | forbidden | disabled
    message: str = ''
    username: str = ''
    full_name: str = ''
    email: str = ''
    department: str = ''
    phone: str = ''
    mobile: str = ''
    groups: list = field(default_factory=list)
    role: str = ''
    accounts: dict = field(default_factory=dict)  # estado en AD de las cuentas consultadas


def normalize_username(raw, settings=None):
    """'EMPRESA\\juan', 'juan@empresa.local' o 'Juan ' -> 'juan'."""
    name = (raw or '').strip()
    if '\\' in name:
        name = name.split('\\', 1)[1]
    if '@' in name:
        name = name.split('@', 1)[0]
    return name.lower()


def _cn(dn):
    first = (dn or '').split(',', 1)[0]
    return first[3:] if first.upper().startswith('CN=') else first


def _role_for(groups, settings):
    names = {_cn(g).lower() for g in groups} | {g.lower() for g in groups}
    for role, group in settings.role_groups:  # el orden define la prioridad
        if group.lower() in names:
            return role
    return None


def _account_states(conn, base_dn, usernames, escape):
    """Estado de otras cuentas (active | disabled | missing), leído con la sesión de quien entra.

    Sirve para saber si los administradores siguen en la empresa. Si el directorio no deja consultar,
    no se devuelve nada (nunca se supone que alguien se fue por un error de lectura)."""
    states = {}
    for name in usernames:
        try:
            conn.search(base_dn, f'(&(objectClass=user)(sAMAccountName={escape(name)}))',
                        attributes=['userAccountControl'])
            if not conn.entries:
                states[name] = 'missing'
                continue
            raw = conn.entries[0]['userAccountControl'].value
            if raw is not None:
                states[name] = 'disabled' if int(raw) & 2 else 'active'
        except Exception as exc:
            logger.warning('No se pudo consultar la cuenta %s: %s', name, exc)
    return states


BAD_CREDENTIALS = 'Usuario o contraseña incorrectos'
# Motivo que Active Directory agrega al rechazar («data NNN»). 525 y 52e no se distinguen a propósito.
_AD_REASONS = {
    '530': 'Tu cuenta de red no puede iniciar sesión a esta hora.',
    '532': 'Tu contraseña de red venció. Cámbiala en Windows e intenta de nuevo.',
    '533': 'Tu cuenta de red está desactivada. Acude a TI.',
    '701': 'Tu cuenta de red venció. Acude a TI.',
    '773': 'Debes cambiar tu contraseña de red en Windows antes de entrar.',
    '775': 'Tu cuenta de red está bloqueada por intentos fallidos. Espera o acude a TI.',
}


def _ad_reason(exc):
    import re
    found = re.search(r'data ([0-9a-f]+)', str(getattr(exc, 'message', '') or exc))
    return _AD_REASONS.get(found.group(1) if found else '', BAD_CREDENTIALS)


def reachable(server, timeout=3):
    """¿El servidor acepta conexiones? (no prueba credenciales)."""
    import socket
    from urllib.parse import urlsplit
    parts = urlsplit(server if '://' in server else f'ldap://{server}')
    try:
        with socket.create_connection((parts.hostname, parts.port or (636 if parts.scheme == 'ldaps' else 389)), timeout):
            return True
    except (OSError, ValueError, TypeError):
        return False


def restore_access():
    """Rescate: olvida la configuración LDAP guardada en SAMI y vuelve a la de sami_shared.env."""
    from app import db
    from app.models.setting import Setting
    n = Setting.query.filter(Setting.setting_key.like('ldap.%')).delete(synchronize_session=False)
    db.session.commit()
    return n


def authenticate(raw_username, password, settings=None, check_accounts=()):
    """Valida usuario/contraseña con un bind al directorio y lee sus atributos."""
    settings = settings or LdapSettings.load()
    if not settings.enabled or not settings.servers:
        return LdapResult('disabled', 'LDAP desactivado')
    username = normalize_username(raw_username, settings)
    if not username or not password:
        return LdapResult('invalid', 'Usuario o contraseña vacíos')

    from ldap3 import ALL_ATTRIBUTES, NTLM, SIMPLE, Connection, Server, ServerPool, FIRST  # noqa: F401
    from ldap3.core.exceptions import (LDAPBindError, LDAPException, LDAPInvalidCredentialsResult,
                                       LDAPSocketOpenError)
    from ldap3.utils.conv import escape_filter_chars

    servers = [Server(s, use_ssl=settings.use_ssl or s.lower().startswith('ldaps://'),
                      connect_timeout=settings.timeout) for s in settings.servers]
    pool = ServerPool(servers, FIRST, active=True, exhaust=True)
    bind_user = f'{username}@{settings.upn_suffix}' if settings.upn_suffix else username

    try:
        conn = Connection(pool, user=bind_user, password=password, authentication=SIMPLE,
                          receive_timeout=settings.timeout, raise_exceptions=True, read_only=True)
        conn.bind()
    except LDAPInvalidCredentialsResult as exc:
        return LdapResult('invalid', _ad_reason(exc), username=username)
    except LDAPBindError:
        return LdapResult('invalid', BAD_CREDENTIALS, username=username)
    except (LDAPSocketOpenError, LDAPException) as exc:
        logger.warning('LDAP no disponible: %s', exc)
        return LdapResult('unavailable', f'No se pudo contactar al directorio: {exc}', username=username)

    result = LdapResult('ok', username=username)
    try:
        if settings.base_dn:
            conn.search(settings.base_dn,
                        f'(&(objectClass=user)(sAMAccountName={escape_filter_chars(username)}))',
                        attributes=['displayName', 'mail', 'department', 'telephoneNumber', 'mobile',
                                    'memberOf', 'userPrincipalName'])
            if conn.entries:
                entry = conn.entries[0]

                def val(attr):
                    try:
                        value = entry[attr].value
                    except Exception:
                        return ''
                    if isinstance(value, list):
                        return value
                    return str(value) if value is not None else ''

                result.full_name = val('displayName') or username
                result.email = val('mail') or ''
                result.department = val('department') or ''
                result.phone = val('telephoneNumber') or ''
                result.mobile = val('mobile') or ''
                groups = val('memberOf') or []
                result.groups = groups if isinstance(groups, list) else [groups]
                others = [u for u in check_accounts if u != username]
                if others:
                    result.accounts = _account_states(conn, settings.base_dn, others, escape_filter_chars)
    finally:
        try:
            conn.unbind()
        except Exception:
            pass

    if settings.allowed_group:
        allowed = settings.allowed_group.lower()
        if allowed not in {_cn(g).lower() for g in result.groups} | {g.lower() for g in result.groups}:
            result.status = 'forbidden'
            result.message = f'Tu cuenta no pertenece al grupo autorizado ({settings.allowed_group}).'
            return result
    result.role = _role_for(result.groups, settings) or ''
    return result


def is_ldap_account(user):
    return bool(user and (user.password_hash or '').startswith(LDAP_HASH_PREFIX))


def local_login_allowed():
    """¿Se aceptan cuentas propias de SAMI (usuario y contraseña cifrada)?

    * Sí, si el administrador lo permitió (ajuste «auth.local_accounts») o si LDAP está apagado: empresas sin
      directorio activo o personas sin cuenta de red.
    * En el código fuente en desarrollo/pruebas, también con SAMI_DEV_LOCAL_LOGIN=1 (el ejecutable instalado no
      toma en cuenta esa variable).
    """
    import config
    if not config.IS_FROZEN and _env_bool('SAMI_DEV_LOCAL_LOGIN'):
        return True
    try:
        from app.core.settings_schema import cfg
        return bool(cfg('auth.local_accounts')) or not bool(cfg('ldap.enabled'))
    except Exception:   # noqa: BLE001
        return False


MIN_LOCAL_PASSWORD = 10


def local_password_problem(password):
    """Texto del problema de una contraseña propia de SAMI, o None si es aceptable."""
    if len(password or '') < MIN_LOCAL_PASSWORD:
        return f'La contraseña debe tener al menos {MIN_LOCAL_PASSWORD} caracteres.'
    if (password or '').isdigit() or (password or '').isalpha():
        return 'La contraseña debe combinar letras y números o símbolos.'
    return None


def provision_user(result, settings=None, claim_admin=False):
    """Crea o actualiza el usuario a partir de los datos del directorio.

    ``claim_admin``: quien entra está en el equipo donde se instaló SAMI; si todavía no hay usuarios,
    queda como administrador."""
    from sqlalchemy import func
    from app import db
    from app.models.user import User
    from app.services import identity, succession

    settings = settings or LdapSettings.load()
    user = User.query.filter(func.lower(User.username) == result.username).first()
    first_admin = succession.can_claim_first_admin() if claim_admin else False
    email = (result.email or f'{result.username}@{settings.upn_suffix or "ldap.local"}').lower()
    email_taken = User.query.filter(func.lower(User.email) == email)
    if user:
        email_taken = email_taken.filter(User.id != user.id)
    if email_taken.first():
        email = f'{result.username}+{secrets.token_hex(3)}@{settings.upn_suffix or "ldap.local"}'

    from app.core.access import assign_profile
    from app.core.models import Profile

    def profile_for(key):
        profile = Profile.query.filter_by(key=key, is_active=True).first() if key else None
        return profile or Profile.query.filter_by(key='tecnico').first()

    if not user:
        if not settings.auto_create and not first_admin:
            return None
        target = profile_for('admin' if first_admin else result.role or settings.default_role)
        user = User(username=result.username, email=email,
                    password_hash=LDAP_HASH_PREFIX + secrets.token_hex(16),
                    role=target.base_role if target else (result.role or 'tecnico'), is_active=True)
        db.session.add(user)
        db.session.flush()
        if target:
            assign_profile(user, target)
        created = True
    else:
        created = False
        if not is_ldap_account(user):
            # Cuenta creada en versiones anteriores con contraseña propia: ahora la valida el directorio
            user.password_hash = LDAP_HASH_PREFIX + secrets.token_hex(16)
        target = None
        if first_admin:
            target = profile_for('admin')
            user.is_active = True
            user.deleted_at = None
        elif result.role and settings.sync_roles:
            target = profile_for(result.role)
            if target and target.base_role != 'admin' and succession.is_last_admin(user):
                target = None  # un cambio de grupos en AD nunca deja al sistema sin administrador
        if target:
            assign_profile(user, target)
    user.full_name = result.full_name or user.full_name
    if result.email:
        user.email = email
    user.department = result.department or user.department
    user.phone = result.phone or user.phone
    user.mobile_phone = result.mobile or user.mobile_phone
    identity.mark_synced(user, {'full_name': result.full_name, 'email': result.email,
                                'department': result.department, 'phone': result.phone,
                                'mobile_phone': result.mobile})
    db.session.commit()
    if created:
        try:
            from app.services import seed_data
            seed_data.seed_user_preferences(user.id)
        except Exception:
            db.session.rollback()
    if first_admin:
        succession.first_admin_created(user)
    return user
