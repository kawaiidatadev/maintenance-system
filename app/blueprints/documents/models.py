"""Archivo digital de documentación de mantenimiento (estructura tipo "locker")."""
from datetime import datetime

from app import db

SECTIONS = {
    'equipment': ('Equipos', 'fa-microchip'),
    'procedures': ('Procedimientos', 'fa-list-ol'),
    'plans': ('Planes de mantenimiento', 'fa-calendar-check'),
    'standards': ('Normas', 'fa-balance-scale'),
    'safety': ('Seguridad', 'fa-hard-hat'),
    'manuals': ('Manuales y diagramas', 'fa-book'),
    'other': ('Otros', 'fa-folder'),
}


class Document(db.Model):
    __tablename__ = 'documents'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=True)
    title = db.Column(db.String(250), nullable=False)
    section = db.Column(db.String(20), default='other', nullable=False, index=True)
    description = db.Column(db.Text)
    tags = db.Column(db.String(300))
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=True)
    is_generated = db.Column(db.Boolean, default=False)  # plan generado por el sistema
    is_active = db.Column(db.Boolean, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    area = db.relationship('Area')
    created_by = db.relationship('User')
    versions = db.relationship('DocumentVersion', backref='document', cascade='all, delete-orphan',
                               order_by='DocumentVersion.version.desc()')
    links = db.relationship('DocumentLink', backref='document', cascade='all, delete-orphan')

    @property
    def current(self):
        return self.versions[0] if self.versions else None

    @property
    def section_label(self):
        return SECTIONS.get(self.section, (self.section, 'fa-folder'))[0]

    @property
    def section_icon(self):
        return SECTIONS.get(self.section, (self.section, 'fa-folder'))[1]

    @property
    def tag_list(self):
        return [t.strip() for t in (self.tags or '').split(',') if t.strip()]


class DocumentVersion(db.Model):
    __tablename__ = 'document_versions'

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False)
    version = db.Column(db.Integer, nullable=False, default=1)
    file_path = db.Column(db.String(500), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100))
    file_size = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    notes = db.Column(db.String(500))
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    uploaded_by = db.relationship('User')

    __table_args__ = (db.UniqueConstraint('document_id', 'version', name='uq_document_version'),)


class DocumentLink(db.Model):
    __tablename__ = 'document_links'

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=True)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id', ondelete='CASCADE'), nullable=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id', ondelete='CASCADE'), nullable=True)

    equipment = db.relationship('Equipment', backref=db.backref('document_links', cascade='all, delete-orphan'))
    group = db.relationship('FrequencyGroup')
    activity = db.relationship('PreventiveActivity')

    @property
    def target_label(self):
        if self.equipment:
            return f'Equipo {self.equipment.code} - {self.equipment.name}'
        if self.group:
            return f'Grupo {self.group.name}'
        if self.activity:
            return f'Actividad {self.activity.name}'
        return '—'
