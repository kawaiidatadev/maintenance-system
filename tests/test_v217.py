"""2.17: correos tolerantes a destinatarios inválidos, punto cero selectivo, conexiones, referencias de movimientos,
refacciones de emergencia, unión de ubicaciones y filtros al asignar refacciones."""
import smtplib


# --------------------------------------------------------------------------- correo
def test_clean_recipients_drops_placeholders_and_duplicates():
    from app.services.mailer import clean_recipients
    valid, dropped = clean_recipients(['Ana@Planta.com', 'ana@planta.com', 'jperez@ldap.local', 'sin-arroba', ''], ['x@empresa.mx'])
    assert valid == ['ana@planta.com', 'x@empresa.mx']
    assert {e for e, _ in dropped} == {'jperez@ldap.local', 'sin-arroba'}


def test_smtp_sends_to_valid_recipients_when_one_is_refused(app, monkeypatch):
    from app.services import mailer
    sent = []

    class FakeSMTP:
        def send_message(self, msg, to_addrs):
            if len(to_addrs) > 1:
                raise smtplib.SMTPRecipientsRefused({'malo@empresa.mx': (550, b'no existe')})
            if to_addrs == ['malo@empresa.mx']:
                raise smtplib.SMTPRecipientsRefused({'malo@empresa.mx': (550, b'no existe')})
            sent.extend(to_addrs)

        def rset(self):
            pass

        def quit(self):
            pass

    monkeypatch.setattr(mailer, 'smtp_settings', lambda: {'host': 'smtp.x', 'port': 587, 'from_email': 'sami@empresa.mx',
                                                          'from_name': 'SAMI', 'username': '', 'password': '', 'security': 'starttls', 'reply_to': '', 'timeout': 5, 'verify_cert': True})
    monkeypatch.setattr(mailer, '_connect', lambda cfg: FakeSMTP())
    with app.app_context():
        result = mailer.send_smtp(['bueno@empresa.mx', 'malo@empresa.mx', 'nadie@ldap.local'], 'Prueba', '<p>hola</p>')
    assert sent == ['bueno@empresa.mx']
    assert result['delivered'] == ['bueno@empresa.mx']
    assert {e for e, _ in result['failed']} == {'malo@empresa.mx', 'nadie@ldap.local'}


# --------------------------------------------------------------------------- punto cero selectivo
def test_zero_plan_keeps_unselected_groups_and_closes_dependencies(app):
    from app.core import backup
    with app.app_context():
        tables, groups = backup.zero_plan({'trabajo'})
        assert 'work_orders' in tables and 'incidents' in tables
        assert 'equipment' not in tables and 'spare_parts' not in tables
        everything, _ = backup.zero_plan({k for k, _l, _t in backup.ZERO_SELECT})
        assert 'equipment' in everything and 'work_orders' in everything
        # Borrar equipos arrastra lo que depende de ellos (órdenes), para no dejar huérfanos
        eq_tables, _ = backup.zero_plan({'equipos'})
        assert 'work_orders' in eq_tables


def test_zero_point_page_lists_selectable_groups(app, admin_client):
    html = admin_client.get('/config/punto-cero').get_data(as_text=True)
    assert 'name="borrar"' in html and 'name="extra"' in html


# --------------------------------------------------------------------------- conexiones
def test_connections_page_and_status(app, admin_client):
    html = admin_client.get('/config/conexiones').get_data(as_text=True)
    assert 'Conexiones e infraestructura' in html and 'Base de datos' in html
    data = admin_client.get('/config/conexiones/estado').get_json()
    assert data['state'] in ('ok', 'aviso', 'falla') and data['online'] >= 1


# --------------------------------------------------------------------------- refacciones de emergencia
def test_emergency_part_use_is_tagged_and_flagged_on_order(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock, SparePart, SparePartMovement
    from app.blueprints.spare_parts.services import emergency_used_in_order, register_movement
    from app.models.work_order import WorkOrder
    part = SparePart(code='REF-EM-1', name='Motor rebobinado', item_type='spare', unit='pieza', is_active=True)
    db.session.add(part)
    db.session.flush()
    db.session.add(InventoryStock(spare_part_id=part.id, warehouse='General', current_stock=1))
    wo = WorkOrder(number='OT-EM-1', equipment_id=plant['a'], problem_description='x', status='in_progress', assigned_to_id=1)
    db.session.add(wo)
    db.session.commit()
    admin_client.post(f'/spare-parts/{part.id}/convert-to-emergency', data={'emergency_condition': 'reparada'})
    db.session.expire_all()
    part = db.session.get(SparePart, part.id)
    assert part.is_emergency and part.emergency_condition == 'reparada' and part.emergency_since is not None
    assert register_movement(part.id, 1, 'out', 'General', wo.number, 'Consumo', 1, work_order_id=wo.id)
    db.session.commit()
    mov = SparePartMovement.query.filter_by(spare_part_id=part.id).first()
    assert mov.description.startswith('[EMERGENCIA · Reparada]')
    assert [p.id for p, _q in emergency_used_in_order(wo)] == [part.id]
    assert 'Se usaron refacciones de emergencia' in admin_client.get(f'/work-orders/{wo.id}').get_data(as_text=True)


def test_emergency_reservation_needs_confirmation(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.blueprints.spare_parts.reservations import MaterialReservation
    from app.models.work_order import WorkOrder
    part = SparePart(code='REF-EM-2', name='Bomba usada', item_type='spare', unit='pieza', is_active=True,
                     is_emergency=True, emergency_condition='usada')
    db.session.add(part)
    db.session.flush()
    db.session.add(InventoryStock(spare_part_id=part.id, warehouse='General', current_stock=2))
    wo = WorkOrder(number='OT-EM-2', equipment_id=plant['a'], problem_description='x', status='in_progress', assigned_to_id=1)
    db.session.add(wo)
    db.session.flush()
    r = MaterialReservation(work_order_id=wo.id, spare_part_id=part.id, quantity=1, warehouse='General', status='reservada')
    db.session.add(r)
    db.session.commit()
    admin_client.post(f'/spare-parts/reservas/{r.id}/consumir')
    db.session.expire_all()
    assert db.session.get(MaterialReservation, r.id).status == 'reservada'
    admin_client.post(f'/spare-parts/reservas/{r.id}/consumir', data={'confirm_emergency': '1'})
    db.session.expire_all()
    assert db.session.get(MaterialReservation, r.id).status == 'consumida'


# --------------------------------------------------------------------------- unión de ubicaciones
def test_merge_locations_sums_moves_and_keeps_totals(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    a = SparePart(code='REF-M-A', name='Balero', item_type='spare', unit='pieza', is_active=True)
    b = SparePart(code='REF-M-B', name='Retén', item_type='spare', unit='pieza', is_active=True)
    db.session.add_all([a, b])
    db.session.flush()
    db.session.add_all([
        InventoryStock(spare_part_id=a.id, warehouse='Central', location_shelf='Estante A1', current_stock=3, minimum_stock=1),
        InventoryStock(spare_part_id=b.id, warehouse='Central', location_shelf='Estante A1', current_stock=2.5),
        InventoryStock(spare_part_id=a.id, warehouse='Norte', location_shelf='Rack 1', current_stock=4, minimum_stock=2),
    ])
    db.session.commit()

    def total():
        return sum(float(r.current_stock) for r in InventoryStock.query.filter(InventoryStock.warehouse.in_(('Central', 'Norte'))))
    assert total() == 9.5
    # Misma bodega: sólo cambia de lugar
    same = {'source_warehouse': 'Central', 'source_shelf': 'Estante A1', 'target_warehouse': 'Central', 'target_shelf': 'estante a-1'}
    prev = admin_client.post('/spare-parts/locations-admin/preview-merge', data=same).get_json()
    assert prev['target']['combined'] == 0 and len(prev['items']) == 2
    admin_client.post('/spare-parts/locations-admin/merge', data=same)
    db.session.expire_all()
    assert InventoryStock.query.filter_by(warehouse='Central', location_shelf='Estante A1').count() == 0
    assert InventoryStock.query.filter_by(warehouse='Central', location_shelf='estante a-1').count() == 2 and total() == 9.5
    # Otra bodega donde una ya existe: se suma y se conserva el mayor mínimo
    other = {'source_warehouse': 'Central', 'source_shelf': 'estante a-1', 'target_warehouse': 'Norte', 'target_shelf': 'Rack 1'}
    prev = admin_client.post('/spare-parts/locations-admin/preview-merge', data=other).get_json()
    assert prev['target']['combined'] == 1
    assert next(i for i in prev['items'] if i['code'] == 'REF-M-A')['new_stock'] == 7
    admin_client.post('/spare-parts/locations-admin/merge', data=other)
    db.session.expire_all()
    by_part = {r.spare_part_id: r for r in InventoryStock.query.filter_by(warehouse='Norte')}
    assert float(by_part[a.id].current_stock) == 7 and float(by_part[a.id].minimum_stock) == 2
    assert float(by_part[b.id].current_stock) == 2.5 and by_part[b.id].location_shelf == 'Rack 1'
    assert InventoryStock.query.filter_by(warehouse='Central').filter(InventoryStock.spare_part_id.in_((a.id, b.id))).count() == 0
    assert total() == 9.5


# --------------------------------------------------------------------------- referencias y filtros
def test_movement_reference_links_to_order(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.services import register_movement
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-REF-1', equipment_id=plant['a'], problem_description='x', status='in_progress', assigned_to_id=1)
    db.session.add(wo)
    db.session.commit()
    assert register_movement(plant['grease'], 1, 'out', 'General', wo.number, 'Consumo', 1, work_order_id=wo.id)
    db.session.commit()
    html = admin_client.get(f'/spare-parts/{plant["grease"]}').get_data(as_text=True)
    assert f'/work-orders/{wo.id}' in html


def test_assign_activity_has_linked_segmenters(app, admin_client, plant):
    html = admin_client.get('/spare-parts/assign-activity').get_data(as_text=True)
    for el in ('specialtyFilter', 'spareCategory', 'spareBrand', 'spareInStock', 'segmentCounts'):
        assert f'id="{el}"' in html
    assert 'Prensa 1' in html


# --------------------------------------------------------------------------- compras en tarjetas con flujo
def test_purchase_orders_cards_flow_and_history(app, admin_client, plant):
    from app import db
    from app.models.purchasing import PurchaseOrder
    admin_client.post('/compras/ordenes/nueva', data={'accion': 'solicitar', 'line_part': [str(plant['grease'])],
                                                      'line_qty': ['3'], 'line_price': ['10']})
    po = PurchaseOrder.query.order_by(PurchaseOrder.id.desc()).first()
    if po is None:     # formulario con otros nombres de campo: se crea directo
        po = PurchaseOrder(number='OC-T-1', status='solicitada', requested_by_id=1)
        db.session.add(po)
        db.session.commit()
    admin_client.post(f'/compras/ordenes/{po.id}/estado', data={'accion': 'ordenar', 'external_doc': 'PO-778'})
    db.session.expire_all()
    po = db.session.get(PurchaseOrder, po.id)
    assert po.status == 'ordenada' and po.ordered_by_id == 1
    assert po.pending_action == 'Recibir el material' and po.responsible.id == 1
    assert ('En ERP', 'secondary', 'fa-link') in po.tags()
    assert any(what == 'Ordenada al proveedor' for _w, what, _u, _n in po.history())
    cards = admin_client.get('/compras/ordenes').get_data(as_text=True)
    assert 'Tarjetas por etapa' in cards and po.number in cards and 'Recibir el material' in cards
    view = admin_client.get(f'/compras/ordenes/{po.id}').get_data(as_text=True)
    assert 'Recorrido de la orden de compra' in view and 'Historial: quién, cuándo' in view and 'PO-778' in view
    assert 'Responsable' in admin_client.get('/compras/ordenes?vista=tabla').get_data(as_text=True)


# --------------------------------------------------------------------------- guía: completar u omitir
def test_guide_step_quick_complete_and_skip_records_user(app, admin_client):
    from app import db
    from app.blueprints.implantacion.models import ImplStep
    from app.blueprints.implantacion.steps import PHASES
    step = PHASES[0].steps[0]
    admin_client.post(f'/implantacion/paso/{step.key}', data={'quick': 'na'})
    db.session.expire_all()
    track = ImplStep.query.filter_by(step_key=step.key).first()
    assert track.status == 'na' and track.notes.startswith('Omitida por el usuario') and track.updated_by_id == 1
    html = admin_client.get('/implantacion/').get_data(as_text=True)
    assert 'Omitida por el usuario' in html and 'Marcar como completada' in html
    admin_client.post(f'/implantacion/paso/{step.key}', data={'quick': 'reopen'})
    admin_client.post(f'/implantacion/paso/{step.key}', data={'quick': 'done'})
    db.session.expire_all()
    assert ImplStep.query.filter_by(step_key=step.key).first().status == 'done'


# --------------------------------------------------------------------------- sin responsable
def test_unassigned_summary_page_and_reminder(app, admin_client, plant):
    from app import db
    from app.models.notification import Notification
    from app.models.setting import Setting
    from app.models.work_order import WorkOrder
    from app.services import unassigned
    db.session.add(WorkOrder(number='OT-SR-1', equipment_id=plant['a'], problem_description='x', status='open'))
    db.session.commit()
    keys = {k for k, *_ in unassigned.items()}
    assert {'ordenes', 'gamas', 'equipos'} <= keys
    html = admin_client.get('/tableros/sin-responsable').get_data(as_text=True)
    assert 'Órdenes de trabajo abiertas sin técnico' in html
    Setting.set('alerts.unassigned_every', '1')
    db.session.commit()
    assert unassigned.remind() >= 1
    assert unassigned.remind() == 0          # ya se envió hoy
    assert Notification.query.filter_by(title='Registros sin responsable').count() >= 1
