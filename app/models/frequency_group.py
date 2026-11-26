from app import db
from datetime import datetime


class FrequencyGroup(db.Model):
    __tablename__ = 'frequency_groups'

    id = db.Column(db.Integer, primary_key=True)

    equipments = db.relationship('Equipment', secondary=db.Table('frequency_group_equipments',
                                                                 db.Column('group_id', db.Integer,
                                                                           db.ForeignKey('frequency_groups.id'),
                                                                           primary_key=True),
                                                                 db.Column('equipment_id', db.Integer,
                                                                           db.ForeignKey('equipment.id'),
                                                                           primary_key=True)
                                                                 ), backref='frequency_groups')

    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    freq_type = db.Column(db.String(20), nullable=False)
    freq_value = db.Column(db.Integer, nullable=False)
    tolerance_days = db.Column(db.Integer, default=2)
    responsible_role = db.Column(db.String(20), nullable=False)
    requires_shutdown = db.Column(db.Boolean, default=False)
    is_legal_requirement = db.Column(db.Boolean, default=False)
    legal_reference = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    plan_status = db.Column(db.String(20), default='activo')   # activo | suspendido | obsoleto
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    assigned_to_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    assigned_to = db.relationship('User', foreign_keys=[assigned_to_id])

    documents = db.relationship('GroupDocument', backref='group', lazy='dynamic', cascade='all, delete-orphan')

    # ==============================================
    # 🔥 NOTA: La relación 'activities' YA EXISTE
    # a través del backref en PreventiveActivity:
    # group = db.relationship('FrequencyGroup', backref='activities', foreign_keys=[group_id])
    # Por lo tanto NO la declaramos aquí.
    # ==============================================

    # ==============================================
    # DICCIONARIO DE TIPOS DE FRECUENCIA
    # ==============================================
    FREQ_TYPES = {
        'days': 'Días',
        'weeks': 'Semanas',
        'months': 'Meses',
        'years': 'Años'
    }

    # ==============================================
    # PROPIEDADES
    # ==============================================
    @property
    def frequency_suggested(self):
        if not self.freq_value or not self.freq_type:
            return "No especificada"

        freq_type_es = self.FREQ_TYPES.get(self.freq_type, self.freq_type)

        if self.freq_value == 1:
            if freq_type_es == 'Días':
                freq_type_es = 'Día'
            elif freq_type_es == 'Semanas':
                freq_type_es = 'Semana'
            elif freq_type_es == 'Meses':
                freq_type_es = 'Mes'
            elif freq_type_es == 'Años':
                freq_type_es = 'Año'

        return f"Cada {self.freq_value} {freq_type_es}"

    @property
    def responsible_role_es(self):
        roles = {
            'specialized': 'Especializado',
            'external': 'Externo'
        }
        return roles.get(self.responsible_role, self.responsible_role)

    @property
    def activities_count(self):
        """Devuelve el número de actividades activas usando la relación existente"""
        return self.activities.filter_by(is_active=True).count()

    @property
    def documents_count(self):
        return self.documents.count()

    def __repr__(self):
        return f'<FrequencyGroup {self.name}>'