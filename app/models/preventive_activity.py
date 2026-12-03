# app/models/preventive_activity.py

from app import db


from datetime import datetime
import json


class PreventiveActivity(db.Model):
    __tablename__ = 'preventive_activities'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)  # solo una vez
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id'), nullable=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    instructions = db.Column(db.Text)
    # Los campos de frecuencia y responsable ahora se heredan del grupo, se mantienen por si acaso
    freq_type = db.Column(db.String(20))
    freq_value = db.Column(db.Integer)
    tolerance_days = db.Column(db.Integer, default=2)
    responsible_role = db.Column(db.String(20))
    requires_shutdown = db.Column(db.Boolean, default=False)
    tools_required = db.Column(db.Text)
    spare_parts_required = db.Column(db.Text)
    is_legal_requirement = db.Column(db.Boolean, default=False)
    legal_reference = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    # Medición (v2.13): unidad estandarizada, rango esperado y si exige foto (None = sí, si es medición)
    measure_unit_id = db.Column(db.Integer, db.ForeignKey('units_of_measure.id'), nullable=True)
    measure_min = db.Column(db.Float)
    measure_max = db.Column(db.Float)
    photo_required = db.Column(db.Boolean, nullable=True)
    measure_unit = db.relationship('UnitOfMeasure', foreign_keys=[measure_unit_id])
    measure_points = db.relationship('ActivityMeasurePoint', order_by='ActivityMeasurePoint.position', lazy=True,
                                     cascade='all, delete-orphan')   # varias lecturas estructuradas (L1–L2, L2–L3…)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relaciones
    group = db.relationship('FrequencyGroup', backref='activities', foreign_keys=[group_id])

    # ============================================
    # NUEVA RELACIÓN CON REFACCIONES (Paso 3.1)
    # ============================================
    # Relación uno a muchos con ActivitySparePart
    spare_parts_links = db.relationship('ActivitySparePart',
                                        back_populates='preventive_activity',
                                        lazy='dynamic')

    # ============================================
    # NUEVA RELACIÓN CON RESPONSABLES (Paso 1)
    # ============================================
    responsibles = db.relationship('ActivityResponsible',
                                   back_populates='activity',
                                   cascade='all, delete-orphan')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.code:
            self.code = self.generate_code()

    def generate_code(self):
        last = PreventiveActivity.query.order_by(PreventiveActivity.id.desc()).first()
        next_id = (last.id + 1) if last else 1
        return f"PRE-{next_id:04d}"

    def get_tools(self):
        return json.loads(self.tools_required) if self.tools_required else []

    def get_spare_parts(self):
        return json.loads(self.spare_parts_required) if self.spare_parts_required else []

    # ============================================
    # PROPIEDAD PARA ACCEDER DIRECTAMENTE A LOS OBJETOS SparePart (Paso 3.1)
    # ============================================
    @property
    def spare_parts(self):
        """
        Retorna una lista de objetos SparePart asociados a esta actividad.
        """
        return [link.spare_part for link in self.spare_parts_links]

    @property
    def spare_parts_with_quantity(self):
        """
        Retorna una lista de tuplas (spare_part, quantity_required) para usar en formularios.
        """
        return [(link.spare_part, link.quantity_required) for link in self.spare_parts_links]