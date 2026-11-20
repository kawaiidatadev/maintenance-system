import os
from functools import wraps

from app import db
from app.blueprints.minutes.forms import MinuteForm
from app.blueprints.minutes.forms import TaskForm
from app.blueprints.minutes.models import Minute
from app.blueprints.minutes.models import MinuteAttachment
from app.blueprints.minutes.models import MinuteParticipant
from app.blueprints.minutes.models import MinuteTask
from app.blueprints.minutes.models import TaskHistory
from app.blueprints.minutes.services import add_comment
from app.blueprints.minutes.services import add_task
from app.blueprints.minutes.services import add_task_comment
from app.blueprints.minutes.services import complete_task
from app.blueprints.minutes.services import create_minute
from app.blueprints.minutes.services import delete_attachment
from app.blueprints.minutes.services import edit_task
from app.blueprints.minutes.services import save_attachment
from app.blueprints.minutes.services import set_user_task_progress
from app.blueprints.minutes.services import update_minute
from app.models.user import User
from flask import current_app
from flask import flash
from flask import jsonify
from flask import make_response
from flask import redirect
from flask import render_template
from flask import request
from flask import send_file
from flask import url_for
from flask_login import current_user
from flask_login import login_required

from . import minutes_bp
from app.storage import static_path


def admin_or_creator_required(f):
    """Decorador que permite acceso solo a admin o al creador de la minuta"""
    @wraps(f)
    def decorated_function(minute_id, *args, **kwargs):
        minute = Minute.query.get_or_404(minute_id)
        if not (current_user.role == 'admin' or minute.created_by_id == current_user.id):
            flash('No tienes permiso para realizar esta acción.', 'danger')
            return redirect(url_for('minutes.view_minute', minute_id=minute_id))
        return f(minute, *args, **kwargs)
    return decorated_function


# ============================================
# LISTADO DE MINUTAS (ACTIVAS)
# ============================================

@minutes_bp.route('/')
@login_required
def list_minutes():
    status = request.args.get('status', '')
    topic = request.args.get('topic', '')
    user_id = request.args.get('user', type=int)
    page = request.args.get('page', 1, type=int)
    per_page = 10

    query = Minute.query.filter_by(is_deleted=False).options(
        db.joinedload(Minute.participants).joinedload(MinuteParticipant.user),
        db.joinedload(Minute.tasks)
    )

    if status:
        query = query.filter(Minute.status == status)
    if topic:
        query = query.filter(Minute.topic.ilike(f'%{topic}%'))
    if user_id:
        query = query.filter(db.or_(
            Minute.created_by_id == user_id,
            Minute.participants.any(user_id=user_id)
        ))

    from sqlalchemy import case
    status_order = case(
        (Minute.status == 'open', 1),
        (Minute.status == 'closed', 2),
        else_=3
    )
    query = query.order_by(status_order, Minute.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    minutes = pagination.items

    for m in minutes:
        m.participant_count = len(m.participants)
        m.participant_names = ', '.join([p.user.username for p in m.participants])
        m.pending_tasks_count = sum(1 for t in m.tasks if t.status == 'pending')

    return render_template('minutes/list.html',
                           minutes=minutes,
                           pagination=pagination,
                           status=status,
                           topic=topic,
                           title='Minutas')


# ============================================
# VISTAS FILTRADAS PARA MINUTAS (ACTIVAS)
# ============================================

@minutes_bp.route('/my')
@login_required
def my_minutes():
    minutes = Minute.query.filter(
        Minute.is_deleted == False,
        db.or_(
            Minute.created_by_id == current_user.id,
            Minute.participants.any(user_id=current_user.id)
        )
    ).order_by(Minute.created_at.desc()).all()

    for m in minutes:
        m.participant_count = len(m.participants)
        m.participant_names = ', '.join([p.user.username for p in m.participants])
        m.pending_tasks_count = sum(1 for t in m.tasks if t.status == 'pending')

    return render_template('minutes/list.html', minutes=minutes, title='Mis minutas')


@minutes_bp.route('/pending')
@login_required
def pending_minutes():
    from datetime import datetime
    tasks = MinuteTask.query.join(Minute).filter(
        MinuteTask.status.in_(['pending', 'in_progress']),
        MinuteTask.responsibles.any(user_id=current_user.id),
        Minute.is_deleted == False,
        MinuteTask.is_deleted == False
    ).order_by(MinuteTask.due_date.asc()).all()
    return render_template('minutes/pending_tasks.html',
                           tasks=tasks,
                           now=datetime.utcnow(),
                           current_user=current_user)


@minutes_bp.route('/participants')
@login_required
def my_participations():
    minutes = Minute.query.filter(
        Minute.is_deleted == False,
        Minute.participants.any(user_id=current_user.id),
        Minute.created_by_id != current_user.id
    ).order_by(Minute.created_at.desc()).all()

    for m in minutes:
        m.participant_count = len(m.participants)
        m.participant_names = ', '.join([p.user.username for p in m.participants])
        m.pending_tasks_count = sum(1 for t in m.tasks if t.status == 'pending')

    return render_template('minutes/list.html', minutes=minutes, title='Participante')


# ============================================
# MINUTAS ELIMINADAS (SOLO ADMIN)
# ============================================

@minutes_bp.route('/deleted')
@login_required
def deleted_minutes():
    if current_user.role != 'admin':
        flash('Acceso denegado.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    minutes = Minute.query.filter_by(is_deleted=True).order_by(Minute.deleted_at.desc()).all()
    return render_template('minutes/deleted_list.html', minutes=minutes)


# ============================================
# CREAR MINUTA (SOLO USUARIOS ACTIVOS)
# ============================================

@minutes_bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    form = MinuteForm()
    # Cargar solo usuarios activos en el selector de participantes
    active_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    form.participants.choices = [(u.id, u.username) for u in active_users]

    if form.validate_on_submit():
        title = form.title.data
        description = form.description.data
        topic = form.topic.data
        meeting_date_str = form.meeting_date.data
        participants_ids = form.participants.data if form.participants.data else []

        minute_id = create_minute(
            title=title,
            description=description,
            topic=topic,
            meeting_date_str=meeting_date_str,
            participants_ids=participants_ids,
            created_by=current_user
        )
        flash('Minuta creada exitosamente.', 'success')
        return redirect(url_for('minutes.view_minute', minute_id=minute_id))
    return render_template('minutes/create.html', form=form)


# ============================================
# VER DETALLE DE MINUTA
# ============================================

@minutes_bp.route('/<int:minute_id>')
@login_required
def view_minute(minute_id):
    minute = Minute.query.get_or_404(minute_id)
    if minute.is_deleted and current_user.role != 'admin':
        flash('Esta minuta ha sido eliminada.', 'danger')
        return redirect(url_for('minutes.list_minutes'))
    if not (current_user.role == 'admin' or minute.created_by_id == current_user.id or
            any(p.user_id == current_user.id for p in minute.participants)):
        flash('No tienes permiso para ver esta minuta.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    page = request.args.get('page', 1, type=int)
    per_page = 5

    responsible_filter = request.args.get('responsible', type=int)
    status_filter = request.args.get('status', '')
    search_text = request.args.get('search', '').strip()

    tasks_query = MinuteTask.query.filter_by(
        minute_id=minute.id,
        parent_task_id=None
    )

    if responsible_filter:
        tasks_query = tasks_query.filter(
            MinuteTask.responsibles.any(user_id=responsible_filter)
        )
    if status_filter:
        tasks_query = tasks_query.filter_by(status=status_filter)
    if search_text:
        tasks_query = tasks_query.filter(
            MinuteTask.description.ilike(f'%{search_text}%')
        )

    tasks_query = tasks_query.order_by(MinuteTask.order.asc(), MinuteTask.created_at.desc())

    pagination = tasks_query.paginate(page=page, per_page=per_page, error_out=False)
    root_tasks = pagination.items

    from app.blueprints.minutes.services import load_subtasks_recursive
    for task in root_tasks:
        task.subtasks_list = load_subtasks_recursive(task.id)

    task_form = TaskForm()
    # Cargar usuarios activos para el selector de responsables
    active_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    task_form.responsible_ids.choices = [(u.id, u.username) for u in active_users]

    from app.blueprints.minutes.services import get_attachments, get_task_attachments

    minute_attachments = get_attachments('minute', minute.id)

    def load_attachments_recursive(task):
        task.attachments_list = get_task_attachments(task.id)
        for subtask in getattr(task, 'subtasks_list', []):
            load_attachments_recursive(subtask)

    for task in root_tasks:
        load_attachments_recursive(task)

    return render_template('minutes/view.html',
                           minute=minute,
                           task_form=task_form,
                           root_tasks=root_tasks,
                           pagination=pagination,
                           responsible_filter=responsible_filter,
                           status_filter=status_filter,
                           search_text=search_text,
                           minute_attachments=minute_attachments)


# ============================================
# EDITAR MINUTA (SOLO USUARIOS ACTIVOS)
# ============================================

@minutes_bp.route('/<int:minute_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_or_creator_required
def edit_minute(minute, minute_id=None):
    form = MinuteForm(obj=minute)
    # Cargar solo usuarios activos en el selector de participantes
    active_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    form.participants.choices = [(u.id, u.username) for u in active_users]

    if request.method == 'GET':
        form.participants.data = [p.user_id for p in minute.participants]
    if form.validate_on_submit():
        update_minute(minute, form.data, form.participants.data, current_user)
        flash('Minuta actualizada.', 'success')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))
    return render_template('minutes/edit.html', form=form, minute=minute)


# ============================================
# RESTAURAR MINUTA (SOLO ADMIN)
# ============================================

@minutes_bp.route('/<int:minute_id>/restore', methods=['POST'])
@login_required
def restore_minute(minute_id):
    if current_user.role != 'admin':
        flash('Solo los administradores pueden restaurar minutas.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    minute = Minute.query.get_or_404(minute_id)
    if not minute.is_deleted:
        flash('La minuta no está eliminada.', 'warning')
        return redirect(url_for('minutes.view_minute', minute_id=minute_id))

    minute.restore()
    flash('Minuta restaurada correctamente.', 'success')
    return redirect(url_for('minutes.view_minute', minute_id=minute_id))


# ============================================
# AGREGAR TAREA (con soporte para subtareas y usuarios activos)
# ============================================

@minutes_bp.route('/<int:minute_id>/add_task', methods=['POST'])
@login_required
def add_task_view(minute_id):
    minute = Minute.query.get_or_404(minute_id)
    if not (current_user.role == 'admin' or minute.created_by_id == current_user.id):
        flash('No autorizado.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute_id))

    form = TaskForm()
    # Cargar usuarios activos para el selector de responsables
    active_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    form.responsible_ids.choices = [(u.id, u.username) for u in active_users]

    if form.validate_on_submit():
        parent_task_id = request.form.get('parent_task_id', type=int) or None
        responsible_ids = form.responsible_ids.data or []

        add_task(
            minute,
            form.description.data,
            responsible_ids,
            form.due_date.data,
            current_user,
            parent_task_id
        )
        flash('Tarea agregada.', 'success')
    else:
        flash('Error en el formulario. ' + str(form.errors), 'danger')
    return redirect(url_for('minutes.view_minute', minute_id=minute_id))


# ============================================
# MARCAR PROGRESO INDIVIDUAL DE TAREA
# ============================================

@minutes_bp.route('/task/<int:task_id>/progress', methods=['POST'])
@login_required
def set_task_progress(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute

    is_responsible = any(r.user_id == current_user.id for r in task.responsibles)
    if not is_responsible:
        flash('No eres responsable de esta tarea.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    completed = request.form.get('completed') == 'true'
    progress = request.form.get('progress', type=int)

    set_user_task_progress(task_id, current_user.id, completed, progress)
    flash('Tu progreso ha sido actualizado.', 'success')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


# ============================================
# AGREGAR COMENTARIO A TAREA
# ============================================

@minutes_bp.route('/task/<int:task_id>/comment', methods=['POST'])
@login_required
def add_task_comment_view(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute
    comment_text = request.form.get('comment')

    if comment_text:
        add_task_comment(task_id, current_user.id, comment_text)
        flash('Comentario agregado.', 'success')
    else:
        flash('El comentario no puede estar vacío.', 'danger')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


# ============================================
# COMPLETAR TAREA (LEGADO)
# ============================================

@minutes_bp.route('/task/<int:task_id>/complete', methods=['POST'])
@login_required
def complete_task_view(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute

    is_responsible = any(r.user_id == current_user.id for r in task.responsibles)
    if not (current_user.role == 'admin' or minute.created_by_id == current_user.id or is_responsible):
        flash('No autorizado.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    complete_task(task, current_user)
    flash('Tarea marcada como completada.', 'success')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


# ============================================
# AGREGAR COMENTARIO GENERAL A MINUTA
# ============================================

@minutes_bp.route('/<int:minute_id>/add_comment', methods=['POST'])
@login_required
def add_comment_view(minute_id):
    minute = Minute.query.get_or_404(minute_id)
    comment_text = request.form.get('comment')
    if comment_text:
        add_comment(minute, comment_text, current_user)
        flash('Comentario agregado.', 'success')
    else:
        flash('El comentario no puede estar vacío.', 'danger')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


# ============================================
# EDITAR TAREA (con usuarios activos)
# ============================================

@minutes_bp.route('/task/<int:task_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_task_view(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute
    if not (current_user.role == 'admin' or minute.created_by_id == current_user.id):
        flash('No autorizado.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    form = TaskForm(obj=task)
    # Cargar usuarios activos para el selector de responsables
    active_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    form.responsible_ids.choices = [(u.id, u.username) for u in active_users]

    if request.method == 'GET':
        form.responsible_ids.data = [r.user_id for r in task.responsibles]
    if form.validate_on_submit():
        edit_task(
            task.id,
            form.description.data,
            form.responsible_ids.data,
            form.due_date.data,
            current_user
        )
        flash('Tarea actualizada.', 'success')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))
    return render_template('minutes/task_edit.html', form=form, task=task, minute=minute)


# ============================================
# HISTORIAL DE TAREA
# ============================================

@minutes_bp.route('/task/<int:task_id>/history')
@login_required
def task_history(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute
    if not (current_user.role == 'admin' or minute.created_by_id == current_user.id or
            any(r.user_id == current_user.id for r in task.responsibles)):
        flash('No autorizado.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    history = TaskHistory.query.filter_by(task_id=task.id).order_by(TaskHistory.created_at.desc()).all()
    return render_template('minutes/task_history.html', history=history, task=task)


# ============================================
# ADJUNTOS (SUBIENDO ARCHIVOS)
# ============================================

@minutes_bp.route('/<int:minute_id>/upload_attachment', methods=['POST'])
@login_required
def upload_minute_attachment(minute_id):
    minute = Minute.query.get_or_404(minute_id)
    if not (current_user.role == 'admin' or
            minute.created_by_id == current_user.id or
            any(p.user_id == current_user.id for p in minute.participants)):
        flash('No tienes permiso para subir archivos a esta minuta.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    file = request.files.get('file')
    description = request.form.get('description', '')
    attachment, error = save_attachment(file, 'minute', minute_id, current_user.id, description)
    if error:
        flash(error, 'danger')
    else:
        flash(f'Archivo {attachment.filename} subido correctamente.', 'success')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


@minutes_bp.route('/task/<int:task_id>/upload_attachment', methods=['POST'])
@login_required
def upload_task_attachment(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute
    if not (current_user.role == 'admin' or
            minute.created_by_id == current_user.id or
            any(p.user_id == current_user.id for p in minute.participants)):
        flash('No tienes permiso para subir archivos a esta tarea.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    file = request.files.get('file')
    description = request.form.get('description', '')
    attachment, error = save_attachment(file, 'task', task_id, current_user.id, description)
    if error:
        flash(error, 'danger')
    else:
        flash(f'Archivo adjunto a tarea correctamente.', 'success')
    return redirect(url_for('minutes.view_minute', minute_id=minute.id))


@minutes_bp.route('/attachment/<int:attachment_id>/delete', methods=['POST'])
@login_required
def delete_attachment_view(attachment_id):
    att = MinuteAttachment.query.get_or_404(attachment_id)
    if att.entity_type == 'minute':
        minute = Minute.query.get(att.entity_id)
        if not (current_user.role == 'admin' or
                minute.created_by_id == current_user.id or
                att.uploaded_by_id == current_user.id or
                any(p.user_id == current_user.id for p in minute.participants)):
            flash('No autorizado.', 'danger')
            return redirect(url_for('minutes.list_minutes'))
        redirect_url = url_for('minutes.view_minute', minute_id=minute.id)
    else:
        task = MinuteTask.query.get(att.entity_id)
        minute = task.minute
        if not (current_user.role == 'admin' or minute.created_by_id == current_user.id):
            flash('No autorizado.', 'danger')
            return redirect(url_for('minutes.list_minutes'))
        redirect_url = url_for('minutes.view_minute', minute_id=minute.id)

    delete_attachment(attachment_id, current_user.id)
    flash('Archivo eliminado.', 'success')
    return redirect(redirect_url)


@minutes_bp.route('/attachment/<int:attachment_id>/download')
@login_required
def download_attachment(attachment_id):
    att = MinuteAttachment.query.get_or_404(attachment_id)

    if att.entity_type == 'minute':
        minute = Minute.query.get(att.entity_id)
        if not (current_user.role == 'admin' or minute.created_by_id == current_user.id or
                any(p.user_id == current_user.id for p in minute.participants)):
            flash('No tienes permiso para descargar este archivo.', 'danger')
            return redirect(url_for('minutes.list_minutes'))
    else:
        task = MinuteTask.query.get(att.entity_id)
        minute = task.minute
        if not (current_user.role == 'admin' or minute.created_by_id == current_user.id or
                any(p.user_id == current_user.id for p in minute.participants)):
            flash('No tienes permiso para descargar este archivo.', 'danger')
            return redirect(url_for('minutes.list_minutes'))

    file_path = static_path(att.file_path)
    if not os.path.exists(file_path):
        flash('El archivo ya no existe en el servidor.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    return send_file(file_path, as_attachment=True, download_name=att.filename)


# ============================================
# FUNCIÓN AUXILIAR PARA CONSTRUIR ÁRBOL DE TAREAS
# ============================================

def build_task_tree(tasks):
    """Construye recursivamente la jerarquía de tareas."""
    task_dict = {t.id: t for t in tasks}
    for t in tasks:
        if t.parent_task_id and t.parent_task_id in task_dict:
            parent = task_dict[t.parent_task_id]
            if not hasattr(parent, 'children'):
                parent.children = []
            parent.children.append(t)
    for t in task_dict.values():
        if hasattr(t, 'children'):
            t.children.sort(key=lambda x: x.order)
    return [t for t in tasks if not t.parent_task_id]


# ============================================
# GENERACIÓN DE PDF DE MINUTA
# ============================================

@minutes_bp.route('/<int:id>/pdf')
@login_required
def minute_pdf(id):
    minute = Minute.query.get_or_404(id)

    if not (current_user.id == minute.created_by_id or current_user.role == 'admin' or
            any(p.user_id == current_user.id for p in minute.participants)):
        flash('No tienes permiso para ver esta minuta.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    from app.blueprints.minutes.services import get_attachments
    minute_attachments = get_attachments('minute', minute.id)

    tasks = MinuteTask.query.filter_by(
        minute_id=id,
        parent_task_id=None,
        is_deleted=False
    ).order_by(MinuteTask.order).all()

    tasks_tree = build_task_tree(tasks)

    from app.blueprints.minutes.services import load_subtasks_recursive
    for task in tasks_tree:
        task.subtasks_list = load_subtasks_recursive(task.id)

    from app.services.minute_pdf_generator import generate_minute_pdf
    pdf_bytes = generate_minute_pdf(
        minute=minute,
        tasks_tree=tasks_tree,
        minute_attachments=minute_attachments,
        include_history=True,
        include_comments=True,
        include_attachments=True
    )

    response = make_response(pdf_bytes)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename=minuta_{minute.id}.pdf'
    return response


# ============================================
# GENERACIÓN DE PDF DE TAREA
# ============================================

@minutes_bp.route('/task/<int:task_id>/pdf')
@login_required
def task_pdf(task_id):
    task = MinuteTask.query.get_or_404(task_id)
    minute = task.minute

    if not (current_user.id == minute.created_by_id or current_user.role == 'admin' or
            any(p.user_id == current_user.id for p in minute.participants)):
        flash('No tienes permiso para ver esta tarea.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    if task.is_deleted:
        flash('Esta tarea ha sido eliminada.', 'danger')
        return redirect(url_for('minutes.view_minute', minute_id=minute.id))

    from app.blueprints.minutes.services import load_subtasks_recursive
    task.children = load_subtasks_recursive(task.id)

    from app.services.minute_pdf_generator import generate_task_pdf
    pdf_bytes = generate_task_pdf(task, minute, include_history=True, include_comments=True, include_attachments=True)

    response = make_response(pdf_bytes)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename=tarea_{task.id}.pdf'
    return response


# ============================================
# API PARA OBTENER INFO DE ELIMINACIÓN
# ============================================

@minutes_bp.route('/api/minute/<int:id>/delete-info')
@login_required
def delete_info_api(id):
    minute = Minute.query.get_or_404(id)
    if current_user.id != minute.created_by_id and current_user.role != 'admin':
        return jsonify({'error': 'No autorizado'}), 403

    from sqlalchemy import func
    from app.blueprints.minutes.models import TaskResponsible

    task_count = MinuteTask.query.filter_by(minute_id=id, is_deleted=False).count()
    responsible_count = db.session.query(func.count(func.distinct(TaskResponsible.user_id))).join(
        MinuteTask
    ).filter(
        MinuteTask.minute_id == id,
        MinuteTask.is_deleted == False
    ).scalar() or 0

    return jsonify({
        'task_count': task_count,
        'responsible_count': responsible_count
    })


# ============================================
# ELIMINAR MINUTA (SOFT DELETE)
# ============================================

@minutes_bp.route('/<int:id>/delete', methods=['POST'])
@login_required
def delete_minute(id):
    minute = Minute.query.get_or_404(id)
    if current_user.id != minute.created_by_id and current_user.role != 'admin':
        flash('No tienes permiso para eliminar esta minuta.', 'danger')
        return redirect(url_for('minutes.list_minutes'))

    from app.blueprints.minutes.services import soft_delete_minute
    result = soft_delete_minute(id, current_user)
    if 'error' in result:
        flash(result['error'], 'danger')
    else:
        flash(
            f'Minuta eliminada correctamente. Se han afectado {result["task_count"]} tareas y {result["responsible_count"]} responsables.',
            'success')
    return redirect(url_for('minutes.list_minutes'))