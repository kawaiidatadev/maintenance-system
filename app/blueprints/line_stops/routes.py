from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopStatus
from app.blueprints.line_stops.forms import LineStopForm, SupervisorDecisionForm, ManagerDecisionForm, ResolveForm
from app.blueprints.line_stops.services import (
    create_line_stop,
    supervisor_decision,
    manager_decision,
    resolve_line_stop,
    get_line_stop_data,
    get_elapsed_seconds
)
from app.models.user import User
from functools import wraps
from datetime import datetime

from . import line_stops_bp


def role_required(*roles):
    """Decorador para verificar roles de usuario"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('Por favor inicie sesión', 'warning')
                return redirect(url_for('auth.login'))
            if current_user.role not in roles:
                flash('No tiene permisos para acceder a esta sección', 'danger')
                return redirect(url_for('dashboard.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# Helper para obtener áreas disponibles (desde usuarios con área asignada)
def get_available_areas():
    areas = User.query.filter(User.area.isnot(None), User.area != '').with_entities(User.area).distinct().all()
    return [area[0] for area in areas if area[0]]


# ================================
# RUTA DE PRUEBA (debe ir PRIMERO que las rutas con parámetros)
# ================================
@line_stops_bp.route('/test')
def test():
    return jsonify({"status": "ok", "message": "Blueprint de paros de línea funcionando"})


# ================================
# RUTAS PRINCIPALES
# ================================

@line_stops_bp.route('/')
@login_required
def list_stops():
    """Listado de eventos de paro (con filtros según rol)"""
    status_filter = request.args.get('status', '')
    area_filter = request.args.get('area', '')

    # Base query según rol
    if current_user.role == 'admin':
        query = LineStop.query
    elif current_user.role == 'manager':
        query = LineStop.query
    elif current_user.role == 'supervisor':
        query = LineStop.query.filter_by(area=current_user.area)
    elif current_user.role == 'line_leader':
        query = LineStop.query.filter_by(started_by_id=current_user.id)
    else:
        query = LineStop.query.filter_by(started_by_id=current_user.id)

    # Aplicar filtros
    if status_filter:
        try:
            status_enum = LineStopStatus(status_filter)
            query = query.filter_by(status=status_enum)
        except ValueError:
            pass

    if area_filter:
        query = query.filter_by(area=area_filter)

    stops = query.order_by(LineStop.started_at.desc()).all()
    areas = get_available_areas()

    return render_template('line_stops/list.html',
                           stops=stops,
                           areas=areas,
                           status_filter=status_filter,
                           area_filter=area_filter)


@line_stops_bp.route('/create', methods=['GET', 'POST'])
@login_required
@role_required('line_leader', 'admin')
def create_stop():
    """Crear un nuevo evento de paro (solo líderes)"""
    form = LineStopForm()

    # Cargar áreas disponibles para el select
    areas = get_available_areas()
    form.area.choices = [(area, area) for area in areas]

    # Si el líder tiene área asignada, preseleccionarla
    if current_user.area and current_user.area in areas:
        form.area.data = current_user.area

    if form.validate_on_submit():
        try:
            stop = create_line_stop(
                leader_id=current_user.id,
                area=form.area.data,
                initial_comment=form.initial_comment.data
            )
            flash(f'Paro de línea registrado exitosamente. ID: {stop.id}', 'success')
            return redirect(url_for('line_stops.detail', id=stop.id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error al crear el paro: {str(e)}', 'danger')

    return render_template('line_stops/create.html', form=form)


@line_stops_bp.route('/<int:id>')
@login_required
def detail(id):
    """Ver detalle de un evento de paro"""
    stop = LineStop.query.get_or_404(id)

    # Verificar permisos de visualización
    if current_user.role not in ['admin', 'manager']:
        if current_user.role == 'supervisor' and stop.area != current_user.area:
            flash('No tiene permiso para ver este evento', 'danger')
            return redirect(url_for('line_stops.list_stops'))
        elif current_user.role == 'line_leader' and stop.started_by_id != current_user.id:
            flash('No tiene permiso para ver este evento', 'danger')
            return redirect(url_for('line_stops.list_stops'))

    # Obtener datos del evento
    stop_data = get_line_stop_data(id)

    # Preparar formularios según el rol y estado
    supervisor_form = None
    manager_form = None
    resolve_form = None

    if stop.status == LineStopStatus.PENDING and current_user.role == 'supervisor' and stop.area == current_user.area:
        supervisor_form = SupervisorDecisionForm()

    if stop.status == LineStopStatus.CONFIRMED and current_user.role == 'manager':
        manager_form = ManagerDecisionForm()

    if stop.status not in [LineStopStatus.RESOLVED, LineStopStatus.DISCARDED]:
        allowed_roles = ['line_leader', 'supervisor', 'manager', 'admin']
        if current_user.role in allowed_roles:
            if current_user.role == 'line_leader' and stop.started_by_id != current_user.id:
                pass
            else:
                resolve_form = ResolveForm()

    return render_template('line_stops/detail.html',
                           stop=stop,
                           stop_data=stop_data,
                           supervisor_form=supervisor_form,
                           manager_form=manager_form,
                           resolve_form=resolve_form)


# ================================
# ACCIONES
# ================================

@line_stops_bp.route('/<int:id>/supervisor-decision', methods=['POST'])
@login_required
@role_required('supervisor', 'admin')
def supervisor_decision_action(id):
    """Procesa la decisión del supervisor"""
    stop = LineStop.query.get_or_404(id)

    if stop.status != LineStopStatus.PENDING:
        flash('Este evento ya fue procesado', 'warning')
        return redirect(url_for('line_stops.detail', id=id))

    if current_user.role != 'admin' and stop.area != current_user.area:
        flash('No tiene permiso para decidir sobre este evento', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    form = SupervisorDecisionForm()
    if form.validate_on_submit():
        try:
            supervisor_decision(
                line_stop_id=id,
                user_id=current_user.id,
                is_real=form.is_real.data,
                comment=form.comment.data
            )
            if form.is_real.data:
                flash('Paro confirmado. Se ha notificado a gerencia.', 'success')
            else:
                flash('Paro descartado. El evento ha sido cerrado.', 'info')
            return redirect(url_for('line_stops.detail', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error al procesar la decisión: {str(e)}', 'danger')
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f'Error en {field}: {error}', 'danger')

    return redirect(url_for('line_stops.detail', id=id))


@line_stops_bp.route('/<int:id>/manager-decision', methods=['POST'])
@login_required
@role_required('manager', 'admin')
def manager_decision_action(id):
    """Procesa la decisión del gerente"""
    stop = LineStop.query.get_or_404(id)

    if stop.status != LineStopStatus.CONFIRMED:
        flash('Este evento no está en estado confirmado', 'warning')
        return redirect(url_for('line_stops.detail', id=id))

    form = ManagerDecisionForm()
    if form.validate_on_submit():
        try:
            manager_decision(
                line_stop_id=id,
                user_id=current_user.id,
                is_real=form.is_real.data,
                comment=form.comment.data
            )
            if form.is_real.data:
                flash('Paro confirmado oficialmente. Espere a que se resuelva la situación.', 'success')
            else:
                flash('Paro descartado por gerencia. El evento ha sido cerrado.', 'info')
            return redirect(url_for('line_stops.detail', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error al procesar la decisión: {str(e)}', 'danger')
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f'Error en {field}: {error}', 'danger')

    return redirect(url_for('line_stops.detail', id=id))


@line_stops_bp.route('/<int:id>/resolve', methods=['POST'])
@login_required
def resolve_action(id):
    """Finaliza un paro (línea volvió a operar)"""
    stop = LineStop.query.get_or_404(id)

    # Verificar permisos
    allowed_roles = ['line_leader', 'supervisor', 'manager', 'admin']
    if current_user.role not in allowed_roles:
        flash('No tiene permiso para finalizar este evento', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    if current_user.role == 'line_leader' and stop.started_by_id != current_user.id:
        flash('No tiene permiso para finalizar este evento', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    if stop.status in [LineStopStatus.RESOLVED, LineStopStatus.DISCARDED]:
        flash('Este evento ya está cerrado', 'warning')
        return redirect(url_for('line_stops.detail', id=id))

    form = ResolveForm()
    if form.validate_on_submit():
        try:
            resolve_line_stop(
                line_stop_id=id,
                user_id=current_user.id,
                comment=form.comment.data
            )
            flash('Paro finalizado. Se ha registrado el tiempo total.', 'success')
            return redirect(url_for('line_stops.detail', id=id))
        except Exception as e:
            db.session.rollback()
            flash(f'Error al finalizar el paro: {str(e)}', 'danger')
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f'Error en {field}: {error}', 'danger')

    return redirect(url_for('line_stops.detail', id=id))


# ================================
# API PARA CONTADOR EN TIEMPO REAL
# ================================

@line_stops_bp.route('/api/elapsed/<int:id>')
@login_required
def api_elapsed(id):
    """Devuelve el tiempo transcurrido en segundos para el contador en tiempo real"""
    stop = LineStop.query.get_or_404(id)
    elapsed = get_elapsed_seconds(stop)
    return jsonify({
        'elapsed_seconds': elapsed,
        'status': stop.status.value
    })