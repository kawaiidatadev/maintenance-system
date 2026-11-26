"""Análisis RCM / FMEA.

Estructura de las siete preguntas de RCM (SAE JA1011): función y estándar de desempeño → falla funcional → modo de falla
(con su causa) → efecto → consecuencia → tarea propuesta (o qué hacer si no hay tarea). Para priorizar se usa además el
número de prioridad de riesgo del FMEA (severidad × ocurrencia × detección, de 1 a 10 cada uno).

Nada se da por bueno automáticamente: cada modo de falla nace como borrador y sólo cuenta como validado cuando una
persona con permiso lo aprueba.
"""
from datetime import datetime

from app import db

CONSEQUENCES = {
    'oculta': ('Oculta', 'La falla no se nota en operación normal; sólo se descubre cuando ocurre otra falla.'),
    'seguridad': ('Seguridad', 'Puede lesionar o matar a alguien.'),
    'ambiental': ('Ambiental', 'Puede incumplir una norma o un permiso ambiental.'),
    'operacional': ('Operacional', 'Afecta producción, calidad, servicio o costos de operación.'),
    'no_operacional': ('No operacional', 'Sólo cuesta la reparación.'),
}
TASK_TYPES = {
    'condicion': ('Basada en condición', 'Medir o inspeccionar para detectar la falla antes de que ocurra.'),
    'sistematico': ('Reacondicionamiento o sustitución cíclica', 'Cambiar o reparar cada cierto tiempo o uso.'),
    'busqueda': ('Búsqueda de fallas', 'Probar periódicamente si una función oculta todavía responde.'),
    'rediseno': ('Rediseño', 'Cambiar el equipo, el proceso o el procedimiento.'),
    'correctivo': ('Ninguna tarea (operar hasta la falla)', 'Se acepta reparar cuando falle.'),
}
STATUSES = {'borrador': ('Borrador', 'secondary'), 'revision': ('En revisión', 'info'), 'validado': ('Validado', 'success'),
            'descartado': ('Descartado', 'dark')}


class AssetFunction(db.Model):
    __tablename__ = 'rel_functions'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    standard = db.Column(db.String(300))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    equipment = db.relationship('Equipment')
    failures = db.relationship('FunctionalFailure', backref='function', cascade='all, delete-orphan',
                               order_by='FunctionalFailure.id')


class FunctionalFailure(db.Model):
    __tablename__ = 'rel_functional_failures'

    id = db.Column(db.Integer, primary_key=True)
    function_id = db.Column(db.Integer, db.ForeignKey('rel_functions.id', ondelete='CASCADE'), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    modes = db.relationship('FailureMode', backref='failure', cascade='all, delete-orphan', order_by='FailureMode.id')


class FailureMode(db.Model):
    __tablename__ = 'rel_failure_modes'

    id = db.Column(db.Integer, primary_key=True)
    failure_id = db.Column(db.Integer, db.ForeignKey('rel_functional_failures.id', ondelete='CASCADE'), nullable=False, index=True)
    component_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)
    mode = db.Column(db.String(300), nullable=False)
    cause = db.Column(db.Text)
    effect = db.Column(db.Text)
    consequence = db.Column(db.String(20), default='operacional')
    detection = db.Column(db.String(300))
    severity = db.Column(db.Integer)
    occurrence = db.Column(db.Integer)
    detectability = db.Column(db.Integer)
    task_type = db.Column(db.String(20))
    task = db.Column(db.Text)
    frequency = db.Column(db.String(100))
    specialty = db.Column(db.String(50))
    status = db.Column(db.String(20), default='borrador', nullable=False)
    source = db.Column(db.String(20), default='manual')
    validated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    validated_at = db.Column(db.DateTime)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id'), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    component = db.relationship('Equipment', foreign_keys=[component_id])
    validated_by = db.relationship('User', foreign_keys=[validated_by_id])
    activity = db.relationship('PreventiveActivity', foreign_keys=[activity_id])

    @property
    def rpn(self):
        if self.severity and self.occurrence and self.detectability:
            return self.severity * self.occurrence * self.detectability
        return None

    @property
    def risk(self):
        """Clasificación del riesgo para colorear: alto ≥ 200 o severidad ≥ 9."""
        if self.rpn is None:
            return ('Sin evaluar', 'secondary')
        if self.rpn >= 200 or (self.severity or 0) >= 9:
            return ('Alto', 'danger')
        if self.rpn >= 80:
            return ('Medio', 'warning')
        return ('Bajo', 'success')

    @property
    def status_label(self):
        return STATUSES.get(self.status, (self.status, 'secondary'))
