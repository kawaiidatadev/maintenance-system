"""2.14: logo de SAMI y pantalla de carga, menú clásico con «Mi trabajo», muestreos con límites, tiempo operativo
mensual (captura, Excel, archivo sincronizado) y costos de personal (mano de obra en las OTs)."""
import io
from datetime import date, datetime, timedelta

from conftest import login

TCCM = [0.861, 0.863, 0.865, 0.863, 0.865, 0.862, 0.863, 0.863, 0.861, 0.866,
        0.865, 0.866, 0.861, 0.865, 0.865, 0.865, 0.866, 0.866, 0.864, 0.862]


# --------------------------------------------------------------------------- identidad y carga
def test_login_has_blurred_background_logo_and_no_footer(app, client):
    page = client.get('/auth/login').get_data(as_text=True)
    assert 'class="login-bg"' in page and 'login-brand' in page
    assert 'pagi-credit' not in page                                     # el crédito ya va en la tarjeta
    assert 'M16 53V11' not in page                                       # la «P» de PAGI no es el logo de SAMI
    assert 'id="samiLoader"' in page and 'sm-syn' in page                # pantalla de carga con la red neuronal


def test_sami_icons_exist(app):
    import os
    static = os.path.join(app.root_path, 'static')
    for name in ('img/sami-mark.svg', 'img/sami-mark-192.png', 'img/sami-mark-512.png', 'favicon.ico'):
        assert os.path.getsize(os.path.join(static, name)) > 200
    assert 'M39.66 15.57' in open(os.path.join(static, 'img/sami-mark.svg'), encoding='utf-8').read()


def test_loader_script_skips_downloads_and_hooks_programmatic_submit(app):
    import os
    js = open(os.path.join(app.root_path, 'static', 'js', 'loader.js'), encoding='utf-8').read()
    assert 'HTMLFormElement.prototype.submit' in js and 'data-no-loader' in js and 'xlsx' in js


# --------------------------------------------------------------------------- menú
def test_classic_menu_has_my_work_measurements_and_personnel(app, admin_client):
    page = admin_client.get('/').get_data(as_text=True)
    for label in ('Mi trabajo', 'Órdenes', 'Preventivo', 'Mediciones', 'Personal', 'Indicadores', 'Configuración'):
        assert f'<span>{label}</span>' in page, label
    assert 'sami-today-btn' in page


def test_technician_sees_my_work_but_not_payroll(app, client):
    login(client, 'tecnico1', 'Tec123!')
    page = client.get('/tableros/hoy').get_data(as_text=True)
    assert 'Mi trabajo de hoy' in page
    assert '<span>Personal</span>' not in page
    assert client.get('/personal/').status_code in (302, 403)


def test_today_lists_due_preventives_with_play_button(app, admin_client, plant):
    from app import db
    from app.models.preventive_schedule import PreventiveSchedule
    for s in PreventiveSchedule.query.all():
        s.next_due_date = datetime.utcnow() - timedelta(days=1)
    db.session.commit()
    page = admin_client.get('/tableros/hoy').get_data(as_text=True)
    assert f'/preventive/execute-group/{plant["group"]}/{plant["a"]}' in page and 'fa-play' in page


# --------------------------------------------------------------------------- muestreos
def test_sampling_stats_match_the_excel_sheets(app):
    from app.services.sampling import stats
    st = stats(TCCM, 0.84, 0.865, 0.89)
    assert round(st['mean'], 5) == 0.86385 and round(st['std'], 6) == 0.001785
    assert st['result'] == 'capaz' and st['out_of_spec'] == 0
    # Hoja CP-CPK: promedio 0.8649, σ 0.0059463 -> Cp 1.4014, Cpk 1.3958
    sd = 0.0059463
    cp, cpk = (0.89 - 0.84) / (6 * sd), min(0.89 - 0.8649, 0.8649 - 0.84) / (3 * sd)
    assert round(cp, 3) == 1.401 and round(cpk, 3) == 1.396


def test_sampling_limits_swapped_and_out_of_spec(app):
    from app.services.sampling import ordered_limits, stats
    assert ordered_limits(0.89, 0.865, 0.84)[:3] == (0.84, 0.865, 0.89)
    st = stats([0.994, 0.977, 0.979, 0.959], 0.89, 0.865, 0.84)        # la hoja «ALTURA» traía LES y LEI al revés
    assert st['out_of_spec'] == 4 and st['result'] == 'no_capaz'


def test_parse_values_accepts_excel_paste_and_decimal_comma(app):
    from app.services.sampling import parse_values
    assert parse_values('1\t0.861\n2\t0.863\n0,865\n0.861, 0.862\n3 0.870') == [0.861, 0.863, 0.865, 0.861, 0.862, 0.87]


def _sheet_like_old_format():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['Empresa', None, 'Fecha: 21/05/19.'])
    ws.append(['Terminal', '400-TCCM'])
    ws.append(['Marca', None, 'LC', 0.865])
    ws.append(['Calibre', 22, 'LES', 0.89])
    ws.append([None, None, 'LEI', 0.84])
    ws.append(['Muestra ', 'Altura de engarzado ', 'Limite central de crimpeo', 'LES', 'LEI'])
    for i, v in enumerate(TCCM, start=1):
        ws.append([i, v, 0.865, 0.89, 0.84])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_parse_workbook_reads_old_sampling_sheets(app):
    from app.services.sampling import parse_workbook
    values, limits, _ = parse_workbook(_sheet_like_old_format())
    assert values == TCCM and limits == {'target': 0.865, 'usl': 0.89, 'lsl': 0.84}


def _plan(admin_client, plant):
    from app.models.measurement import SamplingPlan
    resp = admin_client.post('/mediciones/muestreos/nuevo', data={
        'name': 'Altura 400-TCCM', 'characteristic': 'Altura de engarzado', 'lsl': '0.84', 'target': '0.865', 'usl': '0.89',
        'sample_size': '20', 'decimals': '3', 'equipment_id': str(plant['a']), 'reference_label': 'Terminal', 'frequency_days': '7'})
    assert resp.status_code == 302
    return SamplingPlan.query.filter_by(name='Altura 400-TCCM').first()


def test_sampling_flow_capture_view_export_and_order(app, admin_client, plant):
    from app.models.measurement import SamplingStudy
    plan = _plan(admin_client, plant)
    data = {f'v{i}': str(v) for i, v in enumerate(TCCM, start=1)}
    data['reference'] = '400-TCCM'
    resp = admin_client.post(f'/mediciones/muestreos/{plan.id}/tomar', data=data)
    study = SamplingStudy.query.filter_by(plan_id=plan.id).first()
    assert resp.status_code == 302 and study.result == 'capaz' and study.n == 20
    page = admin_client.get(f'/mediciones/muestreos/estudio/{study.id}').get_data(as_text=True)
    assert 'smp-chart' in page and 'Capaz' in page
    assert admin_client.get(f'/mediciones/muestreos/estudio/{study.id}/excel').status_code == 200
    # Toma fuera de límites -> OT para corregir
    bad = {f'v{i}': str(0.95 + i / 1000) for i in range(1, 21)}
    admin_client.post(f'/mediciones/muestreos/{plan.id}/tomar', data=bad)
    worst = SamplingStudy.query.filter_by(plan_id=plan.id, result='no_capaz').first()
    assert worst and worst.out_of_spec == 20
    admin_client.post(f'/mediciones/muestreos/estudio/{worst.id}/orden')
    from app import db
    db.session.refresh(worst)
    assert worst.work_order is not None and worst.work_order.equipment_id == plant['a']


def test_sampling_upload_excel(app, admin_client, plant):
    from app.models.measurement import SamplingStudy
    plan = _plan(admin_client, plant)
    admin_client.post(f'/mediciones/muestreos/{plan.id}/tomar', data={'archivo': (_sheet_like_old_format(), 'muestreo.xlsx')},
                      content_type='multipart/form-data')
    study = SamplingStudy.query.filter_by(plan_id=plan.id).first()
    assert study and study.values == TCCM and study.source == 'excel'


def test_due_sampling_shows_in_my_work(app, admin_client, plant):
    from app import db
    plan = _plan(admin_client, plant)
    plan.created_at = datetime.utcnow() - timedelta(days=10)
    db.session.commit()
    page = admin_client.get('/tableros/hoy').get_data(as_text=True)
    assert f'/mediciones/muestreos/{plan.id}/tomar' in page


# --------------------------------------------------------------------------- tiempo operativo
def test_operating_month_capture_and_availability(app, admin_client, plant):
    from app.models.measurement import OperatingMonth
    resp = admin_client.post('/mediciones/tiempo-operativo', data={
        'periodo': '2026-10', 'eq': [str(plant['a']), str(plant['b'])],
        f'scheduled_hours_{plant["a"]}': '400', f'planned_stop_hours_{plant["a"]}': '20', f'unplanned_stop_hours_{plant["a"]}': '19',
        f'operating_hours_{plant["a"]}': '361'})
    assert resp.status_code == 302
    rec = OperatingMonth.query.filter_by(equipment_id=plant['a'], year=2026, month=10).first()
    assert rec.availability == 95.0 and rec.source == 'manual'
    assert OperatingMonth.query.filter_by(equipment_id=plant['b']).count() == 0          # fila vacía: no se guarda
    page = admin_client.get('/mediciones/tiempo-operativo?periodo=2026-10').get_data(as_text=True)
    assert '95.0 %' in page


def test_operating_month_derives_hours_from_counter(app):
    from app.models.measurement import OperatingMonth
    rec = OperatingMonth(equipment_id=1, year=2026, month=2, scheduled_hours=300, counter_start=1000, counter_end=1270)
    assert rec.operating == 270 and rec.availability == 90.0 and rec.calendar_hours == 28 * 24


def test_operating_template_roundtrip_and_flexible_headers(app, admin_client, plant):
    import openpyxl
    from app.models.measurement import OperatingMonth
    resp = admin_client.get('/mediciones/tiempo-operativo/plantilla?periodo=2026-09')
    assert resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(resp.data))
    assert wb.active['A1'].value == 'Código del equipo' and wb.active['A2'].value == 'PR-01'
    # Un Excel propio con otros encabezados
    own = openpyxl.Workbook()
    ws = own.active
    ws.append(['Equipo', 'Mes', 'Horas trabajadas', 'Tiempo muerto', 'Tiempo programado'])
    ws.append(['PR-01', '2026-09', 300, 12, 320])
    ws.append(['NO-EXISTE', '2026-09', 10, 0, 20])
    buf = io.BytesIO()
    own.save(buf)
    buf.seek(0)
    admin_client.post('/mediciones/tiempo-operativo/importar?periodo=2026-09', data={'archivo': (buf, 'mio.xlsx')},
                      content_type='multipart/form-data')
    rec = OperatingMonth.query.filter_by(equipment_id=plant['a'], year=2026, month=9).first()
    assert rec and rec.operating_hours == 300 and rec.unplanned_stop_hours == 12 and rec.source == 'excel'


def test_operating_synced_file_is_read_when_it_changes(app, admin_client, plant, tmp_path):
    import openpyxl
    from app.models.measurement import OperatingMonth
    from app.models.setting import Setting
    path = tmp_path / 'onedrive_tiempo.xlsx'
    wb = openpyxl.Workbook()
    wb.active.append(['Código', 'Periodo', 'Horas operativas', 'Horas programadas'])
    wb.active.append(['PR-02', '2026-08', 410, 450])
    wb.save(path)
    admin_client.post('/mediciones/tiempo-operativo/sincronizar', data={'sync_path': str(path)})
    rec = OperatingMonth.query.filter_by(equipment_id=plant['b'], year=2026, month=8).first()
    assert rec and rec.operating_hours == 410 and rec.source == 'onedrive'
    assert Setting.get('operating.sync_last_read')


def test_kpi_availability_uses_captured_months(app, plant):
    from app import db
    from app.blueprints.metodo.services import kpis
    from app.models.equipment import Equipment
    from app.models.measurement import OperatingMonth
    for e in Equipment.query.all():
        e.criticality = 'A'
        db.session.add(OperatingMonth(equipment_id=e.id, year=2026, month=3, scheduled_hours=400, operating_hours=320))
    db.session.commit()
    data = kpis(datetime(2026, 3, 1), datetime(2026, 4, 1), with_costs=False)
    assert data['availability'] == 80.0


# --------------------------------------------------------------------------- personal y nómina
def test_payroll_rate_hourly_cost_and_labor_in_order_cost(app, admin_client, plant):
    from app import db
    from app.models.personnel import PayrollRate
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.services.costs import order_cost
    tech = User.query.filter_by(username='tecnico1').first()
    resp = admin_client.post('/personal/nuevo', data={'user_id': str(tech.id), 'monthly_salary': '19200', 'burden_pct': '25',
                                                      'hours_per_month': '200', 'valid_from': '2026-01-01', 'currency_code': 'MXN'})
    assert resp.status_code == 302
    rate = PayrollRate.query.filter_by(user_id=tech.id).first()
    assert float(rate.hourly_cost) == 120.0                               # 19200 × 1.25 ÷ 200
    wo = WorkOrder(number='OT-LAB-1', equipment_id=plant['a'], problem_description='x', status='closed', assigned_to_id=tech.id,
                   created_at=datetime(2026, 3, 1, 8), start_date=datetime(2026, 3, 1, 9), completion_date=datetime(2026, 3, 1, 11),
                   labor_hours=3)
    db.session.add(wo)
    db.session.commit()
    cost = order_cost(wo)
    assert float(cost.totals['labor'].amount) == 360.0
    # Un aumento posterior no cambia el costo de la OT vieja
    db.session.add(PayrollRate(user_id=tech.id, monthly_salary=30000, burden_pct=25, hours_per_month=200, valid_from=date(2026, 6, 1)))
    db.session.commit()
    assert float(order_cost(wo).totals['labor'].amount) == 360.0


def test_labor_hours_fallbacks(app, plant):
    from app.models.work_order import WorkOrder
    from app.services.payroll import order_hours
    short = WorkOrder(number='A', problem_description='x', start_date=datetime(2026, 1, 1, 8), completion_date=datetime(2026, 1, 1, 10, 30))
    long = WorkOrder(number='B', problem_description='x', start_date=datetime(2026, 1, 1, 8), completion_date=datetime(2026, 1, 3, 8))
    assert order_hours(short)[0] == 2.5 and order_hours(short)[2] == 'inicio-fin'
    assert order_hours(long)[0] is None                                   # dos días: no se adivina


def test_payroll_import_and_month_summary_page(app, admin_client):
    import openpyxl
    from app.models.personnel import PayrollRate
    wb = openpyxl.Workbook()
    wb.active.append(['Usuario', 'Nombre', 'Puesto', 'Sueldo mensual', 'Prestaciones %', 'Horas al mes', 'Vigente desde'])
    wb.active.append(['tecnico1', '', 'Técnico A', 18000, 0.35, 192, '2026-01-01'])
    wb.active.append(['', 'Contratista Pérez', 'Eventual', 12000, 30, 192, '01/02/2026'])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    admin_client.post('/personal/importar', data={'archivo': (buf, 'nomina.xlsx')}, content_type='multipart/form-data')
    assert PayrollRate.query.count() == 2
    assert PayrollRate.query.filter_by(person_name='Contratista Pérez').first().burden_pct == 30
    assert PayrollRate.query.filter(PayrollRate.user_id.isnot(None)).first().burden_pct == 35.0     # 0.35 de Excel
    page = admin_client.get('/personal/').get_data(as_text=True)
    assert 'Nómina del mes' in page and 'Contratista Pérez' in page
    assert admin_client.get('/personal/plantilla').status_code == 200


def test_complete_order_saves_labor_hours(app, client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    tech = User.query.filter_by(username='tecnico1').first()
    wo = WorkOrder(number='OT-LAB-2', equipment_id=plant['a'], problem_description='x', status='in_progress',
                   assigned_to_id=tech.id, created_at=datetime.utcnow() - timedelta(hours=3), start_date=datetime.utcnow() - timedelta(hours=2))
    db.session.add(wo)
    db.session.commit()
    login(client, 'tecnico1', 'Tec123!')
    client.post(f'/work-orders/{wo.id}/complete', data={'downtime_hours': '1', 'labor_hours': '2.5', 'resolution': 'ok',
                                                       'work_performed': 'Cambio de sensor'})
    db.session.refresh(wo)
    assert wo.labor_hours == 2.5


# --------------------------------------------------------------------------- variables de proceso
def _oven_sheet():
    """Como «Verificación de temperaturas del horno»: perfil, fecha, hora, tiempo, lectura externa y del horno."""
    import openpyxl
    from datetime import time
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'datos'
    ws.append(['Medicion', 'Perfil', 'Fecha', 'TIMESTAMP', 'Tiempo Transcurrido (S)', 'Lectura externa', 'Lectura Horno', 'Diferencia',
               'Limite inferior', 'Limite superiro'])
    for i in range(10):
        ws.append([i + 1, 'T PROT BATT', datetime(2025, 4, 18), time(7, i), 70 + 60 * i, 50 + 10 * i + 3.5, 50 + 10 * i, 3.5, -5, 5])
    for i in range(5):
        ws.append([11 + i, 'T2412', datetime(2026, 7, 7), time(9, i), 10 + 60 * i, 80 + i + (7 if i == 2 else 1), 80 + i, 1, -5, 5])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _round_sheet():
    """Como «Registro de mediciones de equipos»: hoja Registro con una columna por variable y N/A."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Registro'
    ws.append(['Fecha de medicion', 'Fecha de registro', 'Equipo', 'Codigo de Equipo', 'Quien Mide', 'Quien registra',
               'Mantenimiento preventivo (Frecuencia)', 'Voltaje de alimentacion L1-L2', 'Registro de valor de PSI'])
    ws.append([datetime(2026, 5, 10), datetime(2026, 5, 11), 'Prensa 1', 'PR-01', 'Técnico', 'Técnico', 'Semanal', 215, 110])
    ws.append([datetime(2026, 5, 17), datetime(2026, 5, 18), 'Prensa 1', 'PR-01', 'Técnico', 'Técnico', 'Semanal', 'N/A', 95])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_variables_preset_round_and_out_of_range_order(app, admin_client, plant):
    from app.models.measurement import ProcessVariable, VariableReading
    admin_client.post('/mediciones/variables/nueva', data={'preset': 'compresor', 'equipment_id': str(plant['a'])})
    vs = ProcessVariable.query.filter_by(equipment_id=plant['a']).all()
    assert len(vs) == 8 and all(v.mode == 'ronda' for v in vs)
    volt = next(v for v in vs if v.name.endswith('L1-L2'))
    psi = next(v for v in vs if v.name == 'Presión de aire')
    resp = admin_client.post(f'/mediciones/variables/equipo/{plant["a"]}/registrar',
                             data={f'val_{volt.id}': '219.5', f'val_{psi.id}': '135', 'crear_ot': '1'})
    assert resp.status_code == 302
    readings = VariableReading.query.all()
    assert len(readings) == 2 and readings[0].batch == readings[1].batch
    bad = VariableReading.query.filter_by(variable_id=psi.id).first()
    assert bad.out_of_range and bad.work_order_id is not None
    page = admin_client.get(f'/mediciones/variables/equipo/{plant["a"]}').get_data(as_text=True)
    assert 'smp-chart' in page and 'Presión de aire' in page


def test_oven_verification_run_and_excel_import(app, admin_client, plant):
    from app import db
    from app.models.measurement import ProcessVariable, VariableReading
    admin_client.post('/mediciones/variables/nueva', data={'equipment_id': str(plant['b']), 'name': 'Temperatura del horno vs termómetro',
                                                           'mode': 'verificacion', 'context_label': 'Perfil'})
    v = ProcessVariable.query.filter_by(name='Temperatura del horno vs termómetro').first()
    assert v.is_verification and v.min_value is None
    admin_client.post('/mediciones/variables/importar', data={'variable_id': str(v.id), 'archivo': (_oven_sheet(), 'horno.xlsx')},
                      content_type='multipart/form-data')
    db.session.refresh(v)
    assert (v.min_value, v.max_value) == (-5.0, 5.0)                       # la tolerancia viene del archivo
    assert VariableReading.query.filter_by(variable_id=v.id).count() == 15
    assert VariableReading.query.filter_by(variable_id=v.id, out_of_range=True).count() == 1   # 7 °C de diferencia
    first = VariableReading.query.filter_by(variable_id=v.id, context='T PROT BATT').order_by(VariableReading.elapsed_s).first()
    assert first.elapsed_s == 70 and first.difference == 3.5
    admin_client.post('/mediciones/variables/importar', data={'variable_id': str(v.id), 'archivo': (_oven_sheet(), 'horno.xlsx')},
                      content_type='multipart/form-data')
    assert VariableReading.query.filter_by(variable_id=v.id).count() == 15                      # reimportar no duplica
    admin_client.post(f'/mediciones/variables/{v.id}/corrida', data={'context': 'T HORNO 2', 'pegado': '70\t50\t53\n130\t64\t67.5\n190\t73\t76'})
    assert VariableReading.query.filter_by(variable_id=v.id, context='T HORNO 2').count() == 3
    page = admin_client.get(f'/mediciones/variables/{v.id}').get_data(as_text=True)
    assert 'T HORNO 2' in page and 'var-eq' in page


def test_round_register_import_creates_variables(app, admin_client, plant):
    from app.models.measurement import ProcessVariable, VariableReading
    admin_client.post('/mediciones/variables/importar', data={'crear_variables': '1', 'archivo': (_round_sheet(), 'registro.xlsm')},
                      content_type='multipart/form-data')
    names = {v.name for v in ProcessVariable.query.filter_by(equipment_id=plant['a'])}
    assert names == {'Voltaje de alimentacion L1-L2', 'Registro de valor de PSI'}
    assert VariableReading.query.count() == 3                              # el N/A no se guarda


def test_real_workbook_formats_are_understood(app):
    from app.services.variables import parse_round_workbook, parse_verification_workbook
    runs, limits = parse_verification_workbook(_oven_sheet())
    assert [r['context'] for r in runs] == ['T PROT BATT', 'T2412'] and limits == {'min': -5.0, 'max': 5.0}
    rows, headers = parse_round_workbook(_round_sheet())
    assert rows[1]['valores'] == {'Registro de valor de PSI': 95.0} and rows[0]['codigo'] == 'PR-01'


# --------------------------------------------------------------------------- asistente
def test_assistant_answers_how_to_questions(app):
    from app.services.assistant import local_answer
    for question, expected in [('¿Cómo dar de alta un equipo?', 'Dar de alta un equipo'),
                               ('como doy de alta una maquina', 'Dar de alta un equipo'),
                               ('¿cómo registro una salida de material?', 'salida o entrada de material'),
                               ('¿Cómo ejecuto un preventivo?', 'Ejecutar un preventivo'),
                               ('como creo una gama', 'gama de mantenimiento'),
                               ('¿cómo registro las temperaturas del horno?', 'temperaturas u otras variables'),
                               ('como importo equipos de excel', 'Cargar equipos desde Excel'),
                               ('como cierro una orden', 'cerrar una OT')]:
        text, links = local_answer(question)
        assert expected in text, (question, text[:80])


def test_assistant_data_queries(app, plant):
    from app import db
    from app.models.work_order import WorkOrder
    from app.services.assistant import local_answer
    db.session.add(WorkOrder(number='OT00777', equipment_id=plant['a'], problem_description='Fuga de aceite', status='open',
                             priority_due_at=datetime.utcnow() - timedelta(hours=5)))
    db.session.commit()
    assert 'OT00777' in local_answer('¿qué órdenes están atrasadas?')[0]
    assert 'sin técnico' in local_answer('órdenes sin asignar')[0]
    assert 'Fuga de aceite' in local_answer('¿cómo va la OT00777?')[0]
    assert 'Grasa EP2' in local_answer('¿cuánta grasa queda?')[0]
    assert 'PR-01' in local_answer('¿cómo está el PR-01?')[0]
    assert 'Indicadores del mes' in local_answer('dame los indicadores del mes')[0]
    assert 'prestad' in local_answer('¿quién tiene herramientas prestadas?')[0].lower()
    assert 'muestreo' in local_answer('¿hay muestreos no capaces?')[0].lower()


def test_assistant_kb_links_point_to_real_screens(app):
    from app.services.assistant_kb import HOWTO
    endpoints = {r.endpoint for r in app.url_map.iter_rules()}
    missing = [(i['title'], e) for i in HOWTO for _, e, _ in i.get('links', []) if e not in endpoints]
    assert not missing, missing
