"""Procedimientos de seguridad (OSHA 29 CFR 1910.147 — bloqueo/etiquetado) y su evidencia."""
import json
from datetime import datetime

from app import db

PROCEDURE_TYPES = ['LOTO (bloqueo / etiquetado)', 'Espacio confinado', 'Trabajo en alturas',
                   'Trabajo en caliente', 'Riesgo eléctrico', 'Químicos', 'Otro']


class SafetyProcedure(db.Model):
    __tablename__ = 'safety_procedures'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    procedure_type = db.Column(db.String(60), default=PROCEDURE_TYPES[0])
    description = db.Column(db.Text)
    energy_sources = db.Column(db.Text)       # una por línea
    required_ppe = db.Column(db.Text)         # una por línea
    steps = db.Column(db.Text, nullable=False)  # paso de bloqueo por línea
    release_steps = db.Column(db.Text)        # pasos de retiro por línea
    requires_photo_before = db.Column(db.Boolean, default=True)
    requires_photo_after = db.Column(db.Boolean, default=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    links = db.relationship('SafetyProcedureLink', backref='procedure', cascade='all, delete-orphan')
    document = db.relationship('Document')

    @staticmethod
    def _lines(text):
        return [line.strip(' -•\t') for line in (text or '').splitlines() if line.strip(' -•\t')]

    @property
    def step_list(self):
        return self._lines(self.steps)

    @property
    def release_step_list(self):
        return self._lines(self.release_steps)

    @property
    def energy_list(self):
        return self._lines(self.energy_sources)

    @property
    def ppe_list(self):
        return self._lines(self.required_ppe)


class SafetyProcedureLink(db.Model):
    """Asocia un procedimiento a un grupo preventivo, a una actividad, a un equipo o a una OT."""
    __tablename__ = 'safety_procedure_links'

    id = db.Column(db.Integer, primary_key=True)
    procedure_id = db.Column(db.Integer, db.ForeignKey('safety_procedures.id', ondelete='CASCADE'), nullable=False)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id', ondelete='CASCADE'), nullable=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id', ondelete='CASCADE'), nullable=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id', ondelete='CASCADE'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    group = db.relationship('FrequencyGroup')
    activity = db.relationship('PreventiveActivity')
    equipment = db.relationship('Equipment')
    work_order = db.relationship('WorkOrder')

    @property
    def target_label(self):
        if self.group:
            return f'Grupo: {self.group.name}'
        if self.activity:
            return f'Actividad: {self.activity.name}'
        if self.equipment:
            return f'Equipo: {self.equipment.code} - {self.equipment.name}'
        if self.work_order:
            return f'OT: {self.work_order.number}'
        return '—'


class SafetyLockout(db.Model):
    """Aplicación de un bloqueo por un técnico, con evidencia antes/después."""
    __tablename__ = 'safety_lockouts'

    id = db.Column(db.Integer, primary_key=True)
    context_type = db.Column(db.String(20), nullable=False)   # preventive | work_order
    context_key = db.Column(db.String(50), nullable=False, index=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(20), default='applied', nullable=False)  # applied | released
    procedure_ids = db.Column(db.String(200))   # "1,3"
    steps_confirmed = db.Column(db.Text)        # JSON
    lock_numbers = db.Column(db.String(200))    # números de candado / etiqueta
    notes = db.Column(db.Text)
    applied_at = db.Column(db.DateTime, default=datetime.utcnow)
    released_at = db.Column(db.DateTime)
    release_notes = db.Column(db.Text)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    number = db.Column(db.String(20), index=True)      # folio BLQ-año-#### (v2.20)

    user = db.relationship('User')
    equipment = db.relationship('Equipment')
    work_order = db.relationship('WorkOrder')
    evidences = db.relationship('SafetyEvidence', backref='lockout', cascade='all, delete-orphan',
                                order_by='SafetyEvidence.uploaded_at')

    @property
    def procedures(self):
        ids = [int(x) for x in (self.procedure_ids or '').split(',') if x.strip().isdigit()]
        return SafetyProcedure.query.filter(SafetyProcedure.id.in_(ids)).all() if ids else []

    @property
    def confirmed(self):
        try:
            return json.loads(self.steps_confirmed or '{}')
        except ValueError:
            return {}

    def evidences_for(self, phase):
        return [e for e in self.evidences if e.phase == phase]

    @property
    def duration_minutes(self):
        end = self.released_at or datetime.utcnow()
        return int((end - self.applied_at).total_seconds() // 60) if self.applied_at else 0


class SafetyEvidence(db.Model):
    __tablename__ = 'safety_evidences'

    id = db.Column(db.Integer, primary_key=True)
    lockout_id = db.Column(db.Integer, db.ForeignKey('safety_lockouts.id', ondelete='CASCADE'), nullable=False)
    phase = db.Column(db.String(10), nullable=False)  # before | after | extra
    file_path = db.Column(db.String(500), nullable=False)
    original_name = db.Column(db.String(255))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
