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
