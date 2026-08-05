from app import db
from datetime import datetime
from flask_login import current_user
import json

class RoadmapTask(db.Model):
    __tablename__ = 'roadmap_tasks'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), nullable=False, default='General')
    priority = db.Column(db.String(20), nullable=False, default='Media')
    status = db.Column(db.String(20), nullable=False, default='Pendiente')
    progress = db.Column(db.Integer, default=0)
    responsible = db.Column(db.String(100), nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    completion_date = db.Column(db.Date, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    parent_id = db.Column(db.Integer, db.ForeignKey('roadmap_tasks.id'), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    parent = db.relationship('RoadmapTask', remote_side=[id], backref='children')
    creator = db.relationship('User', foreign_keys=[created_by])

    # Usuarios con acceso de lectura (compartidos)
    shared_with = db.relationship('User', secondary='roadmap_shared_users',
                                  backref=db.backref('shared_roadmaps', lazy='dynamic'))

    def to_dict(self):
        """Convierte la tarea a diccionario para comparar cambios."""
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'category': self.category,
            'priority': self.priority,
            'status': self.status,
            'progress': self.progress,
            'responsible': self.responsible,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'due_date': self.due_date.isoformat() if self.due_date else None,
            'completion_date': self.completion_date.isoformat() if self.completion_date else None,
            'notes': self.notes,
            'parent_id': self.parent_id,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat()
        }

    def __repr__(self):
        return f'<RoadmapTask {self.title}>'


# Tabla intermedia para compartir tareas (lectura)
roadmap_shared_users = db.Table('roadmap_shared_users',
    db.Column('task_id', db.Integer, db.ForeignKey('roadmap_tasks.id'), primary_key=True),
    db.Column('user_id', db.Integer, db.ForeignKey('users.id'), primary_key=True)
)


class RoadmapChangeLog(db.Model):
    __tablename__ = 'roadmap_change_logs'

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('roadmap_tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.String(50), nullable=False)  # 'create', 'update', 'delete'
    changes = db.Column(db.Text, nullable=True)       # JSON con los cambios (antes/después)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    task = db.relationship('RoadmapTask', backref='change_logs')
    user = db.relationship('User')

    def __repr__(self):
        return f'<RoadmapChangeLog {self.task_id} - {self.action}>'