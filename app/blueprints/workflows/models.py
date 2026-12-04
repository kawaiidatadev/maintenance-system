"""Flujos de trabajo tipo SAP: estrategias de liberación (definiciones con niveles), instancias por
documento y bitácora de acciones."""
from datetime import datetime

from app import db

DOC_TYPES = {
    'work_order': 'Orden de trabajo correctiva',
    'external_service': 'Servicio externo',
}
PRIORITY_RANK = {'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
PRIORITY_LABELS = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}
INSTANCE_STATES = {
    'pending': ('Pendiente de aprobación', 'warning'),
    'approved': ('Aprobado / liberado', 'success'),
    'rejected': ('Rechazado', 'danger'),
    'cancelled': ('Cancelado', 'secondary'),
}


class WorkflowDefinition(db.Model):
    """Estrategia de liberación: cuándo un documento requiere aprobación y por quién."""
    __tablename__ = 'workflow_definitions'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    doc_type = db.Column(db.String(40), nullable=False, index=True)
    description = db.Column(db.String(300))
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    sequence = db.Column(db.Integer, default=10, nullable=False)  # orden de evaluación (menor primero)
    # Condiciones (vacío = no se evalúa)
    min_amount = db.Column(db.Numeric(20, 2), nullable=True)      # en moneda base
    min_priority = db.Column(db.String(20), nullable=True)        # low|medium|high|critical
    equipment_criticality = db.Column(db.String(20), nullable=True)  # p. ej. "A" o "A,B"
    work_type = db.Column(db.String(20), nullable=True)           # corrective|preventive
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    steps = db.relationship('WorkflowStep', backref='definition', cascade='all, delete-orphan',
                            order_by='WorkflowStep.level')

    @property
    def doc_type_label(self):
        return DOC_TYPES.get(self.doc_type, self.doc_type)

    @property
    def conditions_text(self):
        parts = []
        if self.min_amount is not None:
            parts.append(f'monto ≥ {self.min_amount:,.2f}')
        if self.min_priority:
            parts.append(f'prioridad ≥ {PRIORITY_LABELS.get(self.min_priority, self.min_priority)}')
        if self.equipment_criticality:
            parts.append(f'criticidad de equipo {self.equipment_criticality}')
        if self.work_type:
            parts.append('correctivas' if self.work_type == 'corrective' else 'preventivas')
        return ' y '.join(parts) or 'todos los documentos'


class WorkflowStep(db.Model):
    """Nivel de liberación: quién aprueba y cuántas aprobaciones se requieren."""
    __tablename__ = 'workflow_steps'

    id = db.Column(db.Integer, primary_key=True)
    definition_id = db.Column(db.Integer, db.ForeignKey('workflow_definitions.id', ondelete='CASCADE'),
                              nullable=False)
    level = db.Column(db.Integer, nullable=False, default=1)
    name = db.Column(db.String(120), nullable=False)
    approver_profile = db.Column(db.String(40), nullable=True)   # clave de perfil (app.core.models.Profile)
    approver_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    required_approvals = db.Column(db.Integer, default=1, nullable=False)
    escalate_days = db.Column(db.Integer, nullable=True)
    allow_delegation = db.Column(db.Boolean, default=True, nullable=False)

    approver_user = db.relationship('User')

    @property
    def approver_label(self):
        if self.approver_user:
            return self.approver_user.full_name or self.approver_user.username
        if self.approver_profile:
            from app.core.models import Profile
            profile = Profile.query.filter_by(key=self.approver_profile).first()
            return f'Perfil {profile.name if profile else self.approver_profile}'
        return 'Sin aprobador'


class WorkflowInstance(db.Model):
    """Flujo en curso (o concluido) para un documento concreto."""
    __tablename__ = 'workflow_instances'

    id = db.Column(db.Integer, primary_key=True)
    doc_type = db.Column(db.String(40), nullable=False, index=True)
    doc_id = db.Column(db.Integer, nullable=False, index=True)
    definition_id = db.Column(db.Integer, db.ForeignKey('workflow_definitions.id', ondelete='SET NULL'),
                              nullable=True)
    state = db.Column(db.String(20), nullable=False, default='pending', index=True)
    current_level = db.Column(db.Integer, nullable=False, default=1)
    amount_base = db.Column(db.Numeric(20, 2), nullable=True)
    amount_note = db.Column(db.String(200))
    doc_label = db.Column(db.String(200))
    requested_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    delegated_to_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    level_started_at = db.Column(db.DateTime, default=datetime.utcnow)
    escalated_level = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    closed_at = db.Column(db.DateTime, nullable=True)

    definition = db.relationship('WorkflowDefinition')
    requested_by = db.relationship('User', foreign_keys=[requested_by_id])
    delegated_to = db.relationship('User', foreign_keys=[delegated_to_id])
    actions = db.relationship('WorkflowAction', backref='instance', cascade='all, delete-orphan',
                              order_by='WorkflowAction.created_at')

    @property
    def state_label(self):
        return INSTANCE_STATES.get(self.state, (self.state, 'secondary'))[0]

    @property
    def state_class(self):
        return INSTANCE_STATES.get(self.state, (self.state, 'secondary'))[1]

    @property
    def current_step(self):
        if not self.definition:
            return None
        return next((s for s in self.definition.steps if s.level == self.current_level), None)

    @property
    def total_levels(self):
        return len(self.definition.steps) if self.definition else 0

    @property
    def turn(self):
        """Quién tiene el turno, cuántas firmas lleva el nivel actual y cuándo escala (o None si ya cerró)."""
        step = self.current_step
        if self.state != 'pending' or not step:
            return None
        since = self.level_started_at or self.created_at
        signed = [a for a in self.actions if a.action == 'approve' and a.level == self.current_level
                  and (not since or not a.created_at or a.created_at >= since)]
        escalate_at = None
        if step.escalate_days and since:
            from datetime import timedelta
            escalate_at = since + timedelta(days=step.escalate_days)
        who = self.delegated_to.username if self.delegated_to else step.approver_label
        return {'who': who, 'delegated': bool(self.delegated_to), 'step': step.name, 'level': self.current_level,
                'levels': self.total_levels, 'signed': len(signed), 'required': step.required_approvals or 1,
                'signers': [a.user.username for a in signed if a.user], 'escalate_at': escalate_at,
                'escalated': bool(self.escalated_level and self.escalated_level >= self.current_level),
                'overdue': bool(escalate_at and escalate_at < datetime.utcnow())}

    @property
    def age_hours(self):
        end = self.closed_at or datetime.utcnow()
        return round((end - self.created_at).total_seconds() / 3600, 1) if self.created_at else 0


class WorkflowAction(db.Model):
    __tablename__ = 'workflow_actions'

    id = db.Column(db.Integer, primary_key=True)
    instance_id = db.Column(db.Integer, db.ForeignKey('workflow_instances.id', ondelete='CASCADE'), nullable=False)
    level = db.Column(db.Integer, nullable=False, default=1)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(20), nullable=False)  # start|approve|reject|comment|delegate|escalate|restart
    comment = db.Column(db.Text)
    target_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])
    target_user = db.relationship('User', foreign_keys=[target_user_id])

    LABELS = {
        'start': 'Solicitud de liberación', 'approve': 'Aprobado', 'reject': 'Rechazado', 'comment': 'Comentario',
        'delegate': 'Delegado', 'escalate': 'Escalado', 'restart': 'Reinicio por cambio de monto',
        'cancel': 'Cancelado',
    }

    @property
    def label(self):
        return self.LABELS.get(self.action, self.action)
