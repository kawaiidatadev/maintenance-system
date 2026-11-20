from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models import User
from app.roadmap import bp
from app.roadmap.models import RoadmapChangeLog, RoadmapTask
from app.roadmap.permissions import can_delete_task, can_edit_task, can_view_task
from app.roadmap.utils import get_task_diff, log_change

PRIORITY_RANK = {'Crítica': 0, 'Alta': 1, 'Media': 2, 'Baja': 3}
DELETED = 'Eliminado'  # borrado lógico: conserva el histórico auditable


def _parse_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date() if value else None
    except ValueError:
        return None


def _parse_progress(value):
    try:
        return max(0, min(100, int(value or 0)))
    except ValueError:
        return 0


def _sort_key(task):
    return (task.status == 'Completado', PRIORITY_RANK.get(task.priority, 9), task.due_date or datetime.max.date())


def _parents(exclude_id=None):
    query = RoadmapTask.query.filter(RoadmapTask.parent_id.is_(None), RoadmapTask.status != DELETED)
    if exclude_id:
        query = query.filter(RoadmapTask.id != exclude_id)
    return query.order_by(RoadmapTask.title).all()


@bp.route('/')
@login_required
def index():
    query = RoadmapTask.query.filter(RoadmapTask.parent_id.is_(None), RoadmapTask.status != DELETED)
    if current_user.role not in ['admin', 'supervisor']:
        query = query.filter((RoadmapTask.created_by == current_user.id) |
                             (RoadmapTask.shared_with.contains(current_user)))
    tasks = sorted(query.all(), key=_sort_key)
    for task in tasks:
        task.children[:] = sorted([c for c in task.children if c.status != DELETED], key=_sort_key)
    total = len(tasks)
    done = sum(1 for t in tasks if t.status == 'Completado')
    avg = round(sum(t.progress or 0 for t in tasks) / total) if total else 0
    return render_template('roadmap/index.html', tasks=tasks, summary={'total': total, 'done': done, 'avg': avg})


def _recalc_parent(parent):
    """El avance de una épica es el promedio de sus subtareas."""
    if not parent:
        return
    children = [c for c in parent.children if c.status != DELETED]
    if not children:
        return
    parent.progress = round(sum(c.progress or 0 for c in children) / len(children))
    if all(c.status == 'Completado' for c in children):
        parent.status = 'Completado'
        parent.completion_date = parent.completion_date or datetime.utcnow().date()
    elif parent.status == 'Completado':
        parent.status = 'En progreso'
        parent.completion_date = None


@bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        if not title:
            flash('El título es obligatorio.', 'danger')
            return render_template('roadmap/create.html', parents=_parents())
        task = RoadmapTask(
            title=title[:200],
            description=request.form.get('description'),
            category=request.form.get('category') or 'General',
            priority=request.form.get('priority') or 'Media',
            status=request.form.get('status', 'Pendiente'),
            progress=_parse_progress(request.form.get('progress')),
            responsible=request.form.get('responsible'),
            start_date=_parse_date(request.form.get('start_date')),
            due_date=_parse_date(request.form.get('due_date')),
            notes=request.form.get('notes'),
            parent_id=request.form.get('parent_id', type=int),
            created_by=current_user.id
        )
        if task.status == 'Completado':
            task.completion_date = datetime.utcnow().date()
            task.progress = 100
        db.session.add(task)
        db.session.flush()
        _recalc_parent(task.parent)
        db.session.commit()
        log_change(task, 'create')
        flash('Tarea creada exitosamente.', 'success')
        return redirect(url_for('roadmap.index'))
    return render_template('roadmap/create.html', parents=_parents())


@bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_edit_task(task):
        abort(403)

    if request.method == 'POST':
        old_dict = task.to_dict()
        old_parent = task.parent
        task.title = (request.form.get('title') or task.title)[:200]
        task.description = request.form.get('description')
        task.category = request.form.get('category') or task.category
        task.priority = request.form.get('priority') or task.priority
        task.status = request.form.get('status') or task.status
        task.progress = _parse_progress(request.form.get('progress'))
        task.responsible = request.form.get('responsible')
        task.start_date = _parse_date(request.form.get('start_date'))
        task.due_date = _parse_date(request.form.get('due_date'))
        task.notes = request.form.get('notes')
        if 'parent_id' in request.form:
            parent_id = request.form.get('parent_id', type=int)
            task.parent_id = parent_id if parent_id and parent_id != task.id else None
        if task.status == 'Completado':
            task.completion_date = task.completion_date or datetime.utcnow().date()
            task.progress = 100
        else:
            task.completion_date = None
        db.session.flush()
        db.session.refresh(task)
        _recalc_parent(task.parent)
        if old_parent and old_parent is not task.parent:
            _recalc_parent(old_parent)
        db.session.commit()
        diff = get_task_diff(old_dict, task.to_dict())
        if diff:
            log_change(task, 'update', diff)
        flash('Tarea actualizada.', 'success')
        return redirect(url_for('roadmap.index'))

    return render_template('roadmap/edit.html', task=task, parents=_parents(exclude_id=task.id))


@bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_delete_task(task):
        abort(403)
    targets = [task] + [c for c in task.children if c.status != DELETED]
    for item in targets:
        snapshot = item.to_dict()
        item.status = DELETED
        log_change(item, 'delete', {'task_data': snapshot})
    db.session.commit()
    _recalc_parent(task.parent)
    db.session.commit()
    flash('Tarea eliminada (se conserva en el histórico).', 'success')
    return redirect(url_for('roadmap.index'))


@bp.route('/share/<int:id>', methods=['GET', 'POST'])
@login_required
def share(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_edit_task(task):
        abort(403)
    if request.method == 'POST':
        task.shared_with.clear()
        for user_id in request.form.getlist('user_ids'):
            user = db.session.get(User, int(user_id)) if str(user_id).isdigit() else None
            if user:
                task.shared_with.append(user)
        db.session.commit()
        flash('Permisos de compartición actualizados.', 'success')
        return redirect(url_for('roadmap.index'))
    users = User.query.filter(User.id != current_user.id, User.is_active.is_(True)).all()
    return render_template('roadmap/share.html', task=task, users=users)


@bp.route('/history/<int:id>')
@login_required
def history(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_view_task(task):
        abort(403)
    logs = RoadmapChangeLog.query.filter_by(task_id=id).order_by(RoadmapChangeLog.timestamp.desc()).all()
    return render_template('roadmap/history.html', task=task, logs=logs)
