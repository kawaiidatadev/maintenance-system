"""Permisos efectivos de una persona y de dónde viene cada uno.

Separa cuatro conceptos que antes se mezclaban:
  1. Cuenta: cómo entra (red de la empresa o cuenta propia de SAMI) y si está activa.
  2. Perfil: asignado directamente o, si no tiene, el de su rol base.
  3. Rol propio de un módulo: el de Paros de línea no depende del perfil.
  4. Registros compartidos: tareas del roadmap que otra persona le compartió (sólo lectura y comentarios).
"""
from app.core.registry import ACTIONS, MODULES, SEGMENTS
from app.core.status_catalog import role_label

LS_ROLE_LABELS = {'viewer': 'Consulta', 'line_leader': 'Líder de línea', 'supervisor': 'Supervisor',
                  'manager': 'Gerente', 'admin': 'Administrador del módulo'}

# Acciones que no aplican a un módulo y por qué (se explica en la matriz en vez de dejar un guion mudo)
NOT_APPLICABLE = 'No aplica a este módulo'


def account_info(user):
    from app.services.ldap_auth import is_ldap_account
    ldap = is_ldap_account(user)
    if getattr(user, 'deleted_at', None):
        state = ('Eliminada', 'cancelado', 'Se conserva su historial; no puede entrar.')
    elif not user.is_active:
        state = ('Desactivada', 'en_espera', 'No puede entrar hasta que alguien con permiso la reactive.')
    else:
        state = ('Activa', 'completado', 'Puede entrar.')
    return {'state': state, 'origin': 'Red de la empresa' if ldap else 'Cuenta propia de SAMI',
            'origin_hint': 'Usa su usuario y contraseña de Windows.' if ldap else 'Usa la contraseña que se le dio en SAMI.',
            'ldap': ldap}


def profile_info(user):
    from app.core.models import Profile, UserProfile
    link = UserProfile.query.filter_by(user_id=user.id).first()
    if link and link.profile and link.profile.is_active:
        return link.profile, 'Asignado directamente'
    prof = Profile.query.filter_by(key=user.role).first()
    if prof:
        return prof, f'Por su rol base ({role_label(user.role)}): no tiene un perfil asignado'
    return None, 'Sin perfil'


def effective(user):
    from app.blueprints.line_stops.membership import ls_role
    from app.core.access import LINE_STOP_ACTIONS
    profile, profile_source = profile_info(user)
    perms = profile.perm_set() if profile else set()
    is_admin = user.role == 'admin'
    ls = ls_role(user)
    segments = []
    granted = 0
    for seg_key, (seg_name, seg_icon) in SEGMENTS.items():
        rows = []
        for m in MODULES:
            if m.segment != seg_key:
                continue
            cells = []
            for a in ACTIONS:
                if a not in m.actions:
                    cells.append({'action': a, 'applies': False, 'allowed': False, 'source': NOT_APPLICABLE})
                    continue
                if m.key == 'line_stops':
                    ok = a in LINE_STOP_ACTIONS.get(ls, set())
                    src = (f'Rol en Paros de línea: {LS_ROLE_LABELS.get(ls, ls)}' if ls else 'No es miembro del módulo de Paros de línea')
                elif is_admin:
                    ok, src = True, 'Rol Administrador: acceso total'
                else:
                    ok = (m.key, a) in perms
                    src = (f'Perfil «{profile.name}»' if ok else f'El perfil «{profile.name}» no lo incluye') if profile else 'Sin perfil'
                granted += ok
                cells.append({'action': a, 'applies': True, 'allowed': ok, 'source': src})
            rows.append({'module': m, 'cells': cells, 'any': any(c['allowed'] for c in cells),
                         'via': 'modulo' if m.key == 'line_stops' else 'admin' if is_admin else 'perfil'})
        segments.append({'key': seg_key, 'name': seg_name, 'icon': seg_icon, 'rows': rows})
    shared = []
    try:
        shared = list(user.shared_roadmaps.limit(50))
    except Exception:   # noqa: BLE001
        pass
    return {'account': account_info(user), 'profile': profile, 'profile_source': profile_source,
            'role': role_label(user.role), 'is_admin': is_admin, 'ls_role': ls, 'ls_label': LS_ROLE_LABELS.get(ls, ''),
            'segments': segments, 'granted': granted, 'shared': shared, 'actions': ACTIONS}


def diff(a, b):
    """Diferencias entre dos perfiles: [(segmento, módulo, acción, sólo_en)] y totales."""
    pa, pb = a.perm_set(), b.perm_set()
    if a.key == 'admin':
        pa = {(m.key, x) for m in MODULES for x in m.actions}
    if b.key == 'admin':
        pb = {(m.key, x) for m in MODULES for x in m.actions}
    rows = []
    for m in MODULES:
        if m.key == 'line_stops':
            continue
        cells = []
        for x in ACTIONS:
            if x not in m.actions:
                cells.append(None)
                continue
            ina, inb = (m.key, x) in pa, (m.key, x) in pb
            cells.append('both' if ina and inb else 'a' if ina else 'b' if inb else 'none')
        changed = any(c in ('a', 'b') for c in cells)
        rows.append({'module': m, 'cells': cells, 'changed': changed})
    only_a = sum(c == 'a' for r in rows for c in r['cells'])
    only_b = sum(c == 'b' for r in rows for c in r['cells'])
    return {'rows': rows, 'only_a': only_a, 'only_b': only_b, 'changed_modules': sum(r['changed'] for r in rows)}


def last_change(profile):
    """(usuario, fecha) de la última modificación de permisos del perfil, desde la bitácora."""
    from app.core.models import AuditLog
    row = (AuditLog.query.filter(AuditLog.action == f'Permisos del perfil {profile.key}')
           .order_by(AuditLog.id.desc()).first())
    return (row.username, row.created_at) if row else (None, profile.updated_at)
