"""Datos de ejemplo por escenario para los entornos de Pruebas y Capacitación (NUNCA en Producción).

El usuario elige la situación de la planta (en orden, apagando fuegos, crisis de refacciones…) y unos ajustes
(tamaño, meses de historia, cumplimiento, fallas, inventario, paros, backlog). Con eso se genera una planta
ficticia con historia: ubicaciones, sistemas, equipos y componentes, refacciones con existencias, planes
preventivos con ejecuciones a tiempo / tarde / omitidas, órdenes correctivas con tiempos y paros, paros de
línea, avisos y reservas de material.

Todo lleva un prefijo por carga (E1-, E2-…) para no chocar con datos capturados a mano, y antes de generar se
hace un respaldo de la base del entorno. Los usuarios de ejemplo no pueden iniciar sesión.
"""
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

import config

LEVELS = ('bajo', 'medio', 'alto')
LEVEL_LABELS = {'bajo': 'Bajo', 'medio': 'Medio', 'alto': 'Alto'}
SIZES = {'pequena': ('Pequeña', 2, 4), 'mediana': ('Mediana', 3, 7), 'grande': ('Grande', 5, 9)}  # líneas, equipos por línea
MONTHS = (3, 6, 12)

KNOBS = (
    ('cumplimiento', 'Cumplimiento del preventivo', 'Qué tanto se hacen los preventivos en su fecha.'),
    ('fallas', 'Frecuencia de fallas', 'Cuántas averías correctivas hay por equipo al mes.'),
    ('inventario', 'Salud del inventario', 'Bajo = muchas refacciones por debajo del mínimo y órdenes esperando material.'),
    ('paros', 'Paros de línea', 'Cuántos paros reportan producción.'),
    ('backlog', 'Trabajo acumulado (backlog)', 'Cuántas órdenes quedan abiertas o atrasadas.'),
)

SCENARIOS = {
    'ordenada': ('Planta en orden', 'fa-circle-check', 'success',
                 'Preventivo al día, pocas fallas, inventario sano. Sirve para conocer el sistema funcionando bien.',
                 {'cumplimiento': 'alto', 'fallas': 'bajo', 'inventario': 'alto', 'paros': 'bajo', 'backlog': 'bajo'}),
    'reactiva': ('Apagando fuegos', 'fa-fire', 'danger',
                 'Muchas averías, preventivos atrasados y órdenes acumuladas. Para practicar priorizar y recuperar el control.',
                 {'cumplimiento': 'bajo', 'fallas': 'alto', 'inventario': 'medio', 'paros': 'alto', 'backlog': 'alto'}),
    'refacciones': ('Crisis de refacciones', 'fa-boxes-stacked', 'warning',
                    'Existencias por debajo del mínimo, órdenes detenidas por falta de material y reservas pendientes.',
                    {'cumplimiento': 'medio', 'fallas': 'medio', 'inventario': 'bajo', 'paros': 'medio', 'backlog': 'alto'}),
    'arranque': ('Arrancando la implantación', 'fa-seedling', 'info',
                 'Equipos dados de alta, pocos planes y poca historia. Para practicar armar planes y estrategias.',
                 {'cumplimiento': 'medio', 'fallas': 'medio', 'inventario': 'medio', 'paros': 'bajo', 'backlog': 'medio'}),
    'critica': ('Una línea crítica en problemas', 'fa-triangle-exclamation', 'danger',
                'La línea 1 concentra fallas repetidas y paros. Para practicar análisis de causa, RCM y reincidencia.',
                {'cumplimiento': 'medio', 'fallas': 'alto', 'inventario': 'medio', 'paros': 'alto', 'backlog': 'medio'}),
    'auditoria': ('Antes de una auditoría', 'fa-clipboard-check', 'primary',
                  'Planes legales y de seguridad con algunos vencidos y evidencias faltantes. Para practicar cumplimiento.',
                  {'cumplimiento': 'medio', 'fallas': 'bajo', 'inventario': 'alto', 'paros': 'bajo', 'backlog': 'medio'}),
}

# Catálogo de tipos de equipo: (categoría, nombre, fabricante, modelo, sistema, especialidad, costo, paro/h, peso de criticidad)
EQUIPMENT_TYPES = [
    ('Prensa', 'Prensa hidráulica', 'Schuler', 'HP-150', 'HID', 'Mecánico', 850000, 4500, 3),
    ('Banda', 'Banda transportadora', 'Interroll', 'BT-400', None, 'Mecánico', 120000, 1500, 1),
    ('Robot', 'Robot de soldadura', 'Fanuc', 'ARC Mate 100', 'ELEC', 'Electrónico', 1400000, 6000, 3),
    ('Inyectora', 'Inyectora de plástico', 'Engel', 'Victory 200', 'HID', 'Mecánico', 2100000, 7000, 3),
    ('CNC', 'Centro de maquinado CNC', 'Haas', 'VF-2', 'ELEC', 'Electrónico', 1600000, 5000, 2),
    ('Horno', 'Horno de curado', 'Despatch', 'LCC-2', 'ELEC', 'Eléctrico', 450000, 3000, 2),
    ('Probador', 'Banco de pruebas eléctricas', 'Keysight', 'TS-500', 'ELEC', 'Electrónico', 380000, 2500, 1),
    ('Empacadora', 'Empacadora automática', 'Bosch', 'Pack 301', None, 'Mecánico', 520000, 2800, 1),
    ('Atornilladora', 'Estación de atornillado', 'Atlas Copco', 'Tensor ST', 'AIRE', 'Mecánico', 160000, 1200, 1),
]
UTILITIES = [
    ('Compresor', 'Compresor de tornillo', 'Atlas Copco', 'GA 37', 'AIRE', 'Mecánico', 650000, 5000, 3, 'CM'),
    ('Secador', 'Secador de aire', 'Atlas Copco', 'FD 50', 'AIRE', 'Mecánico', 140000, 2000, 2, 'CM'),
    ('Chiller', 'Chiller de agua helada', 'Carrier', '30RB', 'ENF', 'Refrigeración', 900000, 4000, 2, 'CM'),
    ('Tablero eléctrico', 'Tablero general de baja tensión', 'Schneider Electric', 'Prisma P', 'ELEC', 'Eléctrico', 300000, 8000, 3, 'SUB'),
    ('Subestación', 'Subestación eléctrica 750 kVA', 'Prolec GE', '750 kVA', 'ELEC', 'Eléctrico', 1200000, 9000, 3, 'SUB'),
]
PARTS_BY_CATEGORY = {
    'Prensa': [('Sello hidráulico 80 mm', 'Sellos', 'Parker', 650), ('Filtro hidráulico 10 µm', 'Filtros', 'Hydac', 980),
               ('Válvula direccional 4/3', 'Hidráulica', 'Rexroth', 7400)],
    'Banda': [('Banda de PVC 400 mm', 'Bandas', 'Habasit', 3200), ('Rodamiento 6205-2RS', 'Rodamientos', 'SKF', 190),
              ('Motorreductor 0.5 HP', 'Motores', 'SEW', 8900)],
    'Robot': [('Punta de contacto 1.2 mm', 'Soldadura', 'Fanuc', 45), ('Antorcha de soldadura', 'Soldadura', 'Binzel', 6200),
              ('Batería de encoder', 'Electrónica', 'Fanuc', 1300)],
    'Inyectora': [('Resistencia de banda 400 W', 'Calefacción', 'Watlow', 1100), ('Termopar tipo J', 'Sensores', 'Omega', 420),
                  ('Aceite hidráulico ISO 46 (cubeta)', 'Lubricantes', 'Mobil', 1900)],
    'CNC': [('Portaherramientas BT40', 'Herramental', 'Haas', 2300), ('Refrigerante soluble 20 L', 'Lubricantes', 'Blaser', 2600)],
    'Horno': [('Resistencia tubular 3 kW', 'Calefacción', 'Watlow', 2400), ('Controlador de temperatura', 'Control', 'Honeywell', 5200)],
    'Probador': [('Punta de prueba tipo pogo', 'Electrónica', 'Ingun', 85), ('Fuente de poder 24 V', 'Electrónica', 'Mean Well', 1400)],
    'Empacadora': [('Cuchilla de corte', 'Herramental', 'Bosch', 1700), ('Sensor fotoeléctrico', 'Sensores', 'Sick', 2100)],
    'Atornilladora': [('Embrague de atornillador', 'Herramental', 'Atlas Copco', 3600)],
    'Compresor': [('Filtro de aceite GA 37', 'Filtros', 'Atlas Copco', 1250), ('Separador aire-aceite', 'Filtros', 'Atlas Copco', 4800),
                  ('Aceite para compresor 20 L', 'Lubricantes', 'Atlas Copco', 5600)],
    'Secador': [('Purga automática de condensados', 'Neumática', 'Atlas Copco', 2900)],
    'Chiller': [('Filtro deshidratador', 'Refrigeración', 'Danfoss', 1300)],
    'Tablero eléctrico': [('Interruptor termomagnético 3x100 A', 'Eléctrico', 'Schneider Electric', 4300)],
    'Subestación': [('Fusible de potencia 25 kV', 'Eléctrico', 'S&C', 3900)],
}
PLANS_BY_CATEGORY = {
    'Prensa': ('Preventivo mensual de prensas', 'months', 1, ['Revisar nivel y fugas de aceite hidráulico', 'Verificar presión de trabajo',
                                                             'Inspeccionar guardas y paros de emergencia']),
    'Banda': ('Inspección quincenal de bandas', 'weeks', 2, ['Revisar tensión y alineación de banda', 'Lubricar rodamientos de rodillos']),
    'Robot': ('Preventivo trimestral de robots', 'months', 3, ['Respaldar programa del robot', 'Revisar cableado del brazo',
                                                               'Cambiar punta de contacto']),
    'Inyectora': ('Preventivo mensual de inyectoras', 'months', 1, ['Revisar resistencias y termopares', 'Revisar nivel de aceite']),
    'CNC': ('Preventivo mensual de CNC', 'months', 1, ['Limpiar virutas y filtros de refrigerante', 'Verificar concentración de refrigerante']),
    'Horno': ('Preventivo bimestral de hornos', 'months', 2, ['Medir consumo de resistencias', 'Verificar calibración del controlador']),
    'Probador': ('Verificación mensual de bancos de prueba', 'months', 1, ['Verificar con patrón de referencia']),
    'Empacadora': ('Preventivo mensual de empacadoras', 'months', 1, ['Afilar o cambiar cuchilla', 'Limpiar sensores']),
    'Atornilladora': ('Calibración semestral de atornilladoras', 'months', 6, ['Verificar par con transductor']),
    'Compresor': ('Inspección mensual de compresores', 'months', 1, ['Revisar nivel de aceite', 'Purgar condensados',
                                                                    'Limpiar filtro de admisión']),
    'Secador': ('Inspección mensual de secadores', 'months', 1, ['Verificar punto de rocío']),
    'Chiller': ('Preventivo trimestral de chiller', 'months', 3, ['Limpiar condensador', 'Revisar presiones de refrigerante']),
    'Tablero eléctrico': ('Termografía semestral de tableros', 'months', 6, ['Termografía de conexiones principales',
                                                                            'Reapriete de conexiones']),
    'Subestación': ('Mantenimiento anual de subestación', 'years', 1, ['Prueba de aceite dieléctrico', 'Prueba de resistencia de aislamiento']),
}
LEGAL = {'Subestación': 'NOM-029-STPS', 'Tablero eléctrico': 'NOM-029-STPS', 'Compresor': 'NOM-020-STPS', 'Prensa': 'NOM-004-STPS'}
FAILURES = {
    'Mecánico': [('Ruido anormal en rodamiento', 'mantenimiento', 'desgaste'), ('Fuga de aceite', 'material', 'sellado'),
                 ('Banda desalineada', 'operacion', 'ajuste'), ('Atasco de material', 'operacion', 'bloqueo')],
    'Electrónico': [('Falla de comunicación con PLC', 'externa', 'electrico'), ('Sensor sin señal', 'material', 'electrico'),
                    ('Alarma de servomotor', 'mantenimiento', 'electrico')],
    'Eléctrico': [('Disparo de interruptor', 'externa', 'electrico'), ('Punto caliente en conexión', 'mantenimiento', 'electrico'),
                  ('Resistencia abierta', 'material', 'electrico')],
    'Refrigeración': [('Baja presión de refrigerante', 'material', 'fuga'), ('Alta temperatura de agua', 'mantenimiento', 'ensuciamiento')],
}
TECHS = ['Carlos Ruiz', 'Sofía Lara', 'Miguel Ángel Soto', 'Daniela Pineda', 'Héctor Gallardo', 'Paola Ríos']

# Parámetros por nivel
P_ON_TIME = {'bajo': 0.45, 'medio': 0.75, 'alto': 0.95}
P_SKIP = {'bajo': 0.30, 'medio': 0.10, 'alto': 0.02}
FAIL_RATE = {'bajo': 0.10, 'medio': 0.30, 'alto': 0.75}          # averías por equipo por mes (se ajusta por criticidad)
STOCK_OK = {'bajo': 0.35, 'medio': 0.70, 'alto': 0.95}          # parte de artículos por encima del mínimo
STOPS_PER_MONTH = {'bajo': 2, 'medio': 6, 'alto': 14}
OPEN_FRACTION = {'bajo': 0.05, 'medio': 0.15, 'alto': 0.35}     # de las órdenes del último mes, cuántas siguen abiertas


class NotAllowed(RuntimeError):
    pass


@dataclass
class Options:
    scenario: str = 'ordenada'
    size: str = 'mediana'
    months: int = 6
    cumplimiento: str = 'alto'
    fallas: str = 'bajo'
    inventario: str = 'alto'
    paros: str = 'bajo'
    backlog: str = 'bajo'
    seed: int = 0

    @classmethod
    def from_form(cls, form):
        scenario = form.get('escenario') if form.get('escenario') in SCENARIOS else 'ordenada'
        defaults = SCENARIOS[scenario][4]
        opts = cls(scenario=scenario)
        opts.size = form.get('tamano') if form.get('tamano') in SIZES else 'mediana'
        try:
            opts.months = int(form.get('meses') or 6)
        except ValueError:
            opts.months = 6
        opts.months = opts.months if opts.months in MONTHS else 6
        for key, _, _ in KNOBS:
            value = form.get(key)
            setattr(opts, key, value if value in LEVELS else defaults[key])
        try:
            opts.seed = int(form.get('semilla') or 0)
        except ValueError:
            opts.seed = 0
        return opts


def allowed():
    """Sólo en Pruebas y Capacitación."""
    return config.SAMI_ENV != 'produccion'


def is_empty():
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    return Equipment.query.count() == 0 and WorkOrder.query.count() == 0


def _next_batch():
    from app.models.equipment import Equipment
    n = 1
    while Equipment.query.filter(Equipment.code.like(f'E{n}-%')).first() is not None:
        n += 1
    return n


def generate(opts, user=None, now=None):
    """Genera la planta de ejemplo y devuelve un resumen. Lanza NotAllowed en Producción."""
    if not allowed():
        raise NotAllowed('Los datos de ejemplo sólo se cargan en Pruebas o Capacitación, nunca en Producción.')
    return _Generator(opts, user, now or datetime.utcnow()).run()


class _Generator:
    def __init__(self, opts, user, now):
        self.o = opts
        self.user = user
        self.now = now.replace(microsecond=0)
        self.rnd = random.Random(opts.seed or None)
        self.batch = _next_batch()
        self.p = f'E{self.batch}-'
        self.summary = {}
        self.ot_seq = 0

    # --- utilidades ------------------------------------------------------------------------------------
    def code(self, text):
        return f'{self.p}{text}'

    def ago(self, days_max, days_min=0):
        seconds = self.rnd.uniform(days_min * 86400, days_max * 86400)
        return self.now - timedelta(seconds=seconds)

    def count(self, key, n=1):
        self.summary[key] = self.summary.get(key, 0) + n

    def next_ot(self):
        self.ot_seq += 1
        return self.code(f'OT{self.ot_seq:05d}')

    # --- pasos -----------------------------------------------------------------------------------------
    def run(self):
        from app import db
        from app.services.bootstrap import ensure_base_catalogs
        from app.services.money import base_code
        ensure_base_catalogs()                     # base nueva sin monedas: los equipos las exigen (llave foránea)
        try:
            self.cur = base_code() or 'MXN'
        except Exception:   # noqa: BLE001
            self.cur = 'MXN'
        self.people()
        self.structure()
        self.equipment()
        self.parts()
        self.plans()
        db.session.commit()
        self.preventive_history()
        self.correctives()
        self.line_stops()
        self.incidents()
        self.reservations()
        db.session.commit()
        self.summary['prefijo'] = self.p
        return self.summary

    def people(self):
        from app import db
        from app.core.access import assign_profile
        from app.core.models import Profile
        from app.models.user import User
        n_tech = {'pequena': 2, 'mediana': 4, 'grande': 6}[self.o.size]
        specs = [(f'tecnico{i + 1}', TECHS[i], 'tecnico') for i in range(n_tech)]
        specs += [('supervisor', 'Laura Méndez', 'supervisor'), ('lider', 'Jorge Díaz', 'line_leader')]
        self.techs, self.staff = [], {}
        for key, name, role in specs:
            username = f'e{self.batch}.{key}'
            u = User.query.filter_by(username=username).first()
            if u is None:
                u = User(username=username, email=f'{username}@ejemplo.invalid', full_name=f'{name} (ejemplo)',
                         department='Mantenimiento' if role != 'line_leader' else 'Producción', is_active=True, role=role)
                u.password_hash = '!ejemplo-sin-acceso'      # no corresponde a ninguna contraseña: no puede entrar
                db.session.add(u)
                db.session.flush()
                profile = Profile.query.filter_by(key=role).first()
                if profile:
                    assign_profile(u, profile)
                self.count('usuarios')
            if role == 'tecnico':
                self.techs.append(u)
            self.staff[key] = u
        self.requester = self.staff['lider']
        self.boss = self.user if getattr(self.user, 'id', None) else self.staff['supervisor']

    def structure(self):
        from app import db
        from app.blueprints.assets.models import AssetLocation
        from app.models.areas import Area
        from app.models.system import System
        lines, _ = SIZES[self.o.size][1], SIZES[self.o.size][2]
        plant = AssetLocation(level='planta', code=self.code('P1'), name=f'Planta de ejemplo {self.batch}')
        db.session.add(plant)
        db.session.flush()
        self.loc = {}
        for key, name, level in (('CM', 'Cuarto de máquinas', 'area'), ('SUB', 'Subestación', 'area')):
            self.loc[key] = AssetLocation(level=level, code=self.code(f'P1-{key}'), name=name, parent_id=plant.id)
            db.session.add(self.loc[key])
        self.lines = []
        for i in range(1, lines + 1):
            node = AssetLocation(level='linea', code=self.code(f'P1-L{i}'), name=f'Línea {i}', parent_id=plant.id)
            db.session.add(node)
            self.lines.append(node)
        self.count('ubicaciones', 3 + lines)
        self.systems = {}
        for key, name, where in (('AIRE', 'Aire comprimido', 'Cuarto de máquinas'), ('ELEC', 'Distribución eléctrica', 'Subestación'),
                                 ('ENF', 'Agua helada', 'Cuarto de máquinas'), ('HID', 'Hidráulica de líneas', 'Líneas')):
            s = System(code=self.code(key)[:20], name=name, location=where)
            db.session.add(s)
            self.systems[key] = s
        self.count('sistemas', 4)
        area = Area.query.filter_by(name='Producción').first()
        if area is None:
            area = Area(name='Producción', is_active=True)
            db.session.add(area)
        db.session.flush()
        self.areas = {}
        for line in self.lines:
            a = Area.query.filter_by(name=line.name, parent_id=area.id).first()
            if a is None:
                a = Area(name=line.name, parent_id=area.id, is_active=True)
                db.session.add(a)
            self.areas[line.id] = a
        db.session.flush()

    def _criticality(self, weight):
        r = self.rnd.random()
        return 'A' if r < 0.15 * weight else ('B' if r < 0.15 * weight + 0.4 else 'C')

    def equipment(self):
        from app import db
        from app.models.equipment import Equipment
        per_line = SIZES[self.o.size][2]
        self.eqs = []
        self.line_of = {}
        months_back = self.o.months
        for line_index, line in enumerate(self.lines, start=1):
            types = self.rnd.sample(EQUIPMENT_TYPES, k=min(per_line, len(EQUIPMENT_TYPES)))
            for n, (cat, name, maker, model, sys_key, spec, cost, stop_cost, weight) in enumerate(types, start=1):
                e = Equipment(code=self.code(f'L{line_index}-{cat[:3].upper()}{n:02d}'), name=f'{name} L{line_index}-{n:02d}',
                              category=cat, location='Planta de ejemplo', plant_section=line.name, location_id=line.id,
                              system_id=self.systems[sys_key].id if sys_key else None, manufacturer=maker, model=model,
                              serial_number=f'SN{self.rnd.randint(100000, 999999)}', recommended_specialty=spec,
                              status='Operativo', criticality=self._criticality(weight), currency_code=self.cur,
                              equipment_cost=float(cost), downtime_cost=float(stop_cost), asset_level='equipo',
                              installation_date=date.today() - timedelta(days=self.rnd.randint(400, 3000)),
                              estimated_life_hours=float(self.rnd.choice((40000, 60000, 80000))),
                              operating_time_method='manual_fixed', daily_operating_hours=16.0, operating_days_per_week=6,
                              strategies='sistematico' + (',condicion' if weight >= 2 else ''))
                if self.o.scenario == 'critica' and line_index == 1:
                    e.criticality = 'A'
                e.calculate_repair_cost()
                db.session.add(e)
                self.eqs.append(e)
                self.line_of[id(e)] = line
        for cat, name, maker, model, sys_key, spec, cost, stop_cost, weight, where in UTILITIES[:3 + (self.o.size != 'pequena') * 2]:
            e = Equipment(code=self.code(f'{cat[:3].upper()}-01'), name=f'{name} 1', category=cat, location='Planta de ejemplo',
                          plant_section=self.loc[where].name, location_id=self.loc[where].id, system_id=self.systems[sys_key].id,
                          manufacturer=maker, model=model, recommended_specialty=spec, status='Operativo',
                          criticality=self._criticality(weight), currency_code=self.cur, equipment_cost=float(cost),
                          downtime_cost=float(stop_cost), asset_level='equipo', operating_time_method='manual_fixed',
                          daily_operating_hours=24.0, operating_days_per_week=7,
                          installation_date=date.today() - timedelta(days=self.rnd.randint(800, 4000)),
                          strategies='sistematico,predictivo' + (',reglamentario' if cat in LEGAL else ''),
                          has_legal_maintenance=cat in LEGAL, legal_requirements=LEGAL.get(cat))
            e.calculate_repair_cost()
            db.session.add(e)
            self.eqs.append(e)
        db.session.flush()
        # Componentes de los equipos críticos
        for e in [x for x in self.eqs if x.criticality == 'A'][:6]:
            comp = Equipment(code=f'{e.code}-M1', name=f'Motor principal de {e.name.lower()}', category='Motor eléctrico',
                             location=e.location, plant_section=e.plant_section, location_id=e.location_id, parent_id=e.id,
                             asset_level='componente', manufacturer='WEG', status='Operativo', criticality='A',
                             currency_code=self.cur, strategies='predictivo')
            db.session.add(comp)
            self.count('componentes')
        for e in self.eqs:
            e.update_operating_hours()
        if self.o.months and months_back:
            pass
        self.count('equipos', len(self.eqs))
        db.session.flush()

    def parts(self):
        from app import db
        from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart
        self.parts_by_cat = {}
        self.low_parts = []
        seq = 0
        for cat in sorted({e.category for e in self.eqs}):
            for name, category, brand, price in PARTS_BY_CATEGORY.get(cat, []):
                seq += 1
                consumable = any(w in name.lower() for w in ('aceite', 'refrigerante', 'punta de contacto'))
                part = SparePart(code=self.code(f'REF{seq:04d}'), name=name, item_type='consumable' if consumable else 'spare',
                                 unit='pieza' if not consumable else 'cubeta', category=category, brand=brand,
                                 supplier=self.rnd.choice(['Refacciones Industriales del Norte', 'Suministros del Bajío',
                                                           'Distribuidora Técnica de Occidente']),
                                 currency_code=self.cur, unit_price=Decimal(str(price)), is_active=True,
                                 criticality=self.rnd.choice(['medium', 'high', 'critical', 'low']),
                                 stock_class=self.rnd.choice(['A', 'A', 'B', 'C']))
                db.session.add(part)
                db.session.flush()
                minimum = self.rnd.choice((2, 3, 4, 5))
                ok = self.rnd.random() < STOCK_OK[self.o.inventario]
                current = self.rnd.randint(minimum + 1, minimum * 3) if ok else self.rnd.randint(0, max(0, minimum - 1))
                db.session.add(InventoryStock(spare_part_id=part.id, warehouse='General',
                                              location_shelf=f'{self.rnd.choice("ABCD")}-{self.rnd.randint(1, 9):02d}',
                                              current_stock=current, minimum_stock=minimum, reorder_point=minimum + 1,
                                              maximum_stock=minimum * 4))
                if not ok:
                    self.low_parts.append(part)
                self.parts_by_cat.setdefault(cat, []).append(part)
                self.count('refacciones')
        for e in self.eqs:
            for part in self.parts_by_cat.get(e.category, [])[:2]:
                db.session.add(EquipmentSparePart(equipment_id=e.id, spare_part_id=part.id,
                                                  quantity_required=self.rnd.choice((1, 1, 2))))
        db.session.flush()

    def plans(self):
        from app import db
        from app.models.frequency_group import FrequencyGroup
        from app.models.preventive_activity import PreventiveActivity
        from app.models.standard_activity import StandardActivity
        self.groups = []
        cats = sorted({e.category for e in self.eqs})
        if self.o.scenario == 'arranque':
            cats = cats[:max(1, len(cats) // 3)]         # pocos planes: el resto queda por armar
        act_seq = 0
        for cat in cats:
            if cat not in PLANS_BY_CATEGORY:
                continue
            name, ftype, fvalue, activities = PLANS_BY_CATEGORY[cat]
            legal = cat in LEGAL and self.o.scenario in ('auditoria', 'ordenada', 'refacciones', 'reactiva', 'critica')
            g = FrequencyGroup(name=f'{name} ({self.p.rstrip("-")})', description=f'Plan de ejemplo para {cat.lower()}',
                               freq_type=ftype, freq_value=fvalue, tolerance_days=3 if ftype != 'years' else 15,
                               responsible_role='specialized', is_active=True, plan_status='activo',
                               assigned_to_id=self.rnd.choice(self.techs).id, is_legal_requirement=legal,
                               legal_reference=LEGAL.get(cat) if legal else None)
            g.equipments = [e for e in self.eqs if e.category == cat]
            db.session.add(g)
            db.session.flush()
            for text in activities:
                act_seq += 1
                db.session.add(PreventiveActivity(code=self.code(f'ACT{act_seq:03d}'), name=text, group_id=g.id, is_active=True))
                if not StandardActivity.query.filter_by(name=text).first():
                    db.session.add(StandardActivity(name=text, category=cat, is_active=True, estimated_duration_min=
                                                    self.rnd.choice((15, 20, 30, 45, 60)), default_freq_type=ftype,
                                                    default_freq_value=fvalue))
            self.groups.append(g)
        self.count('planes', len(self.groups))
        db.session.flush()

    def _interval(self, g):
        return {'days': timedelta(days=g.freq_value), 'weeks': timedelta(weeks=g.freq_value),
                'months': timedelta(days=30 * g.freq_value), 'years': timedelta(days=365 * g.freq_value)}[g.freq_type]

    def preventive_history(self):
        """Simula las ejecuciones de cada plan en los meses de historia: a tiempo, tarde u omitidas."""
        from app import db
        from app.models.preventive_execution_log import PreventiveExecutionLog
        from app.models.preventive_schedule import PreventiveSchedule
        from app.models.work_order import WorkOrder
        from app.services import schedule_service
        start = self.now - timedelta(days=30 * self.o.months)
        history = self.o.scenario != 'arranque'
        for g in self.groups:
            schedule_service.sync_group_schedules(g, commit=False)
            db.session.flush()
            step = self._interval(g)
            tol = timedelta(days=g.tolerance_days or 2)
            n_acts = len(PLANS_BY_CATEGORY.get(g.equipments[0].category, ('', '', '', ['x']))[3]) if g.equipments else 1
            for s in PreventiveSchedule.query.filter_by(group_id=g.id).filter(PreventiveSchedule.equipment_id.isnot(None)):
                due = start + timedelta(days=self.rnd.uniform(0, step.days or 1))
                last = None
                while history and due < self.now:
                    roll = self.rnd.random()
                    if roll < P_SKIP[self.o.cumplimiento]:
                        # omitido: queda vencido y el siguiente se reprograma desde esa fecha
                        if due + step >= self.now:
                            break
                        due = due + step
                        continue
                    on_time = self.rnd.random() < P_ON_TIME[self.o.cumplimiento]
                    delay = timedelta(days=self.rnd.uniform(-1, tol.days)) if on_time else \
                        tol + timedelta(days=self.rnd.uniform(2, 15))
                    when = min(due + delay, self.now - timedelta(hours=1))
                    tech = self.rnd.choice(self.techs)
                    minutes = self.rnd.choice((20, 30, 45, 60, 90))
                    wo = WorkOrder(number=self.next_ot(), equipment_id=s.equipment_id, work_type='preventive',
                                   problem_description=f'Preventivo: {g.name}', created_by_id=self.boss.id,
                                   assigned_to_id=tech.id, created_at=due - timedelta(days=2), assigned_at=due - timedelta(days=1),
                                   start_date=when - timedelta(minutes=minutes), completion_date=when, closed_at=when,
                                   closed_by_id=self.boss.id, status='closed', preventive_schedule_id=s.id,
                                   work_performed='Se realizaron las actividades del plan.', completion_state='total')
                    db.session.add(wo)
                    db.session.flush()
                    db.session.add(PreventiveExecutionLog(group_id=g.id, equipment_id=s.equipment_id, executed_at=when,
                                                          executed_by_id=tech.id, work_order_id=wo.id, duration_minutes=minutes,
                                                          completed_activities=n_acts, total_activities=n_acts,
                                                          notes='Ejecución de ejemplo'))
                    last = when
                    self.count('preventivos ejecutados')
                    due = when + step
                s.last_execution_date = last
                s.next_due_date = due if last or not history else start + step
                if s.next_due_date < self.now:
                    self.count('preventivos vencidos')
        db.session.flush()

    def _fail_rate(self, e):
        base = FAIL_RATE[self.o.fallas] * {'A': 1.4, 'B': 1.0, 'C': 0.6}.get(e.criticality, 1.0)
        if self.o.scenario == 'critica':
            base *= 3.0 if self.line_of.get(id(e)) is self.lines[0] else 0.5
        return base

    def correctives(self):
        from app import db
        from app.models.work_order import WorkOrder
        open_fraction = OPEN_FRACTION[self.o.backlog]
        days = 30 * self.o.months
        self.open_orders = []
        for e in self.eqs:
            expected = self._fail_rate(e) * self.o.months
            n = self._poisson(expected)
            last_failure = None
            for _ in range(n):
                spec = e.recommended_specialty or 'Mecánico'
                text, cause, mechanism = self.rnd.choice(FAILURES.get(spec, FAILURES['Mecánico']))
                if self.o.scenario == 'critica' and last_failure and self.rnd.random() < 0.5:
                    text, cause, mechanism = last_failure          # reincidencia: misma falla
                created = self.ago(days)
                if self.o.scenario == 'critica' and self.rnd.random() < 0.4:
                    created = self.ago(25)
                last_failure = (text, cause, mechanism)
                priority = self.rnd.choices(['P0', 'P1', 'P2', 'P3'], weights=(1, 3, 5, 2))[0]
                due_hours = {'P0': 4, 'P1': 24, 'P2': 72, 'P3': 336}[priority]
                tech = self.rnd.choice(self.techs)
                repair = self.rnd.lognormvariate(math.log(2.5), 0.7)
                downtime = round(repair * self.rnd.uniform(0.6, 1.3), 1) if e.criticality != 'C' else round(repair * 0.3, 1)
                recent = created > self.now - timedelta(days=30)
                stays_open = recent and self.rnd.random() < open_fraction * 2.2
                wo = WorkOrder(number=self.next_ot(), equipment_id=e.id, work_type='corrective', problem_description=text,
                               created_by_id=self.requester.id, created_at=created, detected_at=created,
                               priority_level=priority, priority_due_at=created + timedelta(hours=due_hours),
                               failure_type=text, cause_category=cause, failure_mechanism=mechanism)
                if stays_open:
                    state = self.rnd.choices(['open', 'assigned', 'in_progress'], weights=(2, 3, 2))[0]
                    wo.status = state
                    if state != 'open':
                        wo.assigned_to_id, wo.assigned_at = tech.id, created + timedelta(hours=1)
                    if state == 'in_progress':
                        wo.start_date = created + timedelta(hours=2)
                    if self.o.inventario == 'bajo' and self.rnd.random() < 0.6:
                        wo.pending_reason = 'repuesto'
                    elif self.rnd.random() < 0.2:
                        wo.pending_reason = 'parada'
                    self.open_orders.append(wo)
                    self.count('órdenes abiertas')
                else:
                    start = created + timedelta(hours=self.rnd.uniform(0.3, due_hours * (0.4 if self.o.backlog == 'bajo' else 1.2)))
                    end = start + timedelta(hours=repair)
                    end = min(end, self.now - timedelta(minutes=30))
                    start = min(start, end - timedelta(minutes=20))
                    wo.status = 'closed'
                    wo.assigned_to_id, wo.assigned_at = tech.id, created + timedelta(minutes=30)
                    wo.start_date, wo.completion_date = start, end
                    wo.closed_at, wo.closed_by_id = end + timedelta(hours=self.rnd.uniform(1, 30)), self.boss.id
                    wo.back_in_service_at = end
                    wo.downtime_hours = downtime
                    wo.completion_state = 'total'
                    wo.work_performed = 'Se corrigió la falla y se probó el equipo en operación.'
                    wo.root_cause = {'mantenimiento': 'Falta de inspección a tiempo', 'material': 'Pieza al final de su vida útil',
                                     'operacion': 'Ajuste incorrecto en el cambio de modelo', 'externa': 'Variación del suministro'}[cause]
                    self.count('órdenes cerradas')
                db.session.add(wo)
        db.session.flush()

    def _poisson(self, lam):
        if lam <= 0:
            return 0
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.rnd.random()
            if p <= limit:
                return k
            k += 1

    def line_stops(self):
        from app import db
        from app.blueprints.line_stops.models import LineStop, LineStopStatus
        per_month = STOPS_PER_MONTH[self.o.paros] * len(self.lines) / 3.0
        total = self._poisson(per_month * self.o.months)
        for _ in range(total):
            line = self.lines[0] if (self.o.scenario == 'critica' and self.rnd.random() < 0.6) else self.rnd.choice(self.lines)
            started = self.ago(30 * self.o.months)
            minutes = self.rnd.lognormvariate(math.log(35), 0.8)
            status = self.rnd.choices([LineStopStatus.RESOLVED, LineStopStatus.DISCARDED, LineStopStatus.CONFIRMED],
                                      weights=(8, 1, 1 if started < self.now - timedelta(days=2) else 4))[0]
            stop = LineStop(area=line.name, area_id=self.areas[line.id].id, started_by_id=self.requester.id, started_at=started,
                            initial_comment=self.rnd.choice(['Equipo detenido por alarma', 'Falta de aire comprimido',
                                                             'Atasco en transportador', 'Falla de calidad, se detiene la línea']),
                            status=status)
            if status != LineStopStatus.PENDING:
                stop.supervisor_decision = status != LineStopStatus.DISCARDED
                stop.supervisor_id, stop.supervisor_decided_at = self.staff['supervisor'].id, started + timedelta(minutes=5)
            if status == LineStopStatus.RESOLVED:
                stop.resolved_at = min(started + timedelta(minutes=minutes), self.now)
                stop.resolved_by_id = self.rnd.choice(self.techs).id
                stop.resolution_comment = 'Se restableció la operación.'
                stop.total_duration_seconds = int((stop.resolved_at - started).total_seconds())
                stop.downtime_hours = round(stop.total_duration_seconds / 3600.0, 2)
            db.session.add(stop)
            self.count('paros de línea')
        db.session.flush()

    def incidents(self):
        from app import db
        from app.blueprints.incidents.models import Incident
        n = {'bajo': 1, 'medio': 3, 'alto': 6}[self.o.backlog]
        for i in range(n):
            e = self.rnd.choice(self.eqs)
            db.session.add(Incident(number=self.code(f'AV{i + 1:04d}'), title=self.rnd.choice(
                ['Ruido anormal al arrancar', 'Goteo de aceite bajo el equipo', 'Guarda floja', 'Sensor intermitente']),
                description='Aviso de ejemplo reportado por producción.', category='Mecánica', priority='medium',
                equipment_id=e.id, reported_by_id=self.requester.id, status='new', affects_production=self.rnd.random() < 0.4,
                created_at=self.ago(5)))
            self.count('avisos')
        db.session.flush()

    def reservations(self):
        from app import db
        from app.blueprints.spare_parts.reservations import MaterialReservation
        for wo in [o for o in self.open_orders if o.pending_reason == 'repuesto']:
            equipment = next((e for e in self.eqs if e.id == wo.equipment_id), None)
            options = self.parts_by_cat.get(equipment.category, []) if equipment else []
            if not options:
                continue
            part = self.rnd.choice(options)
            db.session.add(MaterialReservation(spare_part_id=part.id, work_order_id=wo.id, quantity=self.rnd.choice((1, 2, 3)),
                                               note='Material para la orden (ejemplo)', created_by_id=self.boss.id))
            self.count('reservas de material')
        db.session.flush()
