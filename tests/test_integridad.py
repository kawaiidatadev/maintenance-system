"""Integridad del historial (auditoría CRUD 2026-11-27): nada que sea historia de un equipo se borra físicamente."""
from datetime import datetime, timedelta


def _closed_order_with_consumption(plant, status='closed'):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number=f'OT-INT-{status}', equipment_id=plant['a'], problem_description='x', status=status,
                   created_at=datetime.utcnow() - timedelta(days=2))
    db.session.add(wo)
    db.session.flush()
    db.session.add(ConsumptionRecord(spare_part_id=plant['grease'], quantity=2, work_order_id=wo.id, equipment_id=plant['a'],
                                     work_type='corrective'))
    db.session.commit()
    return wo.id


def test_closed_work_order_is_never_deleted(app, admin_client, plant):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.models.work_order import WorkOrder
    wo_id = _closed_order_with_consumption(plant)
    admin_client.post(f'/work-orders/{wo_id}/delete')
    db.session.expire_all()
    assert db.session.get(WorkOrder, wo_id).status == 'closed'
    assert ConsumptionRecord.query.filter_by(work_order_id=wo_id).count() == 1        # el costo sigue ligado a su OT


def test_open_work_order_delete_becomes_cancellation_with_reason(app, admin_client, plant):
    from app import db
    from app.core.states import StateChange
    from app.models.work_order import WorkOrder
    wo_id = _closed_order_with_consumption(plant, status='assigned')
    admin_client.post(f'/work-orders/{wo_id}/delete', data={'reason': 'Duplicada de otra OT'})
    db.session.expire_all()
    wo = db.session.get(WorkOrder, wo_id)
    assert wo is not None and wo.status == 'cancelled'
    change = StateChange.query.filter_by(entity='work_order', record_id=wo_id, to_state='cancelled').first()
    assert change and change.reason == 'Duplicada de otra OT'


def test_equipment_with_any_history_is_retired_not_deleted(app, admin_client):
    from app import db
    from app.models.equipment import Equipment
    from app.models.measurement import ProcessVariable
    e = Equipment(code='INT-EQ', name='Equipo con variables')
    db.session.add(e)
    db.session.flush()
    db.session.add(ProcessVariable(equipment_id=e.id, name='Temperatura'))
    db.session.commit()
    admin_client.post(f'/equipment/delete/{e.id}')
    db.session.expire_all()
    eq = db.session.get(Equipment, e.id)
    assert eq is not None and eq.status == 'Retirado'
    assert ProcessVariable.query.filter_by(equipment_id=e.id).count() == 1


def test_equipment_without_history_can_be_deleted(app, admin_client):
    from app import db
    from app.models.equipment import Equipment
    e = Equipment(code='INT-NUEVO', name='Alta por error')
    db.session.add(e)
    db.session.commit()
    admin_client.post(f'/equipment/delete/{e.id}')
    db.session.expire_all()
    assert Equipment.query.filter_by(code='INT-NUEVO').first() is None


def test_equipment_edit_keeps_field_history(app, admin_client, plant):
    from app import db
    from app.blueprints.assets.models import AssetChange
    from app.models.equipment import Equipment
    e = db.session.get(Equipment, plant['a'])
    admin_client.post(f'/equipment/edit/{e.id}', data={'code': e.code, 'name': 'Prensa uno', 'location': 'L1', 'serial_number': 'SN-9'})
    fields = {c.field for c in AssetChange.query.filter_by(equipment_id=e.id)}
    assert {'name', 'serial_number'} <= fields


def test_repository_does_not_track_data_dumps_or_uploads():
    import os
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        files = subprocess.run(['git', 'ls-files'], cwd=root, capture_output=True, text=True, timeout=30).stdout.splitlines()
    except Exception:   # noqa: BLE001 - sin git (instalación): no aplica
        return
    bad = [f for f in files if f.endswith('.sql') or f.startswith('static_uploads/') or f.endswith('.db')]
    assert not bad, bad
