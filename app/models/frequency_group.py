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
    specialty = db.Column(db.String(30))          # v2.13: mecánica, eléctrica, lubricación… (gama)
    estimated_minutes = db.Column(db.Integer)     # v2.15: duración estimada por equipo (capacidad)
    counter_interval_hours = db.Column(db.Float)  # v2.15: además del calendario, vence cada N horas de horómetro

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
    # Frecuencias comunes con nombre propio (lo demás se dice «Cada N …»)
    FREQ_NAMES = {
        ('days', 1): 'Diaria', ('weeks', 1): 'Semanal', ('weeks', 2): 'Quincenal', ('days', 15): 'Quincenal',
        ('months', 1): 'Mensual', ('months', 2): 'Bimestral', ('months', 3): 'Trimestral', ('months', 4): 'Cuatrimestral',
        ('months', 6): 'Semestral', ('months', 12): 'Anual', ('years', 1): 'Anual', ('years', 2): 'Bienal',
    }
    SPECIALTIES = (
        ('mecanica', 'Mecánica'), ('electrica', 'Eléctrica'), ('electronica', 'Electrónica / instrumentación'),
        ('lubricacion', 'Lubricación'), ('inspeccion', 'Inspección / predictivo'), ('limpieza', 'Limpieza y ajuste'),
        ('legal', 'Legal / seguridad'), ('externa', 'Contratista externo'),
    )

    @property
    def frequency_label(self):
        """«Mensual», «Semestral», «Cada 10 días»… (nunca «Anual» para algo que no lo es)."""
        name = self.FREQ_NAMES.get((self.freq_type, self.freq_value))
        if name:
            return name
        return self.frequency_suggested

    @property
    def specialty_label(self):
        if not self.specialty:
            return ''
        from app.services.specialties import label
        return label(self.specialty)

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

        return f"Cada {self.freq_value} {freq_type_es.lower()}"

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