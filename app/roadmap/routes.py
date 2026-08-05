from flask import render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user
from app import db
from app.roadmap import bp
from app.roadmap.models import RoadmapTask, RoadmapChangeLog
from app.roadmap.permissions import can_view_task, can_edit_task, can_delete_task
from app.roadmap.utils import log_change, get_task_diff
from app.models import User
from datetime import datetime

@bp.route('/')
@login_required
def index():
    # Mostrar tareas según permisos
    if current_user.role in ['admin', 'supervisor']:
        tasks = RoadmapTask.query.filter_by(parent_id=None).order_by(
            RoadmapTask.priority.desc(), RoadmapTask.due_date.asc()).all()
    else:
        tasks = RoadmapTask.query.filter(
            (RoadmapTask.created_by == current_user.id) |
            (RoadmapTask.shared_with.contains(current_user))
        ).filter_by(parent_id=None).order_by(
            RoadmapTask.priority.desc(), RoadmapTask.due_date.asc()).all()
    return render_template('roadmap/index.html', tasks=tasks)

@bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        category = request.form.get('category')
        priority = request.form.get('priority')
        status = request.form.get('status', 'Pendiente')
        progress = int(request.form.get('progress', 0))
        responsible = request.form.get('responsible')
        start_date = request.form.get('start_date')
        due_date = request.form.get('due_date')
        notes = request.form.get('notes')
        parent_id = request.form.get('parent_id', type=int)

        if not title:
            flash('El título es obligatorio.', 'danger')
            return render_template('roadmap/create.html')

        task = RoadmapTask(
            title=title,
            description=description,
            category=category,
            priority=priority,
            status=status,
            progress=progress,
            responsible=responsible,
            start_date=datetime.strptime(start_date, '%Y-%m-%d') if start_date else None,
            due_date=datetime.strptime(due_date, '%Y-%m-%d') if due_date else None,
            notes=notes,
            parent_id=parent_id,
            created_by=current_user.id
        )
        db.session.add(task)
        db.session.commit()
        log_change(task, 'create')
        flash('Tarea creada exitosamente.', 'success')
        return redirect(url_for('roadmap.index'))

    parents = RoadmapTask.query.filter_by(parent_id=None).all()
    return render_template('roadmap/create.html', parents=parents)

@bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_edit_task(task):
        abort(403)

    if request.method == 'POST':
        old_dict = task.to_dict()
        # Actualizar campos
        task.title = request.form.get('title')
        task.description = request.form.get('description')
        task.category = request.form.get('category')
        task.priority = request.form.get('priority')
        task.status = request.form.get('status')
        task.progress = int(request.form.get('progress', 0))
        task.responsible = request.form.get('responsible')
        task.start_date = datetime.strptime(request.form.get('start_date'), '%Y-%m-%d') if request.form.get('start_date') else None
        task.due_date = datetime.strptime(request.form.get('due_date'), '%Y-%m-%d') if request.form.get('due_date') else None
        task.notes = request.form.get('notes')
        if task.status == 'Completado' and not task.completion_date:
            task.completion_date = datetime.utcnow().date()
        elif task.status != 'Completado':
            task.completion_date = None
        db.session.commit()
        # Registrar cambios
        new_dict = task.to_dict()
        diff = get_task_diff(old_dict, new_dict)
        if diff:
            log_change(task, 'update', diff)
        flash('Tarea actualizada.', 'success')
        return redirect(url_for('roadmap.index'))

    parents = RoadmapTask.query.filter_by(parent_id=None).all()
    return render_template('roadmap/edit.html', task=task, parents=parents)

@bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_delete_task(task):
        abort(403)
    log_change(task, 'delete', {'task_data': task.to_dict()})
    for child in task.children.all():
        db.session.delete(child)
    db.session.delete(task)
    db.session.commit()
    flash('Tarea eliminada.', 'success')
    return redirect(url_for('roadmap.index'))

@bp.route('/share/<int:id>', methods=['GET', 'POST'])
@login_required
def share(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_edit_task(task):
        abort(403)
    if request.method == 'POST':
        user_ids = request.form.getlist('user_ids')
        task.shared_with.clear()
        for user_id in user_ids:
            user = User.query.get(user_id)
            if user:
                task.shared_with.append(user)
        db.session.commit()
        flash('Permisos de compartición actualizados.', 'success')
        return redirect(url_for('roadmap.index'))

    users = User.query.filter(User.id != current_user.id).all()
    return render_template('roadmap/share.html', task=task, users=users)

@bp.route('/history/<int:id>')
@login_required
def history(id):
    task = RoadmapTask.query.get_or_404(id)
    if not can_view_task(task):
        abort(403)
    logs = RoadmapChangeLog.query.filter_by(task_id=id).order_by(RoadmapChangeLog.timestamp.desc()).all()
    return render_template('roadmap/history.html', task=task, logs=logs)