# app/blueprints/spare_parts/services.py
from app.blueprints.spare_parts.models import StockAlert
from app.models.notification_rule import NotificationRule
from app.notifications_helper import create_notification
from datetime import datetime
from flask import url_for
from app import db
from app.blueprints.spare_parts.models import SparePart, InventoryStock, SparePartMovement
from flask_login import current_user
from app.email_dispatcher import send_email_with_attachment_to_multiple
from flask import url_for

def get_or_create_stock(spare_part_id, warehouse='General'):
    """Obtiene el stock para una refacción en un almacén específico. Evita duplicados."""
    stock = InventoryStock.query.filter_by(spare_part_id=spare_part_id, warehouse=warehouse).first()
    if not stock:
        # Buscar cualquier stock existente de esa refacción (para no duplicar)
        existing = InventoryStock.query.filter_by(spare_part_id=spare_part_id).first()
        if existing:
            # Si ya existe en otro almacén, no crear uno nuevo
            return existing
        stock = InventoryStock(spare_part_id=spare_part_id, warehouse=warehouse, current_stock=0)
        db.session.add(stock)
        db.session.commit()
    return stock

def update_stock_after_movement(spare_part_id, quantity, movement_type, warehouse='General'):
    """
    Actualiza el stock actual después de un movimiento.
    Retorna True si se pudo actualizar, False si hay stock insuficiente.
    """
    from decimal import Decimal
    quantity = Decimal(str(quantity))
    if quantity <= 0:
        return True

    stock = get_or_create_stock(spare_part_id, warehouse)
    stock.current_stock = Decimal(str(stock.current_stock or 0))

    if movement_type == 'in':
        stock.current_stock += quantity
        db.session.commit()
        return True
    else:  # 'out'
        if stock.current_stock < quantity:
            print(f"❌ Stock insuficiente para {spare_part_id}: requiere {quantity}, disponible {stock.current_stock}")
            return False
        stock.current_stock -= quantity
        db.session.commit()
        return True


def register_movement(spare_part_id, quantity, movement_type, warehouse, reference, description,
                      performed_by_id, work_order_id=None, preventive_execution_log_id=None):
    """
    Registra un movimiento (entrada o salida) y actualiza el stock.
    Retorna True si se registró correctamente, False si falla (stock insuficiente).
    """

    if quantity <= 0:
        return True

    # Para salidas, validar stock disponible ANTES de crear el movimiento
    if movement_type == 'out':
        from decimal import Decimal
        stock = get_or_create_stock(spare_part_id, warehouse)
        if Decimal(str(stock.current_stock or 0)) < Decimal(str(quantity)):
            return False

    part = SparePart.query.get(spare_part_id) if movement_type == 'out' else None
    if part is not None and part.is_emergency:
        tag = f'[EMERGENCIA · {part.emergency_label}] Uso temporal: programar reemplazo definitivo.'
        description = f'{tag} {description or ""}'.strip()

    part = SparePart.query.get(spare_part_id) if movement_type == 'out' else None
    if part is not None and part.is_emergency:
        tag = f'[EMERGENCIA · {part.emergency_label}] Uso temporal: programar reemplazo definitivo.'
        description = f'{tag} {description or ""}'.strip()

    # Crear movimiento
    movement = SparePartMovement(
        spare_part_id=spare_part_id,
        warehouse=warehouse,
        movement_type=movement_type,
        quantity=quantity,
        reference_number=reference,
        description=description,
        performed_by_id=performed_by_id,
        work_order_id=work_order_id,
        preventive_execution_log_id=preventive_execution_log_id
    )
    db.session.add(movement)

    # Actualizar stock
    success = update_stock_after_movement(spare_part_id, quantity, movement_type, warehouse)
    if not success:
        db.session.rollback()
        return False
    if part is not None and part.is_emergency:
        _notify_emergency_use(part, quantity, reference, work_order_id, performed_by_id)
    return True


def _notify_emergency_use(part, quantity, reference, work_order_id, performed_by_id):
    """Usar una refacción de emergencia deja pendiente el reemplazo definitivo: se avisa a quien administra el
    almacén y a quien creó la OT (un solo aviso por uso)."""
    try:
        from app.models.user import User
        from app.notifications_helper import create_notification
        targets = {u.id for u in User.query.filter_by(role='admin', is_active=True).limit(5)}
        if work_order_id:
            from app.models.work_order import WorkOrder
            wo = WorkOrder.query.get(work_order_id)
            if wo and wo.created_by_id:
                targets.add(wo.created_by_id)
        targets.discard(performed_by_id)
        for uid in targets:
            create_notification(user_id=uid, title='Se usó una refacción de emergencia',
                                message=f'{part.code} · {part.name} ({part.emergency_label}) × {quantity:g} en {reference or "salida de almacén"}. '
                                        'Es de uso temporal: programa su reemplazo con una pieza en buen estado.',
                                event_type='emergency_part_used', related_id=work_order_id)
    except Exception:   # noqa: BLE001 - el aviso nunca impide registrar la salida
        pass


def emergency_used_in_order(order):
    """Refacciones de emergencia consumidas en una OT (para el aviso de reemplazo definitivo)."""
    if not order or not getattr(order, 'id', None):
        return []
    rows = (db.session.query(SparePart, db.func.sum(SparePartMovement.quantity))
            .join(SparePartMovement, SparePartMovement.spare_part_id == SparePart.id)
            .filter(SparePartMovement.work_order_id == order.id, SparePartMovement.movement_type == 'out',
                    SparePart.is_emergency.is_(True))
            .group_by(SparePart.id).all())
    return [(p, float(q or 0)) for p, q in rows]


def consume_spare_part(spare_part_id, quantity, warehouse, reference, preventive_execution_log_id=None,
                       work_order_id=None, performed_by_id=None):
    """
    Registra un consumo (movimiento 'out') para mantenimiento preventivo o correctivo.
    Retorna True si se registró correctamente, False si hay stock insuficiente.
    """
    return register_movement(
        spare_part_id=spare_part_id,
        quantity=quantity,
        movement_type='out',
        warehouse=warehouse,
        reference=reference,
        description=f"Consumo en mantenimiento: {reference}",
        performed_by_id=performed_by_id,
        preventive_execution_log_id=preventive_execution_log_id,
        work_order_id=work_order_id
    )


def add_stock(spare_part_id, quantity, warehouse, reference, description, performed_by_id):
    """
    Registra una entrada de stock (compra, devolución, etc.)
    """
    return register_movement(
        spare_part_id=spare_part_id,
        quantity=quantity,
        movement_type='in',
        warehouse=warehouse,
        reference=reference,
        description=description,
        performed_by_id=performed_by_id
    )


# ============================================================
# 🔥 5.2. MODIFICAR check_stock_availability()
# ============================================================
def check_stock_availability(spare_part_id, quantity, warehouse=None):
    """
    Verifica si hay suficiente stock disponible.
    Si la refacción es de emergencia, siempre retorna True (disponible).
    Si no se especifica warehouse, busca cualquier almacén.
    Retorna (disponible, stock_actual)
    """
    # 🔥 Verificar si es refacción de emergencia
    spare = SparePart.query.get(spare_part_id)
    if spare and spare.is_emergency:
        # Las emergencias siempre disponibles (no se controla stock)
        print(f"🔧 Refacción {spare.code} es de emergencia - siempre disponible")
        return True, 999  # Valor simbólico para indicar disponibilidad

    if warehouse:
        stock = InventoryStock.query.filter_by(spare_part_id=spare_part_id, warehouse=warehouse).first()
        if not stock:
            return False, 0
        return float(stock.current_stock or 0) >= float(quantity), float(stock.current_stock or 0)

    # Sin almacén: disponibilidad total sumando todos los almacenes
    total = sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=spare_part_id).all())
    return total >= float(quantity), total


# ============================================================
# 🔥 5.1. MODIFICAR check_stock_alerts() - VERSIÓN CORREGIDA
# ============================================================
def check_stock_alerts():
    """
    Verifica todos los stocks y genera alertas no resueltas.
    IGNORA refacciones marcadas como emergencia (is_emergency = True).
    Ahora evalúa el stock TOTAL por refacción, no por almacén individual.
    También envía notificaciones internas y correos según las reglas configuradas.
    """
    from app.models.user import User
    from app.email_dispatcher import get_recipients_for_rule, send_email_with_attachment_to_multiple
    from sqlalchemy import func

    # 🔥 Agrupar por spare_part_id y sumar current_stock
    stocks = db.session.query(
        InventoryStock.spare_part_id,
        func.sum(InventoryStock.current_stock).label('total_stock'),
        func.min(InventoryStock.minimum_stock).label('min_stock'),
        func.min(InventoryStock.reorder_point).label('reorder_point')
    ).join(SparePart).filter(
        SparePart.is_emergency == False
    ).group_by(InventoryStock.spare_part_id).all()

    for row in stocks:
        spare_part_id = row.spare_part_id
        total_stock = float(row.total_stock) if row.total_stock else 0
        min_stock = float(row.min_stock) if row.min_stock else 0
        reorder_point = float(row.reorder_point) if row.reorder_point else 0

        alert_type = None
        event_type = None

        if total_stock <= min_stock:
            alert_type = 'low_stock'
            event_type = 'inventory_low_stock'
        elif total_stock <= reorder_point:
            alert_type = 'reorder'
            event_type = 'inventory_reorder_point'

        if alert_type and event_type:
            # Verificar si ya hay alerta sin resolver para esta refacción (sin almacén específico)
            existing = StockAlert.query.filter_by(
                spare_part_id=spare_part_id,
                warehouse=None,  # Alerta sin almacén específico
                alert_type=alert_type,
                resolved_at=None
            ).first()

            if not existing:
                # Crear alerta en la tabla stock_alerts (sin asociar a un almacén específico)
                alert = StockAlert(
                    spare_part_id=spare_part_id,
                    warehouse=None,  # Alerta general por refacción
                    alert_type=alert_type
                )
                db.session.add(alert)
                db.session.commit()

                # Obtener la regla de notificación correspondiente
                rule = NotificationRule.query.filter_by(event_type=event_type, is_active=True).first()

                if rule:
                    # Obtener destinatarios según configuración de la regla
                    recipients = get_recipients_for_rule(rule, include_central=True)

                    if recipients:
                        spare_part = SparePart.query.get(spare_part_id)
                        if not spare_part:
                            continue

                        title = f"⚠️ {rule.name}: {spare_part.code}"
                        message = f"Stock total: {total_stock} {spare_part.unit}. "

                        if alert_type == 'low_stock':
                            message += f"Por debajo del mínimo ({min_stock} {spare_part.unit})."
                        else:
                            message += f"Punto de pedido alcanzado ({reorder_point} {spare_part.unit})."

                        # ============================================
                        # NOTIFICACIONES INTERNAS (campanario)
                        # ============================================
                        for email in recipients:
                            user = User.query.filter_by(email=email).first()
                            if user:
                                create_notification(
                                    user_id=user.id,
                                    title=title,
                                    message=message,
                                    event_type=event_type,
                                    related_id=spare_part_id,
                                    link=url_for('spare_parts.inventory', _external=True)
                                )

                        # ============================================
                        # ENVÍO DE CORREO (un solo correo a todos los destinatarios)
                        # ============================================
                        context = {
                            'spare_part_code': spare_part.code,
                            'spare_part_name': spare_part.name,
                            'current_stock': total_stock,
                            'minimum_stock': min_stock,
                            'reorder_point': reorder_point,
                            'unit': spare_part.unit,
                            'warehouse': 'Todos los almacenes',
                            'link': url_for('spare_parts.inventory', _external=True)
                        }

                        template = f'email/{event_type}.html'

                        send_email_with_attachment_to_multiple(
                            to_emails=recipients,
                            subject=title,
                            template=template,
                            context=context,
                            attachment_path=None,
                            attachment_name=None
                        )

                        print(f"📧 Notificaciones enviadas para {spare_part.code} - {rule.name} (stock total: {total_stock})")

        else:
            # Si ya no hay condición de alerta, resolver alertas pendientes de esta refacción
            pending = StockAlert.query.filter_by(
                spare_part_id=spare_part_id,
                warehouse=None,
                resolved_at=None
            ).all()

            for alert in pending:
                alert.resolved_at = datetime.utcnow()

            if pending:
                db.session.commit()


# ============================================================
# 🔥 2. CORREGIR transfer_stock para copiar ubicación
# ============================================================
def transfer_stock(spare_part_id, from_warehouse, to_warehouse, quantity, performed_by_id, comment='', destination_location=None):
    """
    Transfiere stock de un almacén a otro.
    AHORA busca por la combinación EXACTA de warehouse + location_shelf.
    """
    try:
        from_stock = InventoryStock.query.filter_by(
            spare_part_id=spare_part_id,
            warehouse=from_warehouse
        ).first()
        if not from_stock or from_stock.current_stock < quantity:
            return False, f'Stock insuficiente en {from_warehouse}'

        # Determinar la ubicación destino
        if destination_location:
            target_location = destination_location
        else:
            target_location = from_stock.location_shelf

        print(f"🔍 Transferencia: destino_location='{destination_location}', target_location='{target_location}'")

        # 🔥 BUSCAR POR COMBINACIÓN EXACTA (warehouse + location_shelf)
        to_stock = InventoryStock.query.filter_by(
            spare_part_id=spare_part_id,
            warehouse=to_warehouse,
            location_shelf=target_location
        ).first()

        if not to_stock:
            print(f"🔍 Creando nuevo stock en {to_warehouse} > {target_location}")
            # Crear nuevo stock en la ubicación destino exacta
            to_stock = InventoryStock(
                spare_part_id=spare_part_id,
                warehouse=to_warehouse,
                current_stock=0,
                location_shelf=target_location,
                minimum_stock=from_stock.minimum_stock or 0,
                maximum_stock=from_stock.maximum_stock or 0,
                reorder_point=from_stock.reorder_point or 0
            )
            db.session.add(to_stock)
        else:
            print(f"🔍 Stock existente en {to_warehouse} > {target_location}")

        # Transferir
        from_stock.current_stock -= quantity
        to_stock.current_stock += quantity

        # Descripción con comentario
        desc_out = f'Transferencia interna de {quantity} unidades a {to_warehouse}'
        desc_in = f'Transferencia interna de {quantity} unidades desde {from_warehouse}'
        if comment:
            desc_out += f' Motivo: {comment}'
            desc_in += f' Motivo: {comment}'

        movement_out = SparePartMovement(
            spare_part_id=spare_part_id,
            warehouse=from_warehouse,
            movement_type='out',
            quantity=quantity,
            reference_number=f'Transferencia a {to_warehouse}',
            description=desc_out,
            performed_by_id=performed_by_id
        )
        movement_in = SparePartMovement(
            spare_part_id=spare_part_id,
            warehouse=to_warehouse,
            movement_type='in',
            quantity=quantity,
            reference_number=f'Transferencia desde {from_warehouse}',
            description=desc_in,
            performed_by_id=performed_by_id
        )

        db.session.add(movement_out)
        db.session.add(movement_in)
        db.session.commit()

        return True, f'Transferidos {quantity} unidades de {from_warehouse} a {to_warehouse} (ubicación: {target_location})'
    except Exception as e:
        db.session.rollback()
        print(f"Error en transfer_stock: {e}")
        return False, f'Error al transferir: {str(e)}'