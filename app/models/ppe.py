"""Equipo de protección personal (EPP): catálogo, a qué trabajos se exige y a quién se entregó.

* PPEItem — el artículo: casco dieléctrico, lentes, guantes de nitrilo… con proveedor, costo, vigencia, tallas,
  componentes, foto y ficha técnica.
* PPERequirement — dónde se exige: un equipo, una gama, una actividad o un perfil de usuario. Antes de ejecutar
  una actividad o terminar una OT, quien ejecuta confirma con una casilla que cuenta con cada EPP exigido.
* PPEAssignment — entrega a una persona (talla, cantidad, fecha y vencimiento) y su devolución.
Justificación: el EPP no es una refacción (no se consume en la OT) ni una herramienta (es personal), y la exigencia
por trabajo y su confirmación al ejecutar no cabían en ninguna tabla existente.
"""
from datetime import date, datetime

from app import db

CATEGORIES = (('cabeza', 'Cabeza'), ('ojos', 'Ojos y cara'), ('oidos', 'Oídos'), ('respiratoria', 'Vías respiratorias'),
              ('manos', 'Manos'), ('pies', 'Pies'), ('cuerpo', 'Cuerpo'), ('caidas', 'Trabajo en alturas'),
              ('electrico', 'Protección eléctrica'), ('otro', 'Otro'))
CATEGORY_LABELS = dict(CATEGORIES)
TARGETS = (('equipment', 'Equipo'), ('group', 'Gama'), ('activity', 'Actividad'), ('profile', 'Perfil de usuario'))


class PPEItem(db.Model):
    __tablename__ = 'ppe_items'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(20), nullable=False, default='otro')
    standard = db.Column(db.String(100))                     # norma que cumple (NOM, ANSI…)
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'))
    unit_cost = db.Column(db.Numeric(14, 2))
    currency_code = db.Column(db.String(3))
    acquired_on = db.Column(db.Date)
    valid_until = db.Column(db.Date)                         # vigencia del lote o certificado
    life_months = db.Column(db.Integer)                      # vida útil de cada pieza entregada
    sizes = db.Column(db.String(200))                        # «CH, M, G, EG» o medidas
    components = db.Column(db.Text)                          # elementos que lo componen
    stock_qty = db.Column(db.Integer, default=0)
    photo_path = db.Column(db.String(300))
    document_path = db.Column(db.String(300))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    supplier = db.relationship('Supplier')
    requirements = db.relationship('PPERequirement', backref='item', cascade='all, delete-orphan', lazy=True)
    assignments = db.relationship('PPEAssignment', backref='item', lazy=True, order_by='PPEAssignment.delivered_on.desc()')

    @property
    def category_label(self):
        return CATEGORY_LABELS.get(self.category, self.category)

    @property
    def expired(self):
        return bool(self.valid_until and self.valid_until < date.today())


class PPERequirement(db.Model):
    __tablename__ = 'ppe_requirements'

    id = db.Column(db.Integer, primary_key=True)
    ppe_id = db.Column(db.Integer, db.ForeignKey('ppe_items.id'), nullable=False, index=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), index=True)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id'), index=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id'), index=True)
    profile_key = db.Column(db.String(40))
    notes = db.Column(db.String(200))

    equipment = db.relationship('Equipment')
    group = db.relationship('FrequencyGroup')
    activity = db.relationship('PreventiveActivity')

    @property
    def target_label(self):
        if self.equipment_id and self.equipment:
            return f'Equipo {self.equipment.code} · {self.equipment.name}'
        if self.group_id and self.group:
            return f'Gama {self.group.name}'
        if self.activity_id and self.activity:
            return f'Actividad {self.activity.name}'
        if self.profile_key:
            return f'Perfil {self.profile_key}'
        return '—'


class PPEAssignment(db.Model):
    __tablename__ = 'ppe_assignments'

    id = db.Column(db.Integer, primary_key=True)
    ppe_id = db.Column(db.Integer, db.ForeignKey('ppe_items.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    size = db.Column(db.String(20))
    quantity = db.Column(db.Integer, nullable=False, default=1)
    delivered_on = db.Column(db.Date, nullable=False, default=date.today)
    valid_until = db.Column(db.Date)
    returned_on = db.Column(db.Date)
    notes = db.Column(db.String(200))
    delivered_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    user = db.relationship('User', foreign_keys=[user_id])

    @property
    def expired(self):
        return bool(self.valid_until and self.valid_until < date.today() and not self.returned_on)


def required_for(equipment=None, group=None, activity=None, user=None):
    """EPP exigido para un trabajo: lo del equipo, la gama, la actividad y el perfil de quien ejecuta (sin repetir)."""
    from sqlalchemy import or_
    conds = []
    if equipment is not None:
        conds.append(PPERequirement.equipment_id == equipment.id)
    if group is not None:
        conds.append(PPERequirement.group_id == group.id)
    if activity is not None:
        conds.append(PPERequirement.activity_id == activity.id)
    if user is not None:
        try:
            prof = user.profile
        except Exception:   # noqa: BLE001
            prof = None
        keys = {k for k in (getattr(prof, 'key', None), getattr(user, 'role', None)) if k}
        if keys:
            conds.append(PPERequirement.profile_key.in_(keys))
    if not conds:
        return []
    items = {}
    for r in PPERequirement.query.join(PPEItem).filter(PPEItem.is_active.is_(True), or_(*conds)).all():
        items.setdefault(r.ppe_id, r.item)
    return sorted(items.values(), key=lambda i: (i.category, i.name))
