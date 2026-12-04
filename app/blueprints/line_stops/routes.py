# app/blueprints/line_stops/routes.py

from flask import send_file
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.blueprints.line_stops.models import LineStop, LineStopStatus, CustomAlert, CustomAlertRecipient
from app.blueprints.line_stops.forms import LineStopForm, SupervisorDecisionForm, ManagerDecisionForm, ResolveForm, \
    CustomAlertForm
from app.blueprints.line_stops.services import (
    create_line_stop,
    supervisor_decision,
    manager_decision,
    resolve_line_stop,
    get_line_stop_data,
    get_elapsed_seconds,
    add_history_entry
)
from app.models.user import User
from app.models.areas import Area, AreaResponsible
from app.decorators import check_limit
from app.services.license_service import LicenseService
from functools import wraps
from datetime import datetime

from . import line_stops_bp

from app.models.pdf_template import PDFTemplate
from app.models.pdf_template_config import PDFTemplateConfig
from app.models.setting import Setting
from app.services.pdf_registry import PDFRegistry

import io
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from app.blueprints.line_stops.membership import ls_role, member_ids  # roles propios del módulo
from app.blueprints.line_stops.causes import CauseError
from app.core.settings_schema import cfg


def role_required(*roles):
    """Decorador para verificar roles de usuario"""

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('Por favor inicie sesión', 'warning')
                return redirect(url_for('auth.login'))
            if ls_role(current_user) not in roles:
                flash('No tiene permisos para acceder a esta sección', 'danger')
                return redirect(url_for('dashboard.index'))
            return f(*args, **kwargs)

        return decorated_function

    return decorator


# ================================
# FUNCIONES AUXILIARES
# ================================

def get_areas_for_line_leader(user_id):
    from app.models.user import User
    from app.models.areas import Area, AreaResponsible

    user = User.query.get(user_id)

    # 🔥 ADMINISTRADOR: TODAS las áreas activas
    if ls_role(user) == 'admin':
        areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()
        print(f"DEBUG: Admin - todas las áreas: {[a.name for a in areas]}")
        return areas

    # Gerente: todas las áreas
    if ls_role(user) == 'manager':
        areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()
        print(f"DEBUG: Manager - todas las áreas: {[a.name for a in areas]}")
        return areas

    # Supervisor: áreas donde está asignado como supervisor
    if ls_role(user) == 'supervisor':
        supervisor_areas = AreaResponsible.query.filter_by(
            user_id=user_id,
            position='supervisor',
            is_active=True
        ).all()
        areas = [resp.area for resp in supervisor_areas if resp.area and resp.area.is_active]
        print(f"DEBUG: Supervisor - áreas: {[a.name for a in areas]}")
        return areas

    # Líder de línea: áreas donde está asignado como líder
    leader_areas = AreaResponsible.query.filter_by(
        user_id=user_id,
        position='line_leader',
        is_active=True
    ).all()
    areas = [resp.area for resp in leader_areas if resp.area and resp.area.is_active]
    print(f"DEBUG: Line Leader - áreas: {[a.name for a in areas]}")
    return areas


def get_all_descendants(area_id):
    """Retorna todas las áreas hijas de un área (recursivo)"""
    from app.models.areas import Area
    descendants = []
    children = Area.query.filter_by(parent_id=area_id, is_active=True).all()
    for child in children:
        descendants.append(child)
        descendants.extend(get_all_descendants(child.id))
    return descendants


def get_available_areas():
    """Retorna todas las áreas activas desde la tabla areas"""
    from app.models.areas import Area
    areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()
    return [area.name for area in areas]


def get_all_area_ids_for_supervisor(user_id):
    """
    Obtiene todos los IDs de áreas donde un supervisor tiene autoridad
    (incluyendo las áreas donde está asignado y todas sus subáreas)
    """
    supervisor_areas = get_areas_for_line_leader(user_id)
    all_area_ids = set()

    for area in supervisor_areas:
        all_area_ids.add(area.id)
        # Agregar todas las subáreas recursivamente
        descendants = get_all_descendants(area.id)
        for descendant in descendants:
            all_area_ids.add(descendant.id)

    return list(all_area_ids)


# ================================
# RUTA DE PRUEBA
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
    if ls_role(current_user) in ('admin', 'viewer'):
        query = LineStop.query
    elif ls_role(current_user) == 'manager':
        query = LineStop.query
    elif ls_role(current_user) == 'supervisor':
        # Usar area_id con jerarquía
        area_ids = get_all_area_ids_for_supervisor(current_user.id)
        if area_ids:
            query = LineStop.query.filter(LineStop.area_id.in_(area_ids))
        else:
            query = LineStop.query.filter_by(started_by_id=current_user.id)
    elif ls_role(current_user) == 'line_leader':
        query = LineStop.query.filter_by(started_by_id=current_user.id)
    else:
        query = LineStop.query.filter_by(started_by_id=current_user.id)

    # Aplicar filtros
    if status_filter:
        try:
            status_enum = LineStopStatus(status_filter.upper())
            query = query.filter_by(status=status_enum)
        except ValueError:
            pass
    else:
        # Por defecto, excluir paros descartados (soft delete)
        query = query.filter(LineStop.status != LineStopStatus.DISCARDED)

    if area_filter:
        # Buscar área por nombre y filtrar por area_id
        area_obj = Area.query.filter_by(name=area_filter, is_active=True).first()
        if area_obj:
            query = query.filter_by(area_id=area_obj.id)

    origin_filter = request.args.get('origen', '')          # v2.21: atribuible o no a mantenimiento
    if origin_filter == 'mantenimiento':
        query = query.filter(LineStop.is_maintenance.is_(True))
    elif origin_filter == 'otros':
        query = query.filter(LineStop.cause_key.isnot(None), LineStop.is_maintenance.isnot(True))
    elif origin_filter == 'sin_causa':
        query = query.filter(LineStop.cause_key.is_(None))

    stops = query.order_by(LineStop.started_at.desc()).all()
    areas = get_available_areas()

    vista = 'tarjetas' if request.args.get('vista') == 'tarjetas' else 'tabla'
    cards = []
    if vista == 'tarjetas':
        from app.services.cards import line_stop_card
        cards = [line_stop_card(s) for s in stops[:120]]
    return render_template('line_stops/list.html',
                           stops=stops,
                           areas=areas,
                           status_filter=status_filter,
                           area_filter=area_filter, vista=vista, cards=cards, origin_filter=origin_filter)


def _render_create(form):
    from app.blueprints.line_stops.catalog import MACHINE_STATES, TRIGGER_KINDS, causes
    rows = causes()
    cause_data = {c.key: {'maint': bool(c.is_maintenance), 'kinds': c.kinds, 'needs': bool(c.needs_trigger),
                          'desc': c.description or ''} for c in rows}
    return render_template('line_stops/create.html', form=form, causes=rows, cause_data=cause_data,
                           trigger_kinds=TRIGGER_KINDS, machine_states=MACHINE_STATES, sel=request.form,
                           require_confirmation=cfg('line_stops.require_confirmation'))


@line_stops_bp.route('/api/triggers')
@login_required
def api_triggers():
    """Buscador del detonante del paro (código, nombre y ubicación; sin datos de costo)."""
    from app.blueprints.line_stops.causes import search_triggers
    if ls_role(current_user) is None:
        return jsonify([]), 403
    area = Area.query.get(request.args.get('area_id', type=int) or 0) if request.args.get('area_id') else None
    if area is None and request.args.get('area'):
        area = Area.query.filter_by(name=request.args.get('area')).first()
    return jsonify(search_triggers(request.args.get('type', ''), request.args.get('q', ''), area))


@line_stops_bp.route('/create', methods=['GET', 'POST'])
@login_required
@check_limit('line_stops', redirect_url='line_stops.list_stops')
def create_stop():
    """Crear un nuevo evento de paro (solo líderes)"""
    print("\n" + "=" * 60)
    print("🔍 CREATE_STOP - INICIO")
    print(f"👤 Usuario: {current_user.username} (ID: {current_user.id}, Rol: {ls_role(current_user)})")
    print("=" * 60)

    form = LineStopForm()

    # Obtener áreas según el rol del usuario
    print("📡 Llamando a get_areas_for_line_leader...")
    user_areas = get_areas_for_line_leader(current_user.id)
    print(f"📋 Áreas obtenidas ({len(user_areas)}): {[area.name for area in user_areas]}")

    form.area.choices = [(area.name, area.name) for area in user_areas]
    print(f"📋 Choices del formulario: {form.area.choices}")

    # 🔥 IMPORTANTE: NO PRESELECCIONAR NADA - El usuario debe elegir manualmente
    form.area.data = ''
    print("⚠️ Sin preselección - el usuario debe elegir el área manualmente")

    # Verificar si es una petición POST
    if request.method == 'POST':
        # Obtener valores directamente del request
        selected_area = request.form.get('area')
        initial_comment = request.form.get('initial_comment', '')

        print("\n" + "-" * 40)
        print("📝 PROCESANDO POST - Datos recibidos:")
        print(f"   - area (del request): {selected_area}")
        print(f"   - initial_comment: {initial_comment}")
        print("-" * 40)

        # Validar que se haya seleccionado un área
        if not selected_area:
            flash('Por favor, seleccione un área', 'danger')
            print("❌ Error: No se seleccionó ningún área")
            return _render_create(form)

        # Verificar que el área existe en la BD
        print(f"🔎 Buscando área en BD: '{selected_area}'")
        area_obj = Area.query.filter_by(name=selected_area, is_active=True).first()

        if not area_obj:
            print(f"❌ ERROR: No se encontró el área '{selected_area}' en la tabla areas")
            flash(f'Error: El área "{selected_area}" no es válida', 'danger')
            return _render_create(form)

        print(f"✅ Área encontrada: ID={area_obj.id}, Nombre='{area_obj.name}', Parent_ID={area_obj.parent_id}")

        try:
            print(f"📦 Llamando a create_line_stop con:")
            print(f"   - leader_id: {current_user.id}")
            print(f"   - area: {selected_area}")
            print(f"   - area_id: {area_obj.id}")
            print(f"   - initial_comment: {initial_comment[:50]}...")

            stop = create_line_stop(
                leader_id=current_user.id,
                area=selected_area,
                area_id=area_obj.id,
                initial_comment=initial_comment,
                cause_key=request.form.get('cause_key') or None,
                trigger_type=request.form.get('trigger_type') or None,
                trigger_id=request.form.get('trigger_id') or None,
                machine_state=request.form.get('machine_state') or None,
            )

            print(f"✅ Paro creado exitosamente:")
            print(f"   - ID: {stop.id}")
            print(f"   - area (texto): {stop.area}")
            print(f"   - area_id: {stop.area_id}")
            print(f"   - status: {stop.status}")

            # Incrementar contador de licencia
            LicenseService.increment_count('line_stops')

            # Mostrar advertencia si quedan pocos registros
            remaining = LicenseService.get_remaining('line_stops')
            if remaining <= 5 and remaining > 0 and not LicenseService.is_unlimited():
                flash(
                    f'⚠️ Te quedan {remaining} paros disponibles en el plan gratuito. Considera actualizar a ilimitado.',
                    'info')

            flash(f'Paro de línea registrado exitosamente. ID: {stop.id}', 'success')
            print("=" * 60)
            print("🔍 CREATE_STOP - FIN EXITOSO")
            print("=" * 60 + "\n")

            return redirect(url_for('line_stops.detail', id=stop.id))

        except CauseError as e:
            db.session.rollback()
            flash(str(e), 'danger')
            return _render_create(form)
        except Exception as e:
            db.session.rollback()
            print(f"\n❌ ERROR en create_line_stop:")
            print(f"   Tipo: {type(e).__name__}")
            print(f"   Mensaje: {str(e)}")
            import traceback
            print(f"   Traceback: {traceback.format_exc()}")

            flash(f'Error al crear el paro: {str(e)}', 'danger')
            print("=" * 60)
            print("🔍 CREATE_STOP - FIN CON ERROR")
            print("=" * 60 + "\n")
            return _render_create(form)

    # GET - mostrar formulario vacío
    print("\n" + "-" * 40)
    print("📄 Mostrando formulario GET")
    print("-" * 40)
    print("=" * 60)
    print("🔍 CREATE_STOP - ESPERANDO POST")
    print("=" * 60 + "\n")

    return _render_create(form)


@line_stops_bp.route('/<int:id>')
@login_required
def detail(id):
    """Ver detalle de un evento de paro"""
    stop = LineStop.query.get(id)

    # Si el paro no existe
    if not stop:
        flash('El paro de línea que está buscando ya no existe o fue eliminado.', 'warning')
        return redirect(url_for('line_stops.list_stops'))

    # Si el paro fue cancelado (soft delete) y el usuario no es admin, mostrar mensaje
    if stop.status == LineStopStatus.DISCARDED and ls_role(current_user) != 'admin':
        flash('Este paro fue cancelado/descartado y ya no está disponible.', 'info')
        return redirect(url_for('line_stops.list_stops'))

    stop_data = get_line_stop_data(id)

    # Verificar permisos según rol
    if ls_role(current_user) not in ['admin', 'manager']:
        if ls_role(current_user) == 'supervisor':
            area_ids = get_all_area_ids_for_supervisor(current_user.id)
            if stop.area_id not in area_ids:
                flash('No tiene permiso para ver este evento', 'danger')
                return redirect(url_for('line_stops.list_stops'))
        elif ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id:
            flash('No tiene permiso para ver este evento', 'danger')
            return redirect(url_for('line_stops.list_stops'))

    supervisor_form = None
    manager_form = None
    resolve_form = None

    # Solo mostrar formularios si el paro NO está descartado
    if stop.status != LineStopStatus.DISCARDED:
        role = ls_role(current_user)
        if stop.status == LineStopStatus.PENDING:
            if role in ('manager', 'admin'):
                supervisor_form = SupervisorDecisionForm()     # gerencia o administración aceptan si el supervisor no está
            elif role == 'supervisor' and stop.area_id in get_all_area_ids_for_supervisor(current_user.id):
                supervisor_form = SupervisorDecisionForm()

        if stop.status == LineStopStatus.CONFIRMED and role in ('manager', 'admin'):
            manager_form = ManagerDecisionForm()

        if stop.status not in [LineStopStatus.RESOLVED, LineStopStatus.DISCARDED]:
            allowed_roles = ['line_leader', 'supervisor', 'manager', 'admin']
            if ls_role(current_user) in allowed_roles:
                if ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id:
                    pass
                else:
                    resolve_form = ResolveForm()

    from app.services.line_stop_alerts import next_escalation
    can_escalate = (stop.status in (LineStopStatus.PENDING, LineStopStatus.CONFIRMED)
                    and ls_role(current_user) in ('line_leader', 'supervisor', 'manager', 'admin')
                    and not (ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id))
    escalation = next_escalation(stop) if can_escalate else None
    return render_template('line_stops/detail.html',
                           stop=stop,
                           stop_data=stop_data,
                           supervisor_form=supervisor_form,
                           manager_form=manager_form,
                           resolve_form=resolve_form,
                           can_escalate=can_escalate,
                           escalation=escalation,
                           can_link_wo=ls_role(current_user) in ('supervisor', 'manager', 'admin'))


def _decision_from_form(form):
    """(es_real, comentario, error). Botones decision=accept|discard; la casilla vieja sigue sirviendo."""
    choice = request.form.get('decision')
    is_real = choice == 'accept' if choice in ('accept', 'discard') else bool(form.is_real.data)
    comment = (form.comment.data or '').strip()
    if not is_real and not comment:
        return is_real, comment, 'Escribe por qué se descarta el paro.'
    return is_real, comment or 'Paro aceptado.', None


@line_stops_bp.route('/<int:id>/escalate', methods=['POST'])
@login_required
@role_required('line_leader', 'supervisor', 'manager', 'admin')
def escalate_action(id):
    """Botón «Notificar al siguiente nivel»: avisa ya al puesto superior de la jerarquía, sin esperar los minutos."""
    from app.services.line_stop_alerts import escalate_now
    stop = LineStop.query.get_or_404(id)
    if stop.status not in (LineStopStatus.PENDING, LineStopStatus.CONFIRMED):
        flash('El paro ya no está abierto.', 'warning')
        return redirect(url_for('line_stops.detail', id=id))
    if ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id:
        flash('No tiene permiso para escalar este paro', 'danger')
        return redirect(url_for('line_stops.detail', id=id))
    position, users = escalate_now(stop, current_user, (request.form.get('comment') or '').strip())
    if position is None:
        flash('Ya se avisó al nivel más alto de la jerarquía configurada.', 'info')
    elif not users:
        flash(f'No hay personas activas en el puesto «{position.name}» para este paro. '
              'Asígnalas en Paros de línea › Integrantes.', 'warning')
    else:
        flash(f'Se avisó a {position.name}: ' + ', '.join(u.username for u in users) + '.', 'success')
    return redirect(url_for('line_stops.detail', id=id))


# ================================
# ACCIONES
# ================================

@line_stops_bp.route('/<int:id>/cancel', methods=['POST'])
@login_required
def cancel_stop(id):
    """Cancela un paro pendiente (solo el líder que lo inició)"""
    stop = LineStop.query.get_or_404(id)

    if stop.status != LineStopStatus.PENDING:
        flash('Solo se puede cancelar un paro pendiente', 'warning')
        return redirect(url_for('line_stops.detail', id=id))

    if stop.started_by_id != current_user.id and ls_role(current_user) != 'admin':
        flash('No tienes permiso para cancelar este paro', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    stop.status = LineStopStatus.DISCARDED
    stop.total_duration_seconds = get_elapsed_seconds(stop)
    db.session.commit()
    add_history_entry(stop.id, current_user.id, ls_role(current_user), 'cancel', comment='Cancelado por el líder')
    flash('Paro cancelado correctamente', 'info')
    return redirect(url_for('line_stops.detail', id=stop.id))


@line_stops_bp.route('/<int:id>/work-order', methods=['POST'])
@login_required
@role_required('supervisor', 'manager', 'admin')
def create_work_order(id):
    """Genera la OT correctiva que atiende el paro (o liga una existente por su folio)."""
    from app.core.access import can
    from app.services.linked_orders import LinkError, link_line_stop, order_from_line_stop
    stop = LineStop.query.get_or_404(id)
    number = (request.form.get('work_order_number') or '').strip()
    if not number and not can(current_user, 'work_orders', 'crear'):
        flash('Tu perfil no puede crear órdenes de trabajo.', 'danger')
        return redirect(url_for('line_stops.detail', id=id))
    try:
        order = link_line_stop(stop, number, current_user) if number else order_from_line_stop(stop, current_user)
    except LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'warning')
        return redirect(url_for('line_stops.detail', id=id))
    flash(f'Paro ligado a la OT {order.number}.', 'success')
    return redirect(url_for('line_stops.detail', id=id))


@line_stops_bp.route('/<int:id>/supervisor-decision', methods=['POST'])
@login_required
@role_required('supervisor', 'manager', 'admin')
def supervisor_decision_action(id):
    """Procesa la decisión del supervisor"""
    stop = LineStop.query.get_or_404(id)

    if stop.status != LineStopStatus.PENDING:
        flash('Este evento ya fue procesado', 'warning')
        return redirect(url_for('line_stops.detail', id=id))

    # Verificar que el supervisor tiene autoridad sobre el área (gerencia y administración ven todas)
    if ls_role(current_user) == 'supervisor':
        area_ids = get_all_area_ids_for_supervisor(current_user.id)
        if stop.area_id not in area_ids:
            flash('No tiene permiso para decidir sobre este evento', 'danger')
            return redirect(url_for('line_stops.detail', id=id))

    form = SupervisorDecisionForm()
    if form.validate_on_submit():
        is_real, comment, error = _decision_from_form(form)
        if error:
            flash(error, 'warning')
            return redirect(url_for('line_stops.detail', id=id) + '#decision')
        try:
            supervisor_decision(
                line_stop_id=id,
                user_id=current_user.id,
                is_real=is_real,
                comment=comment
            )
            if is_real:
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
        is_real, comment, error = _decision_from_form(form)
        if error:
            flash(error, 'warning')
            return redirect(url_for('line_stops.detail', id=id) + '#decision')
        try:
            manager_decision(
                line_stop_id=id,
                user_id=current_user.id,
                is_real=is_real,
                comment=comment
            )
            if is_real:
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

    allowed_roles = ['line_leader', 'supervisor', 'manager', 'admin']
    if ls_role(current_user) not in allowed_roles:
        flash('No tiene permiso para finalizar este evento', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    if ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id:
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


# ================================
# SOFT DELETE (ELIMINAR PARO)
# ================================

@line_stops_bp.route('/<int:id>/soft-delete', methods=['POST'])
@login_required
@role_required('admin', 'supervisor', 'manager')
def soft_delete_stop(id):
    """Soft delete: marca el paro como descartado en lugar de eliminarlo físicamente"""
    stop = LineStop.query.get_or_404(id)

    # Verificar permisos
    if ls_role(current_user) not in ['admin', 'supervisor', 'manager']:
        flash('No tienes permiso para eliminar este paro', 'danger')
        return redirect(url_for('line_stops.list_stops'))

    # Verificar área (para supervisor)
    if ls_role(current_user) == 'supervisor':
        area_ids = get_all_area_ids_for_supervisor(current_user.id)
        if stop.area_id not in area_ids:
            flash('No tienes permiso para eliminar paros de otras áreas', 'danger')
            return redirect(url_for('line_stops.list_stops'))

    try:
        if stop.status != LineStopStatus.DISCARDED:
            stop.status = LineStopStatus.DISCARDED
            stop.total_duration_seconds = get_elapsed_seconds(stop)

        db.session.commit()

        add_history_entry(
            line_stop_id=stop.id,
            user_id=current_user.id,
            user_role=ls_role(current_user),
            action='soft_delete',
            comment='Eliminado por usuario'
        )

        # Decrementar contador de licencia
        LicenseService.decrement_count('line_stops')

        flash(f'Paro #{stop.id} eliminado correctamente', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al eliminar el paro: {str(e)}', 'danger')

    return redirect(url_for('line_stops.list_stops'))


@line_stops_bp.route('/<int:id>/pdf')
@login_required
def download_pdf(id):
    """Genera y descarga el PDF del reporte de paro de línea"""
    stop = LineStop.query.get_or_404(id)

    # Verificar permisos
    if ls_role(current_user) not in ['admin', 'manager']:
        if ls_role(current_user) == 'supervisor':
            area_ids = get_all_area_ids_for_supervisor(current_user.id)
            if stop.area_id not in area_ids:
                flash('No tiene permiso para ver este reporte', 'danger')
                return redirect(url_for('line_stops.list_stops'))
        elif ls_role(current_user) == 'line_leader' and stop.started_by_id != current_user.id:
            flash('No tiene permiso para ver este reporte', 'danger')
            return redirect(url_for('line_stops.list_stops'))

    template = PDFTemplate.get_by_key('line_stop_report')
    if not template:
        flash('Plantilla de reporte no encontrada', 'danger')
        return redirect(url_for('line_stops.detail', id=id))

    config = PDFTemplateConfig.get_or_create(template.id)
    company_name = Setting.get('company_name', 'Mi Empresa')
    company_logo = Setting.get('company_logo', '')

    pdf = PDFRegistry.get_generator('line_stop_report', config, company_name, company_logo)
    pdf.draw_report(stop, preview_mode=False)
    buffer = pdf.output_to_bytes()
    return send_file(buffer, as_attachment=True, download_name=f'paro_{stop.id}.pdf')


@line_stops_bp.route('/export/excel', methods=['GET', 'POST'])
@login_required
def export_excel():
    """Exporta el historial de paros de línea a Excel con filtros"""
    # Obtener filtros del request (POST desde el modal)
    status_filter = request.form.get('status', '')
    area_filter = request.form.get('area', '')
    date_from = request.form.get('date_from', '')
    date_to = request.form.get('date_to', '')

    # Construir query base según rol del usuario
    if ls_role(current_user) == 'admin':
        query = LineStop.query
    elif ls_role(current_user) == 'manager':
        query = LineStop.query
    elif ls_role(current_user) == 'supervisor':
        area_ids = get_all_area_ids_for_supervisor(current_user.id)
        if area_ids:
            query = LineStop.query.filter(LineStop.area_id.in_(area_ids))
        else:
            query = LineStop.query.filter_by(started_by_id=current_user.id)
    else:
        query = LineStop.query.filter_by(started_by_id=current_user.id)

    # Aplicar filtros
    if status_filter:
        try:
            status_enum = LineStopStatus(status_filter.upper())
            query = query.filter_by(status=status_enum)
        except ValueError:
            pass

    if area_filter:
        area_obj = Area.query.filter_by(name=area_filter, is_active=True).first()
        if area_obj:
            query = query.filter_by(area_id=area_obj.id)

    if date_from:
        try:
            date_from_obj = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(LineStop.started_at >= date_from_obj)
        except:
            pass

    if date_to:
        try:
            date_to_obj = datetime.strptime(date_to, '%Y-%m-%d')
            date_to_end = datetime(date_to_obj.year, date_to_obj.month, date_to_obj.day, 23, 59, 59)
            query = query.filter(LineStop.started_at <= date_to_end)
        except:
            pass

    stops = query.order_by(LineStop.started_at.desc()).all()

    # ========== VERIFICAR SI HAY DATOS ==========
    if not stops:
        flash('⚠️ No hay datos para exportar con los filtros seleccionados.', 'warning')
        return redirect(url_for('line_stops.list_stops'))

    # Crear libro de Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Paros de Línea"

    # Encabezados
    headers = [
        "ID", "Área", "Iniciado por", "Fecha inicio", "Duración (segundos)",
        "Duración (HH:MM:SS)", "Estado", "Comentario inicial",
        "Decisión Supervisor", "Comentario Supervisor", "Fecha decisión Supervisor",
        "Decisión Gerente", "Comentario Gerente", "Fecha decisión Gerente",
        "Resuelto por", "Fecha resolución", "Comentario resolución"
    ]

    # Estilos para encabezado
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="0d6efd", end_color="0d6efd", fill_type="solid")
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center')

    # Llenar datos
    for row_idx, stop in enumerate(stops, 2):
        dur_seconds = stop.total_duration_seconds or 0
        hours = dur_seconds // 3600
        minutes = (dur_seconds % 3600) // 60
        secs = dur_seconds % 60
        dur_formatted = f"{hours:02d}:{minutes:02d}:{secs:02d}"

        ws.cell(row=row_idx, column=1, value=stop.id)
        ws.cell(row=row_idx, column=2, value=stop.area)
        ws.cell(row=row_idx, column=3, value=stop.started_by.username if stop.started_by else '')
        ws.cell(row=row_idx, column=4, value=stop.started_at.strftime('%Y-%m-%d %H:%M:%S') if stop.started_at else '')
        ws.cell(row=row_idx, column=5, value=dur_seconds)
        ws.cell(row=row_idx, column=6, value=dur_formatted)
        ws.cell(row=row_idx, column=7, value=stop.status.value)
        ws.cell(row=row_idx, column=8, value=stop.initial_comment or '')
        ws.cell(row=row_idx, column=9,
                value='Confirmado' if stop.supervisor_decision else 'Descartado' if stop.supervisor_decision is not None else '')
        ws.cell(row=row_idx, column=10, value=stop.supervisor_comment or '')
        ws.cell(row=row_idx, column=11,
                value=stop.supervisor_decided_at.strftime('%Y-%m-%d %H:%M:%S') if stop.supervisor_decided_at else '')
        ws.cell(row=row_idx, column=12,
                value='Confirmado' if stop.manager_decision else 'Descartado' if stop.manager_decision is not None else '')
        ws.cell(row=row_idx, column=13, value=stop.manager_comment or '')
        ws.cell(row=row_idx, column=14,
                value=stop.manager_decided_at.strftime('%Y-%m-%d %H:%M:%S') if stop.manager_decided_at else '')
        ws.cell(row=row_idx, column=15, value=stop.resolved_by.username if stop.resolved_by else '')
        ws.cell(row=row_idx, column=16,
                value=stop.resolved_at.strftime('%Y-%m-%d %H:%M:%S') if stop.resolved_at else '')
        ws.cell(row=row_idx, column=17, value=stop.resolution_comment or '')

    # Ajustar anchos de columnas
    for col in range(1, len(headers) + 1):
        max_length = 0
        col_letter = openpyxl.utils.get_column_letter(col)
        for row in range(1, len(stops) + 2):
            cell_value = ws.cell(row=row, column=col).value
            if cell_value:
                max_length = max(max_length, len(str(cell_value)))
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[col_letter].width = adjusted_width

    # Guardar en memoria
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    # Mostrar mensaje de éxito con el número de registros
    flash(f'✅ Exportación exitosa. Se exportaron {len(stops)} registros.', 'success')

    # Nombre de archivo con fecha actual
    filename = f"paros_linea_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(output, as_attachment=True, download_name=filename,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ==============================================
# ALERTAS PERSONALIZADAS - CRUD
# ==============================================

@line_stops_bp.route('/alerts')
@login_required
def list_alerts():
    """Listado de alertas personalizadas."""
    from app.blueprints.line_stops.models import CustomAlert

    alerts = CustomAlert.query.order_by(CustomAlert.created_at.desc()).all()

    # Obtener descripción del ámbito para cada alerta
    from app.models.areas import Area

    alert_data = []
    for alert in alerts:
        scope_desc = ''
        if alert.scope_type == 'global':
            scope_desc = '🌐 Global'
        elif alert.scope_type == 'area':
            area = Area.query.get(alert.scope_id)
            scope_desc = f'🏭 {area.name if area else "Desconocida"}'

        alert_data.append({
            'alert': alert,
            'scope_desc': scope_desc,
            'recipient_count': alert.recipients.count()
        })

    return render_template('line_stops/alerts/list.html', alerts=alert_data)


@line_stops_bp.route('/alerts/create', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def create_alert():
    """Crear nueva alerta personalizada."""
    from app.blueprints.line_stops.models import CustomAlert, CustomAlertRecipient
    from app.models.areas import Area
    from app.models.user import User
    from .forms import CustomAlertForm

    form = CustomAlertForm()

    # ✅ Cargar opciones para los selects - ÁREAS
    form.area_id.choices = [
        (area.id, f'🏭 {area.name}') for area in Area.query.filter_by(is_active=True).order_by(Area.name).all()
    ]

    form.recipients.choices = [
        (user.id, f'{user.username} ({user.email})')
        for user in User.query.filter_by(is_active=True).order_by(User.username).all()
    ]

    if request.method == 'GET':
        form.area_id.data = None
        form.recipients.data = []

    if form.validate_on_submit():
        # 🔥 Guardar area_id como scope_id SOLO si el scope_type es 'area'
        scope_id_value = form.area_id.data if form.scope_type.data == 'area' else None

        alert = CustomAlert(
            name=form.name.data,
            description=form.description.data,

            # Campos de cantidad
            period_type=form.period_type.data,
            period_days=form.period_days.data if form.period_type.data == 'custom' else None,
            threshold=form.threshold.data,
            comparison=form.comparison.data,

            # Tipo de condición
            condition_type=form.condition_type.data,

            # Campos de tiempo
            time_threshold=form.time_threshold.data,
            time_comparison=form.time_comparison.data if form.time_comparison.data else '>=',
            time_period_type=form.time_period_type.data if form.time_period_type.data else 'daily',
            time_period_days=form.time_period_days.data if form.time_period_days.data else None,

            # Ámbito
            scope_type=form.scope_type.data,
            scope_id=scope_id_value,

            # Frecuencia de revisión            review_frequency_value=form.review_frequency_value.data,
            review_frequency_unit=form.review_frequency_unit.data,

            is_active=form.is_active.data == '1',
            created_by_id=current_user.id
        )
        db.session.add(alert)
        db.session.flush()

        # Guardar destinatarios
        for user_id in form.recipients.data:
            if user_id:
                recipient = CustomAlertRecipient(alert_id=alert.id, user_id=user_id)
                db.session.add(recipient)

        db.session.commit()
        flash('Alerta creada exitosamente.', 'success')
        return redirect(url_for('line_stops.list_alerts'))

    if form.errors:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f'Error en {field}: {error}', 'danger')

    return render_template('line_stops/alerts/create.html', form=form)


@line_stops_bp.route('/alerts/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_alert(id):
    """Editar alerta personalizada."""
    from app.blueprints.line_stops.models import CustomAlert, CustomAlertRecipient
    from app.models.areas import Area
    from app.models.user import User
    from .forms import CustomAlertForm
    from datetime import datetime

    alert = CustomAlert.query.get_or_404(id)
    form = CustomAlertForm(obj=alert)

    # ✅ Cargar opciones para los selects - ÁREAS
    form.area_id.choices = [
        (area.id, f'🏭 {area.name}') for area in Area.query.filter_by(is_active=True).order_by(Area.name).all()
    ]

    # ✅ Cargar opciones para destinatarios - USUARIOS ACTIVOS
    form.recipients.choices = [
        (user.id, f'{user.username} ({user.email})')
        for user in User.query.filter_by(is_active=True).order_by(User.username).all()
    ]

    # ============================================
    # GET: Cargar datos actuales en el formulario
    # ============================================
    if request.method == 'GET':
        # Cargar destinatarios actuales
        current_recipients = [r.user_id for r in alert.recipients.all()]
        form.recipients.data = current_recipients

        # Cargar el área seleccionada si existe
        if alert.scope_type == 'area' and alert.scope_id:
            form.area_id.data = alert.scope_id
        else:
            form.area_id.data = None

    # ============================================
    # POST: Procesar actualización
    # ============================================
    if form.validate_on_submit():
        # 🔥 Guardar area_id como scope_id SOLO si el scope_type es 'area'
        scope_id_value = form.area_id.data if form.scope_type.data == 'area' and form.area_id.data else None

        # Actualizar campos básicos
        alert.name = form.name.data
        alert.description = form.description.data
        alert.condition_type = form.condition_type.data

        # Frecuencia de revisión
        alert.review_frequency_value = form.review_frequency_value.data
        alert.review_frequency_unit = form.review_frequency_unit.data

        # Campos de cantidad
        alert.period_type = form.period_type.data
        alert.period_days = form.period_days.data if form.period_type.data == 'custom' else None
        alert.threshold = form.threshold.data
        alert.comparison = form.comparison.data

        # Campos de tiempo
        alert.time_period_type = form.time_period_type.data
        alert.time_period_days = form.time_period_days.data if form.time_period_type.data == 'custom' else None
        alert.time_threshold = form.time_threshold.data
        alert.time_comparison = form.time_comparison.data

        # Ámbito
        alert.scope_type = form.scope_type.data
        alert.scope_id = scope_id_value

        # Estado
        alert.is_active = (form.is_active.data == '1')
        alert.updated_at = datetime.utcnow()

        # ============================================
        # Actualizar destinatarios (eliminar y recrear)
        # ============================================
        # Eliminar destinatarios existentes
        CustomAlertRecipient.query.filter_by(alert_id=alert.id).delete()

        # Agregar nuevos destinatarios
        if form.recipients.data:
            for user_id in form.recipients.data:
                if user_id:  # Validar que no sea None o 0
                    recipient = CustomAlertRecipient(
                        alert_id=alert.id,
                        user_id=user_id
                    )
                    db.session.add(recipient)

        db.session.commit()
        flash(f'Alerta "{alert.name}" actualizada correctamente.', 'success')
        return redirect(url_for('line_stops.list_alerts'))

    # ============================================
    # Si hay errores de validación, mostrarlos
    # ============================================
    if form.errors:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f'Error en {field}: {error}', 'danger')

    return render_template('line_stops/alerts/edit.html', form=form, alert=alert)


@line_stops_bp.route('/alerts/<int:id>/toggle', methods=['POST'])
@login_required
@role_required('admin')
def toggle_alert(id):
    """Activar/desactivar alerta."""
    from app.blueprints.line_stops.models import CustomAlert

    alert = CustomAlert.query.get_or_404(id)
    alert.is_active = not alert.is_active
    db.session.commit()

    status = 'activada' if alert.is_active else 'desactivada'
    flash(f'Alerta {status} exitosamente.', 'success')
    return redirect(url_for('line_stops.list_alerts'))


@line_stops_bp.route('/alerts/<int:id>/delete', methods=['POST'])
@login_required
@role_required('admin')
def delete_alert(id):
    """Eliminar alerta."""
    from app.blueprints.line_stops.models import CustomAlert

    alert = CustomAlert.query.get_or_404(id)

    for recipient in alert.recipients.all():
        db.session.delete(recipient)

    db.session.delete(alert)
    db.session.commit()

    flash('Alerta eliminada exitosamente.', 'success')
    return redirect(url_for('line_stops.list_alerts'))


@line_stops_bp.route('/alerts/status')
@login_required
def alerts_status():
    """Devuelve el estado en tiempo real de todas las alertas personalizadas."""
    from app.blueprints.line_stops.models import CustomAlert
    from datetime import datetime

    alerts = CustomAlert.query.filter_by(is_active=True).all()

    data = []
    for alert in alerts:
        interval_seconds = alert.get_review_interval_seconds()

        if alert.last_evaluated_at:
            elapsed = (datetime.utcnow() - alert.last_evaluated_at).total_seconds()
            remaining = max(0, interval_seconds - elapsed)
        else:
            remaining = 0

        data.append({
            'id': alert.id,
            'name': alert.name,
            'remaining_seconds': int(remaining),
            'interval_seconds': interval_seconds,
            'last_check_status': alert.last_check_status,
            'last_check_message': alert.last_check_message or '',
            'last_evaluated_at': alert.last_evaluated_at.isoformat() if alert.last_evaluated_at else None
        })

    return jsonify(data)