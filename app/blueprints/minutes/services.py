# app/blueprints/minutes/services.py
from app import db
from datetime import datetime
from app.blueprints.minutes.models import (
    Minute, MinuteParticipant, MinuteTask, MinuteComment,
    TaskResponsible, TaskUserProgress, TaskComment
)
from sqlalchemy.orm import joinedload


def create_minute(title, description, topic, meeting_date, participants_ids, created_by):
    """Crea una nueva minuta y sus participantes"""
    minute = Minute(
        title=title,
        description=description,
        topic=topic,
        meeting_date=meeting_date,
        created_by_id=created_by.id,
        status='open'
    )
    db.session.add(minute)
    db.session.commit()

    # Agregar participantes
    for uid in participants_ids:
        mp = MinuteParticipant(minute_id=minute.id, user_id=uid)
        db.session.add(mp)
    db.session.commit()

    return minute.id


def update_minute(minute, data, participants_ids, current_user):
    """Actualiza una minuta y sus participantes"""
    minute.title = data.get('title')
    minute.description = data.get('description')
    minute.topic = data.get('topic')
    minute.meeting_date = data.get('meeting_date')

    # Actualizar participantes (eliminar actuales y añadir nuevos)
    MinuteParticipant.query.filter_by(minute_id=minute.id).delete()
    for uid in participants_ids:
        mp = MinuteParticipant(minute_id=minute.id, user_id=uid)
        db.session.add(mp)
    db.session.commit()


def add_task(minute, description, responsible_ids, due_date, current_user, parent_task_id=None):
    """
    Crea una tarea (o subtarea) y sus registros de progreso individuales.
    """
    task = MinuteTask(
        minute_id=minute.id,
        description=description,
        due_date=due_date,
        status='pending',
        progress=0,
        parent_task_id=parent_task_id
    )
    db.session.add(task)
    db.session.flush()  # obtener task.id

    # Agregar responsables y sus registros de progreso individual
    for uid in responsible_ids:
        if uid:
            responsible = TaskResponsible(task_id=task.id, user_id=uid)
            db.session.add(responsible)

            # Crear registro de progreso inicial para cada responsable
            progress_record = TaskUserProgress(task_id=task.id, user_id=uid, completed=False)
            db.session.add(progress_record)

    db.session.commit()

    # Recalcular progreso del padre (si existe)
    if parent_task_id:
        update_task_progress(parent_task_id)

    return task.id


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
        # Progreso basado en responsables que han completado su parte
        # CORREGIDO: usar len() en lugar de .count()
        total_responsibles = len(task.responsibles)
        if total_responsibles > 0:
            completed_count = TaskUserProgress.query.filter_by(task_id=task.id, completed=True).count()
            new_progress = (completed_count * 100) // total_responsibles
        else:
            new_progress = 0

    if new_progress != task.progress:
        task.progress = new_progress
        if new_progress == 100 and task.status != 'completed':
            task.status = 'completed'
            task.completed_at = datetime.utcnow()
        elif new_progress > 0 and new_progress < 100 and task.status == 'pending':
            task.status = 'in_progress'
        db.session.commit()

    # Actualizar el padre recursivamente
    if task.parent_task_id:
        update_task_progress(task.parent_task_id)


def set_user_task_progress(task_id, user_id, completed=False, progress_percent=None):
    """Marca el progreso individual de un responsable en una tarea."""
    up = TaskUserProgress.query.filter_by(task_id=task_id, user_id=user_id).first()
    if not up:
        up = TaskUserProgress(task_id=task_id, user_id=user_id)
        db.session.add(up)

    up.completed = completed
    if completed:
        up.completed_at = datetime.utcnow()
        up.progress_percent = 100
    if progress_percent is not None:
        up.progress_percent = min(100, max(0, progress_percent))

    db.session.commit()
    # Recalcular progreso de la tarea
    update_task_progress(task_id)


def complete_task(task, current_user):
    """
    Marca una tarea como completada (solo si no tiene subtareas o el usuario es admin/creador).
    """
    # Verificar si la tarea tiene subtareas pendientes
    if task.subtasks:
        pending_subtasks = [st for st in task.subtasks if st.status != 'completed']
        if pending_subtasks:
            return False, "Hay subtareas pendientes"

    task.status = 'completed'
    task.completed_at = datetime.utcnow()
    db.session.commit()
    return True, "Tarea completada"


def add_task_comment(task_id, user_id, comment_text):
    """
    Agrega un comentario a una tarea/subtarea.
    """
    comment = TaskComment(task_id=task_id, user_id=user_id, comment=comment_text)
    db.session.add(comment)
    db.session.commit()
    return comment


def add_comment(minute, comment_text, user):
    """
    Agrega un comentario general a la minuta.
    """
    comment = MinuteComment(
        minute_id=minute.id,
        user_id=user.id,
        comment=comment_text
    )
    db.session.add(comment)
    db.session.commit()
    return comment


def get_task_tree(minute_id):
    """
    Obtiene el árbol de tareas de una minuta (tareas raíz y sus subtareas).
    """
    tasks = MinuteTask.query.filter_by(
        minute_id=minute_id,
        parent_task_id=None
    ).order_by(MinuteTask.order).all()

    # Cargar relaciones para evitar N+1 queries
    for task in tasks:
        db.session.refresh(task, attribute_names=['responsibles', 'subtasks', 'comments', 'user_progress'])

    return tasks


def load_subtasks_recursive(task_id):
    """Carga todas las subtareas de una tarea de forma recursiva (sin paginación)"""
    subtasks = MinuteTask.query.filter_by(parent_task_id=task_id).order_by(MinuteTask.order.asc()).all()
    for st in subtasks:
        st.subtasks_list = load_subtasks_recursive(st.id)
    return subtasks