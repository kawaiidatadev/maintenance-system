from app import db
from datetime import datetime


class Area(db.Model):
    __tablename__ = 'areas'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('areas.id'))
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    parent = db.relationship('Area', remote_side=[id], backref='children')

    def __repr__(self):
        return f'<Area {self.name}>'


class AreaResponsible(db.Model):
    __tablename__ = 'area_responsibles'
    id = db.Column(db.Integer, primary_key=True)
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    position = db.Column(db.Enum('line_leader', 'supervisor', 'manager'), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    area = db.relationship('Area', backref='responsibles')
    user = db.relationship('User', backref='area_responsibilities')

    __table_args__ = (db.UniqueConstraint('area_id', 'user_id', 'position', name='unique_area_position'),)