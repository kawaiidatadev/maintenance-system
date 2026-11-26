"""Arma el Manual de usuario (DOCX) con las capturas tomadas por capture.py. El PDF se exporta con Word.

Uso: python tools/manual/build_manual.py CARPETA_CAPTURAS ARCHIVO_SALIDA.docx VERSION
"""
import datetime as dt
import os
import sys

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
from procesos import PROCESOS  # noqa: E402

SHOTS, OUT, VERSION = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ''
BLUE = RGBColor(0x1F, 0x4E, 0x79)
RED = RGBColor(0xE4, 0x00, 0x2B)


def shade(cell, color):
    tc = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), color)
    tc.append(shd)


def toc(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    for kind, text in (('begin', None), (None, 'TOC \\o "1-1" \\h \\z \\u'), ('separate', None), (None, None), ('end', None)):
        if kind:
            el = OxmlElement('w:fldChar')
            el.set(qn('w:fldCharType'), kind)
            run._r.append(el)
        elif text:
            el = OxmlElement('w:instrText')
            el.set(qn('xml:space'), 'preserve')
            el.text = text
            run._r.append(el)
        else:
            t = OxmlElement('w:t')
            t.text = 'Índice: se actualiza al abrir el documento (o con clic derecho › Actualizar campos).'
            run._r.append(t)


def table(doc, rows, widths, header=True):
    t = doc.add_table(rows=0, cols=len(widths))
    t.style = 'Table Grid'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        cells = t.add_row().cells
        for j, value in enumerate(row):
            cells[j].width = widths[j]
            cells[j].text = ''
            para = cells[j].paragraphs[0]
            run = para.add_run(str(value))
            run.font.size = Pt(9.5)
            if header and i == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                shade(cells[j], '1F4E79')
    return t


def ficha(doc, p):
    rows = [('Objetivo', p['objetivo']), ('Responsable', p['responsable']), ('Permisos necesarios', p['permisos']),
            ('Requisitos', p['requisitos']), ('Ruta en el sistema', p['ruta'])]
    t = doc.add_table(rows=0, cols=2)
    t.style = 'Table Grid'
    for label, value in rows:
        c = t.add_row().cells
        c[0].width, c[1].width = Cm(4.2), Cm(12.3)
        shade(c[0], 'E8EEF5')
        r = c[0].paragraphs[0].add_run(label)
        r.bold = True
        r.font.size = Pt(9.5)
        r2 = c[1].paragraphs[0].add_run(value)
        r2.font.size = Pt(9.5)


def steps(doc, items):
    for i, text in enumerate(items, 1):
        para = doc.add_paragraph(style='List Number')
        # Los [n] del texto corresponden a los números rojos de las capturas
        parts = text.replace(']', '[').split('[')
        for k, part in enumerate(parts):
            run = para.add_run(part if k % 2 == 0 else f' ({part}) ')
            if k % 2:
                run.bold = True
                run.font.color.rgb = RED


def build():
    from app.core.registry import DEFAULT_PROFILES, MODULES
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.59), Cm(27.94)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    st = doc.styles['Normal']
    st.font.name = 'Segoe UI'
    st.element.rPr.rFonts.set(qn('w:eastAsia'), 'Segoe UI')
    st.font.size = Pt(10.5)
    for name, size in (('Heading 1', 17), ('Heading 2', 13), ('Title', 30)):
        doc.styles[name].font.name = 'Segoe UI'
        doc.styles[name].font.size = Pt(size)
        doc.styles[name].font.color.rgb = BLUE
    footer = sec.footer.paragraphs[0]
    footer.text = f'SAMI · Manual de usuario · versión {VERSION}'
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.runs[0].font.size = Pt(8)

    # Portada
    for _ in range(5):
        doc.add_paragraph()
    t = doc.add_paragraph('Manual de usuario', style='Title')
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph('SAMI · Sistema de Asistencia al Mantenimiento Industrial')
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].font.size = Pt(15)
    p = doc.add_paragraph(f'Versión {VERSION} · {dt.date.today():%d/%m/%Y}')
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for _ in range(6):
        doc.add_paragraph()
    note = doc.add_paragraph('Las capturas son de la aplicación real, tomadas con una base de DATOS DE EJEMPLO (planta, equipos y '
                             'personas ficticias). Los números rojos de cada captura corresponden a los pasos del procedimiento.')
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.runs[0].italic = True
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    doc.add_heading('Contenido', level=1)
    toc(doc)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # Introducción
    doc.add_heading('Cómo está organizado SAMI', level=1)
    doc.add_paragraph('La barra superior agrupa el sistema por áreas de trabajo. Al elegir un área, el menú de la izquierda muestra sólo '
                      'sus pantallas. El botón ☰ muestra u oculta ese menú. Cada pantalla tiene arriba una explicación de qué es, qué se '
                      'hace ahí y qué afecta, y cada campo tiene su descripción debajo (el botón ? las muestra u oculta).')
    table(doc, [('Área', 'Para qué'), ('Inicio', 'Resumen del día, guía de implantación e indicadores rápidos.'),
                ('Equipos', 'Inventario de equipos, sistemas, criticidad, códigos QR y documentación.'),
                ('Planificar', 'Plan de mantenimiento, calendario, programa por equipo y mantenimiento autónomo.'),
                ('Ejecutar', 'Avisos, prioridades, órdenes de trabajo, trabajo seguro, paros de línea y minutas.'),
                ('Almacén y taller', 'Refacciones, consumibles, movimientos, ubicaciones y herramientas.'),
                ('Mejorar', 'Indicadores, análisis de fallos, confiabilidad y reportes.'),
                ('Administrar', 'Usuarios, perfiles, sucesión, listas de valores, respaldos, conexión y configuración.')],
          [Cm(4), Cm(12.5)])
    doc.add_heading('Reglas que aplica SAMI al capturar', level=2)
    for text in ('Lo obligatorio está marcado con un asterisco rojo (*). Si falta algo, SAMI lo señala en rojo y no se pierde lo capturado.',
                 'SAMI corrige el formato sin cambiar el significado: espacios de más, códigos en mayúsculas con guiones («bm 01» → «BM-01»), '
                 'correos en minúsculas, teléfonos legibles y la escritura oficial de las listas de valores. Avisa cada ajuste y lo registra en la bitácora.',
                 'Los códigos no se repiten: SAMI avisa al escribir si ya existen.',
                 'Las fechas y cantidades relacionadas se revisan: por ejemplo, la puesta en marcha no puede ser anterior a la instalación, y el '
                 'stock mínimo no puede ser mayor que el punto de pedido.'):
        doc.add_paragraph(text, style='List Bullet')
    doc.add_heading('Perfiles y permisos de fábrica', level=2)
    doc.add_paragraph('El administrador puede crear perfiles propios en Administrar › Perfiles y permisos. V = ver, C = crear, '
                      'E = editar, X = eliminar, A = aprobar, P = exportar, F = configurar.')
    letters = {'ver': 'V', 'crear': 'C', 'editar': 'E', 'eliminar': 'X', 'aprobar': 'A', 'exportar': 'P', 'configurar': 'F'}
    keys = ['admin', 'supervisor', 'manager', 'line_leader', 'tecnico', 'viewer']
    rows = [['Módulo'] + [DEFAULT_PROFILES[k][0] for k in keys]]
    for m in MODULES:
        rows.append([m.name] + [''.join(letters[a] for a in DEFAULT_PROFILES[k][2].get(m.key, ()) if a in letters) or '—' for k in keys])
    table(doc, rows, [Cm(4.4)] + [Cm(2.0)] * 6)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # Procesos
    for p in PROCESOS:
        doc.add_heading(f"Proceso {p['n']}. {p['titulo']}", level=1)
        ficha(doc, p)
        doc.add_heading('Procedimiento', level=2)
        steps(doc, p['pasos'])
        for spec in p['capturas']:
            path = os.path.join(SHOTS, spec['key'] + '.png')
            if not os.path.exists(path):
                doc.add_paragraph(f'[Captura pendiente: {spec["caption"]}]')
                continue
            from PIL import Image
            with Image.open(path) as im:
                w, h = im.size
            width = Cm(16.5)
            if h / w > 1.25:            # capturas muy altas: más angostas para que quepan en la página
                width = Cm(16.5 * 1.25 * w / h * 1.15)
            doc.add_picture(path, width=width)
            doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap = doc.add_paragraph(f"Figura {p['n']}.{p['capturas'].index(spec) + 1}. {spec['caption']}")
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap.runs[0].italic = True
            cap.runs[0].font.size = Pt(9)
        doc.add_heading('Resultado esperado', level=2)
        doc.add_paragraph(p['resultado'])
        doc.add_heading('Errores frecuentes', level=2)
        table(doc, [('Si ves…', 'Qué hacer')] + list(p['errores']), [Cm(6), Cm(10.5)])
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    doc.add_heading('Funciones pendientes de implementación', level=1)
    doc.add_paragraph('Estas funciones forman parte del plan por fases y todavía NO existen en el sistema; no se documentan como si existieran:')
    for text in ('Jerarquía completa de activos (planta › área › línea › equipo › subconjunto › componente) con ubicaciones técnicas.',
                 'Análisis RCM/FMEA por modo de fallo vinculados a componentes, y estrategias por activo (hoy: criticidad y modelo de mantenimiento por equipo).',
                 'Motor central de estados y etiquetas configurables para todos los registros.',
                 'Calendario con detección de sobrecarga de técnicos, materiales faltantes y ventanas de producción.',
                 'Planes versionados con aprobación, y frecuencias por horas, ciclos o condición.',
                 'Gestión de competencias, turnos y capacidad del personal.',
                 'Tableros por nivel (dirección, supervisión, técnico) y catálogo de indicadores con fórmulas.',
                 'Asistencia con inteligencia artificial y mantenimiento predictivo con sensores.'):
        doc.add_paragraph(text, style='List Bullet')
    doc.save(OUT)
    print('Manual:', OUT)


if __name__ == '__main__':
    build()
