"""Identidad de las personas: qué datos vienen del directorio (LDAP / Active Directory).

SAMI no administra usuarios ni contraseñas: los administra el directorio de la empresa. Los datos que
el directorio entrega quedan bloqueados en SAMI y se actualizan solos en cada inicio de sesión. Lo que
el directorio no tiene (por ejemplo el celular) sí puede capturarse aquí.
"""
from datetime import datetime

# Campo de User -> etiqueta
LDAP_FIELDS = {
    'username': 'Usuario',
    'full_name': 'Nombre completo',
    'email': 'Correo',
    'department': 'Departamento',
    'phone': 'Teléfono',
    'mobile_phone': 'Teléfono móvil',
}


def locked_fields(user):
    """Campos que nadie puede editar dentro de SAMI (ni siquiera el administrador)."""
    from app.services.ldap_auth import is_ldap_account
    locked = {'username'}
    if not user:
        return locked
    if user.ldap_synced_at is None:
        # Aún no ha entrado desde que se controla esto: se protege todo lo que ya tiene valor
        if is_ldap_account(user):
            locked |= {f for f in LDAP_FIELDS if getattr(user, f, None)} | {'full_name', 'email'}
        return locked
    return locked | {f for f in (user.ldap_fields or '').split(',') if f in LDAP_FIELDS}


def apply_editable(user, form, fields):
    """Copia del formulario sólo los campos que no controla el directorio. Devuelve los cambiados."""
    locked = locked_fields(user)
    changed = []
    for name in fields:
        if name in locked or name not in form:
            continue
        value = (form.get(name) or '').strip() or None
        if name == 'email' and not value:
            continue  # el correo es obligatorio
        if value != getattr(user, name):
            setattr(user, name, value)
            changed.append(name)
    return changed


def mark_synced(user, values):
    """Guarda qué campos entregó el directorio en este inicio de sesión."""
    user.ldap_fields = ','.join(sorted(['username'] + [k for k, v in values.items() if v and k in LDAP_FIELDS]))
    user.ldap_synced_at = datetime.utcnow()
