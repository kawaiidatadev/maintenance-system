"""Catálogo único de estados, prioridades y puestos.

Un mismo estado se dice igual y se ve igual en tarjetas, tablas, diagramas y correos. Cada estado de cada tipo de
registro tiene un *significado* común, que fija color e icono:

* pendiente  — gris, reloj: espera que alguien lo tome.
* en_curso   — azul, actividad: alguien trabaja en él.
* en_espera  — ámbar, reloj de arena: detenido; siempre se acompaña del motivo.
* vencido    — rojo, alerta: pasó su plazo; se muestra el tiempo de retraso.
* completado — verde, marca: terminó.
* cancelado  — oscuro, prohibido: se descartó o canceló (no se borra).

El texto y el icono conservan el significado aunque no se distingan los colores. La prioridad es otra cosa (urgencia)
y tiene su propio aspecto (contorno con bandera), para no confundirla con el estado.
"""
from datetime import datetime

from markupsafe import Markup, escape

MEANINGS = {
    'pendiente': ('secondary', 'fa-clock', 'Pendiente'),
    'en_curso': ('primary', 'fa-person-digging', 'En curso'),
    'en_espera': ('warning', 'fa-hourglass-half', 'En espera'),
    'vencido': ('danger', 'fa-triangle-exclamation', 'Vencido'),
    'completado': ('success', 'fa-circle-check', 'Completado'),
    'cancelado': ('dark', 'fa-ban', 'Cancelado'),
}

# entidad -> estado -> (texto, significado, quién actúa, siguiente acción)
CATALOG = {
    'work_order': {
        'open': ('Por asignar', 'pendiente', 'Supervisor', 'Asignar técnico'),
        'assigned': ('Asignada', 'pendiente', 'Técnico', 'Iniciar el trabajo'),
        'in_progress': ('En ejecución', 'en_curso', 'Técnico', 'Terminar el trabajo'),
        'completed': ('Terminada · por validar', 'en_espera', 'Supervisor', 'Validar y cerrar OT'),
        'closed': ('Cerrada', 'completado', '', ''),
        'cancelled': ('Cancelada', 'cancelado', '', ''),
    },
    'incident': {
        'new': ('Nuevo', 'pendiente', 'Supervisor', 'Revisar y priorizar'),
        'review': ('En revisión', 'en_curso', 'Supervisor', 'Convertir en OT o cerrar'),
        'converted': ('Convertido en OT', 'completado', '', ''),
        'closed': ('Cerrado', 'completado', '', ''),
        'discarded': ('Descartado', 'cancelado', '', ''),
    },
    'line_stop': {
        'PENDING': ('Pendiente · esperando supervisor', 'en_espera', 'Supervisor', 'Confirmar o descartar el paro'),
        'CONFIRMED': ('Confirmado · en atención', 'en_curso', 'Mantenimiento', 'Resolver el paro'),
        'RESOLVED': ('Resuelto', 'completado', '', ''),
        'DISCARDED': ('Descartado', 'cancelado', '', ''),
    },
    'purchase': {
        'borrador': ('Borrador', 'pendiente', 'Solicitante', 'Enviar la solicitud'),
        'solicitada': ('Solicitada', 'en_espera', 'Compras', 'Autorizar y ordenar'),
        'ordenada': ('Ordenada al proveedor', 'en_curso', 'Almacén', 'Recibir el material'),
        'parcial': ('Recibida parcial', 'en_curso', 'Almacén', 'Recibir lo pendiente'),
        'recibida': ('Recibida', 'completado', '', ''),
        'cancelada': ('Cancelada', 'cancelado', '', ''),
    },
    'lockout': {
        'applied': ('Activo · equipo aislado', 'en_espera', 'Responsable del bloqueo', 'Liberar el equipo'),
        'released': ('Liberado', 'completado', '', ''),
    },
    'tool': {
        'available': ('Disponible', 'completado', '', ''), 'in_use': ('Prestada', 'en_curso', 'Quien la tiene', 'Devolver'),
        'repair': ('En reparación', 'en_espera', 'Mantenimiento', 'Reparar'), 'retired': ('Baja', 'cancelado', '', ''),
    },
}

PRIORITIES = {
    'P0': ('P0 · Emergencia', 'danger'), 'P1': ('P1 · Urgente', 'warning'), 'P2': ('P2 · Corto plazo', 'primary'),
    'P3': ('P3 · Medio plazo', 'info'), 'P4': ('P4 · Parada', 'secondary'), 'SEG': ('SEG · Seguimiento', 'secondary'),
    'ESP': ('ESP · En espera', 'secondary'),
    'critical': ('Crítica', 'danger'), 'high': ('Alta', 'warning'), 'medium': ('Media', 'primary'), 'low': ('Baja', 'secondary'),
}

# Claves internas de roles y puestos -> etiqueta en español
ROLE_LABELS = {
    'admin': 'Administrador', 'supervisor': 'Supervisor', 'tecnico': 'Técnico', 'technician': 'Técnico',
    'specialized': 'Técnico especializado', 'especializado': 'Técnico especializado', 'manager': 'Gerente',
    'gerente': 'Gerente', 'line_leader': 'Líder de línea', 'viewer': 'Consulta', 'operator': 'Operador',
    'operador': 'Operador', 'almacen': 'Almacén', 'warehouse': 'Almacén', 'compras': 'Compras', 'calidad': 'Calidad',
    'external': 'Proveedor externo', 'lectura': 'Sólo consulta',
}


def role_label(key):
    if not key:
        return ''
    return ROLE_LABELS.get(str(key).strip().lower(), str(key).replace('_', ' ').capitalize())


def info(entity, value):
    """(texto, significado, quién actúa, siguiente acción) del estado; desconocido -> pendiente."""
    value = getattr(value, 'value', value)          # enums
    row = CATALOG.get(entity, {}).get(value)
    if row:
        return row
    return ((value or '—') if isinstance(value, str) else '—', 'pendiente', '', '')


def meaning_style(meaning):
    return MEANINGS.get(meaning, MEANINGS['pendiente'])


def status_chip(entity, value, reason=None, small=False):
    label, meaning, _who, _next = info(entity, value)
    color, icon, _ = meaning_style(meaning)
    extra = f'<span class="sami-status-reason"> · {escape(reason)}</span>' if reason else ''
    return Markup(f'<span class="sami-status s-{meaning}{" sm" if small else ""}" data-status="{escape(meaning)}">'
                  f'<i class="fas {icon}" aria-hidden="true"></i>{escape(label)}{extra}</span>')


def meaning_chip(meaning, label=None):
    color, icon, default = meaning_style(meaning)
    return Markup(f'<span class="sami-status s-{meaning}"><i class="fas {icon}" aria-hidden="true"></i>{escape(label or default)}</span>')


def priority_chip(level):
    if not level:
        return Markup('<span class="sami-prio p-none" title="Sin prioridad asignada"><i class="far fa-flag" aria-hidden="true"></i>Sin prioridad</span>')
    label, color = PRIORITIES.get(level, (level, 'secondary'))
    return Markup(f'<span class="sami-prio p-{escape(color)}" title="Prioridad (urgencia)"><i class="fas fa-flag" aria-hidden="true"></i>{escape(label)}</span>')


def human_delta(delta):
    mins = int(abs(delta.total_seconds()) // 60)
    if mins < 60:
        return f'{mins} min'
    hours = mins // 60
    if hours < 48:
        return f'{hours} h'
    return f'{hours // 24} d'


def age_text(since, now=None):
    if not since:
        return ''
    return human_delta((now or datetime.utcnow()) - since)


def sla_chip(due_at, done=False, now=None):
    """Plazo: neutro si falta tiempo (no se alarma sólo porque se acerca), rojo con el retraso si ya venció."""
    if not due_at or done:
        return Markup('')
    now = now or datetime.utcnow()
    if due_at < now:
        return Markup(f'<span class="sami-sla late"><i class="fas fa-triangle-exclamation" aria-hidden="true"></i>Vencida hace {human_delta(now - due_at)}</span>')
    return Markup(f'<span class="sami-sla"><i class="far fa-calendar" aria-hidden="true"></i>Vence en {human_delta(due_at - now)}</span>')


def person(user, with_role=True):
    """«Nombre · Puesto» (puesto = perfil asignado, o el rol traducido)."""
    if not user:
        return ''
    name = user.full_name or user.username
    if not with_role:
        return name
    return f'{name} · {position(user)}' if position(user) else name


def position(user):
    try:
        from flask import g
        cache = g.setdefault('_sami_positions', {})
        if user.id in cache:
            return cache[user.id]
        from app.core.models import UserProfile
        link = UserProfile.query.filter_by(user_id=user.id).first()
        label = link.profile.name if link and link.profile and link.profile.is_active else role_label(user.role)
        cache[user.id] = label
        return label
    except Exception:   # noqa: BLE001
        return role_label(getattr(user, 'role', ''))


def install(app):
    app.jinja_env.globals.update(status_chip=status_chip, priority_chip=priority_chip, sla_chip=sla_chip, age_text=age_text,
                                 person=person, position=position, role_label=role_label, meaning_chip=meaning_chip,
                                 status_info=info)
