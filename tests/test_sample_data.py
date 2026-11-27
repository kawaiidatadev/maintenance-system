"""Datos de ejemplo por escenario: sólo fuera de Producción, con historia coherente con la situación elegida."""
from datetime import datetime, timedelta

import pytest


def _gen(monkeypatch, **kw):
    import config
    from app.services import sample_data as sd
    monkeypatch.setattr(config, 'SAMI_ENV', 'pruebas')
    opts = sd.Options(seed=7, size='pequena', months=3, **kw)
    defaults = sd.SCENARIOS[opts.scenario][4]
    for key, _, _ in sd.KNOBS:
        if key not in kw:
            setattr(opts, key, defaults[key])
    return sd.generate(opts)


def test_never_in_production(app, monkeypatch):
    import config
    from app.services import sample_data as sd
    monkeypatch.setattr(config, 'SAMI_ENV', 'produccion')
    with pytest.raises(sd.NotAllowed):
        sd.generate(sd.Options())


@pytest.mark.parametrize('scenario', ['ordenada', 'reactiva', 'refacciones', 'arranque', 'critica', 'auditoria'])
def test_every_scenario_generates(app, monkeypatch, scenario):
    from app.models.equipment import Equipment
    from app.models.user import User
    summary = _gen(monkeypatch, scenario=scenario)
    assert summary['equipos'] >= 8 and summary['prefijo'] == 'E1-'
    assert Equipment.query.filter(Equipment.code.like('E1-%')).count() >= 8
    # Los usuarios de ejemplo no pueden iniciar sesión
    for u in User.query.filter(User.username.like('e1.%')):
        assert not u.check_password('') and not u.check_password('Ejemplo123!')


def test_scenarios_differ_in_kpis(app, monkeypatch):
    from app.models.work_order import WorkOrder
    from app.blueprints.spare_parts.models import InventoryStock
    good = _gen(monkeypatch, scenario='ordenada', cumplimiento='alto', fallas='bajo', inventario='alto')
    bad = _gen(monkeypatch, scenario='reactiva', fallas='alto', inventario='bajo', backlog='alto')
    assert bad['prefijo'] == 'E2-'                                   # segunda carga: no choca con la primera
    corr = lambda p: WorkOrder.query.filter(WorkOrder.number.like(f'{p}%'), WorkOrder.work_type == 'corrective').count()
    assert corr('E2-') > corr('E1-')
    assert bad.get('preventivos vencidos', 0) >= good.get('preventivos vencidos', 0)


def test_sample_page(app, admin_client, monkeypatch):
    import config
    monkeypatch.setattr(config, 'SAMI_ENV', 'produccion')
    resp = admin_client.get('/environments/datos-ejemplo')
    assert resp.status_code == 302                                    # en producción no se ofrece
    monkeypatch.setattr(config, 'SAMI_ENV', 'pruebas')
    page = admin_client.get('/environments/datos-ejemplo').get_data(as_text=True)
    assert 'Apagando fuegos' in page and 'Crisis de refacciones' in page
    resp = admin_client.post('/environments/datos-ejemplo', data={'escenario': 'refacciones', 'tamano': 'pequena',
                                                                  'meses': '3', 'semilla': '3'})
    assert resp.status_code == 302
    from app.models.equipment import Equipment
    assert Equipment.query.filter(Equipment.code.like('E1-%')).count() >= 8
    assert admin_client.get('/tableros/direccion').status_code == 200
    assert admin_client.get('/tableros/supervision').status_code == 200
    assert admin_client.get('/work-orders/').status_code == 200
    assert admin_client.get('/spare-parts/faltantes').status_code == 200


def test_switching_environment_does_not_block(app, admin_client, monkeypatch):
    """Cambiar a Pruebas: se lanza en segundo plano y la página «Encendiendo…» entra sola cuando responde."""
    from app.core import environments as envs
    launched = []
    monkeypatch.setattr(envs, 'is_running', lambda key, timeout=2.0: False)
    monkeypatch.setattr(envs, 'spawn', lambda key: launched.append(key) or True)
    page = admin_client.get('/env/pruebas').get_data(as_text=True)
    assert launched == ['pruebas'] and 'Encendiendo Pruebas' in page and '/env/pruebas/estado' in page
    status = admin_client.get('/env/pruebas/estado').get_json()
    assert status['running'] is False and status['url'].endswith(':%d/' % envs.get('pruebas')['port'])
    monkeypatch.setattr(envs, 'is_running', lambda key, timeout=2.0: True)
    assert admin_client.get('/env/pruebas').status_code == 302


def test_netstat_output_in_spanish_never_breaks(monkeypatch):
    import subprocess
    from app.core import environments as envs

    class R:
        stdout = '  TCP    0.0.0.0:5051    0.0.0.0:0    ESCUCHANDO    4321\r\n  Conexión  ñ'.encode('cp850')
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: R())
    assert envs._listening_pids(5051) == {4321}


def test_fresh_environment_without_catalogs(app, monkeypatch):
    """Base de Pruebas recién creada (sin monedas): antes fallaba con FOREIGN KEY al insertar equipos."""
    from app import db
    from app.models.currency import Currency, UserCurrencyPreference
    from app.models.setting import Setting
    from app.services import bootstrap
    UserCurrencyPreference.query.delete()
    Currency.query.delete()
    Setting.set('base_currency_id', '')
    db.session.commit()
    summary = _gen(monkeypatch, scenario='critica')
    assert summary['equipos'] >= 8 and Currency.query.filter_by(code='MXN').first() is not None
    assert bootstrap.ensure_base_catalogs() is False          # con monedas ya no vuelve a sembrar


def test_new_database_gets_base_catalogs(app):
    from app import db
    from app.models.currency import Currency, UserCurrencyPreference
    from app.services import bootstrap
    UserCurrencyPreference.query.delete()
    Currency.query.delete()
    db.session.commit()
    assert bootstrap.ensure_base_catalogs() is True
    assert Currency.query.filter_by(code='MXN').first() is not None


def test_flows_are_complete_and_large(app, monkeypatch):
    """Más de mil registros y cada flujo con su historia: aviso -> OT -> asignación -> cierre, servicios en otras monedas."""
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.incidents.models import Incident
    from app.core.states import StateChange
    from app.models.work_order import WorkOrder
    summary = _gen(monkeypatch, scenario='reactiva')
    assert summary['total'] >= 1000
    converted = Incident.query.filter_by(status='converted').all()
    assert converted and all(i.work_order_id for i in converted)
    wo = db_get(WorkOrder, converted[0].work_order_id)
    assert wo.failure_type and wo.failure_mechanism and wo.cause_category
    steps = [s.to_state for s in StateChange.query.filter_by(entity='work_order', record_id=wo.id).order_by(StateChange.created_at)]
    assert steps[0] == 'open' and (wo.status != 'closed' or steps[-1] == 'closed')
    services = ExternalService.query.filter(ExternalService.code.like('E1-%')).all()
    assert {s.currency_code for s in services} - {'MXN'}, 'debe haber servicios en otras monedas'
    assert any(s.work_order_id for s in services)
    for s in services:
        assert abs(float(s.base_amount) - float(s.cost) * float(s.exchange_rate_to_base)) < 1


def test_stock_matches_movements(app, monkeypatch):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock, SparePart, SparePartMovement
    _gen(monkeypatch, scenario='refacciones')
    for part in SparePart.query.filter(SparePart.code.like('E1-%')):
        moves = SparePartMovement.query.filter_by(spare_part_id=part.id).all()
        net = sum(float(m.quantity) * (1 if m.movement_type == 'in' else -1) for m in moves)
        stock = sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=part.id))
        assert abs(net - stock) < 0.001, part.code


def db_get(model, pk):
    from app import db
    return db.session.get(model, pk)
