"""Ubicaciones técnicas (planta › edificio › área › línea › zona) e historial de cambios de los activos.

Los equipos existentes no cambian de identificador: se les agregan, sin borrar nada, la ubicación técnica, el equipo
padre (para subconjuntos y componentes), el nivel del activo y la garantía (ver app/core/schema_migrations.py).
"""
from datetime import datetime

from app import db

LEVELS = (('planta', 'Planta'), ('edificio', 'Edificio'), ('area', 'Área'), ('linea', 'Línea'), ('zona', 'Zona o estación'))
LEVEL_LABELS = dict(LEVELS)
ASSET_LEVELS = (('equipo', 'Equipo'), ('subconjunto', 'Subconjunto'), ('componente', 'Componente'))
ASSET_LEVEL_LABELS = dict(ASSET_LEVELS)
# Estrategias que se pueden combinar en cada activo o componente (no se impone una sola para todos)
STRATEGIES = (('sistematico', 'Preventivo sistemático (por tiempo o uso)'), ('condicion', 'Basado en condición / inspección'),
              ('predictivo', 'Predictivo (mediciones y tendencias)'), ('correctivo', 'Correctivo (operar hasta la falla)'),
              ('oportunidad', 'De oportunidad (en paradas)'), ('reglamentario', 'Reglamentario o legal'),
              ('autonomo', 'Autónomo / TPM (lo hace el operador)'), ('rcm', 'Definido por análisis RCM'),
              ('mejora', 'Mejora o rediseño de ingeniería'))
STRATEGY_LABELS = dict(STRATEGIES)
# Campos del equipo que se guardan en el historial cuando cambian
TRACKED = {
    'code': 'Código', 'name': 'Nombre', 'category': 'Tipo', 'status': 'Estado', 'location': 'Ubicación (texto)',
    'plant_section': 'Sección', 'system_id': 'Sistema', 'location_id': 'Ubicación técnica', 'parent_id': 'Pertenece a',
    'asset_level': 'Nivel', 'manufacturer': 'Fabricante', 'model': 'Modelo', 'serial_number': 'Número de serie',
    'criticality': 'Criticidad', 'maintenance_model': 'Estrategia', 'warranty_until': 'Garantía hasta',
    'equipment_cost': 'Costo', 'downtime_cost': 'Costo de parada', 'strategies': 'Estrategias',
    'responsible_id': 'Responsable', 'external_code': 'Código externo (ERP)', 'fixed_asset_code': 'Activo fijo',
    'cost_center': 'Centro de costo', 'useful_life_years': 'Vida útil (años)', 'end_of_support_date': 'Fin de soporte',
    'safety_score': 'Criticidad · seguridad', 'production_score': 'Criticidad · producción',
    'quality_score': 'Criticidad · calidad', 'maintenance_score': 'Criticidad · mantenimiento',
    'model_justification': 'Justificación del modelo', 'installation_date': 'Fecha de instalación',
    'commissioning_date': 'Puesta en marcha',
}


class AssetLocation(db.Model):
    __tablename__ = 'asset_locations'

    id = db.Column(db.Integer, primary_key=True)
    parent_id = db.Column(db.Integer, db.ForeignKey('asset_locations.id'), nullable=True)
    level = db.Column(db.String(20), nullable=False, default='area')
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    parent = db.relationship('AssetLocation', remote_side=[id], backref=db.backref('children', order_by='AssetLocation.code'))

    @property
    def level_label(self):
        return LEVEL_LABELS.get(self.level, self.level)

    def path(self):
        node, out = self, []
        seen = set()
        while node is not None and node.id not in seen:
            seen.add(node.id)
            out.append(node)
            node = node.parent
        return list(reversed(out))

    def descendants_ids(self):
        ids, stack = [], [self]
        while stack:
            node = stack.pop()
            ids.append(node.id)
            stack.extend(node.children)
        return ids


class AssetChange(db.Model):
    """Historial de modificaciones de un activo: quién cambió qué, cuándo y desde dónde."""
    __tablename__ = 'asset_changes'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=False, index=True)
    field = db.Column(db.String(40), nullable=False)
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    username = db.Column(db.String(80))
    source = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    @property
    def label(self):
        return TRACKED.get(self.field, self.field)


def _track(session, flush_context, instances):
    """Antes de guardar, anota los campos que cambiaron en cada equipo."""
    from sqlalchemy import inspect as sa_inspect
    from app.models.equipment import Equipment
    user_id = username = source = None
    try:
        from flask import has_request_context, request
        from flask_login import current_user
        if has_request_context():
            source = request.endpoint
            if current_user.is_authenticated:
                user_id, username = current_user.id, current_user.username
    except Exception:
        pass
    for obj in list(session.dirty):
        if not isinstance(obj, Equipment) or obj.id is None:
            continue
        state = sa_inspect(obj)
        for field in TRACKED:
            if field not in state.attrs:
                continue
            hist = state.attrs[field].history
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            if str(old or '') == str(new or ''):
                continue
            session.add(AssetChange(equipment_id=obj.id, field=field, old_value=None if old is None else str(old),
                                    new_value=None if new is None else str(new), user_id=user_id, username=username,
                                    source=source))


def install_tracking():
    from sqlalchemy import event
    if not event.contains(db.session.__class__, 'before_flush', _track):
        event.listen(db.session.__class__, 'before_flush', _track)
