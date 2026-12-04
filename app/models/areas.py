from app import db
from datetime import datetime


class Area(db.Model):
    __tablename__ = 'areas'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('areas.id', ondelete='CASCADE'), nullable=True)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    location_id = db.Column(db.Integer, db.ForeignKey('asset_locations.id'), nullable=True)   # ubicación técnica equivalente
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ⚠️ IMPORTANTE: Esta relación debe existir
    parent = db.relationship('Area', remote_side=[id], backref='children')

    def __repr__(self):
        return f'<Area {self.name}>'


class AreaResponsible(db.Model):
    __tablename__ = 'area_responsibles'
    id = db.Column(db.Integer, primary_key=True)
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    position = db.Column(db.Enum('line_leader', 'supervisor', 'manager'), nullable=False)   # función base
    position_id = db.Column(db.Integer, nullable=True)     # puesto con el nombre de la empresa (v2.21)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    area = db.relationship('Area', backref='responsibles')
    user = db.relationship('User', backref='area_responsibilities')

    __table_args__ = (db.UniqueConstraint('area_id', 'user_id', 'position', name='unique_area_position'),)

    def __repr__(self):
        return f'<AreaResponsible area={self.area_id} user={self.user_id} position={self.position}>'