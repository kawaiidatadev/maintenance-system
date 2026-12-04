"""Reservas de materiales por orden de trabajo y detección de faltantes.

* Reservar aparta existencias para una OT: el disponible = existencia − reservado.
* Consumir genera la salida de almacén (movimiento auditable) ligada a la OT.
* Liberar devuelve lo apartado sin mover existencias.
* Faltantes: lo reservado que ya no alcanza, y lo que piden los preventivos de los próximos días contra lo disponible.
"""
from datetime import datetime, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.spare_parts import spare_parts_bp

STATUSES = {'reservada': ('Reservada', 'info'), 'consumida': ('Consumida', 'success'), 'liberada': ('Liberada', 'secondary')}


class MaterialReservation(db.Model):
    __tablename__ = 'material_reservations'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False, index=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True, index=True)
    warehouse = db.Column(db.String(50), default='General')
    quantity = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(20), default='reservada', nullable=False, index=True)
    note = db.Column(db.String(200))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    closed_at = db.Column(db.DateTime)
    number = db.Column(db.String(20), index=True)      # folio RES-año-#### (v2.20)

    spare_part = db.relationship('SparePart')
    work_order = db.relationship('WorkOrder')


def stock_of(part_id):
    from app.blueprints.spare_parts.models import InventoryStock
    return sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=part_id))


def reserved_quantity(part_id, exclude_id=None):
    q = MaterialReservation.query.filter_by(spare_part_id=part_id, status='reservada')
    if exclude_id:
        q = q.filter(MaterialReservation.id != exclude_id)
    return sum(float(r.quantity) for r in q)


def available(part_id):
    return stock_of(part_id) - reserved_quantity(part_id)


def shortages_for_order(order):
    """Reservas de la OT que hoy no alcanzan (por orden de llegada: la reserva más antigua tiene preferencia)."""
    short = []
    for r in MaterialReservation.query.filter_by(work_order_id=order.id, status='reservada'):
        earlier = sum(float(x.quantity) for x in MaterialReservation.query.filter(
            MaterialReservation.spare_part_id == r.spare_part_id, MaterialReservation.status == 'reservada',
            MaterialReservation.id < r.id))
        free = stock_of(r.spare_part_id) - earlier
        if free < float(r.quantity):
            short.append((r, max(0.0, free)))
    return short


def upcoming_needs(days=14):
    """Material que piden los preventivos programados en los próximos días, contra lo disponible."""
    from app.blueprints.spare_parts.models import ActivitySparePart, SparePart
    from app.models.preventive_activity import PreventiveActivity
    from app.services.schedule_service import active_schedules_query
    from app.models.preventive_schedule import PreventiveSchedule
    limit = datetime.utcnow() + timedelta(days=days)
    need = {}
    for sch in active_schedules_query().filter(PreventiveSchedule.next_due_date <= limit):
        acts = PreventiveActivity.query.filter_by(group_id=sch.group_id, is_active=True).all()
        for link in ActivitySparePart.query.filter(ActivitySparePart.preventive_activity_id.in_([a.id for a in acts] or [0])):
            row = need.setdefault(link.spare_part_id, {'qty': 0.0, 'uses': []})
            row['qty'] += float(link.quantity_required or 0)
            row['uses'].append(f'{sch.equipment.code if sch.equipment else "?"} ({sch.next_due_date:%d/%m})')
    out = []
    for part_id, row in need.items():
        part = db.session.get(SparePart, part_id)
        free = available(part_id)
        out.append({'part': part, 'need': row['qty'], 'available': free, 'missing': max(0.0, row['qty'] - free), 'uses': row['uses']})
    return sorted(out, key=lambda r: (-r['missing'], r['part'].code if r['part'] else ''))


@spare_parts_bp.route('/reservas/orden/<int:order_id>', methods=['POST'])
@login_required
def reservation_create(order_id):
    from app.models.work_order import WorkOrder
    from app.blueprints.spare_parts.models import SparePart
    from app.core.access import audit
    if not current_user.can('spare_parts', 'crear') and not current_user.can('work_orders', 'editar'):
        abort(403)
    order = WorkOrder.query.get_or_404(order_id)
    part = SparePart.query.get_or_404(request.form.get('spare_part_id', type=int) or 0)
    try:
        qty = float(request.form.get('quantity') or 0)
    except ValueError:
        qty = 0
    if qty <= 0:
        flash('La cantidad debe ser mayor que cero.', 'danger')
        return redirect(url_for('work_orders.view_order', id=order.id))
    if order.status in ('closed', 'cancelled'):
        flash('La orden ya está cerrada.', 'danger')
        return redirect(url_for('work_orders.view_order', id=order.id))
    free = available(part.id)
    db.session.add(MaterialReservation(spare_part_id=part.id, work_order_id=order.id, quantity=qty,
                                       note=(request.form.get('note') or '')[:200] or None, created_by_id=current_user.id))
    db.session.commit()
    audit('spare_parts', 'Reserva de material', f'{part.code} × {qty:g} para {order.number}')
    if free < qty:
        flash(f'Reservado, pero faltan {qty - max(free, 0):g} {part.unit or ""}: sólo hay {max(free, 0):g} disponibles. '
              'La orden queda marcada «Espera refacción».', 'warning')
    else:
        flash(f'Reservado: {part.code} × {qty:g}.', 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))


@spare_parts_bp.route('/reservas/<int:reservation_id>/<action>', methods=['POST'])
@login_required
def reservation_close(reservation_id, action):
    from app.core.access import audit
    from app.blueprints.spare_parts.services import register_movement
    r = MaterialReservation.query.get_or_404(reservation_id)
    if action not in ('consumir', 'liberar') or r.status != 'reservada':
        abort(400)
    if not current_user.can('spare_parts', 'editar') and not current_user.can('work_orders', 'editar'):
        abort(403)
    if action == 'consumir' and r.spare_part.is_emergency and request.form.get('confirm_emergency') != '1':
        flash(f'{r.spare_part.code} es una refacción de emergencia ({r.spare_part.emergency_label}): confirma que revisaste '
              'su condición antes de consumirla.', 'warning')
        return redirect(request.referrer or url_for('spare_parts.shortages'))
    if action == 'consumir':
        ok = register_movement(spare_part_id=r.spare_part_id, quantity=float(r.quantity), movement_type='out', warehouse=r.warehouse or 'General',
                               reference=r.work_order.number if r.work_order else f'RES-{r.id}',
                               description=f'Consumo de reserva {r.id}', performed_by_id=current_user.id)
        if not ok:
            flash('No hay existencias suficientes en el almacén para registrar la salida.', 'danger')
            return redirect(request.referrer or url_for('spare_parts.shortages'))
        r.status = 'consumida'
    else:
        r.status = 'liberada'
    r.closed_at = datetime.utcnow()
    db.session.commit()
    audit('spare_parts', f'Reserva {STATUSES[r.status][0].lower()}', f'{r.spare_part.code} × {float(r.quantity):g}')
    flash(f'Reserva {STATUSES[r.status][0].lower()}.', 'success')
    return redirect(request.referrer or url_for('spare_parts.shortages'))


@spare_parts_bp.route('/faltantes')
@login_required
def shortages():
    if not current_user.can('spare_parts', 'ver'):
        abort(403)
    days = max(1, min(request.args.get('dias', 14, type=int), 180))
    open_res = MaterialReservation.query.filter_by(status='reservada').order_by(MaterialReservation.id).all()
    from app.models.work_order import WorkOrder
    short_orders = []
    for order in {r.work_order for r in open_res if r.work_order}:
        for r, free in shortages_for_order(order):
            short_orders.append({'r': r, 'free': free})
    return render_template('spare_parts/shortages.html', needs=upcoming_needs(days), days=days, reservations=open_res,
                           short_orders=short_orders, statuses=STATUSES)
