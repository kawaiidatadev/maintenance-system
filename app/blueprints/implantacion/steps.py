"""Ruta de implantación del mantenimiento: fases y pasos en orden, con verificación automática.

Cada paso tiene ``check`` (función que mira los datos y devuelve (hechos, meta, texto)) o es manual (se
confirma con una evidencia escrita). Meta 0 = no aplica todavía (no cuenta como hecho).
"""
from dataclasses import dataclass, field

from app import db


@dataclass
class Step:
    key: str
    title: str
    why: str
    how: tuple = ()
    who: str = ''
    endpoint: str = ''
    args: dict = field(default_factory=dict)
    action: str = 'Ir al paso'
    check: object = None
    output: str = ''
    module: str = ''


@dataclass
class Phase:
    key: str
    title: str
    goal: str
    duration: str
    icon: str
    steps: tuple = ()


def _count(model, *filters):
    q = db.session.query(db.func.count(model.id))
    for f in filters:
        q = q.filter(f)
    return q.scalar() or 0


def _equipment():
    from app.models.equipment import Equipment
    return Equipment


def c_company():
    from app.models.setting import Setting
    name = (Setting.get('company_name') or '').strip()
    ok_name = bool(name) and name not in ('Sistema de Mantenimiento', 'Mi Empresa')
    ok_logo = bool(Setting.get('company_logo'))
    return int(ok_name) + int(ok_logo), 2, ('nombre listo' if ok_name else 'falta el nombre') + (' · logo listo' if ok_logo else ' · falta el logo')


def c_areas():
    from app.models.areas import Area, AreaResponsible
    n, r = _count(Area, Area.is_active.is_(True)), _count(AreaResponsible, AreaResponsible.is_active.is_(True))
    return int(n > 0) + int(r > 0), 2, f'{n} zonas, {r} responsables'


def c_users():
    from app.models.user import User
    total = _count(User, User.is_active.is_(True))
    tec = _count(User, User.is_active.is_(True), User.role == 'tecnico')
    return int(total >= 2) + int(tec >= 1), 2, f'{total} usuarios activos, {tec} técnicos'


def c_second_admin():
    from app.services.succession import active_admins, valid_successors
    n, s = len(active_admins()), len(valid_successors())
    return int(n >= 2 or s >= 1), 1, f'{n} administrador(es), {s} sucesor(es)'


def c_backup():
    from app.core.settings_schema import cfg
    on = bool(cfg('backup.enabled'))
    return int(on), 1, 'respaldo automático activo' if on else 'respaldo automático apagado'


def c_audit():
    from app.blueprints.implantacion.models import MaintenanceAudit
    n = _count(MaintenanceAudit)
    return min(n, 1), 1, f'{n} auditorías' if n else 'sin auditoría inicial'


def c_targets():
    from app.models.setting import Setting
    keys = ('metodo.target_availability', 'metodo.target_mttr', 'metodo.target_imc', 'metodo.target_compliance')
    n = sum(1 for k in keys if Setting.get(k))
    return n, len(keys), f'{n} de {len(keys)} objetivos definidos'


def c_parts():
    from app.blueprints.spare_parts.models import SparePart
    n = _count(SparePart, SparePart.is_active.is_(True))
    return min(n, 1), 1, f'{n} refacciones y consumibles'


def c_equipment():
    n = _count(_equipment())
    return min(n, 1), 1, f'{n} equipos'


def c_plan_zero():
    from app.models.preventive_activity import PreventiveActivity
    from app.models.preventive_schedule import PreventiveSchedule
    groups = _count(PreventiveActivity, PreventiveActivity.is_active.is_(True))
    prog = _count(PreventiveSchedule)
    return int(groups > 0) + int(prog > 0), 2, f'{groups} tareas, {prog} programas'


def c_plan_people():
    from app.models.activity_responsible import ActivityResponsible
    n = db.session.query(db.func.count()).select_from(ActivityResponsible).scalar() or 0
    return min(n, 1), 1, f'{n} responsables asignados'


def c_tuneup():
    from app.models.work_order import WorkOrder
    n = _count(WorkOrder, WorkOrder.work_type != 'preventive')
    return min(n, 1), 1, f'{n} órdenes de puesta a punto / correctivas'


def c_tools():
    from app.blueprints.tools.models import Tool
    n = _count(Tool)
    return min(n, 1), 1, f'{n} herramientas'


def c_loto():
    from app.blueprints.safety.models import SafetyProcedureLink
    n = _count(SafetyProcedureLink)
    return min(n, 1), 1, f'{n} vínculos de bloqueo con equipos o grupos'


def c_priorities():
    from app.models.work_order import WorkOrder
    q = (WorkOrder.status.in_(('open', 'assigned', 'in_progress')), WorkOrder.work_type != 'preventive')
    total, done = _count(WorkOrder, *q), _count(WorkOrder, WorkOrder.priority_level.isnot(None), *q)
    if not total:
        used = _count(WorkOrder, WorkOrder.priority_level.isnot(None))
        return min(used, 1), 1, 'sin órdenes abiertas' if used else 'todavía no se asigna ninguna prioridad'
    return done, total, f'{done} de {total} órdenes abiertas con prioridad'


def _ratio(*filters, label):
    E = _equipment()
    total, done = _count(E), _count(E, *filters)
    return done, total, f'{done} de {total} {label}'


def c_sheets():
    E = _equipment()
    return _ratio(E.code.isnot(None), E.system_id.isnot(None), E.location.isnot(None), label='equipos con código, sistema y ubicación')


def c_criticality():
    return _ratio(_equipment().criticality.isnot(None), label='equipos con criticidad')


def c_model():
    return _ratio(_equipment().maintenance_model.isnot(None), label='equipos con modelo de mantenimiento')


def c_plan_model():
    from app.models.preventive_schedule import PreventiveSchedule
    E = _equipment()
    need = {i for (i,) in db.session.query(E.id).filter(E.maintenance_model.in_(('condicional', 'sistematico', 'alta_disponibilidad')))}
    have = {i for (i,) in db.session.query(PreventiveSchedule.equipment_id).filter(PreventiveSchedule.equipment_id.isnot(None))}
    return len(need & have), len(need), f'{len(need & have)} de {len(need)} equipos programados con plan'


def c_windows():
    from app.blueprints.metodo.models import MaintenanceWindow
    n = _count(MaintenanceWindow)
    return min(n, 1), 1, f'{n} ventanas de mantenimiento'


def c_min_stock():
    from app.blueprints.spare_parts.models import SparePart
    total = _count(SparePart, SparePart.is_active.is_(True))
    done = _count(SparePart, SparePart.is_active.is_(True), SparePart.stock_class.isnot(None))
    return done, total, f'{done} de {total} clasificadas A/B/C'


def c_failures():
    from app.blueprints.metodo.models import FailureAnalysis
    n = _count(FailureAnalysis, FailureAnalysis.status == 'closed')
    return min(n, 1), 1, f'{n} análisis cerrados'


def c_second_audit():
    from app.blueprints.implantacion.models import MaintenanceAudit
    n = _count(MaintenanceAudit)
    return min(max(n - 1, 0), 1), 1, f'{max(n - 1, 0)} auditorías de seguimiento'


PHASES = (
    Phase('preparar', 'Preparar el sistema', 'Que SAMI tenga tu empresa, tu gente y sus datos a salvo.', '1 día', 'fa-door-open', (
        Step('empresa', 'Identidad de la empresa', 'Aparece en pantallas, correos y documentos.',
             ('Escribe el nombre de la empresa y la planta.', 'Sube el logo y elige la paleta de colores.'),
             'Administrador', 'config.branding', check=c_company, module='settings'),
        Step('areas', 'Zonas de la planta', 'Todo lo demás se organiza por zona: equipos, paros y responsables.',
             ('Divide la planta por líneas, procesos o cercanía.', 'Asigna un responsable a cada zona.'),
             'Jefe de mantenimiento', 'admin.areas', check=c_areas, module='line_stops'),
        Step('usuarios', 'Personas y permisos', 'Cada quien ve sólo lo que necesita.',
             ('Da de alta a los técnicos y supervisores.', 'Asigna su perfil.'),
             'Administrador', 'config.users', check=c_users, module='settings'),
        Step('sucesion', 'Suplente de la administración', 'Si la única persona administradora deja la empresa, nadie más podría configurar SAMI.',
             ('Da el perfil de administrador a una segunda persona.', 'O agrega al menos un sucesor en orden.'),
             'Administrador', 'config.succession', check=c_second_admin, module='settings'),
        Step('respaldos', 'Respaldo automático', 'Antes de capturar datos, asegúralos.',
             ('Activa el respaldo diario y su hora.',), 'Administrador', 'config.section', {'key': 'respaldos'}, check=c_backup,
             module='settings'),
    )),
    Phase('partida', 'Saber dónde estamos y a dónde vamos', 'Medir la situación actual y fijar objetivos por escrito.', '1 a 2 meses', 'fa-compass', (
        Step('auditoria', 'Auditoría inicial', 'Sin punto de partida no se puede demostrar ninguna mejora.',
             ('Responde el cuestionario con el equipo de mantenimiento.', 'El sistema guarda también los indicadores de ese día como línea base.'),
             'Jefe de mantenimiento', 'implantacion.audit', action='Hacer la auditoría', check=c_audit, output='Calificación por área y línea base',
             module='implantacion'),
        Step('objetivos', 'Objetivos', 'Definen qué necesita la planta de mantenimiento.',
             ('Acuerda con producción la disponibilidad y los tiempos de reparación.', 'Guarda los objetivos: el tablero los compara cada mes.'),
             'Dirección y jefe de mantenimiento', 'config.section', {'key': 'metodo'}, check=c_targets, output='Objetivos por indicador',
             module='settings'),
        Step('plan_actuacion', 'Plan de actuación', 'Convierte la auditoría en compromisos con fecha.',
             ('Elige las oportunidades de mejora con mayor efecto.', 'Presenta conclusiones a la dirección y registra el acuerdo.'),
             'Jefe de mantenimiento', 'minutes.create', action='Crear minuta del acuerdo', output='Minuta con responsables', module='minutes'),
    )),
    Phase('arranque', 'Primeros resultados', 'Acciones rápidas y visibles que generan confianza.', '3 a 6 meses', 'fa-bolt', (
        Step('personal', 'Organizar al personal', 'Cantidad, turnos y habilidades acordes a la planta.',
             ('Revisa turnos, funciones y quién atiende cada zona.', 'Anota qué formación falta.'),
             'Jefe de mantenimiento', output='Turnos y funciones'),
        Step('equipos', 'Lista de equipos significativos', 'El plan inicial se arma sobre los equipos con cierta entidad, sean críticos o no.',
             ('Agrúpalos por sistema o zona.', 'Captura código, nombre y ubicación; el detalle viene después.'),
             'Técnico de apoyo', 'equipment.list_equipment', check=c_equipment, module='equipment'),
        Step('almacen', 'Ordenar el almacén', 'Reduce la espera por repuestos.',
             ('Inventaría lo que hay.', 'Define ubicaciones señalizadas.', 'Registra toda entrada y salida.'),
             'Almacén', 'spare_parts.inventory', check=c_parts, module='spare_parts'),
        Step('plan_cero', 'Plan inicial (versión 0)', 'Un plan imperfecto que se cumple vale más que uno perfecto que no se hace.',
             ('Aplica tareas estándar por clase de equipo: diarias, semanales, mensuales y anuales.', 'Apóyate en el manual del equipo.'),
             'Técnico de apoyo', 'preventive.groups_list', check=c_plan_zero, module='preventive'),
        Step('responsables', 'Responsables del plan', 'Evita que la responsabilidad se diluya.',
             ('Asigna pocas personas fijas a cada grupo.', 'Explícales alcance, método y valores de referencia.'),
             'Jefe de mantenimiento', 'preventive.groups_list', check=c_plan_people, module='preventive'),
        Step('puesta_punto', 'Puesta a punto de la planta', 'Corrige las anomalías que sí conviene reparar.',
             ('Recorre la planta y registra anomalías.', 'Repara sólo lo rentable; programa el resto.'),
             'Técnicos', 'work_orders.list_orders', check=c_tuneup, module='work_orders'),
        Step('taller', 'Ordenar el taller', 'Separar, ordenar, limpiar, estandarizar y sostener.',
             ('Registra las herramientas útiles y retira lo demás.', 'Toma fotos de antes y después.'),
             'Encargado de taller', 'tools.index', check=c_tools, module='tools'),
        Step('seguridad', 'Trabajo seguro', 'Ningún trabajo empieza sin riesgos evaluados y energía bloqueada.',
             ('Revisa el procedimiento de bloqueo.', 'Vincúlalo a los equipos que lo requieran.'),
             'Seguridad', 'safety.procedures', check=c_loto, module='safety'),
        Step('prioridades', 'Avisos y prioridades', 'Quien avisa estima; mantenimiento asigna con criterios objetivos.',
             ('Asigna la prioridad de cada orden abierta con el diagrama.',),
             'Jefe de mantenimiento', 'metodo.priorities', check=c_priorities, module='metodo'),
    )),
    Phase('desarrollo', 'Desarrollar el sistema', 'Estudio equipo por equipo para ajustar el plan.', '6 meses', 'fa-layer-group', (
        Step('fichas', 'Código y ficha de equipo', 'Cada equipo con referencia única y sus datos principales.',
             ('Completa código, sistema y ubicación.', 'Agrega valores de referencia y documentos.'),
             'Técnico de apoyo', 'equipment.list_equipment', check=c_sheets, module='equipment'),
        Step('criticidad', 'Criticidad', 'Dirige los recursos a lo que más afecta seguridad, producción, calidad y costo.',
             ('Responde el diagrama para cada equipo.',), 'Jefe de mantenimiento', 'metodo.diagram', {'key': 'analisis_equipo'},
             action='Abrir diagrama', check=c_criticality, module='metodo'),
        Step('modelo', 'Modelo de mantenimiento', 'Correctivo, condicional, sistemático o alta disponibilidad.',
             ('Sale del mismo diagrama.', 'Marca mantenimiento legal y subcontratado cuando aplique.'),
             'Jefe de mantenimiento', 'metodo.diagram', {'key': 'analisis_equipo'}, action='Abrir diagrama', check=c_model, module='metodo'),
        Step('plan_revisado', 'Plan según el modelo', 'Sustituye la versión 0 por un plan con base técnica.',
             ('Consulta a operadores y técnicos los fallos frecuentes.', 'Decide una tarea por modo de fallo importante.'),
             'Técnico de apoyo', 'metodo.diagram', {'key': 'estrategia_fallo'}, action='Estrategia por modo de fallo', check=c_plan_model, module='metodo'),
        Step('paradas', 'Tareas de parada', 'Lo que exige parar el equipo se agrupa y se prepara con anticipación.',
             ('Crea la ventana y asígnale las órdenes pendientes de parada.',), 'Planificador', 'metodo.windows', check=c_windows, module='metodo'),
        Step('repuesto_minimo', 'Repuesto mínimo en stock', 'Sólo lo necesario para la disponibilidad que se busca.',
             ('Clasifica cada refacción en A, B o C con el diagrama.',), 'Almacén y mantenimiento', 'metodo.diagram', {'key': 'repuesto'},
             action='Abrir diagrama', check=c_min_stock, module='metodo'),
        Step('formacion', 'Plan de formación', 'Reduce errores y dependencia de especialistas.',
             ('Cursos generales, por equipo, sesiones cortas y seguridad.', 'Registra fechas y asistentes.'),
             'Jefe de mantenimiento', output='Plan de formación'),
        Step('subcontratos', 'Subcontratos', 'Sólo lo que no se puede hacer con medios propios.',
             ('Define alcance: total, averías, rutina o inspecciones.', 'Da seguimiento en Servicios externos.'),
             'Jefe de mantenimiento', 'external_services.list_services', output='Alcance y contratos', module='external_services'),
    )),
    Phase('optimizar', 'Optimizar', 'Analizar resultados y mejorar de forma continua.', 'Continuo', 'fa-chart-line', (
        Step('indicadores', 'Revisión mensual de indicadores', 'Las decisiones salen de la evolución, no de un dato suelto.',
             ('Compara con el mes anterior y con el objetivo.', 'Registra qué se decidió.'), 'Jefe de mantenimiento', 'metodo.kpis', output='Decisiones del mes',
             module='metodo'),
        Step('analisis', 'Análisis de fallos', 'Atacar la causa, no el síntoma.',
             ('Analiza averías repetitivas, costosas o de seguridad.', 'Lleva las medidas al plan.'),
             'Jefe de mantenimiento', 'metodo.analyses', check=c_failures, module='metodo'),
        Step('mejoras', 'Mejoras técnicas, organizativas y económicas', 'Cada mejora reduce costo o mejora el servicio.',
             ('Propón cambios en equipos, procedimientos, turnos, subcontratos e inventario.',), 'Todo el equipo', output='Mejoras aprobadas'),
        Step('reauditoria', 'Repetir la auditoría', 'Demuestra el avance contra el punto de partida.',
             ('Repite el cuestionario y compara.',), 'Jefe de mantenimiento', 'implantacion.audit', check=c_second_audit, module='implantacion'),
    )),
)
STEP_BY_KEY = {s.key: s for p in PHASES for s in p.steps}

# Cuestionario: 0 = no existe, 1 = parcial, 2 = funciona, 3 = consolidado
AUDIT = (
    ('personal', 'Personal', ('La cantidad de personal alcanza para la carga de trabajo', 'Los turnos responden a las necesidades de la planta',
                              'Cada persona conoce sus funciones', 'La formación cubre los equipos que se atienden')),
    ('medios', 'Medios técnicos', ('Hay herramienta suficiente y en buen estado', 'El taller está ordenado y bien ubicado',
                                   'Los instrumentos de medición están verificados', 'La comunicación con producción es inmediata')),
    ('plan', 'Plan de mantenimiento', ('Existe un plan por escrito', 'Todos los equipos significativos están incluidos',
                                       'El plan se cumple en fecha', 'El plan se revisa con la experiencia')),
    ('correctivo', 'Atención de averías', ('Todo aviso queda registrado', 'Las prioridades se asignan con criterios definidos',
                                           'Las averías repetitivas se analizan', 'Las reparaciones provisionales se terminan')),
    ('repuesto', 'Repuestos', ('El inventario coincide con la realidad', 'Las ubicaciones están señalizadas',
                               'El repuesto crítico está identificado', 'Se registran entradas y salidas')),
    ('metodos', 'Métodos de trabajo', ('Hay procedimientos para los trabajos importantes', 'Los trabajos se preparan antes de ejecutarse',
                                       'La documentación técnica se encuentra fácilmente', 'Se prueban los equipos antes de entregarlos')),
    ('seguridad', 'Seguridad', ('Los riesgos se informan en cada trabajo', 'El bloqueo de energías se aplica siempre',
                                'El equipo de protección está disponible', 'Los incidentes se investigan')),
    ('informacion', 'Información y resultados', ('Se miden disponibilidad, frecuencia de fallos y tiempo de reparación', 'Se conocen los costos por equipo o área',
                                                 'Los indicadores tienen objetivo', 'Las decisiones se toman con esos datos')),
)
AUDIT_SCALE = ((0, 'No existe'), (1, 'Parcial'), (2, 'Funciona'), (3, 'Consolidado'))
