"""Base de conocimiento del asistente: cómo se hace cada cosa en SAMI y qué consultas de datos entiende.

Las preguntas se normalizan a *conceptos* (sinónimos y raíces: «alta», «registrar», «agregar», «nuevo» → crear;
«máquina», «activo» → equipo…). Cada tema pide unos conceptos obligatorios y suma puntos con los opcionales; gana el
de mayor puntaje. Así «¿cómo doy de alta una máquina?», «registrar equipo nuevo» y «agregar un activo» llevan al
mismo tema sin depender de la palabra exacta.
"""
import re
import unicodedata


def fold(text):
    text = unicodedata.normalize('NFKD', str(text or '').lower())
    return ''.join(c for c in text if not unicodedata.combining(c))


# Concepto -> raíces (se compara con el inicio de cada palabra ya sin acentos)
CONCEPTS = {
    # acciones
    'crear': ('alta', 'registr', 'agreg', 'nuev', 'crea', 'creo', 'cree', 'hago', 'hacer', 'arm', 'anad', 'captur', 'levant', 'genera', 'meter', 'añad', 'dar de alta', 'abrir una'),
    'editar': ('edit', 'modific', 'cambi', 'corrig', 'actualiz', 'ajust'),
    'borrar': ('borr', 'elimin', 'quit', 'baja', 'desactiv', 'archiv'),
    'buscar': ('busc', 'encontr', 'localiz', 'donde esta', 'donde estan', 'consult'),
    'ejecutar': ('ejecut', 'realiz', 'hacer el', 'cumpl', 'iniciar', 'inicio', 'empez', 'arranc', 'play'),
    'cerrar': ('cerr', 'cierr', 'termin', 'finaliz', 'complet', 'validar', 'valid'),
    'asignar': ('asign', 'turnar', 'mandar a', 'responsable de'),
    'importar': ('import', 'excel', 'masiv', 'cargar', 'plantilla', 'subir archivo', 'carga'),
    'exportar': ('export', 'descarg', 'pdf', 'imprim', 'reporte en'),
    'configurar': ('configur', 'ajuste', 'parametr', 'personaliz', 'activar', 'habilit'),
    'ver': ('ver ', 'mostrar', 'lista', 'cuant', 'cuales', 'que hay', 'tengo', 'hay '),
    # cosas
    'equipo': ('equip', 'maquin', 'activo', 'prensa', 'compresor', 'robot', 'inyector', 'horno'),
    'refaccion': ('refacc', 'repuest', 'pieza', 'parte', 'material', 'insumo', 'articul'),
    'consumible': ('consumib', 'grasa', 'aceite', 'filtro', 'lubric'),
    'inventario': ('inventari', 'existenc', 'stock', 'almacen', 'bodega'),
    'movimiento': ('movimient', 'salida', 'entrada', 'traspas', 'transfer', 'surtir', 'vale'),
    'ot': ('orden', ' ot', 'ot ', 'correctiv', 'trabajo'),
    'aviso': ('aviso', 'falla', 'incidenc', 'reporte de falla', 'reportar', 'averia', 'descompost'),
    'preventivo': ('preventiv', 'mantenimiento programado', 'programa de mantenimiento', 'calendario'),
    'gama': ('gama', 'grupo', 'plan de mantenimiento', 'rutina', 'frecuencia'),
    'tarea': ('tarea', 'actividad', 'checklist', 'lista de verificacion'),
    'autonomo': ('autonom', 'operador', 'limpieza'),
    'herramienta': ('herramient', 'prestamo', 'prest', 'calibrac'),
    'paro': ('paro', 'parada', 'linea detenida', 'detenid'),
    'servicio': ('servicio externo', 'proveedor', 'contratist', 'externo'),
    'usuario': ('usuario', 'cuenta', 'contrasen', 'acceso', 'login', 'iniciar sesion', 'entrar'),
    'permiso': ('permis', 'perfil', 'rol', 'privileg'),
    'muestreo': ('muestreo', 'muestra', 'cpk', ' cp ', 'capacidad', 'limite', 'lei', 'les', 'especificac'),
    'variable': ('variable', 'temperatur', 'presion', 'vibrac', 'corriente', 'humedad', 'termopar', 'grafica de control', 'bitacora de'),
    'tiempo_op': ('tiempo operativo', 'horas operativ', 'disponibilidad', 'horas trabajad', 'tiempo de operacion'),
    'lectura': ('horometro', 'lectura', 'contador', 'odometro'),
    'unidad': ('unidad', 'unidades de medida', 'medida'),
    'nomina': ('nomina', 'sueldo', 'salario', 'costo por hora', 'mano de obra', 'personal'),
    'costo': ('costo', 'gasto', 'dinero', 'presupuest', 'cuanto cuesta', 'cuanto gast'),
    'moneda': ('moneda', 'tasa de cambio', 'dolar', 'euro', 'tipo de cambio'),
    'qr': ('qr', 'etiqueta', 'codigo de barras', 'escane'),
    'documento': ('document', 'manual', 'plano', 'archivo', 'adjunt', 'foto', 'evidencia'),
    'respaldo': ('respald', 'backup', 'copia de seguridad', 'restaur'),
    'entorno': ('entorno', 'capacitacion', 'pruebas', 'datos de ejemplo', 'planta de ejemplo'),
    'indicador': ('indicador', 'kpi', 'mtbf', 'mttr', 'tablero', 'dashboard', 'grafica'),
    'criticidad': ('criticid', 'critico', 'importancia'),
    'loto': ('loto', 'bloqueo', 'candado', 'energia', 'trabajo seguro'),
    'minuta': ('minuta', 'junta', 'reunion', 'acuerdo'),
    'aprobacion': ('aprob', 'autoriz', 'liberac', 'firma'),
    'notificacion': ('notificac', 'correo', 'email', 'aviso por correo', 'alerta'),
    'rcm': ('rcm', 'fmea', 'amef', 'modo de falla', 'confiabilidad'),
    'analisis': ('causa raiz', 'analisis de falla', '5 por que', 'ishikawa'),
    'sencillo': ('modo sencillo', 'sencillo', 'facil', 'simple'),
    'asistente': ('asistente', 'chat', 'burbuja', 'inteligencia artificial', ' ia ', 'chatgpt', 'claude'),
    'ubicacion': ('ubicac', 'jerarquia', 'area', 'linea', 'zona', 'planta'),
    'componente': ('componente', 'subconjunto', 'pieza del equipo'),
    'celular': ('celular', 'telefono', 'movil', 'otra computadora', 'tablet'),
    'mitrabajo': ('mi trabajo', 'que me toca', 'pendientes de hoy', 'que tengo que hacer', 'por hacer'),
}


def concepts(text):
    """Conceptos presentes en un texto (sin acentos, con raíces y frases)."""
    t = ' ' + fold(text) + ' '
    t = re.sub(r'[¿?¡!.,;:()«»"]', ' ', t)
    found = set()
    for concept, stems in CONCEPTS.items():
        for stem in stems:
            s = fold(stem)
            if (' ' in s.strip() or s.startswith(' ') or s.endswith(' ')) and s in t:
                found.add(concept)
                break
            if re.search(r'\b' + re.escape(s.strip()), t):
                found.add(concept)
                break
    return found


# ---------------------------------------------------------------------------------------------------------
# Cómo se hace (pasos cortos y la pantalla donde se hace)
# need: conceptos obligatorios · opt: suman puntos · links: (texto, endpoint, argumentos)
# ---------------------------------------------------------------------------------------------------------
HOWTO = [
    {'need': {'crear', 'equipo'}, 'title': 'Dar de alta un equipo',
     'steps': ['Ve a **Equipos › Lista de equipos** y presiona **Nuevo equipo** (o usa el botón grande **Modo sencillo › Equipos**).',
               'Llena código, nombre, ubicación y criticidad; los campos obligatorios se marcan en rojo.',
               'Guarda. Después puedes agregarle refacciones, componentes, documentos y gamas de preventivo.',
               'Si son muchos, usa **Equipos › Carga masiva (Excel)** con la plantilla.'],
     'links': [('Nuevo equipo', 'equipment.create_equipment', {}), ('Carga masiva', 'carga.index', {})]},
    {'need': {'importar', 'equipo'}, 'title': 'Cargar equipos desde Excel',
     'steps': ['Abre **Equipos › Carga masiva (Excel)**.', 'Descarga la plantilla de equipos; trae listas para criticidad, ubicación, etc.',
               'Llénala, súbela y revisa la vista previa: marca en rojo las filas con error.', 'Confirma para guardar las filas válidas (se respalda antes).'],
     'links': [('Carga masiva', 'carga.index', {})]},
    {'need': {'editar', 'equipo'}, 'title': 'Cambiar los datos de un equipo',
     'steps': ['Abre el equipo desde **Equipos › Lista de equipos** (o búscalo por código arriba en el menú).', 'Presiona **Editar**, corrige y guarda.'],
     'links': [('Lista de equipos', 'equipment.list_equipment', {})]},
    {'need': {'borrar', 'equipo'}, 'title': 'Dar de baja un equipo',
     'steps': ['Abre el equipo y cambia su estado a **Baja** al editarlo: conserva todo su historial.',
               'Sólo un administrador puede eliminarlo, y sólo si no tiene historial.'],
     'links': [('Lista de equipos', 'equipment.list_equipment', {})]},
    {'need': {'componente', 'equipo'}, 'title': 'Agregar componentes a un equipo',
     'steps': ['En **Equipos › Jerarquía de la planta** abre el equipo y agrega subconjuntos y componentes.',
               'En modo sencillo, la sección **Componentes** del equipo permite elegir uno o crear uno nuevo.'],
     'links': [('Jerarquía', 'assets.hierarchy', {})]},
    {'need': {'refaccion', 'equipo'}, 'opt': {'crear'}, 'title': 'Ligar refacciones a un equipo',
     'steps': ['Abre el equipo › pestaña **Refacciones** › **Agregar**; elige la refacción y la cantidad que usa.',
               'Si la refacción no existe, el botón **+** de la lista la crea en ese momento.'],
     'links': [('Lista de equipos', 'equipment.list_equipment', {})]},
    {'need': {'crear', 'refaccion'}, 'title': 'Dar de alta una refacción',
     'steps': ['Ve a **Almacén › Nueva refacción**.', 'Captura código, nombre, unidad (estandarizada), precio y moneda, mínimo y máximo.',
               'Para muchas, usa **Equipos › Carga masiva (Excel)** › refacciones.'],
     'links': [('Nueva refacción', 'spare_parts.create', {})]},
    {'need': {'movimiento'}, 'opt': {'refaccion', 'inventario', 'crear'}, 'title': 'Registrar una salida o entrada de material',
     'steps': ['Ve a **Almacén › Movimientos › Registrar movimiento** (o **Modo sencillo › Salida/Entrada de material**).',
               'Elige la refacción, el tipo (entrada, salida, ajuste), la cantidad y, en salidas, la OT a la que se carga.',
               'La salida descuenta existencias y suma el costo a la OT.'],
     'links': [('Registrar movimiento', 'spare_parts.add_movement', {'part_id': 0}), ('Historial', 'spare_parts.movements_list', {})]},
    {'need': {'inventario'}, 'opt': {'ver', 'buscar', 'refaccion'}, 'title': 'Consultar existencias',
     'steps': ['**Almacén › Existencias** muestra cada refacción con su existencia por almacén y si está bajo mínimo.',
               'También puedes preguntarme: «¿cuánta grasa queda?».'],
     'links': [('Existencias', 'spare_parts.inventory', {})]},
    {'need': {'consumible'}, 'opt': {'importar', 'tarea'}, 'title': 'Consumibles (grasa, aceite, filtros)',
     'steps': ['**Almacén › Consumibles** resume lo que se gasta; **Vincular a actividades** dice cuánto usa cada tarea preventiva.',
               'Al ejecutar el preventivo se descuenta solo.'],
     'links': [('Consumibles', 'consumables.index', {})]},
    {'need': {'aviso'}, 'opt': {'crear'}, 'title': 'Reportar una falla (aviso)',
     'steps': ['Presiona **Mi trabajo › Reportar una falla** (o **Órdenes › Avisos**, o el modo sencillo).',
               'Escribe qué pasa, el equipo (si lo sabes) y si afecta producción; puedes agregar una foto.',
               'Mantenimiento lo revisa y lo convierte en OT o lo descarta.'],
     'links': [('Reportar una falla', 'incidents.create', {})]},
    {'need': {'aviso', 'ot'}, 'opt': {'crear', 'cerrar'}, 'title': 'Convertir un aviso en orden de trabajo',
     'steps': ['Abre el aviso en **Órdenes › Avisos › Por atender**.', 'Presiona **Convertir en OT**, elige prioridad y técnico.',
               'El aviso queda ligado a la OT; quien lo reportó ve su avance.'],
     'links': [('Avisos por atender', 'incidents.index', {})]},
    {'need': {'crear', 'ot'}, 'title': 'Crear una orden de trabajo',
     'steps': ['Ve a **Órdenes › Órdenes de trabajo › Nueva orden**.', 'Describe el trabajo, elige el equipo y la prioridad (P0 a P4).',
               'Asígnala a un técnico ahora o después desde **Supervisión**.'],
     'links': [('Nueva orden', 'work_orders.create_order', {})]},
    {'need': {'asignar', 'ot'}, 'title': 'Asignar una OT a un técnico',
     'steps': ['Abre la OT y presiona **Asignar**, o usa **Inicio › Tableros por nivel › Supervisión** para ver las que no tienen técnico.',
               'El técnico la ve en **Mi trabajo** con el botón ▶ Iniciar.'],
     'links': [('Supervisión', 'tableros.supervision', {})]},
    {'need': {'ejecutar', 'ot'}, 'title': 'Iniciar y trabajar una OT',
     'steps': ['Entra a **Mi trabajo** (botón verde arriba) y presiona **▶ Iniciar** en tu orden.',
               'Si el equipo requiere bloqueo, aplica el LOTO antes.', 'Al terminar presiona **Terminar** y anota lo que hiciste.'],
     'links': [('Mi trabajo de hoy', 'tableros.today', {})]},
    {'need': {'cerrar', 'ot'}, 'title': 'Terminar y cerrar una OT',
     'steps': ['El técnico presiona **Terminar**: anota qué falló, qué se hizo, tiempo de paro y **horas hombre**.',
               'El supervisor la revisa y la **cierra**; se genera el PDF.', 'Las horas hombre con la nómina dan el costo de mano de obra.'],
     'links': [('Todas las órdenes', 'work_orders.list_orders', {})]},
    {'need': {'ejecutar', 'preventivo'}, 'title': 'Ejecutar un preventivo',
     'steps': ['Abre **Mi trabajo** (botón verde ▶ arriba): ahí están los preventivos de hoy y los vencidos.',
               'Presiona **▶ Ejecutar**, marca cada tarea; las que miden algo piden el valor y la foto.',
               'Al guardar se programa la siguiente fecha.'],
     'links': [('Mi trabajo de hoy', 'tableros.today', {}), ('Preventivos por ejecutar', 'preventive.tasks', {})]},
    {'need': {'crear', 'gama'}, 'title': 'Crear una gama de mantenimiento (plan preventivo)',
     'steps': ['Ve a **Preventivo › Plan de mantenimiento › Nueva gama**.',
               'Ponle nombre, frecuencia (mensual, trimestral…) y especialidad; marca los equipos a los que aplica.',
               'Agrega las tareas desde el catálogo de tareas estándar. Cada equipo lleva su propia fecha.'],
     'links': [('Nueva gama', 'preventive.group_create', {}), ('Cómo funciona', 'preventive.how_it_works', {})]},
    {'need': {'preventivo'}, 'opt': {'ver', 'gama'}, 'title': 'Cómo funciona el preventivo',
     'steps': ['1 · **Tareas estándar**: qué se hace.', '2 · **Gamas**: tareas con la misma frecuencia y especialidad, aplicadas a varios equipos.',
               '3 · **Calendario / Mi trabajo**: cada equipo tiene su fecha y se ejecuta con ▶.'],
     'links': [('Cómo funciona el preventivo', 'preventive.how_it_works', {}), ('Calendario', 'preventive.calendar', {})]},
    {'need': {'crear', 'tarea'}, 'title': 'Agregar tareas estándar',
     'steps': ['Ve a **Preventivo › Plan › 1 · Tareas estándar** y presiona **Nueva**.',
               'Si la tarea mide algo (temperatura, presión), elige la unidad y el rango esperado.'],
     'links': [('Tareas estándar', 'preventive.catalog', {})]},
    {'need': {'autonomo'}, 'title': 'Mantenimiento autónomo',
     'steps': ['El operador registra sus revisiones en **Mi trabajo › Autónomo pendiente** (Cumple / Anomalía).',
               'Las actividades se configuran en **Preventivo › Mantenimiento autónomo › Actividades**.'],
     'links': [('Autónomo pendiente', 'autonomous.pending', {})]},
    {'need': {'herramienta'}, 'title': 'Préstamo de herramientas',
     'steps': ['En **Almacén › Herramientas › Catálogo** elige la herramienta y presiona **Prestar**; al regresarla, **Devolver**.',
               'Tus préstamos están en **Mi trabajo › Mis préstamos de herramienta**.'],
     'links': [('Herramientas', 'tools.index', {}), ('Mis préstamos', 'tools.my_loans', {})]},
    {'need': {'paro'}, 'title': 'Avisar un paro de línea',
     'steps': ['Ve a **Órdenes › Paros de línea** (o modo sencillo › Paro de línea) y elige la línea.',
               'Supervisión lo confirma; el sistema mide cuánto duró y escala si nadie responde.'],
     'links': [('Paros de línea', 'line_stops.list_stops', {})]},
    {'need': {'servicio'}, 'title': 'Registrar un servicio externo',
     'steps': ['Ve a **Órdenes › Servicios externos › Nuevo**.', 'Captura proveedor, costo y moneda (se convierte con la tasa del día) y ligalo a una OT si aplica.'],
     'links': [('Servicios externos', 'external_services.list_services', {})]},
    {'need': {'muestreo'}, 'title': 'Muestreos con límites (Cp / Cpk)',
     'steps': ['Ve a **Mediciones › Nuevo muestreo**: qué se mide, límites inferior (LEI), central (LC) y superior (LES), y el equipo o herramienta.',
               'Para tomarlo presiona **▶ Tomar muestra**, escribe o pega los valores (o sube el Excel).',
               'SAMI calcula Cp, Cpk, PPM, la gráfica y el histograma; si no es capaz te ofrece crear la OT.'],
     'links': [('Muestreos', 'mediciones.sampling', {}), ('Nuevo muestreo', 'mediciones.plan_create', {})]},
    {'need': {'variable'}, 'opt': {'crear', 'equipo', 'ver'}, 'title': 'Registrar temperaturas u otras variables de un equipo',
     'steps': ['Ve a **Mediciones › Variables de proceso** y crea la variable del equipo (por ejemplo «Temperatura zona 3 del horno») con su unidad y límites.',
               'Cada turno anota las lecturas (una o varias zonas a la vez) o importa el Excel.',
               'La gráfica muestra las lecturas contra los límites y avisa cuando una sale de rango.'],
     'links': [('Variables de proceso', 'mediciones.variables', {})]},
    {'need': {'tiempo_op'}, 'title': 'Capturar el tiempo operativo del mes',
     'steps': ['Ve a **Mediciones › Tiempo operativo mensual** y elige el mes.',
               'SAMI propone las horas (horario, paros de las OTs, horómetro); corrige y guarda.',
               'También puedes descargar la plantilla de Excel o leer un archivo de OneDrive. De aquí sale la disponibilidad.'],
     'links': [('Tiempo operativo', 'mediciones.operating', {})]},
    {'need': {'lectura'}, 'title': 'Anotar una lectura de horómetro',
     'steps': ['Ve a **Mediciones › Lecturas de horómetro**, elige el equipo y escribe la lectura.',
               'Si se cambió el horómetro, márcalo para aceptar una lectura menor.'],
     'links': [('Lecturas de horómetro', 'mediciones.readings', {})]},
    {'need': {'unidad'}, 'title': 'Unidades de medida',
     'steps': ['En **Mediciones › Unidades de medida** se define una sola forma de escribir cada unidad y cuáles son mediciones (piden foto).'],
     'links': [('Unidades de medida', 'config.units', {})]},
    {'need': {'nomina'}, 'title': 'Costos de personal (nómina)',
     'steps': ['Ve a **Personal › Costos y nómina** › **Agregar persona o sueldo** (o importa la plantilla de Excel).',
               'Costo por hora = sueldo × (1 + prestaciones) ÷ horas al mes; se usa con las horas hombre de cada OT.'],
     'links': [('Costos y nómina', 'personal.index', {})]},
    {'need': {'costo'}, 'opt': {'ver', 'indicador', 'equipo'}, 'title': 'Ver los costos de mantenimiento',
     'steps': ['**Indicadores** muestra el costo del periodo por rubro (refacciones, servicios externos, paro, mano de obra).',
               '**Indicadores › Reportes › Reportes en Excel** tiene el detalle por equipo y por OT.'],
     'links': [('Indicadores', 'metodo.kpis', {}), ('Reportes en Excel', 'informes.index', {})]},
    {'need': {'moneda'}, 'title': 'Monedas y tasas de cambio',
     'steps': ['En **Configuración › Monedas y tasas de cambio** se elige la moneda base y se capturan las tasas por fecha (o se actualizan solas con internet).'],
     'links': [('Monedas', 'config.exchange_rates', {})]},
    {'need': {'crear', 'usuario'}, 'title': 'Agregar un usuario',
     'steps': ['Los usuarios entran con su cuenta de red (la de Windows): la primera vez que entran se crean solos.',
               'Para darle permisos, ve a **Personal › Usuarios** y asígnale un perfil.'],
     'links': [('Usuarios', 'config.users', {})]},
    {'need': {'usuario'}, 'opt': {'editar'}, 'title': 'Contraseña y acceso',
     'steps': ['SAMI usa la cuenta de red de la empresa: la contraseña se cambia en Windows o con TI, no en SAMI.',
               'Si alguien no puede entrar, revisa que su perfil esté activo en **Personal › Usuarios**.'],
     'links': [('Usuarios', 'config.users', {})]},
    {'need': {'permiso'}, 'title': 'Perfiles y permisos',
     'steps': ['En **Personal › Perfiles y permisos** cada perfil tiene por módulo: ver, crear, editar, eliminar, aprobar, exportar y configurar.'],
     'links': [('Perfiles y permisos', 'config.profiles', {})]},
    {'need': {'qr'}, 'title': 'Etiquetas QR',
     'steps': ['Imprime las etiquetas en **Equipos › Códigos QR**.', 'Escanéalas con el celular desde **Mi trabajo › Escanear QR** para abrir la ficha y ejecutar sus preventivos.'],
     'links': [('Escanear QR', 'qr.scan', {})]},
    {'need': {'documento'}, 'title': 'Guardar manuales, planos o fotos',
     'steps': ['En **Equipos › Documentación › Archivar documento** sube el archivo y ligalo al equipo.',
               'Las fotos de evidencia se agregan dentro de la OT.'],
     'links': [('Archivar documento', 'documents.create', {})]},
    {'need': {'respaldo'}, 'title': 'Respaldos',
     'steps': ['En **Configuración › Datos y seguridad › Respaldos** se crea un respaldo o se restaura uno. SAMI también respalda antes de cada cambio masivo.'],
     'links': [('Respaldos', 'config.backups', {})]},
    {'need': {'entorno'}, 'title': 'Pruebas, capacitación y datos de ejemplo',
     'steps': ['En **Configuración › Datos y seguridad › Entornos** abre Pruebas o Capacitación.',
               'Ahí presiona **Datos de ejemplo** para llenar una planta completa y practicar sin tocar Producción.'],
     'links': [('Entornos', 'environments.index', {})]},
    {'need': {'indicador'}, 'title': 'Indicadores (disponibilidad, MTBF, MTTR)',
     'steps': ['**Indicadores** muestra disponibilidad, MTBF, MTTR, cumplimiento y costos del mes contra la meta.',
               'La disponibilidad usa el tiempo operativo capturado cuando existe.'],
     'links': [('Indicadores', 'metodo.kpis', {}), ('Tablero de dirección', 'tableros.direction', {})]},
    {'need': {'criticidad'}, 'title': 'Criticidad de los equipos',
     'steps': ['En **Equipos › Análisis del equipo** responde el diagrama (seguridad, producción, calidad, mantenimiento) y SAMI da A, B o C.'],
     'links': [('Criticidad', 'criticality.index', {})]},
    {'need': {'loto'}, 'title': 'Bloqueo de energías (LOTO)',
     'steps': ['En **Órdenes › Trabajo seguro** están los procedimientos; al iniciar una OT de un equipo que lo requiere se aplica el bloqueo con evidencia.'],
     'links': [('Procedimientos', 'safety.procedures', {})]},
    {'need': {'minuta'}, 'title': 'Minutas de juntas',
     'steps': ['En **Órdenes › Minutas › Nueva** registra la junta, participantes y acuerdos con responsable y fecha.'],
     'links': [('Nueva minuta', 'minutes.create', {})]},
    {'need': {'aprobacion'}, 'title': 'Aprobaciones',
     'steps': ['Lo que espera tu firma está en **Órdenes › Órdenes de trabajo › Aprobaciones**. Las reglas se definen en Configuración › Reglas de aprobación.'],
     'links': [('Aprobaciones', 'workflows.inbox', {})]},
    {'need': {'notificacion'}, 'title': 'Notificaciones y correos',
     'steps': ['Tus avisos están en la campana de arriba. El administrador configura qué se avisa y a quién en **Configuración › Notificaciones y avisos**.'],
     'links': [('Notificaciones', 'notifications.index', {})]},
    {'need': {'rcm'}, 'title': 'Análisis RCM / FMEA',
     'steps': ['En **Indicadores › Análisis RCM / FMEA** registra funciones, fallas funcionales y modos de falla con su riesgo; las tareas validadas pasan al plan.'],
     'links': [('Análisis RCM', 'reliability.index', {})]},
    {'need': {'analisis'}, 'title': 'Análisis de fallos',
     'steps': ['En **Indicadores › Análisis de fallos** documenta la causa raíz de las fallas repetidas o graves.'],
     'links': [('Análisis de fallos', 'metodo.analyses', {})]},
    {'need': {'sencillo'}, 'title': 'Modo sencillo',
     'steps': ['El botón amarillo **Modo sencillo** de arriba deja sólo lo del día a día en una página que se recorre con la rueda.'],
     'links': []},
    {'need': {'asistente'}, 'title': 'El asistente',
     'steps': ['Contesto con los datos de SAMI sin internet. El administrador puede conectar ChatGPT, Claude u otra IA en **Configuración › Asistente de IA**.',
               'Puedes ocultarme desde tu menú de usuario.'],
     'links': [('Asistente de IA', 'config.assistant', {})]},
    {'need': {'ubicacion'}, 'opt': {'crear', 'equipo'}, 'title': 'Ubicaciones y jerarquía de la planta',
     'steps': ['En **Equipos › Jerarquía de la planta** se arma planta › edificio › área › línea › zona y se cuelgan los equipos.'],
     'links': [('Jerarquía', 'assets.hierarchy', {})]},
    {'need': {'celular'}, 'title': 'Usar SAMI en el celular',
     'steps': ['Entra a **Inicio › Otros equipos y celular**: muestra la dirección y un QR para abrir SAMI desde el teléfono en la misma red.'],
     'links': [('Otros equipos y celular', 'auth.devices', {})]},
    {'need': {'mitrabajo'}, 'title': 'Lo que te toca hoy',
     'steps': ['Presiona el botón verde **▶ Mi trabajo** de arriba: preventivos, tus OTs, muestreos y autónomo con su botón para ejecutarlos.'],
     'links': [('Mi trabajo de hoy', 'tableros.today', {})]},
]


ACTIONS = {'crear', 'editar', 'borrar', 'buscar', 'ejecutar', 'cerrar', 'asignar', 'importar', 'exportar', 'configurar', 'ver'}


def best_howto(text):
    """El tema de «cómo se hace» que mejor corresponde, o None."""
    found = concepts(text)
    best, best_score = None, 0
    for item in HOWTO:
        need = item['need']
        if not need <= found:
            continue
        # las acciones genéricas (crear, ver…) pesan poco; el tema (equipo, gama, variable…) pesa más
        score = sum(1 if c in ACTIONS else 3 for c in need) + len(item.get('opt', set()) & found)
        if score > best_score:
            best, best_score = item, score
    return best
