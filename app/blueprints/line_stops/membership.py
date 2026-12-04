"""Usuarios y roles PROPIOS del módulo de Paros de línea.

El módulo es usado sólo por ciertas personas y sus roles son independientes de los del sistema
de mantenimiento: un supervisor de mantenimiento no es supervisor de paros (ni al revés) salvo que
se le agregue aquí. Las reglas del módulo usan ``ls_role(usuario)`` en lugar de ``usuario.role``.

Los administradores del sistema, si no son miembros, actúan como "admin del módulo" sólo para
poder configurarlo (miembros, áreas, alertas).
"""
from datetime import datetime

from flask import g, has_request_context

from app import db

MODULE_ROLES = {
    'line_leader': ('Líder de línea', 'Inicia paros en sus áreas y da seguimiento a los suyos'),
    'supervisor': ('Supervisor de paros', 'Confirma o descarta paros de sus áreas'),
    'manager': ('Gerente de paros', 'Confirmación oficial y escalamientos; ve todas las áreas'),
    'admin': ('Administrador del módulo', 'Todo lo anterior y la configuración del módulo'),
    'viewer': ('Consulta', 'Sólo puede ver los paros'),
}
ROLE_ORDER = ['viewer', 'line_leader', 'supervisor', 'manager', 'admin']


class LineStopMember(db.Model):
    __tablename__ = 'line_stop_members'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    module_role = db.Column(db.String(20), nullable=False, default='line_leader')
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    notes = db.Column(db.String(200))
    position_id = db.Column(db.Integer, db.ForeignKey('line_stop_positions.id'), nullable=True)   # v2.21
    added_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])
    added_by = db.relationship('User', foreign_keys=[added_by_id])
    position = db.relationship('LineStopPosition', foreign_keys=[position_id])

    @property
    def role_label(self):
        if self.position is not None:
            return self.position.name
        from app.blueprints.line_stops.catalog import function_names
        return function_names().get(self.module_role) or MODULE_ROLES.get(self.module_role, (self.module_role,))[0]


def _cache():
    return g.setdefault('_ls_roles', {}) if has_request_context() else {}


def ls_role(user):
    """Rol del usuario dentro del módulo de paros (None = no participa)."""
    if user is None or not getattr(user, 'is_authenticated', True) or getattr(user, 'id', None) is None:
        return None
    cache = _cache()
    if user.id in cache:
        return cache[user.id]
    if getattr(user, 'role', None) == 'admin':
        role = 'admin'  # el administrador del sistema siempre puede administrar el módulo
    else:
        member = LineStopMember.query.filter_by(user_id=user.id, is_active=True).first()
        role = member.module_role if member else None
    cache[user.id] = role
    return role


def is_member(user):
    return ls_role(user) is not None


def can_configure(user):
    return ls_role(user) == 'admin'


def member_ids(roles=None):
    """IDs de usuarios activos del sistema que son miembros activos con alguno de los roles dados."""
    from app.models.user import User
    query = (db.session.query(LineStopMember.user_id)
             .join(User, User.id == LineStopMember.user_id)
             .filter(LineStopMember.is_active.is_(True), User.is_active.is_(True)))
    if roles:
        query = query.filter(LineStopMember.module_role.in_(list(roles)))
    return [uid for (uid,) in query.all()]


def users_with_roles(roles=None):
    from app.models.user import User
    ids = member_ids(roles)
    return User.query.filter(User.id.in_(ids or [0])).all()


def set_member(user, role, actor_id=None, notes=None, position=None):
    """Alta o cambio de un miembro. ``position`` (puesto de la empresa, v2.21) manda sobre ``role``: el rol que se
    guarda es la función base del puesto, así las reglas del módulo no dependen de cómo se llame el puesto."""
    if position is not None:
        role = position.function
    if role not in MODULE_ROLES:
        raise ValueError('Rol de módulo inválido')
    if position is None:
        from app.blueprints.line_stops.catalog import default_position
        position = default_position(role)
    member = LineStopMember.query.filter_by(user_id=user.id).first()
    if not member:
        member = LineStopMember(user_id=user.id)
        db.session.add(member)
    member.module_role = role
    member.position_id = position.id if position is not None else None
    member.is_active = True
    member.added_by_id = actor_id
    if notes is not None:
        member.notes = notes[:200] or None
    _cache().pop(user.id, None)
    return member


def seed_members():
    """Primera vez: toma a los responsables ya asignados por área (y a quienes tenían el rol de
    sistema 'line_leader', que sólo existía para este módulo). No se basa en supervisores/gerentes
    del sistema para no mezclar permisos."""
    if LineStopMember.query.first():
        return 0
    from app.models.areas import AreaResponsible
    from app.models.user import User
    best = {}
    for resp in AreaResponsible.query.filter_by(is_active=True).all():
        rank = ROLE_ORDER.index(resp.position) if resp.position in ROLE_ORDER else 1
        if rank > best.get(resp.user_id, -1):
            best[resp.user_id] = rank
    for user in User.query.filter_by(role='line_leader').all():
        best.setdefault(user.id, ROLE_ORDER.index('line_leader'))
    for user_id, rank in best.items():
        db.session.add(LineStopMember(user_id=user_id, module_role=ROLE_ORDER[rank],
                                      notes='Migrado de responsables de área'))
    db.session.commit()
    return len(best)
