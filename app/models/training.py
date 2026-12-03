"""Capacitación del personal: cursos, sesiones programadas, asistencia, evaluación y vigencia.

* Course — el curso: duración, si es obligatorio y para qué perfiles, cada cuántos meses se repite (recurrencia),
  si lleva examen y la calificación mínima, y un formato o temario adjunto.
* TrainingSession — una fecha en que se imparte (lugar, instructor, cupo).
* TrainingRecord — cada persona convocada a una sesión: obligatoria u opcional, si asistió, su calificación, si
  aprobó, la evidencia en PDF y hasta cuándo queda vigente.
Justificación: la formación define quién puede hacer qué trabajo (competencias) y es un costo operativo; no había
dónde registrarla ni cómo saber cuándo vence.
"""
from datetime import date, datetime

from app import db

SESSION_STATUSES = {'programada': ('Programada', 'primary'), 'realizada': ('Realizada', 'success'), 'cancelada': ('Cancelada', 'secondary')}


class Course(db.Model):
    __tablename__ = 'courses'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(60))                 # seguridad, técnico, calidad, inducción…
    provider = db.Column(db.String(120))                # interno o empresa que lo imparte
    duration_hours = db.Column(db.Float)
    cost = db.Column(db.Numeric(14, 2))
    currency_code = db.Column(db.String(3))
    mandatory = db.Column(db.Boolean, nullable=False, default=False)
    required_profiles = db.Column(db.String(300))       # claves de perfil separadas por coma; vacío = todos (si es obligatorio)
    recurrence_months = db.Column(db.Integer)           # vacío = una sola vez
    has_exam = db.Column(db.Boolean, nullable=False, default=False)
    passing_score = db.Column(db.Float)
    format_path = db.Column(db.String(300))             # temario, formato de asistencia o examen
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sessions = db.relationship('TrainingSession', backref='course', lazy=True, order_by='TrainingSession.starts_at.desc()')

    def profile_keys(self):
        return [k.strip() for k in (self.required_profiles or '').split(',') if k.strip()]

    def applies_to(self, user):
        if not self.mandatory:
            return False
        keys = self.profile_keys()
        if not keys:
            return True
        try:
            prof = user.profile
        except Exception:   # noqa: BLE001
            prof = None
        return bool({getattr(prof, 'key', None), user.role} & set(keys))


class TrainingSession(db.Model):
    __tablename__ = 'training_sessions'

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False, index=True)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime)
    location = db.Column(db.String(150))
    instructor = db.Column(db.String(150))
    capacity = db.Column(db.Integer)
    status = db.Column(db.String(20), nullable=False, default='programada')
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    records = db.relationship('TrainingRecord', backref='session', lazy=True, cascade='all, delete-orphan')

    @property
    def status_info(self):
        return SESSION_STATUSES.get(self.status, (self.status, 'secondary'))


class TrainingRecord(db.Model):
    __tablename__ = 'training_records'

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('training_sessions.id'), nullable=False, index=True)
    course_id = db.Column(db.Integer, db.ForeignKey('courses.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    mandatory = db.Column(db.Boolean, nullable=False, default=True)
    attended = db.Column(db.Boolean)
    score = db.Column(db.Float)
    passed = db.Column(db.Boolean)
    completed_on = db.Column(db.Date)
    valid_until = db.Column(db.Date)
    evidence_path = db.Column(db.String(300))
    notes = db.Column(db.String(300))

    user = db.relationship('User')
    course = db.relationship('Course')


def user_status(user_id, course):
    """('vigente' | 'por_vencer' | 'vencido' | 'pendiente', registro) del curso para una persona."""
    rec = (TrainingRecord.query.filter_by(user_id=user_id, course_id=course.id, passed=True)
           .order_by(TrainingRecord.completed_on.desc()).first())
    if rec is None:
        return 'pendiente', None
    if rec.valid_until is None:
        return 'vigente', rec
    days = (rec.valid_until - date.today()).days
    if days < 0:
        return 'vencido', rec
    if days <= 30:
        return 'por_vencer', rec
    return 'vigente', rec


STATUS_LABELS = {'vigente': ('Vigente', 'success'), 'por_vencer': ('Por vencer', 'warning'), 'vencido': ('Vencido', 'danger'),
                 'pendiente': ('Pendiente', 'secondary')}
