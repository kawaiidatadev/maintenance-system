"""Capacitación: cursos, programación de sesiones, asistencia, evaluación, evidencia y vigencia por persona."""
import os
from datetime import date, datetime, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db

capacitacion_bp = Blueprint('capacitacion', __name__, url_prefix='/capacitacion')


def _float(name):
    raw = (request.form.get(name) or '').replace(',', '').strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _int(name):
    raw = (request.form.get(name) or '').strip()
    return int(raw) if raw.isdigit() else None


def _dt(name):
    raw = (request.form.get(name) or '').strip()
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def _save_pdf(field, prefix, allowed=('pdf', 'jpg', 'jpeg', 'png', 'docx', 'xlsx')):
    f = request.files.get(field)
    if not f or not f.filename:
        return None
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in allowed:
        flash(f'Formato no permitido: {ext or "sin extensión"}.', 'warning')
        return None
    from app.storage import upload_dir
    name = secure_filename(f'{prefix}_{datetime.now():%Y%m%d%H%M%S}.{ext}')
    f.save(os.path.join(upload_dir('capacitacion'), name))
    return f'uploads/capacitacion/{name}'


def _active_users():
    from app.models.user import User
    return User.query.filter(User.is_active.is_(True), User.deleted_at.is_(None)).order_by(User.full_name, User.username).all()


@capacitacion_bp.route('/')
@login_required
def index():
    from app.models.training import Course, TrainingSession, user_status
    courses = Course.query.filter_by(is_active=True).order_by(Course.name).all()
    users = _active_users()
    compliance = {}
    for c in courses:
        required = [u for u in users if c.applies_to(u)]
        ok = sum(1 for u in required if user_status(u.id, c)[0] in ('vigente', 'por_vencer'))
        compliance[c.id] = (ok, len(required))
    upcoming = TrainingSession.query.filter(TrainingSession.status == 'programada',
                                            TrainingSession.starts_at >= datetime.utcnow() - timedelta(days=1)) \
        .order_by(TrainingSession.starts_at).limit(20).all()
    return render_template('capacitacion/index.html', courses=courses, compliance=compliance, upcoming=upcoming)


def _fill_course(c):
    from app.models.training import Course
    c.name = ' '.join((request.form.get('name') or '').split())[:150]
    code = (request.form.get('code') or '').strip().upper()[:30]
    if code:
        c.code = code
    c.description = (request.form.get('description') or '').strip() or None
    c.category = (request.form.get('category') or '').strip()[:60] or None
    c.provider = (request.form.get('provider') or '').strip()[:120] or None
    c.duration_hours = _float('duration_hours')
    c.cost = _float('cost')
    c.currency_code = request.form.get('currency_code') or None
    c.mandatory = request.form.get('mandatory') == '1'
    c.required_profiles = ','.join(request.form.getlist('required_profiles'))[:300] or None
    c.recurrence_months = _int('recurrence_months')
    c.has_exam = request.form.get('has_exam') == '1'
    c.passing_score = _float('passing_score') if c.has_exam else None
    if not c.name:
        return 'Escribe el nombre del curso.'
    if Course.query.filter(Course.code == c.code, Course.id != (c.id or 0)).first():
        return f'El código {c.code} ya existe.'
    return None


def _course_form(c):
    from app.core.models import Profile
    from app.models.currency import Currency
    return render_template('capacitacion/course_form.html', c=c, profiles=Profile.query.order_by(Profile.name).all(),
                           currencies=Currency.query.filter_by(is_active=True).all())


@capacitacion_bp.route('/curso/nuevo', methods=['GET', 'POST'])
@login_required
def course_create():
    from app.models.training import Course
    c = Course(code=f'CAP-{Course.query.count() + 1:03d}', currency_code='MXN')
    if request.method == 'POST':
        error = _fill_course(c)
        if error:
            flash(error, 'danger')
        else:
            c.format_path = _save_pdf('format_file', c.code) or c.format_path
            db.session.add(c)
            db.session.commit()
            flash(f'Curso {c.code} registrado.', 'success')
            return redirect(url_for('capacitacion.course_view', course_id=c.id))
    return _course_form(c)


@capacitacion_bp.route('/curso/<int:course_id>/editar', methods=['GET', 'POST'])
@login_required
def course_edit(course_id):
    from app.models.training import Course
    c = Course.query.get_or_404(course_id)
    if request.method == 'POST':
        error = _fill_course(c)
        if error:
            db.session.rollback()
            flash(error, 'danger')
        else:
            c.format_path = _save_pdf('format_file', c.code) or c.format_path
            db.session.commit()
            flash('Curso actualizado.', 'success')
            return redirect(url_for('capacitacion.course_view', course_id=c.id))
    return _course_form(c)


@capacitacion_bp.route('/curso/<int:course_id>')
@login_required
def course_view(course_id):
    from app.models.training import STATUS_LABELS, Course, user_status
    c = Course.query.get_or_404(course_id)
    users = _active_users()
    matrix = [(u, *user_status(u.id, c)) for u in users if c.applies_to(u)]
    return render_template('capacitacion/course_view.html', c=c, matrix=matrix, labels=STATUS_LABELS, users=users,
                           now=datetime.now())


@capacitacion_bp.route('/curso/<int:course_id>/sesion', methods=['POST'])
@login_required
def session_create(course_id):
    """Programa una sesión y convoca: los obligados que no lo tienen vigente y las personas elegidas (opcionales)."""
    from app.models.training import Course, TrainingRecord, TrainingSession, user_status
    c = Course.query.get_or_404(course_id)
    start = _dt('starts_at')
    if not start:
        flash('Indica la fecha y hora de la sesión.', 'danger')
        return redirect(url_for('capacitacion.course_view', course_id=c.id))
    s = TrainingSession(course_id=c.id, starts_at=start, ends_at=_dt('ends_at'), location=(request.form.get('location') or '').strip()[:150] or None,
                        instructor=(request.form.get('instructor') or '').strip()[:150] or None, capacity=_int('capacity'),
                        notes=(request.form.get('session_notes') or '').strip() or None, created_by_id=current_user.id)
    db.session.add(s)
    db.session.flush()
    invited = set()
    if request.form.get('invite_required') == '1':
        for u in _active_users():
            if c.applies_to(u) and user_status(u.id, c)[0] != 'vigente':
                invited.add((u.id, True))
    for uid in request.form.getlist('invite_users'):
        if uid.isdigit():
            invited.add((int(uid), False))
    seen = set()
    for uid, mandatory in sorted(invited, key=lambda t: not t[1]):
        if uid in seen:
            continue
        seen.add(uid)
        db.session.add(TrainingRecord(session_id=s.id, course_id=c.id, user_id=uid, mandatory=mandatory))
    db.session.commit()
    try:
        from app.notifications_helper import create_notification
        for uid in seen:
            create_notification(user_id=uid, title=f'Capacitación: {c.name}',
                                message=f'Estás convocado el {start:%d/%m/%Y %H:%M}' + (f' en {s.location}' if s.location else '') + '.',
                                event_type='training_scheduled', related_id=s.id,
                                link=url_for('capacitacion.session_view', session_id=s.id, _external=True))
    except Exception:   # noqa: BLE001 - los avisos no impiden programar
        pass
    flash(f'Sesión programada con {len(seen)} persona(s) convocada(s).', 'success')
    return redirect(url_for('capacitacion.session_view', session_id=s.id))


@capacitacion_bp.route('/sesion/<int:session_id>', methods=['GET', 'POST'])
@login_required
def session_view(session_id):
    """Asistencia, calificación, evidencia y vigencia de cada persona convocada."""
    from dateutil.relativedelta import relativedelta
    from app.models.training import SESSION_STATUSES, TrainingRecord, TrainingSession
    s = TrainingSession.query.get_or_404(session_id)
    c = s.course
    if request.method == 'POST':
        action = request.form.get('accion') or 'guardar'
        if action == 'agregar':
            uid = _int('add_user')
            if uid and not TrainingRecord.query.filter_by(session_id=s.id, user_id=uid).first():
                db.session.add(TrainingRecord(session_id=s.id, course_id=c.id, user_id=uid, mandatory=request.form.get('add_mandatory') == '1'))
                db.session.commit()
            return redirect(url_for('capacitacion.session_view', session_id=s.id))
        if action == 'cancelar':
            s.status = 'cancelada'
            db.session.commit()
            flash('Sesión cancelada; queda en el historial.', 'info')
            return redirect(url_for('capacitacion.session_view', session_id=s.id))
        day = s.starts_at.date()
        for r in s.records:
            r.attended = request.form.get(f'att_{r.id}') == '1'
            raw = (request.form.get(f'score_{r.id}') or '').replace(',', '').strip()
            try:
                r.score = float(raw) if raw else None
            except ValueError:
                r.score = None
            if r.attended:
                r.passed = (r.score is not None and r.score >= (c.passing_score or 0)) if c.has_exam else True
                r.completed_on = day
                r.valid_until = day + relativedelta(months=c.recurrence_months) if (r.passed and c.recurrence_months) else None
            else:
                r.passed, r.completed_on, r.valid_until = False, None, None
            path = _save_pdf(f'evidence_{r.id}', f'{c.code}_{r.user_id}')
            if path:
                r.evidence_path = path
        if action == 'cerrar':
            s.status = 'realizada'
        db.session.commit()
        flash('Asistencia y resultados guardados.' + (' La sesión queda como realizada.' if action == 'cerrar' else ''), 'success')
        return redirect(url_for('capacitacion.session_view', session_id=s.id))
    invited = {r.user_id for r in s.records}
    return render_template('capacitacion/session_view.html', s=s, c=c, statuses=SESSION_STATUSES,
                           others=[u for u in _active_users() if u.id not in invited])


@capacitacion_bp.route('/mia')
@login_required
def mine():
    """Mi historial de formación (acceso directo desde «Mi trabajo»)."""
    return person(current_user.id)


@capacitacion_bp.route('/persona/<int:user_id>')
@login_required
def person(user_id):
    """Historial de formación de una persona y lo que le falta."""
    from app.models.training import STATUS_LABELS, Course, TrainingRecord, user_status
    from app.models.user import User
    if user_id != current_user.id and not current_user.can('training', 'ver'):
        from flask import abort
        abort(403)
    u = User.query.get_or_404(user_id)
    history = TrainingRecord.query.filter_by(user_id=u.id).join(TrainingRecord.session).order_by(TrainingRecord.id.desc()).all()
    required = [(c, *user_status(u.id, c)) for c in Course.query.filter_by(is_active=True).order_by(Course.name) if c.applies_to(u)]
    return render_template('capacitacion/person.html', u=u, history=history, required=required, labels=STATUS_LABELS)


def my_training_alerts(user):
    """Para «Mi trabajo»: sesiones a las que está convocado y cursos obligatorios vencidos o por vencer."""
    from app.models.training import Course, TrainingRecord, TrainingSession, user_status
    sessions = (TrainingRecord.query.join(TrainingSession).filter(TrainingRecord.user_id == user.id, TrainingSession.status == 'programada',
                                                                 TrainingSession.starts_at >= datetime.utcnow() - timedelta(hours=12))
                .order_by(TrainingSession.starts_at).limit(5).all())
    due = []
    for c in Course.query.filter_by(is_active=True, mandatory=True):
        if c.applies_to(user):
            st, rec = user_status(user.id, c)
            if st in ('vencido', 'por_vencer', 'pendiente'):
                due.append((c, st))
    return {'sessions': sessions, 'due': due}
