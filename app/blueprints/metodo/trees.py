"""Diagramas de decisión de la gestión integral del mantenimiento.

Basados en la metodología de Santiago García Garrido (RENOVETEC): libro «Organización y gestión
integral de mantenimiento» (análisis de equipos, selección del modelo, asignación de prioridades,
causas de fallo, selección de repuesto) actualizado con sus planteamientos recientes (7 niveles de
prioridad asignados por preguntas y no a criterio, «lo crítico son los fallos», mantenimiento por
condición, ventanas de mantenimiento). Textos redactados para SAMI; no son citas del autor.

Tipos de nodo
  question   pregunta Sí/No             -> yes / no
  choice     opción múltiple             -> options[i].next (cada opción puede asignar valores)
  set        asigna valores y continúa  -> next
  switch_max toma la categoría más alta de varias respuestas (A > B > C) -> cases[valor]
  end        resultado final (puede asignar valores)
  step       paso de proceso (sólo mapas de proceso, con responsable)
El mismo recorrido se ejecuta en el navegador (interactivo) y en el servidor (validación).
"""

ABC = ('A', 'B', 'C')


def _abc_choice(node_id, text, help_text, nxt, a, b, c, store):
    return {
        'id': node_id, 'type': 'choice', 'text': text, 'help': help_text, 'store': store,
        'options': [
            {'value': 'A', 'label': 'A · Crítico', 'help': a, 'next': nxt},
            {'value': 'B', 'label': 'B · Importante', 'help': b, 'next': nxt},
            {'value': 'C', 'label': 'C · Prescindible', 'help': c, 'next': nxt},
        ],
    }


# ---------------------------------------------------------------------------
# 1. Análisis del equipo: criticidad + modelo de mantenimiento (+ legal y subcontratado)
# ---------------------------------------------------------------------------
ANALISIS_EQUIPO = {
    'key': 'analisis_equipo',
    'title': 'Análisis de equipo: criticidad y modelo de mantenimiento',
    'short': 'Criticidad y modelo',
    'icon': 'fa-microchip',
    'applies_to': 'equipment',
    'who': 'Jefe de mantenimiento / ingeniería',
    'source': 'Libro cap. 2.6–2.7 (criticidad A/B/C y selección del modelo)',
    'description': 'Valora el equipo en seguridad, producción, calidad y mantenimiento; la categoría más '
                   'alta manda. Después decide el modelo (correctivo, condicional, sistemático o alta '
                   'disponibilidad) y si requiere mantenimiento legal o subcontratado.',
    'start': 'seg',
    'nodes': [
        _abc_choice('seg', '¿Cómo afecta un fallo a la seguridad y al medio ambiente?',
                    'Piensa en el peor fallo razonable del equipo.', 'prod',
                    'Puede originar un accidente muy grave, ya los ha producido o necesita revisiones frecuentes.',
                    'Podría ocasionar un accidente grave, pero es poco probable; revisiones periódicas (anuales).',
                    'Poca o ninguna influencia en seguridad.', 'safety'),
        _abc_choice('prod', '¿Cómo afecta su parada a la producción?',
                    'Considera si es cuello de botella o si hay alternativa.', 'cal',
                    'Su parada afecta al plan de producción / a clientes.',
                    'Afecta a la producción pero es recuperable (no llega al cliente).',
                    'Poca influencia en producción.', 'production'),
        _abc_choice('cal', '¿Qué influencia tiene en la calidad del producto?', '', 'mto',
                    'Es clave para la calidad o causa un alto porcentaje de rechazos.',
                    'Afecta a la calidad, pero habitualmente no es problemático.',
                    'No afecta a la calidad.', 'quality'),
        _abc_choice('mto', '¿Qué representa para mantenimiento?', '', 'crit',
                    'Reparación costosa, averías muy frecuentes o consume muchos recursos.',
                    'Coste medio de mantenimiento.',
                    'Bajo coste de mantenimiento, normalmente no da problemas.', 'maintenance'),
        {'id': 'crit', 'type': 'switch_max', 'of': ['seg', 'prod', 'cal', 'mto'], 'order': list(ABC),
         'assign_as': 'criticality', 'text': 'Criticidad = la categoría más alta de las cuatro',
         'cases': {'A': 'prog', 'B': 'q_parada', 'C': 'set_corr'}},
        {'id': 'q_parada', 'type': 'question', 'text': '¿El valor de una hora de parada es alto?',
         'help': 'Pérdida de producción por hora comparada con tu umbral de referencia.',
         'yes': 'prog', 'no': 'q_repar', 'assign_yes': {'downtime_cost_level': 'Alto'},
         'assign_no': {'downtime_cost_level': 'Bajo'}},
        {'id': 'q_repar', 'type': 'question', 'text': '¿El coste de una reparación (materiales + mano de obra) es alto?',
         'help': 'Si tiene piezas cuya avería supone un gasto grande, conviene programar.',
         'yes': 'prog', 'no': 'set_corr', 'assign_yes': {'repair_cost_level': 'Alto'},
         'assign_no': {'repair_cost_level': 'Bajo'}},
        {'id': 'prog', 'type': 'choice', 'text': '¿Qué disponibilidad se le exige al equipo?',
         'help': 'Modelos programados: elige según cuánto tiempo debe estar en servicio.', 'store': 'availability',
         'options': [
             {'value': 'alta', 'label': 'Más del 90 %', 'help': 'Opera de forma continua; una avería cuesta mucho.',
              'next': 'set_alta', 'assign': {'availability_level': 'Mayor a 90%'}},
             {'value': 'media', 'label': 'Disponibilidad media',
              'help': 'No funciona 24 h o tiene épocas paradas, pero cuando trabaja debe ser fiable.',
              'next': 'set_sist', 'assign': {'availability_level': 'Media'}},
             {'value': 'baja', 'label': 'Poco uso / baja probabilidad de fallo / duplicado',
              'help': 'Se usa ocasionalmente o tiene reserva.', 'next': 'set_cond',
              'assign': {'availability_level': 'Poco uso o baja posibilidad de fallo'}},
         ]},
        {'id': 'set_alta', 'type': 'set', 'text': 'Modelo de ALTA DISPONIBILIDAD',
         'detail': 'Predictivo con el equipo en marcha + puesta a cero programada (parada anual o ventana).',
         'assign': {'maintenance_model': 'alta_disponibilidad'}, 'next': 'q_legal'},
        {'id': 'set_sist', 'type': 'set', 'text': 'Modelo SISTEMÁTICO',
         'detail': 'Tareas fijas sin importar el estado + mediciones + reparación de averías.',
         'assign': {'maintenance_model': 'sistematico'}, 'next': 'q_legal'},
        {'id': 'set_cond', 'type': 'set', 'text': 'Modelo CONDICIONAL',
         'detail': 'Pruebas o ensayos periódicos; sólo se interviene si aparece una anomalía.',
         'assign': {'maintenance_model': 'condicional'}, 'next': 'q_legal'},
        {'id': 'set_corr', 'type': 'set', 'text': 'Modelo CORRECTIVO',
         'detail': 'Inspección visual + lubricación + reparar las averías que surjan.',
         'assign': {'maintenance_model': 'correctivo'}, 'next': 'q_legal'},
        {'id': 'q_legal', 'type': 'question', 'text': '¿Está sujeto a normativa legal de mantenimiento?',
         'help': 'Recipientes a presión, alta/media tensión, elevación, contra incendios, etc.',
         'yes': 'q_sub', 'no': 'q_sub', 'assign_yes': {'has_legal_maintenance': True},
         'assign_no': {'has_legal_maintenance': False}},
        {'id': 'q_sub', 'type': 'question', 'text': '¿Faltan medios o conocimientos propios para alguna tarea?',
         'help': 'Si sí, se añade mantenimiento subcontratado (fabricante o especialista). '
                 'Considera formar al personal para reducir la dependencia.',
         'yes': 'fin', 'no': 'fin', 'assign_yes': {'has_subcontracted': True},
         'assign_no': {'has_subcontracted': False}},
        {'id': 'fin', 'type': 'end', 'tone': 'success', 'title': 'Análisis completo',
         'text': 'Se guardan criticidad, modelo y adicionales en la ficha del equipo. Recuerda: lo crítico '
                 'son sus modos de fallo; revisa la estrategia por modo de fallo para las tareas concretas.'},
    ],
}

# ---------------------------------------------------------------------------
# 2. Asignación de prioridad de una avería / OT (7 niveles, asignada por preguntas)
# ---------------------------------------------------------------------------
PRIORIDAD = {
    'key': 'prioridad',
    'title': 'Asignación de prioridad de una avería u OT',
    'short': 'Prioridad',
    'icon': 'fa-sort-amount-down',
    'applies_to': 'work_order|incident',
    'who': 'Responsable de mantenimiento (no el solicitante)',
    'source': 'Libro cap. 4.2 (diagrama de prioridades) + video «Asignación de prioridades en OT» (7 niveles)',
    'description': 'El solicitante sólo ESTIMA la urgencia; la prioridad la ASIGNA mantenimiento respondiendo '
                   'preguntas objetivas (seguridad, producción, parada, reserva, evolución). Así se evita que '
                   'todo sea «urgente».',
    'start': 'q_seg',
    'nodes': [
        {'id': 'q_seg', 'type': 'question', 'auto': 'safety',
         'text': '¿La avería afecta a la seguridad de las personas, a las instalaciones o al medio ambiente?',
         'help': 'Ej.: paro de emergencia que no funciona, soporte dudoso, fuga peligrosa.',
         'yes': 'q_inm', 'no': 'q_prod'},
        {'id': 'q_inm', 'type': 'question', 'text': '¿El riesgo es inmediato (puede ocurrir ahora mismo)?',
         'yes': 'p0', 'no': 'p1'},
        {'id': 'q_prod', 'type': 'question', 'auto': 'production',
         'text': '¿La avería para la producción o afecta al plan de producción / a la calidad entregada?',
         'help': 'Equipos cuello de botella o de los que depende la cantidad producida.',
         'yes': 'p1', 'no': 'q_parar'},
        {'id': 'q_parar', 'type': 'question',
         'text': '¿Repararla exige parar un equipo crítico que ahora puede seguir funcionando?',
         'help': 'Si puede seguir en marcha, la reparación espera a una parada por otra razón.',
         'yes': 'q_fecha', 'no': 'q_reserva'},
        {'id': 'q_fecha', 'type': 'question', 'text': '¿La fecha de la próxima parada es previsible?',
         'yes': 'p3', 'no': 'p4'},
        {'id': 'q_reserva', 'type': 'question',
         'text': '¿La avería afecta a un equipo de reserva (se perdió la redundancia)?',
         'help': 'El equipo que queda en servicio pasa a ser crítico temporalmente.',
         'yes': 'p2', 'no': 'q_seguir'},
        {'id': 'q_seguir', 'type': 'question',
         'text': '¿Es prematuro intervenir y conviene vigilar cómo evoluciona el defecto?',
         'help': 'Se detectó un síntoma incipiente; se monitoriza hasta decidir.',
         'yes': 'pseg', 'no': 'q_degr'},
        {'id': 'q_degr', 'type': 'question',
         'text': 'Si se deja llegar a su máxima degradación, ¿causará daños o costes importantes?',
         'yes': 'q_dias', 'no': 'q_estetico'},
        {'id': 'q_dias', 'type': 'question', 'text': '¿Hay que resolverla en días (no puede esperar semanas)?',
         'yes': 'p2', 'no': 'p3'},
        {'id': 'q_estetico', 'type': 'question',
         'text': '¿Es un defecto menor o estético que ya no empeorará?',
         'yes': 'pesp', 'no': 'p4l'},
        {'id': 'p0', 'type': 'end', 'tone': 'danger', 'title': 'P0 · EMERGENCIA',
         'text': 'Deja lo que estés haciendo: atención inmediata. Si no hay personal en planta, llamar a guardia.',
         'assign': {'priority_level': 'P0'}},
        {'id': 'p1', 'type': 'end', 'tone': 'warning', 'title': 'P1 · URGENTE',
         'text': 'Se atiende al terminar las emergencias; reacción en horas.', 'assign': {'priority_level': 'P1'}},
        {'id': 'p2', 'type': 'end', 'tone': 'primary', 'title': 'P2 · CORTO PLAZO',
         'text': 'Resolver en días, cuando no haya urgencias pendientes.', 'assign': {'priority_level': 'P2'}},
        {'id': 'p3', 'type': 'end', 'tone': 'info', 'title': 'P3 · MEDIO PLAZO (a programar con fecha)',
         'text': 'Programar en semanas con fecha determinada; agrupar con otros trabajos del equipo.',
         'assign': {'priority_level': 'P3'}},
        {'id': 'p4', 'type': 'end', 'tone': 'secondary', 'title': 'P4 · PENDIENTE DE PARADA',
         'text': 'Esperar a la próxima parada o ventana de mantenimiento del equipo.',
         'assign': {'priority_level': 'P4'}},
        {'id': 'p4l', 'type': 'end', 'tone': 'secondary', 'title': 'P4 · LARGO PLAZO',
         'text': 'Puede resolverse en meses o en la próxima ventana de mantenimiento.',
         'assign': {'priority_level': 'P4'}},
        {'id': 'pseg', 'type': 'end', 'tone': 'dark', 'title': 'SEG · EN SEGUIMIENTO',
         'text': 'No se interviene todavía: se monitoriza la evolución hasta decidir.',
         'assign': {'priority_level': 'SEG'}},
        {'id': 'pesp', 'type': 'end', 'tone': 'light', 'title': 'ESP · EN ESPERA',
         'text': 'Defecto estabilizado: se atiende cuando haya recursos y poca carga de trabajo.',
         'assign': {'priority_level': 'ESP'}},
    ],
}

# ---------------------------------------------------------------------------
# 3. ¿Requiere análisis de fallo?
# ---------------------------------------------------------------------------
NECESIDAD_ANALISIS = {
    'key': 'necesidad_analisis',
    'title': '¿Esta avería requiere análisis de fallo?',
    'short': 'Necesidad de análisis',
    'icon': 'fa-search-plus',
    'applies_to': 'work_order',
    'who': 'Jefe de mantenimiento',
    'source': 'Libro cap. 4.5 (análisis de averías repetitivas y de alto coste)',
    'description': 'Las averías repetitivas, costosas, con paro largo o que afectaron a la seguridad deben '
                   'analizarse para eliminar la causa, no sólo el síntoma. El sistema sugiere las respuestas.',
    'start': 'q_seg',
    'nodes': [
        {'id': 'q_seg', 'type': 'question', 'auto': 'safety', 'text': '¿Afectó a la seguridad o al medio ambiente?',
         'yes': 'req', 'no': 'q_rep'},
        {'id': 'q_rep', 'type': 'question', 'auto': 'repetitive', 'text': '¿Es una avería repetitiva en este equipo?',
         'yes': 'req', 'no': 'q_paro'},
        {'id': 'q_paro', 'type': 'question', 'auto': 'long_downtime', 'text': '¿Causó un paro largo?',
         'yes': 'req', 'no': 'q_cost'},
        {'id': 'q_cost', 'type': 'question', 'auto': 'high_cost', 'text': '¿Su coste fue alto?',
         'yes': 'req', 'no': 'opt'},
        {'id': 'req', 'type': 'end', 'tone': 'danger', 'title': 'Análisis de fallo REQUERIDO',
         'text': 'Se abre un análisis: relato, condiciones, historial, causas y medidas preventivas.',
         'assign': {'analysis': 'required'}},
        {'id': 'opt', 'type': 'end', 'tone': 'success', 'title': 'No es obligatorio',
         'text': 'Registra la causa en la OT y, si aporta, agrégala a la lista de ayuda al diagnóstico.',
         'assign': {'analysis': 'optional'}},
    ],
}

# ---------------------------------------------------------------------------
# 4. Causa del fallo (4 orígenes + mecanismo) y medidas sugeridas
# ---------------------------------------------------------------------------
CAUSA_FALLO = {
    'key': 'causa_fallo',
    'title': 'Causa del fallo y medida preventiva',
    'short': 'Causa del fallo',
    'icon': 'fa-microscope',
    'applies_to': 'work_order',
    'who': 'Técnico que reparó + jefe de mantenimiento',
    'source': 'Libro cap. 4.4–4.5 (material, operación, mantenimiento, condiciones externas)',
    'description': 'Toda avería se origina en el material, en un error de operación, en un error de '
                   'mantenimiento o en condiciones externas anómalas. Cada origen tiene medidas típicas.',
    'start': 'q_ext',
    'nodes': [
        {'id': 'q_ext', 'type': 'question',
         'text': '¿El equipo trabajaba fuera de sus condiciones de diseño (temperatura, humedad, polvo, '
                 'electricidad, aire, agua…)?',
         'yes': 'ext', 'no': 'q_op'},
        {'id': 'q_op', 'type': 'question',
         'text': '¿Hubo un error de operación (indicador mal interpretado, actuación incorrecta, falta de '
                 'instrucciones o de formación)?',
         'yes': 'op', 'no': 'q_mto'},
        {'id': 'q_mto', 'type': 'question',
         'text': '¿Una intervención de mantenimiento reciente quedó mal o el diagnóstico fue erróneo?',
         'yes': 'mto', 'no': 'mat'},
        {'id': 'mat', 'type': 'choice', 'text': 'Fallo del material: ¿qué mecanismo?', 'store': 'mechanism',
         'options': [
             {'value': 'desgaste', 'label': 'Desgaste', 'next': 'f_desg',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'desgaste'}},
             {'value': 'fatiga', 'label': 'Fatiga (esfuerzos cíclicos)', 'next': 'f_fat',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'fatiga'}},
             {'value': 'corrosion', 'label': 'Corrosión', 'next': 'f_corr',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'corrosion'}},
             {'value': 'rotura', 'label': 'Rotura por sobrecarga', 'next': 'f_rot',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'rotura'}},
             {'value': 'termico', 'label': 'Fluencia / dilatación térmica', 'next': 'f_term',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'termico'}},
             {'value': 'electrico', 'label': 'Eléctrico / electrónico', 'next': 'f_elec',
              'assign': {'cause_category': 'material', 'failure_mechanism': 'electrico'}},
         ]},
        {'id': 'ext', 'type': 'end', 'tone': 'info', 'title': 'Condiciones externas anómalas',
         'text': 'Corregir las condiciones (suministros, ambiente). Si no es posible, minimizar su efecto '
                 '(mejor filtración, protección, aislamiento).', 'assign': {'cause_category': 'externa'}},
        {'id': 'op', 'type': 'end', 'tone': 'warning', 'title': 'Error del personal de operación',
         'text': 'Formación específica, instrucciones de operación claras y, si se puede, un sistema '
                 'antierror (poka-yoke).', 'assign': {'cause_category': 'operacion'}},
        {'id': 'mto', 'type': 'end', 'tone': 'warning', 'title': 'Error del personal de mantenimiento',
         'text': 'Redactar o mejorar el procedimiento de trabajo (pasos, reglajes y comprobaciones finales) '
                 'y formar al personal.', 'assign': {'cause_category': 'mantenimiento'}},
        {'id': 'f_desg', 'type': 'end', 'tone': 'success', 'title': 'Material · desgaste',
         'text': 'Mejorar la lubricación; si no se puede reducir el desgaste, conocer la vida útil y '
                 'sustituir antes del fallo (tarea sistemática o por condición).'},
        {'id': 'f_fat', 'type': 'end', 'tone': 'success', 'title': 'Material · fatiga',
         'text': 'Reducir la energía o frecuencia de las tensiones, mejor material o acabado superficial, '
                 'tratamiento superficial o rediseño para evitar concentración de tensiones.'},
        {'id': 'f_corr', 'type': 'end', 'tone': 'success', 'title': 'Material · corrosión',
         'text': 'Recubrimientos o protección catódica/anódica y eliminar el medio corrosivo (humedad, pH).'},
        {'id': 'f_rot', 'type': 'end', 'tone': 'success', 'title': 'Material · rotura',
         'text': 'Revisar cargas y condiciones de uso; dimensionar o proteger contra sobrecargas.'},
        {'id': 'f_term', 'type': 'end', 'tone': 'success', 'title': 'Material · térmico',
         'text': 'Permitir la libre dilatación (soportes, juntas de expansión) y controlar temperaturas.'},
        {'id': 'f_elec', 'type': 'end', 'tone': 'success', 'title': 'Material · eléctrico/electrónico',
         'text': 'Revisar sobretensiones, calentamiento y condiciones ambientales; proteger y ventilar.'},
    ],
}

# ---------------------------------------------------------------------------
# 5. Clasificación del repuesto (A en stock / B localizado / C no se prevé)
# ---------------------------------------------------------------------------
REPUESTO = {
    'key': 'repuesto',
    'title': 'Selección de repuesto: ¿debe estar en stock?',
    'short': 'Clase de repuesto',
    'icon': 'fa-boxes',
    'applies_to': 'spare_part',
    'who': 'Jefe de mantenimiento / almacén',
    'source': 'Libro cap. 5.1–5.3 (clasificación y diagrama de selección de repuesto)',
    'description': 'Repuesto A: debe estar en stock. B: no se almacena pero debe estar localizado '
                   '(proveedor, teléfono, plazo). C: no es necesario preverlo.',
    'start': 'rol',
    'nodes': [
        {'id': 'rol', 'type': 'choice', 'text': '¿Qué papel tiene la pieza en el equipo?', 'store': 'role',
         'options': [
             {'value': 'desgaste', 'label': 'Sometida a desgaste (cojinetes, juntas, retenes…)', 'next': 'apr',
              'assign': {'part_role': 'desgaste'}},
             {'value': 'consumible', 'label': 'Consumible (filtros, lubricantes, lámparas…)', 'next': 'apr',
              'assign': {'part_role': 'consumible'}},
             {'value': 'regulacion', 'label': 'Regulación y mando (válvulas, muelles…)', 'next': 'apr',
              'assign': {'part_role': 'regulacion'}},
             {'value': 'movil', 'label': 'Pieza móvil (engranes, ejes, correas, cadenas…)', 'next': 'apr',
              'assign': {'part_role': 'movil'}},
             {'value': 'electronico', 'label': 'Electrónico / instrumentación', 'next': 'apr',
              'assign': {'part_role': 'electronico'}},
             {'value': 'estructural', 'label': 'Estructural (bastidores, soportes)', 'next': 'apr',
              'assign': {'part_role': 'estructural'}},
         ]},
        {'id': 'apr', 'type': 'choice', 'text': '¿Cómo se aprovisiona?', 'store': 'supply',
         'options': [
             {'value': 'estandar', 'label': 'Estándar (varios proveedores)', 'next': 'q_frec',
              'assign': {'supply_type': 'estandar'}},
             {'value': 'fabricante', 'label': 'Específica del fabricante', 'next': 'q_frec',
              'assign': {'supply_type': 'fabricante'}},
             {'value': 'medida', 'label': 'A medida (bajo plano)', 'next': 'q_frec',
              'assign': {'supply_type': 'medida'}},
         ]},
        {'id': 'q_frec', 'type': 'question', 'text': '¿Su uso es muy frecuente (alta rotación o muy estándar)?',
         'yes': 'cls_a', 'no': 'q_crit'},
        {'id': 'q_crit', 'type': 'question', 'text': '¿Su fallo afecta a un equipo crítico?',
         'yes': 'q_prev', 'no': 'q_hist'},
        {'id': 'q_hist', 'type': 'question',
         'text': '¿Ha habido fallos en el pasado que afectaran a seguridad, producción o calidad?',
         'yes': 'q_prev', 'no': 'cls_c'},
        {'id': 'q_prev', 'type': 'question', 'text': '¿Se puede prever el fallo con inspecciones periódicas?',
         'yes': 'q_tiempo', 'no': 'q_igual'},
        {'id': 'q_tiempo', 'type': 'question',
         'text': 'Una vez detectado el fallo incipiente, ¿se llega a tiempo de comprar el repuesto?',
         'yes': 'cls_b', 'no': 'cls_a'},
        {'id': 'q_igual', 'type': 'question', 'text': '¿Se tarda lo mismo en reparar haya o no haya repuesto?',
         'yes': 'cls_b', 'no': 'q_prov'},
        {'id': 'q_prov', 'type': 'question',
         'text': '¿Es posible una medida provisional mientras llega el repuesto?',
         'yes': 'cls_b', 'no': 'cls_a'},
        {'id': 'cls_a', 'type': 'end', 'tone': 'danger', 'title': 'Repuesto A · mantener en stock',
         'text': 'Define stock mínimo (punto de pedido) y cantidad a pedir; buscar siempre el mínimo imprescindible.',
         'assign': {'stock_class': 'A'}},
        {'id': 'cls_b', 'type': 'end', 'tone': 'warning', 'title': 'Repuesto B · localizado, sin stock',
         'text': 'Registra proveedor, número de parte, teléfono y plazo de entrega.', 'assign': {'stock_class': 'B'}},
        {'id': 'cls_c', 'type': 'end', 'tone': 'secondary', 'title': 'Repuesto C · no se prevé',
         'text': 'Su fallo no compromete la operación; se compra cuando haga falta.', 'assign': {'stock_class': 'C'}},
    ],
}

# ---------------------------------------------------------------------------
# 6. Estrategia por modo de fallo (lo crítico son los fallos; RCM simplificado)
# ---------------------------------------------------------------------------
ESTRATEGIA_FALLO = {
    'key': 'estrategia_fallo',
    'title': 'Estrategia por modo de fallo (RCM simplificado)',
    'short': 'Estrategia por fallo',
    'icon': 'fa-project-diagram',
    'applies_to': 'equipment|none',
    'who': 'Ingeniería de mantenimiento / técnico con experiencia',
    'source': 'Videos «¿Existe la criticidad de equipos?», «RCM: flujograma de decisión», mantenimiento basado en condición',
    'description': 'Para cada modo de fallo importante decide qué tarea lo evita o lo detecta a tiempo: '
                   'condición (predictivo), sistemática, prueba de fallos ocultos, rediseño o correctivo.',
    'start': 'q_oculto',
    'nodes': [
        {'id': 'q_oculto', 'type': 'question',
         'text': '¿El fallo es evidente para el operador cuando ocurre?',
         'help': 'Si NO es evidente (protecciones, alarmas, equipos de reserva) es un fallo oculto.',
         'yes': 'q_conse', 'no': 'oculto'},
        {'id': 'oculto', 'type': 'end', 'tone': 'warning', 'title': 'Prueba funcional periódica',
         'text': 'Programa una verificación de que la función oculta sigue disponible (p. ej. probar paros '
                 'de emergencia, alarmas, bombas de reserva).', 'assign': {'strategy': 'prueba_funcional'}},
        {'id': 'q_conse', 'type': 'question',
         'text': '¿Sus consecuencias afectan a seguridad, medio ambiente, producción o tienen un coste alto?',
         'yes': 'q_sintoma', 'no': 'correctivo'},
        {'id': 'correctivo', 'type': 'end', 'tone': 'secondary', 'title': 'Correctivo + inspección visual',
         'text': 'No compensa una tarea específica: inspección visual, lubricación y reparar al fallar.',
         'assign': {'strategy': 'correctivo'}},
        {'id': 'q_sintoma', 'type': 'question',
         'text': '¿El fallo da síntomas medibles antes de ocurrir (vibración, temperatura, ruido, consumo, aspecto)?',
         'yes': 'q_margen', 'no': 'q_vida'},
        {'id': 'q_margen', 'type': 'question',
         'text': '¿Entre el síntoma y el fallo hay tiempo suficiente para actuar?',
         'yes': 'condicion', 'no': 'q_vida'},
        {'id': 'condicion', 'type': 'end', 'tone': 'success', 'title': 'Mantenimiento basado en condición',
         'text': 'Inspección o medición periódica (ruta) con rangos de referencia; intervenir sólo si hay '
                 'anomalía. Es la opción preferente.', 'assign': {'strategy': 'condicion'}},
        {'id': 'q_vida', 'type': 'question',
         'text': '¿La pieza tiene una vida útil predecible (desgaste por horas o ciclos)?',
         'yes': 'sistematico', 'no': 'rediseno'},
        {'id': 'sistematico', 'type': 'end', 'tone': 'info', 'title': 'Sustitución sistemática',
         'text': 'Sustituir o reacondicionar a intervalo fijo antes del fin de su vida (aprovechar ventanas).',
         'assign': {'strategy': 'sistematico'}},
        {'id': 'rediseno', 'type': 'end', 'tone': 'danger', 'title': 'Rediseño / mejora (modificativo)',
         'text': 'Ninguna tarea periódica lo controla: modifica el diseño, el material o la operación; '
                 'mientras tanto, asegura repuesto y procedimiento de reparación.', 'assign': {'strategy': 'rediseno'}},
    ],
}

# ---------------------------------------------------------------------------
# Mapa del flujo de una OT correctiva (estado en vivo de una OT concreta)
# ---------------------------------------------------------------------------
FLUJO_OT = {
    'key': 'flujo_ot',
    'title': 'Flujo de la orden de trabajo correctiva',
    'short': 'Flujo de OT',
    'icon': 'fa-route',
    'applies_to': 'work_order',
    'map': True,
    'who': 'Producción, jefe de mantenimiento, planificador, técnico',
    'source': 'Libro cap. 9.1 (diagrama de flujo de OT) y cap. 4.1 (tiempos de una reparación)',
    'description': 'Del aviso al cierre: quién hace cada paso y qué decisiones se toman. Seleccionando una '
                   'OT se ve en qué punto está.',
    'start': 'aviso',
    'nodes': [
        {'id': 'aviso', 'type': 'step', 'who': 'Producción / mantenimiento', 'text': 'Aviso o incidencia',
         'detail': 'Síntomas, equipo, fecha y hora; el solicitante estima la urgencia.', 'next': 'prio'},
        {'id': 'prio', 'type': 'step', 'who': 'Jefe de mantenimiento', 'text': 'Asignar prioridad (diagrama)',
         'detail': 'P0…ESP según preguntas, no a criterio del solicitante.', 'next': 'q_inm'},
        {'id': 'q_inm', 'type': 'question', 'text': '¿Emergencia (P0)?', 'yes': 'q_pers', 'no': 'q_estado'},
        {'id': 'q_pers', 'type': 'question', 'text': '¿Hay personal en planta?', 'yes': 'ejec', 'no': 'reten'},
        {'id': 'reten', 'type': 'step', 'who': 'Jefe de mantenimiento', 'text': 'Llamar a guardia / retén',
         'next': 'ejec'},
        {'id': 'q_estado', 'type': 'question', 'text': '¿Seguimiento o espera (SEG/ESP)?',
         'yes': 'vigilar', 'no': 'q_parada'},
        {'id': 'vigilar', 'type': 'step', 'who': 'Mantenimiento', 'text': 'Vigilar evolución / esperar recursos',
         'detail': 'Se reevalúa la prioridad cuando cambie el estado.', 'next': 'prio'},
        {'id': 'q_parada', 'type': 'question', 'text': '¿Requiere parada del equipo (P4)?',
         'yes': 'ventana', 'no': 'plan'},
        {'id': 'ventana', 'type': 'step', 'who': 'Planificador', 'text': 'Asignar a ventana de mantenimiento',
         'next': 'plan'},
        {'id': 'plan', 'type': 'step', 'who': 'Encargado / planificador', 'text': 'Aprobar y planificar (asignar técnico)',
         'next': 'q_ext'},
        {'id': 'q_ext', 'type': 'question', 'text': '¿Faltan medios o conocimientos propios?',
         'yes': 'externo', 'no': 'prep'},
        {'id': 'externo', 'type': 'step', 'who': 'Jefe de mantenimiento', 'text': 'Servicio externo / especialista',
         'next': 'prep'},
        {'id': 'prep', 'type': 'step', 'who': 'Preparador', 'text': 'Preparar: riesgos, EPP, herramientas',
         'next': 'q_rep'},
        {'id': 'q_rep', 'type': 'question', 'text': '¿Hay repuesto disponible?', 'yes': 'permiso', 'no': 'esp_rep'},
        {'id': 'esp_rep', 'type': 'step', 'who': 'Almacén / compras', 'text': 'Pendiente de repuesto',
         'detail': 'Cuenta en el indicador de OT pendientes por repuesto.', 'next': 'permiso'},
        {'id': 'permiso', 'type': 'step', 'who': 'Operación / técnico', 'text': 'Permiso de trabajo y bloqueo (LOTO)',
         'next': 'ejec'},
        {'id': 'ejec', 'type': 'step', 'who': 'Técnico', 'text': 'Ejecutar: diagnóstico y reparación',
         'detail': 'Consultar la lista de ayuda al diagnóstico del equipo.', 'next': 'pruebas'},
        {'id': 'pruebas', 'type': 'step', 'who': 'Técnico', 'text': 'Pruebas funcionales y entrega a planta',
         'next': 'q_final'},
        {'id': 'q_final', 'type': 'question', 'text': '¿Quedó finalizada totalmente?', 'yes': 'cierre',
         'no': 'provisional'},
        {'id': 'provisional', 'type': 'step', 'who': 'Planificador', 'text': 'Reparación provisional: programar la definitiva',
         'next': 'cierre'},
        {'id': 'cierre', 'type': 'step', 'who': 'Supervisor', 'text': 'Supervisión, informe y cierre',
         'detail': 'Causa del fallo, tiempos, repuestos y costos.', 'next': 'q_anal'},
        {'id': 'q_anal', 'type': 'question', 'text': '¿Requiere análisis de fallo?', 'yes': 'analisis', 'no': 'fin'},
        {'id': 'analisis', 'type': 'step', 'who': 'Jefe de mantenimiento', 'text': 'Análisis de fallo y medidas',
         'detail': 'Las medidas pueden modificar el plan de mantenimiento (mejora continua).', 'next': 'fin'},
        {'id': 'fin', 'type': 'end', 'tone': 'success', 'title': 'OT cerrada', 'text': 'Datos listos para indicadores.'},
    ],
}

TREES = [ANALISIS_EQUIPO, PRIORIDAD, NECESIDAD_ANALISIS, CAUSA_FALLO, REPUESTO, ESTRATEGIA_FALLO, FLUJO_OT]
TREE_BY_KEY = {t['key']: t for t in TREES}
for _t in TREES:
    _t['by_id'] = {n['id']: n for n in _t['nodes']}


def applies(tree, record_type):
    return record_type in (tree.get('applies_to') or '').split('|')


class WalkResult(dict):
    pass


def walk(tree, answers):
    """Recorre el árbol con las respuestas dadas. Devuelve path, assign, end (o pending)."""
    nodes = tree['by_id']
    node_id = tree['start']
    path, assign, labels = [], {}, []
    for _ in range(200):
        node = nodes.get(node_id)
        if node is None:
            break
        path.append(node_id)
        kind = node['type']
        if kind == 'end':
            assign.update(node.get('assign') or {})
            return WalkResult(path=path, assign=assign, end=node_id, pending=None, labels=labels)
        if kind in ('set', 'step'):
            assign.update(node.get('assign') or {})
            labels.append((node.get('text'), ''))
            node_id = node.get('next')
            continue
        if kind == 'switch_max':
            values = [answers.get(k) for k in node['of']]
            if any(v not in node['order'] for v in values):
                return WalkResult(path=path, assign=assign, end=None, pending=node['of'][0], labels=labels)
            best = min(values, key=node['order'].index)
            assign[node['assign_as']] = best
            labels.append((node.get('text'), best))
            node_id = node['cases'][best]
            continue
        answer = answers.get(node_id)
        if kind == 'question':
            if answer not in ('yes', 'no'):
                return WalkResult(path=path, assign=assign, end=None, pending=node_id, labels=labels)
            assign.update(node.get('assign_' + answer) or {})
            labels.append((node['text'], 'Sí' if answer == 'yes' else 'No'))
            node_id = node[answer]
            continue
        if kind == 'choice':
            option = next((o for o in node['options'] if o['value'] == answer), None)
            if option is None:
                return WalkResult(path=path, assign=assign, end=None, pending=node_id, labels=labels)
            if node.get('store'):
                assign[node['store']] = answer
            assign.update(option.get('assign') or {})
            labels.append((node['text'], option['label']))
            node_id = option['next']
            continue
        break
    return WalkResult(path=path, assign=assign, end=None, pending=node_id, labels=labels)


def edges(tree):
    """Aristas (origen, destino, etiqueta) para dibujar el diagrama."""
    out = []
    for node in tree['nodes']:
        kind = node['type']
        if kind == 'question':
            if node['yes'] == node['no']:
                out.append((node['id'], node['yes'], 'Sí / No'))
            else:
                out.append((node['id'], node['yes'], 'Sí'))
                out.append((node['id'], node['no'], 'No'))
        elif kind == 'choice':
            seen = {}
            for opt in node['options']:
                seen.setdefault(opt['next'], []).append(opt['value'] if len(opt['value']) <= 3 else opt['label'].split(' (')[0])
            for target, labels in seen.items():
                out.append((node['id'], target, ' / '.join(labels) if len(labels) < 4 else ''))
        elif kind == 'switch_max':
            for value, target in node['cases'].items():
                out.append((node['id'], target, value))
        elif kind in ('set', 'step') and node.get('next'):
            out.append((node['id'], node['next'], ''))
    return out


def public(tree):
    """Versión serializable para el navegador."""
    return {k: v for k, v in tree.items() if k != 'by_id'} | {'edges': edges(tree)}
