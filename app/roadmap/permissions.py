from flask_login import current_user
from app.models import User

def can_view_task(task, user=None):
    """Verifica si el usuario puede ver la tarea."""
    if user is None:
        user = current_user
    # Admin y supervisor ven todo
    if user.role in ['admin', 'supervisor']:
        return True
    # Creador o compartido
    if task.created_by == user.id:
        return True
    if user in task.shared_with:
        return True
    return False

def can_edit_task(task, user=None):
    """Verifica si el usuario puede editar la tarea."""
    if user is None:
        user = current_user
    # Solo admin y supervisor pueden editar (o también el creador)
    if user.role in ['admin', 'supervisor']:
        return True
    if task.created_by == user.id:
        return True
    return False

def can_delete_task(task, user=None):
    """Verifica si el usuario puede eliminar la tarea."""
    if user is None:
        user = current_user
    return user.role == 'admin'