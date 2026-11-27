"""Datos de ejemplo por escenario para los entornos de Pruebas y Capacitación (NUNCA en Producción).

Recorre los flujos reales del sistema, uno por uno, para que cada pantalla tenga qué mostrar:
aviso → revisión → OT → asignación → ejecución (falla, causa, mecanismo, material, herramientas, bloqueo LOTO)
→ cierre y validación; preventivos con mediciones; compras y consumos; servicios externos en otras monedas
(algunos con su OT); autónomo de operadores; paros de línea; análisis de falla y lecciones; RCM; ventanas de
paro; minutas con tareas; lecturas de horómetro y tasas de cambio históricas. Más de mil registros.

El usuario elige la situación de la planta (en orden, apagando fuegos, crisis de refacciones…) y unos ajustes
(tamaño, meses de historia, cumplimiento, fallas, inventario, paros, backlog). Con eso se genera una planta
ficticia con historia: ubicaciones, sistemas, equipos y componentes, refacciones con existencias, planes
preventivos con ejecuciones a tiempo / tarde / omitidas, órdenes correctivas con tiempos y paros, paros de
línea, avisos y reservas de material.

Todo lleva un prefijo por carga (E1-, E2-…) para no chocar con datos capturados a mano, y antes de generar se
hace un respaldo de la base del entorno. Los usuarios de ejemplo no pueden iniciar sesión.
"""
from dataclasses import dataclass
from datetime import datetime

import config

LEVELS = ('bajo', 'medio', 'alto')
LEVEL_LABELS = {'bajo': 'Bajo', 'medio': 'Medio', 'alto': 'Alto'}
SIZES = {'pequena': ('Pequeña', 2, 5), 'mediana': ('Mediana', 3, 7), 'grande': ('Grande', 5, 9)}  # líneas, equipos por línea
MONTHS = (3, 6, 12, 24)
DEFAULT_MONTHS = 12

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
TECHS = ['Carlos Ruiz', 'Sofía Lara', 'Miguel Ángel Soto', 'Daniela Pineda', 'Héctor Gallardo', 'Paola Ríos',
         'Ricardo Montes', 'Fernanda Cruz']
LEADERS = ['Jorge Díaz', 'Alejandra Vega', 'Rubén Ortega', 'Mónica Salas', 'Iván Treviño']
OPERATORS = ['Luis Herrera', 'Karla Núñez', 'Óscar Medina', 'Brenda Flores']
# Qué mide cada actividad: (palabra clave, unidad, mínimo, máximo)
MEASURES = [('presión de trabajo', 'bar', 140, 180), ('consumo de resistencias', 'A', 10, 14), ('punto de rocío', '°C', 2, 6),
            ('termografía', '°C', 20, 65), ('concentración de refrigerante', '%', 5, 8), ('par con transductor', 'N·m', 9.5, 10.5),
            ('presiones de refrigerante', 'psi', 55, 75), ('resistencia de aislamiento', 'MΩ', 100, None),
            ('patrón de referencia', 'V', 23.9, 24.1), ('nivel de aceite', '%', 60, 100)]
# Proveedores de servicio externo: (nombre, moneda, especialidad, (min, max) del costo en esa moneda)
PROVIDERS = [('Siemens Servicios Industriales', 'USD', 'Electrónico', (900, 6500)),
             ('Fanuc Field Service', 'USD', 'Electrónico', (1500, 9000)),
             ('Engel Austria Service', 'EUR', 'Mecánico', (1200, 8000)),
             ('Atlas Copco Service', 'USD', 'Mecánico', (600, 4200)),
             ('Termografía y Predictivo del Bajío', 'MXN', 'Eléctrico', (6500, 28000)),
             ('Talleres Hidráulicos de Querétaro', 'MXN', 'Mecánico', (4500, 45000)),
             ('Ingeniería Eléctrica Prolec', 'MXN', 'Eléctrico', (12000, 90000)),
             ('Carrier Servicio Autorizado', 'USD', 'Refrigeración', (800, 5200))]
EXTERNAL_JOBS = {'Electrónico': ['Reparación de tarjeta de control', 'Calibración de servo y encoder', 'Actualización de firmware del controlador'],
                 'Mecánico': ['Rectificado de vástago', 'Overhaul de bomba hidráulica', 'Cambio de husillo', 'Mantenimiento mayor de compresor'],
                 'Eléctrico': ['Estudio termográfico de tableros', 'Pruebas a transformador', 'Rebobinado de motor'],
                 'Refrigeración': ['Recarga de refrigerante y prueba de fugas', 'Cambio de compresor del chiller']}
RATE_START = {'USD': 18.9, 'EUR': 20.6}             # MXN por unidad al inicio de la historia (se mueve poco a poco)
TOOLS = [('Multímetro digital', 'Medición / calibración', 'Fluke', True), ('Cámara termográfica', 'Medición / calibración', 'Flir', True),
         ('Torquímetro 10-100 N·m', 'Medición / calibración', 'Tohnichi', True), ('Analizador de vibraciones', 'Diagnóstico', 'SKF', True),
         ('Juego de llaves combinadas', 'Manual', 'Urrea', False), ('Taladro inalámbrico', 'Eléctrica', 'DeWalt', False),
         ('Pistola de impacto neumática', 'Neumática', 'Ingersoll Rand', False), ('Polipasto 1 t', 'Izaje', 'Yale', True),
         ('Kit de candados LOTO', 'Seguridad / EPP', 'Master Lock', False), ('Megóhmetro 1 kV', 'Medición / calibración', 'Megger', True),
         ('Extractor de rodamientos', 'Manual', 'SKF', False), ('Equipo de soldadura MIG', 'Soldadura', 'Lincoln', False)]
AUTONOMOUS = {'Prensa': ['Limpieza de mesa y guardas', 'Revisar fugas visibles'], 'Banda': ['Limpieza de rodillos', 'Revisar tensión visual'],
              'Robot': ['Limpieza de boquilla', 'Revisar cables del brazo'], 'Inyectora': ['Limpieza de tolva', 'Revisar temperatura de barril'],
              'CNC': ['Retirar viruta', 'Revisar nivel de refrigerante'], 'Horno': ['Limpieza de filtros de aire'],
              'Probador': ['Limpieza de puntas'], 'Empacadora': ['Limpieza de sensores'], 'Atornilladora': ['Revisar mangueras de aire'],
              'Compresor': ['Revisar nivel de aceite', 'Purgar condensados'], 'Secador': ['Revisar indicador de punto de rocío'],
              'Chiller': ['Revisar temperatura de salida'], 'Tablero eléctrico': ['Revisar indicadores y ventiladores'],
              'Subestación': ['Inspección visual y limpieza del área']}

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
    months: int = 12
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
            opts.months = int(form.get('meses') or DEFAULT_MONTHS)
        except ValueError:
            opts.months = DEFAULT_MONTHS
        opts.months = opts.months if opts.months in MONTHS else DEFAULT_MONTHS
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
    from app.services.sample_generator import Generator
    return Generator(opts, user, now or datetime.utcnow()).run()


