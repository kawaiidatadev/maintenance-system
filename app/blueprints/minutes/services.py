# app/blueprints/minutes/services.py
from app import db
from datetime import datetime
import pytz
from app.blueprints.minutes.models import (
    Minute, MinuteParticipant, MinuteTask, MinuteComment,
    TaskResponsible, TaskUserProgress, TaskComment, TaskHistory,
    MinuteAttachment, AttachmentHistory
)
from app.models.user import User
from app.models.setting import Setting
from sqlalchemy.orm import joinedload
from sqlalchemy import func
import os
from werkzeug.utils import secure_filename
from flask import current_app
from app.utils.file_utils import ensure_dir

ALLOWED_EXTENSIONS = {'pdf', 'jpg', 'jpeg', 'png', 'gif', 'doc', 'docx', 'xls', 'xlsx', 'txt', 'zip'}


# ============================================
# FUNCIONES AUXILIARES DE FECHAS (conversión a UTC)
# ============================================
def convert_local_to_utc(dt_str):
    """
    Convierte un string de fecha/hora local (ej. '2026-05-20T15:30') a UTC.
    Retorna un datetime naive (UTC) listo para guardar en BD.
    Si dt_str está vacío o es None, retorna None.
    """
    if not dt_str:
        return None

    try:
        # Obtener zona horaria del usuario desde configuración
        tz_name = Setting.get('timezone', 'America/Mexico_City')
        tz = pytz.timezone(tz_name)

        # Parsear la fecha local (sin zona horaria)
        local_dt = datetime.fromisoformat(dt_str)

        # Localizarla en la zona del usuario
        aware_local = tz.localize(local_dt)

        # Convertir a UTC
        aware_utc = aware_local.astimezone(pytz.UTC)

        # Eliminar zona horaria para guardar como naive UTC (compatible con MySQL)
        return aware_utc.replace(tzinfo=None)

    except Exception as e:
        print(f"Error convirtiendo fecha {dt_str} a UTC: {e}")
        return None


# ============================================
# FUNCIONES AUXILIARES DE HISTORIAL
# ============================================
def _add_task_history(task_id, user_id, action, field_name=None, old_value=None, new_value=None):
    """Registra un evento en el historial de la tarea."""
    if user_id is None:
        from app.models.user import User
        system_user = User.query.filter_by(role='admin', is_active=True).first()
        user_id = system_user.id if system_user else 1

    history = TaskHistory(
        task_id=task_id,
        user_id=user_id,
        action=action,
        field_name=field_name,
        old_value=old_value,
        new_value=new_value
    )
    db.session.add(history)
    db.session.commit()


def _add_minute_history(minute_id, user_id, action, field_name=None, old_value=None, new_value=None):
    """Registra un evento en el historial de la minuta (placeholder)."""
    pass


# ============================================
# OBTENER USUARIOS ACTIVOS
# ============================================
def get_active_users():
    """Retorna todos los usuarios activos del sistema."""
    return User.query.filter_by(is_active=True).all()


def get_active_users_by_role(role):
    """Retorna usuarios activos por rol específico."""
    return User.query.filter_by(role=role, is_active=True).all()


# ============================================
# CREAR MINUTA
# ============================================
def create_minute(title, description, topic, meeting_date_str, participants_ids, created_by):
    # Convertir fecha local a UTC
    meeting_date_utc = convert_local_to_utc(meeting_date_str)

    minute = Minute(
        title=title,
        description=description,
        topic=topic,
        meeting_date=meeting_date_utc,
        created_by_id=created_by.id,
        status='open'
    )
    db.session.add(minute)
    db.session.commit()

    # Agregar participantes (solo activos)
    for uid in participants_ids:
        user = User.query.get(uid)
        if user and user.is_active:
            mp = MinuteParticipant(minute_id=minute.id, user_id=uid)
            db.session.add(mp)
    db.session.commit()

    return minute.id


# ============================================
# ACTUALIZAR MINUTA
# ============================================
def update_minute(minute, data, participants_ids, current_user):
    """Actualiza una minuta y sus participantes."""
    # Convertir fecha local a UTC
    meeting_date_str = data.get('meeting_date')
    meeting_date_utc = convert_local_to_utc(meeting_date_str)

    minute.title = data.get('title')
    minute.description = data.get('description')
    minute.topic = data.get('topic')
    minute.meeting_date = meeting_date_utc

    # Actualizar participantes (solo activos)
    MinuteParticipant.query.filter_by(minute_id=minute.id).delete()
    for uid in participants_ids:
        user = User.query.get(uid)
        if user and user.is_active:
            mp = MinuteParticipant(minute_id=minute.id, user_id=uid)
            db.session.add(mp)
    db.session.commit()


# ============================================
# AGREGAR TAREA (con historial)
# ============================================
def add_task(minute, description, responsible_ids, due_date_str, current_user, parent_task_id=None):
    """
    Crea una tarea (o subtarea) y sus registros de progreso individuales.
    due_date_str: string del formulario datetime-local (ej. '2026-05-20T15:30')
    """
    # Convertir fecha local a UTC
    due_date_utc = convert_local_to_utc(due_date_str)

    task = MinuteTask(
        minute_id=minute.id,
        description=description,
        due_date=due_date_utc,
        status='pending',
        progress=0,
        parent_task_id=parent_task_id
    )
    db.session.add(task)
    db.session.flush()

    # Registrar creación
    _add_task_history(task.id, current_user.id, 'create', new_value=f"Descripción: {description}")

    # Agregar responsables y sus registros de progreso individual (solo activos)
    for uid in responsible_ids:
        if uid:
            user = User.query.get(uid)
            if user and user.is_active:
                responsible = TaskResponsible(task_id=task.id, user_id=uid)
                db.session.add(responsible)

                # Crear registro de progreso inicial para cada responsable
                progress_record = TaskUserProgress(task_id=task.id, user_id=uid, completed=False)
                db.session.add(progress_record)
                _add_task_history(task.id, current_user.id, 'edit', 'responsible_added', '', str(uid))

    db.session.commit()

    # Recalcular progreso del padre (si existe)
    if parent_task_id:
        update_task_progress(parent_task_id)

    return task.id


# ============================================
# EDITAR TAREA (con historial de cambios)
# ============================================
def edit_task(task_id, new_description, new_responsible_ids, new_due_date_str, current_user):
    """
    Edita una tarea existente.
    new_due_date_str: string del formulario datetime-local (ej. '2026-05-20T15:30')
    """
    task = MinuteTask.query.get(task_id)
    if not task:
        return None

    old_desc = task.description
    old_due = task.due_date

    # Descripción
    if new_description is not None and new_description != old_desc:
        _add_task_history(task_id, current_user.id, 'edit', 'description', old_desc, new_description)
        task.description = new_description

    # Fecha límite (convertir a UTC)
    if new_due_date_str is not None:
        new_due_date_utc = convert_local_to_utc(new_due_date_str)
        if new_due_date_utc != old_due:
            old_str = old_due.strftime('%Y-%m-%d %H:%M') if old_due else ''
            new_str = new_due_date_utc.strftime('%Y-%m-%d %H:%M') if new_due_date_utc else ''
            _add_task_history(task_id, current_user.id, 'edit', 'due_date', old_str, new_str)
            task.due_date = new_due_date_utc

    # Responsables (solo activos)
    if new_responsible_ids is not None:
        current_ids = [r.user_id for r in task.responsibles]
        # Eliminar los que ya no están
        for r in task.responsibles:
            if r.user_id not in new_responsible_ids:
                db.session.delete(r)
                _add_task_history(task_id, current_user.id, 'edit', 'responsible_removed', '', str(r.user_id))
        # Agregar los nuevos (solo activos)
        for uid in new_responsible_ids:
            if uid not in current_ids:
                user = User.query.get(uid)
                if user and user.is_active:
                    responsible = TaskResponsible(task_id=task.id, user_id=uid)
                    db.session.add(responsible)
                    # Crear registro de progreso para el nuevo responsable
                    existing_progress = TaskUserProgress.query.filter_by(task_id=task.id, user_id=uid).first()
                    if not existing_progress:
                        progress_record = TaskUserProgress(task_id=task.id, user_id=uid, completed=False)
                        db.session.add(progress_record)
                    _add_task_history(task_id, current_user.id, 'edit', 'responsible_added', '', str(uid))

    db.session.commit()
    # Recalcular progreso después de cambios
    update_task_progress(task_id)
    return task


# ============================================
# PROGRESO INDIVIDUAL (con historial)
# ============================================
def set_user_task_progress(task_id, user_id, completed=False, progress_percent=None):
    """Marca el progreso individual de un responsable en una tarea."""
    user = User.query.get(user_id)
    if not user or not user.is_active:
        return

    up = TaskUserProgress.query.filter_by(task_id=task_id, user_id=user_id).first()
    if not up:
        up = TaskUserProgress(task_id=task_id, user_id=user_id)
        db.session.add(up)

    old_completed = up.completed
    old_progress = up.progress_percent

    up.completed = completed
    if completed:
        up.completed_at = datetime.utcnow()
        up.progress_percent = 100
    if progress_percent is not None:
        up.progress_percent = min(100, max(0, progress_percent))

    db.session.commit()

    # Registrar cambios
    if old_completed != up.completed:
        _add_task_history(task_id, user_id, 'edit', 'user_completed', str(old_completed), str(up.completed))
    if old_progress != up.progress_percent:
        _add_task_history(task_id, user_id, 'edit', 'user_progress', str(old_progress), str(up.progress_percent))

    update_task_progress(task_id)


# ============================================
# ACTUALIZAR PROGRESO GLOBAL
# ============================================
def update_task_progress(task_id):
    """Actualiza el progreso de una tarea basado en subtareas o progreso individual."""
    task = MinuteTask.query.get(task_id)
    if not task:
        return

    # Si tiene subtareas, el progreso es el promedio de las subtareas
    subtasks = MinuteTask.query.filter_by(parent_task_id=task.id).all()
    if subtasks:
        total = sum(st.progress for st in subtasks)
        new_progress = total // len(subtasks)
    else:
        # Progreso basado en responsables que han completado su parte (solo activos)
        total_responsibles = len(task.responsibles)
        if total_responsibles > 0:
            completed_count = TaskUserProgress.query.filter_by(task_id=task.id, completed=True).count()
            new_progress = (completed_count * 100) // total_responsibles
        else:
            new_progress = 0

    if new_progress != task.progress:
        old_progress = task.progress
        task.progress = new_progress
        if new_progress == 100 and task.status != 'completed':
            task.status = 'completed'
            task.completed_at = datetime.utcnow()
            _add_task_history(task.id, None, 'complete', 'status', 'pending', 'completed')
        elif new_progress > 0 and new_progress < 100 and task.status == 'pending':
            task.status = 'in_progress'
        db.session.commit()
        _add_task_history(task.id, None, 'edit', 'global_progress', str(old_progress), str(new_progress))

    # Actualizar el padre recursivamente
    if task.parent_task_id:
        update_task_progress(task.parent_task_id)


# ============================================
# COMPLETAR TAREA (legado)
# ============================================
def complete_task(task, current_user):
    """Marca una tarea como completada (solo si no tiene subtareas o el usuario es admin/creador)."""
    if task.subtasks:
        pending_subtasks = [st for st in task.subtasks if st.status != 'completed']
        if pending_subtasks:
            return False, "Hay subtareas pendientes"

    task.status = 'completed'
    task.completed_at = datetime.utcnow()
    db.session.commit()
    return True, "Tarea completada"


# ============================================
# COMENTARIOS
# ============================================
def add_task_comment(task_id, user_id, comment_text):
    """Agrega un comentario a una tarea/subtarea."""
    user = User.query.get(user_id)
    if not user or not user.is_active:
        return None
    comment = TaskComment(task_id=task_id, user_id=user_id, comment=comment_text)
    db.session.add(comment)
    db.session.commit()
    return comment


def add_comment(minute, comment_text, user):
    """Agrega un comentario general a la minuta."""
    if not user.is_active:
        return None
    comment = MinuteComment(
        minute_id=minute.id,
        user_id=user.id,
        comment=comment_text
    )
    db.session.add(comment)
    db.session.commit()
    return comment


# ============================================
# ÁRBOL DE TAREAS
# ============================================
def get_task_tree(minute_id):
    """Obtiene el árbol de tareas de una minuta (tareas raíz y sus subtareas)."""
    tasks = MinuteTask.query.filter_by(
        minute_id=minute_id,
        parent_task_id=None,
        is_deleted=False
    ).order_by(MinuteTask.order).all()

    for task in tasks:
        db.session.refresh(task, attribute_names=['responsibles', 'subtasks', 'comments', 'user_progress'])

    return tasks


def load_subtasks_recursive(task_id):
    """Carga todas las subtareas de una tarea de forma recursiva (sin paginación)"""
    subtasks = MinuteTask.query.filter_by(parent_task_id=task_id, is_deleted=False).order_by(MinuteTask.order.asc()).all()
    for st in subtasks:
        st.subtasks_list = load_subtasks_recursive(st.id)
    return subtasks


# ============================================
# ADJUNTOS (ATTACHMENTS)
# ============================================
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def save_attachment(file, entity_type, entity_id, user_id, description=''):
    """Guarda un archivo adjunto y registra en la BD."""
    if not file or not allowed_file(file.filename):
        return None, "Tipo de archivo no permitido"

    original_name = secure_filename(file.filename)
    timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
    stored_name = f"{entity_type}_{entity_id}_{timestamp}_{original_name}"
    upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'minutes')
    ensure_dir(upload_folder)
    filepath = os.path.join(upload_folder, stored_name)
    file.save(filepath)

    attachment = MinuteAttachment(
        entity_type=entity_type,
        entity_id=entity_id,
        filename=original_name,
        stored_filename=stored_name,
        file_path=f'uploads/minutes/{stored_name}',
        file_size=os.path.getsize(filepath),
        mime_type=file.mimetype,
        description=description,
        uploaded_by_id=user_id
    )
    db.session.add(attachment)
    db.session.commit()

    # Registrar en historial del adjunto
    hist = AttachmentHistory(attachment_id=attachment.id, action='upload', user_id=user_id)
    db.session.add(hist)
    db.session.commit()

    # Registrar en el historial de la entidad (minuta o tarea)
    if entity_type == 'minute':
        _add_minute_history(entity_id, user_id, 'attachment_upload', new_value=original_name)
    else:
        _add_task_history(entity_id, user_id, 'attachment_upload', new_value=original_name)

    return attachment, None


def delete_attachment(attachment_id, user_id):
    """Elimina lógicamente un adjunto y registra en historial."""
    att = MinuteAttachment.query.get_or_404(attachment_id)
    att.soft_delete()

    hist = AttachmentHistory(attachment_id=att.id, action='delete', user_id=user_id)
    db.session.add(hist)
    db.session.commit()

    if att.entity_type == 'minute':
        _add_minute_history(att.entity_id, user_id, 'attachment_delete', old_value=att.filename)
    else:
        _add_task_history(att.entity_id, user_id, 'attachment_delete', old_value=att.filename)

    return True


def get_attachments(entity_type, entity_id):
    """Devuelve los adjuntos activos de una entidad."""
    return MinuteAttachment.query.filter_by(
        entity_type=entity_type,
        entity_id=entity_id,
        is_deleted=False
    ).order_by(MinuteAttachment.uploaded_at.desc()).all()


def get_task_attachments(task_id):
    """Obtiene los adjuntos activos de una tarea."""
    return MinuteAttachment.query.filter_by(
        entity_type='task',
        entity_id=task_id,
        is_deleted=False
    ).order_by(MinuteAttachment.uploaded_at.desc()).all()


def build_task_tree(tasks):
    """Construye recursivamente la jerarquía de tareas."""
    # Filtrar solo tareas no eliminadas
    active_tasks = [t for t in tasks if not t.is_deleted]
    task_dict = {t.id: t for t in active_tasks}

    # Asegurar que cada tarea tenga lista de hijos
    for t in active_tasks:
        if not hasattr(t, 'children'):
            t.children = []

    # Construir jerarquía
    for t in active_tasks:
        if t.parent_task_id and t.parent_task_id in task_dict:
            parent = task_dict[t.parent_task_id]
            if not hasattr(parent, 'children'):
                parent.children = []
            parent.children.append(t)

    # Retornar solo las tareas raíz (sin padre)
    return [t for t in active_tasks if not t.parent_task_id]


# ============================================
# SOFT DELETE MINUTA (con advertencia de tareas afectadas)
# ============================================
def soft_delete_minute(minute_id, deleted_by_user):
    """
    Realiza un soft delete de una minuta y todas sus tareas.
    Retorna información sobre las tareas y responsables afectados.
    """
    minute = Minute.query.get_or_404(minute_id)
    if minute.is_deleted:
        return {'error': 'La minuta ya está eliminada'}

    # Contar tareas activas y responsables afectados
    task_count = MinuteTask.query.filter_by(minute_id=minute_id, is_deleted=False).count()
    responsible_count = db.session.query(func.count(func.distinct(TaskResponsible.user_id))).join(
        MinuteTask
    ).filter(
        MinuteTask.minute_id == minute_id,
        MinuteTask.is_deleted == False
    ).scalar() or 0

    # Marcar minuta como eliminada
    minute.is_deleted = True
    minute.deleted_at = datetime.utcnow()
    minute.deleted_by_id = deleted_by_user.id

    # Marcar todas las tareas de la minuta como eliminadas
    MinuteTask.query.filter_by(minute_id=minute_id).update({'is_deleted': True}, synchronize_session=False)

    db.session.commit()

    return {
        'task_count': task_count,
        'responsible_count': responsible_count
    }


from app.blueprints.minutes.models import MinuteTask, Minute
from sqlalchemy import select

def count_user_pending_tasks(user_id):
    """Cuenta las tareas pendientes o en progreso donde el usuario NO ha completado su parte."""
    from app.blueprints.minutes.models import MinuteTask, Minute, TaskUserProgress

    user_tasks_subq = select(MinuteTask.id).join(Minute).filter(
        MinuteTask.responsibles.any(user_id=user_id),
        Minute.is_deleted == False,
        MinuteTask.is_deleted == False
    ).scalar_subquery()

    count = db.session.query(MinuteTask).join(
        TaskUserProgress,
        db.and_(
            TaskUserProgress.task_id == MinuteTask.id,
            TaskUserProgress.user_id == user_id
        ),
        isouter=True
    ).filter(
        MinuteTask.id.in_(user_tasks_subq),
        MinuteTask.status != 'completed',
        db.or_(
            TaskUserProgress.id == None,
            TaskUserProgress.completed == False
        )
    ).count()

    return count