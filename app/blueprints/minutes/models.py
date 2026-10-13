from app import db
from datetime import datetime


class Minute(db.Model):
    __tablename__ = 'minutes'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    topic = db.Column(db.String(100))  # tema/equipo
    meeting_date = db.Column(db.DateTime)  # fecha de la reunión
    status = db.Column(db.String(20), default='open')  # open, closed
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, onupdate=datetime.utcnow)

    # ============================================
    # CIERRE DE MINUTA (quién y cuándo la cerró)
    # ============================================
    closed_at = db.Column(db.DateTime, nullable=True)
    closed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    closed_by = db.relationship('User', foreign_keys=[closed_by_id])

    # ============================================
    # SOFT DELETE (eliminación lógica)
    # ============================================
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    deleted_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    deleted_by = db.relationship('User', foreign_keys=[deleted_by_id])

    # Relaciones
    created_by = db.relationship('User', foreign_keys=[created_by_id])
    participants = db.relationship('MinuteParticipant', back_populates='minute', cascade='all, delete-orphan')
    tasks = db.relationship('MinuteTask', back_populates='minute', cascade='all, delete-orphan')
    comments = db.relationship('MinuteComment', back_populates='minute', cascade='all, delete-orphan')

    # ============================================
    # MÉTODOS DE SOFT DELETE
    # ============================================
    def soft_delete(self, user):
        """Marca la minuta como eliminada lógicamente."""
        self.is_deleted = True
        self.deleted_at = datetime.utcnow()
        self.deleted_by_id = user.id
        db.session.commit()

    def restore(self):
        """Restaura una minuta eliminada lógicamente."""
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by_id = None
        db.session.commit()

    def close(self, user):
        """Cierra la minuta (cambia estado a 'closed')."""
        self.status = 'closed'
        self.closed_at = datetime.utcnow()
        self.closed_by_id = user.id
        db.session.commit()

    def __repr__(self):
        return f'<Minute {self.title}>'


class MinuteParticipant(db.Model):
    __tablename__ = 'minute_participants'

    id = db.Column(db.Integer, primary_key=True)
    minute_id = db.Column(db.Integer, db.ForeignKey('minutes.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relaciones
    minute = db.relationship('Minute', back_populates='participants')
    user = db.relationship('User', backref='minute_participations')

    __table_args__ = (db.UniqueConstraint('minute_id', 'user_id', name='unique_minute_user'),)


class MinuteTask(db.Model):
    __tablename__ = 'minute_tasks'

    id = db.Column(db.Integer, primary_key=True)
    minute_id = db.Column(db.Integer, db.ForeignKey('minutes.id'), nullable=False)
    description = db.Column(db.Text, nullable=False)
    due_date = db.Column(db.DateTime, nullable=True)
    parent_task_id = db.Column(db.Integer, db.ForeignKey('minute_tasks.id'), nullable=True)
    order = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='pending')
    progress = db.Column(db.Integer, default=0)
    is_deleted = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    completed_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.Text)

    # ============================================
    # QUIÉN COMPLETÓ LA TAREA
    # ============================================
    completed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    completed_by = db.relationship('User', foreign_keys=[completed_by_id])

    # ============================================
    # RELACIONES CORREGIDAS (sin conflictos de backref)
    # ============================================
    minute = db.relationship('Minute', back_populates='tasks')
    parent = db.relationship('MinuteTask', remote_side=[id], backref='subtasks')
    responsibles = db.relationship('TaskResponsible', cascade='all, delete-orphan', back_populates='task')
    user_progress = db.relationship('TaskUserProgress', cascade='all, delete-orphan', backref='task')
    comments = db.relationship('TaskComment', cascade='all, delete-orphan', backref='task')
    history_records = db.relationship('TaskHistory', cascade='all, delete-orphan', back_populates='task')

    # ============================================
    # MÉTODOS AUXILIARES
    # ============================================
    def status_label(self):
        """Devuelve el estado en español para mostrar en la UI y PDF."""
        labels = {
            'pending': 'Pendiente',
            'in_progress': 'En progreso',
            'completed': 'Completada'
        }
        return labels.get(self.status, self.status)

    def complete(self, user=None):
        """Marca la tarea como completada."""
        if self.subtasks:
            pending_subtasks = [st for st in self.subtasks if st.status != 'completed']
            if pending_subtasks:
                return False, "Hay subtareas pendientes"
        self.status = 'completed'
        self.completed_at = datetime.utcnow()
        if user:
            self.completed_by_id = user.id
        db.session.commit()
        return True, "Tarea completada"

    def __repr__(self):
        return f'<MinuteTask {self.description[:30]}>'


class MinuteComment(db.Model):
    __tablename__ = 'minute_comments'

    id = db.Column(db.Integer, primary_key=True)
    minute_id = db.Column(db.Integer, db.ForeignKey('minutes.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    comment = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relaciones
    minute = db.relationship('Minute', back_populates='comments')
    user = db.relationship('User', backref='minute_comments')


class TaskResponsible(db.Model):
    __tablename__ = 'task_responsibles'
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('minute_tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    task = db.relationship('MinuteTask', back_populates='responsibles')
    user = db.relationship('User', backref='task_responsibilities')

    __table_args__ = (db.UniqueConstraint('task_id', 'user_id', name='unique_task_user'),)


class TaskUserProgress(db.Model):
    __tablename__ = 'task_user_progress'
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('minute_tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    progress_percent = db.Column(db.Integer, default=0)

    user = db.relationship('User', backref='task_progresses')

    __table_args__ = (db.UniqueConstraint('task_id', 'user_id', name='unique_task_user_progress'),)


class TaskComment(db.Model):
    __tablename__ = 'task_comments'
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('minute_tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    comment = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref='task_comments')


class TaskHistory(db.Model):
    __tablename__ = 'task_history'
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('minute_tasks.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.String(50), nullable=False)  # 'create', 'edit', 'complete', 'progress'
    field_name = db.Column(db.String(50))
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # RELACIÓN CORREGIDA: usa back_populates para conectar con MinuteTask.history_records
    task = db.relationship('MinuteTask', back_populates='history_records')
    user = db.relationship('User')


class MinuteAttachment(db.Model):
    __tablename__ = 'minute_attachments'
    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.Enum('minute', 'task'), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    mime_type = db.Column(db.String(100))
    description = db.Column(db.Text)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    uploaded_by = db.relationship('User')

    def soft_delete(self):
        self.is_deleted = True
        self.deleted_at = datetime.utcnow()
        db.session.commit()


class AttachmentHistory(db.Model):
    __tablename__ = 'attachment_history'
    id = db.Column(db.Integer, primary_key=True)
    attachment_id = db.Column(db.Integer, db.ForeignKey('minute_attachments.id'), nullable=False)
    action = db.Column(db.String(20), nullable=False)  # 'upload', 'delete'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    attachment = db.relationship('MinuteAttachment', backref='history_records')
    user = db.relationship('User')