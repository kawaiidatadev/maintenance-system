"""Servidor con DATOS DE EJEMPLO para tomar las capturas del manual. Nunca toca producción.

Uso: python tools/manual/demo_server.py CARPETA_TEMPORAL [PUERTO]
Crea la base en CARPETA_TEMPORAL (si no existe) y arranca en 127.0.0.1:PUERTO. Las cuentas son locales y sólo
existen en esta base de ejemplo (contraseña: Ejemplo123!). Se valida contra un directorio SIMULADO (como el LDAP de
la empresa), así las cuentas se ven y se comportan igual que en una instalación real.
"""
import os
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.abspath(sys.argv[1])
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 5098
os.makedirs(DATA, exist_ok=True)
os.environ.update({'SAMI_LOCAL_DIR': os.path.join(DATA, 'local'), 'SAMI_DATA_DIR': os.path.join(DATA, 'datos'),
                   'DB_ENGINE': 'sqlite', 'SCHEDULER_ENABLED': '0', 'PORT': str(PORT),
                   'SECRET_KEY': 'solo-capturas-del-manual', 'LDAP_SERVER': 'ldap://servidor-de-ejemplo',
                   'LDAP_NETBIOS_DOMAIN': 'EMPRESA', 'BASE_URL': f'http://localhost:{PORT}', 'HOST': '127.0.0.1', 'NET_SHARE': 'no'})
sys.path.insert(0, ROOT)
os.chdir(ROOT)
PASSWORD = 'Ejemplo123!'


DEMO = {}


def fake_directory():
    """Directorio simulado: sólo acepta las cuentas de ejemplo con la contraseña de ejemplo."""
    from app.services import ldap_auth

    def authenticate(raw_username, password, settings=None, check_accounts=()):
        name = ldap_auth.normalize_username(raw_username)
        if name not in DEMO or password != PASSWORD:
            return ldap_auth.LdapResult('invalid', ldap_auth.BAD_CREDENTIALS, username=name)
        full_name = DEMO[name]
        return ldap_auth.LdapResult('ok', username=name, full_name=full_name, email=f'{name}@empresa.ejemplo',
                                    department='Mantenimiento')
    ldap_auth.authenticate = authenticate


def seed():
    from app import db
    from app.core.access import assign_profile
    from app.core.models import Profile
    from app.models.areas import Area
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_activity import PreventiveActivity
    from app.models.setting import Setting
    from app.models.system import System
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.blueprints.incidents.models import Incident
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    from app.blueprints.tools.models import Tool
    from app.services import schedule_service
    from app.services.bootstrap import initialize
    initialize(examples=False)
    if User.query.count():
        return
    Setting.set('company_name', 'Planta de ejemplo')
    people = {}
    for username, name, profile in (('ana.torres', 'Ana Torres', 'admin'), ('luis.mendez', 'Luis Méndez', 'supervisor'),
                                    ('carlos.ruiz', 'Carlos Ruiz', 'tecnico'), ('sofia.lara', 'Sofía Lara', 'tecnico'),
                                    ('jorge.diaz', 'Jorge Díaz', 'line_leader')):
        u = User(username=username, email=f'{username}@empresa.ejemplo', full_name=name, department='Mantenimiento',
                 is_active=True, role=profile)
        u.password_hash = 'ldap$ejemplo'
        u.ldap_fields = 'department,email,full_name,username'
        u.ldap_synced_at = datetime.utcnow()
        db.session.add(u)
        db.session.flush()
        assign_profile(u, Profile.query.filter_by(key=profile).first())
        people[username] = u
        DEMO[username] = name
    prod = Area(name='Producción', is_active=True)
    db.session.add(prod)
    db.session.flush()
    for name in ('Línea 1 · Ensamble', 'Línea 2 · Pruebas', 'Servicios generales'):
        db.session.add(Area(name=name, parent_id=prod.id, is_active=True))
    air = System(code='SIS-AIRE', name='Aire comprimido', location='Cuarto de máquinas')
    ele = System(code='SIS-ELEC', name='Distribución eléctrica', location='Subestación')
    db.session.add_all([air, ele])
    db.session.flush()
    eqs = [
        Equipment(code='CMP-01', name='Compresor de tornillo 1', category='Compresor', location='Planta 1', plant_section='Cuarto de máquinas',
                  system_id=air.id, manufacturer='Atlas Copco', model='GA 37', status='Operativo', criticality='A',
                  downtime_cost=Decimal('2500'), currency_code='MXN', recommended_specialty='Mecánico'),
        Equipment(code='SEC-01', name='Secador de aire', category='Secador', location='Planta 1', plant_section='Cuarto de máquinas',
                  system_id=air.id, manufacturer='Atlas Copco', status='Operativo', criticality='B', currency_code='MXN'),
        Equipment(code='TAB-01', name='Tablero general de baja tensión', category='Tablero eléctrico', location='Planta 1',
                  plant_section='Subestación', system_id=ele.id, manufacturer='Schneider Electric', status='Operativo', criticality='A', currency_code='MXN'),
        Equipment(code='BND-01', name='Banda transportadora L1', category='Banda', location='Planta 1', plant_section='Línea 1',
                  manufacturer='Interroll', status='Operativo', criticality='B', currency_code='MXN'),
        Equipment(code='PRN-02', name='Prensa neumática L2', category='Prensa', location='Planta 1', plant_section='Línea 2',
                  manufacturer='Festo', status='Mantenimiento', criticality='B', currency_code='MXN'),
    ]
    db.session.add_all(eqs)
    db.session.flush()
    g1 = FrequencyGroup(name='Inspección mensual de compresores', description='Revisión general y purgas', freq_type='months',
                        freq_value=1, tolerance_days=3, responsible_role='specialized', is_active=True, assigned_to_id=people['carlos.ruiz'].id)
    g1.equipments = [eqs[0], eqs[1]]
    g2 = FrequencyGroup(name='Termografía semestral de tableros', freq_type='months', freq_value=6, tolerance_days=7,
                        responsible_role='specialized', is_active=True, assigned_to_id=people['sofia.lara'].id)
    g2.equipments = [eqs[2]]
    db.session.add_all([g1, g2])
    db.session.flush()
    for i, (g, name) in enumerate(((g1, 'Revisar nivel de aceite'), (g1, 'Purgar condensados'), (g1, 'Limpiar filtro de admisión'),
                                    (g2, 'Termografía de conexiones principales'))):
        db.session.add(PreventiveActivity(code=f'ACT-{i + 1:03d}', name=name, group_id=g.id, is_active=True))
    stock_items = (('REF-0001', 'Filtro de aceite GA 37', 'spare', 'pieza', 4, 2, 3, 8),
                   ('REF-0002', 'Rodamiento 6205-2RS', 'spare', 'pieza', 1, 2, 3, 6),
                   ('CON-0001', 'Aceite para compresor 5 L', 'consumable', 'galón', 6, 2, 4, 10))
    for code, name, kind, unit, qty, mn, rp, mx in stock_items:
        part = SparePart(code=code, name=name, item_type=kind, unit=unit, criticality='medium', brand='Atlas Copco',
                         supplier='Refacciones Industriales del Norte', currency_code='MXN', unit_price=Decimal('450'), is_active=True)
        db.session.add(part)
        db.session.flush()
        db.session.add(InventoryStock(spare_part_id=part.id, warehouse='General', location_shelf='A-01', current_stock=qty,
                                      minimum_stock=mn, reorder_point=rp, maximum_stock=mx))
    db.session.add(Tool(code='HER-0001', name='Cámara termográfica', category='Medición / calibración', brand='Fluke',
                        location='Taller', quantity=1, requires_calibration=True, calibration_due=date.today() + timedelta(days=40)))
    db.session.add(Incident(number='INC-0001', title='Ruido anormal en banda L1', description='Se escucha golpeteo al arrancar.',
                            category='Mecánica', priority='high', equipment_id=eqs[3].id, reported_by_id=people['jorge.diaz'].id,
                            status='new', affects_production=True))
    db.session.add(WorkOrder(number='OT-0001', equipment_id=eqs[4].id, problem_description='Fuga de aire en cilindro principal',
                             created_by_id=people['luis.mendez'].id, assigned_to_id=people['carlos.ruiz'].id,
                             assigned_at=datetime.utcnow(), status='assigned', work_type='corrective', priority_level='P2'))
    db.session.add(WorkOrder(number='OT-0002', equipment_id=eqs[0].id, problem_description='Cambio de filtro de aceite',
                             created_by_id=people['luis.mendez'].id, assigned_to_id=people['carlos.ruiz'].id, status='closed',
                             work_type='corrective', downtime_hours=1.5, start_date=datetime.utcnow() - timedelta(days=3),
                             completion_date=datetime.utcnow() - timedelta(days=3), closed_at=datetime.utcnow() - timedelta(days=2),
                             work_performed='Se cambió el filtro y se verificó la presión.'))
    db.session.commit()
    for g in (g1, g2):
        schedule_service.sync_group_schedules(g)
    db.session.commit()


if __name__ == '__main__':
    import io
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        from app import create_app
        from config import config
        app = create_app(config['production'])
        with app.app_context():
            seed()
            from app.models.user import User
            DEMO.update({u.username: u.full_name for u in User.query})
        fake_directory()
    from waitress import serve
    print(f'Datos de ejemplo listos en http://127.0.0.1:{PORT}', flush=True)
    serve(app, host='127.0.0.1', port=PORT, threads=6)
