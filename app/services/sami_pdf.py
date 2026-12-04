"""Base común para los PDF de SAMI, gobernada por Configuración › Documentos PDF."""
import io
import os
from datetime import datetime

from fpdf import FPDF


def latin(text):
    """Texto que la fuente base puede dibujar (v2.23: windows-1252, conserva acentos, ñ, €, comillas y guiones)."""
    from app.services.pdf_sections import pdf_safe
    return pdf_safe(str(text if text is not None else ''))


def _hex_to_rgb(value, default=(31, 78, 120)):
    try:
        value = (value or '').lstrip('#')
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return default


def pdf_settings():
    from app.core.settings_schema import cfg
    from app.models.setting import Setting
    return {
        'paper': cfg('pdf.paper') or 'Letter',
        'color': _hex_to_rgb(cfg('pdf.primary_color')),
        'header': cfg('pdf.header_text') or Setting.get('company_name', 'Sistema de Mantenimiento'),
        'footer': cfg('pdf.footer_text') or '',
        'show_logo': cfg('pdf.show_logo'),
        'prefix': cfg('pdf.document_code_prefix') or 'SAMI',
        'plant': cfg('company.plant') or '',
        'address': cfg('company.address') or '',
        'logo': Setting.get('company_logo', ''),
    }


class SamiPDF(FPDF):
    def __init__(self, title, code=None, orientation='P', template_key=None, config=None):
        self.cfg = pdf_settings()
        # Personalización del tipo de documento (Configuración PDF): encabezado y pie por zonas
        from app.services import pdf_branding
        self.template_key = template_key
        self.tpl = config if config is not None else pdf_branding.load_config(template_key)
        self.tpl_header = pdf_branding.has_section(self.tpl, 'header')
        self.tpl_footer = pdf_branding.has_section(self.tpl, 'footer')
        super().__init__(orientation=orientation, unit='mm', format=self.cfg['paper'])
        self.core_fonts_encoding = 'windows-1252'
        self.doc_title = title
        self.doc_code = f"{self.cfg['prefix']}-{code}" if code else self.cfg['prefix']
        self.set_auto_page_break(True, margin=26 if self.tpl_footer else 18)
        self.set_title(latin(title))
        self.alias_nb_pages()

    def header(self):
        if self.tpl_header:
            return self._custom_header()
        r, g, b = self.cfg['color']
        x0 = self.l_margin
        if self.tpl is not None and not getattr(self.tpl, 'use_company_logo', True):
            self.cfg = dict(self.cfg, show_logo=False)
        if self.tpl is not None and not getattr(self.tpl, 'use_company_name', True):
            self.cfg = dict(self.cfg, header='')
        if self.cfg['show_logo'] and self.cfg['logo']:
            try:
                from app.storage import static_path
                path = static_path(self.cfg['logo'])
                if os.path.exists(path):
                    self.image(path, x=x0, y=8, h=14)
                    x0 += 32
            except Exception:
                pass
        self.set_xy(x0, 8)
        self.set_font('Helvetica', 'B', 12)
        self.set_text_color(r, g, b)
        self.cell(0, 6, latin(self.cfg['header']), new_x='LEFT', new_y='NEXT')
        self.set_font('Helvetica', '', 8)
        self.set_text_color(90, 90, 90)
        sub = ' · '.join(x for x in (self.cfg['plant'], self.cfg['address']) if x)
        if sub:
            self.cell(0, 4, latin(sub), new_x='LEFT', new_y='NEXT')
        self.set_xy(self.l_margin, 8)
        self.set_font('Helvetica', 'B', 10)
        self.cell(0, 6, latin(self.doc_title), align='R', new_x='LMARGIN', new_y='NEXT')
        self.set_font('Helvetica', '', 8)
        self.cell(0, 4, latin(self.doc_code), align='R', new_x='LMARGIN', new_y='NEXT')
        self.set_draw_color(r, g, b)
        self.set_line_width(0.6)
        self.line(self.l_margin, 25, self.w - self.r_margin, 25)
        self.set_text_color(0, 0, 0)
        self.set_y(29)

    def _custom_header(self):
        from app.services import pdf_branding
        r, g, b = self.cfg['color']
        bottom = pdf_branding.draw_zones(self, self.tpl, 'header', 8)
        y = max(bottom, 14) + 2
        self.set_draw_color(180, 180, 180)
        self.set_line_width(0.3)
        self.line(self.l_margin, y, self.w - self.r_margin, y)
        self.set_xy(self.l_margin, y + 1.5)
        self.set_font('Helvetica', 'B', 10)
        self.set_text_color(r, g, b)
        self.cell(0, 6, latin(self.doc_title), align='L')
        self.set_x(self.l_margin)
        self.set_font('Helvetica', '', 8)
        self.set_text_color(90, 90, 90)
        self.cell(0, 6, latin(self.doc_code), align='R', new_x='LMARGIN', new_y='NEXT')
        self.set_draw_color(r, g, b)
        self.set_line_width(0.6)
        self.line(self.l_margin, self.get_y() + 0.5, self.w - self.r_margin, self.get_y() + 0.5)
        self.set_text_color(0, 0, 0)
        self.set_y(self.get_y() + 4)

    def footer(self):
        if self.tpl_footer:
            from app.services import pdf_branding
            top = self.h - 22
            self.set_draw_color(200, 200, 200)
            self.set_line_width(0.2)
            self.line(self.l_margin, top, self.w - self.r_margin, top)
            pdf_branding.draw_zones(self, self.tpl, 'footer', top + 2, text_style='I', text_size=7,
                                    defaults=(20, 25, 20))
            self.set_y(-9)
            self.set_font('Helvetica', 'I', 7)
            self.set_text_color(120, 120, 120)
            self.cell(0, 5, latin(f'Página {self.page_no()}/{{nb}}'), align='R')
            self.set_text_color(0, 0, 0)
            return
        self.set_y(-13)
        self.set_font('Helvetica', 'I', 7)
        self.set_text_color(120, 120, 120)
        self.cell(0, 5, latin(f"{self.cfg['footer']}  ·  {datetime.now():%d/%m/%Y %H:%M}"), align='L')
        self.set_x(self.l_margin)
        self.cell(0, 5, latin(f'Página {self.page_no()}/{{nb}}'), align='R')

    # -- utilidades de maquetación --
    def heading(self, text, size=11):
        r, g, b = self.cfg['color']
        self.set_font('Helvetica', 'B', size)
        self.set_fill_color(min(r + 190, 245), min(g + 165, 245), min(b + 125, 248))
        self.set_text_color(r, g, b)
        self.cell(0, 7, latin(text), new_x='LMARGIN', new_y='NEXT', fill=True)
        self.set_text_color(0, 0, 0)
        self.ln(1)

    def kv(self, key, value, key_w=45):
        self.set_font('Helvetica', 'B', 9)
        self.cell(key_w, 5.5, latin(key))
        self.set_font('Helvetica', '', 9)
        self.multi_cell(0, 5.5, latin(value if value not in (None, '') else '-'), new_x='LMARGIN', new_y='NEXT')

    def paragraph(self, text, size=9):
        self.set_font('Helvetica', '', size)
        self.multi_cell(0, 5, latin(text), new_x='LMARGIN', new_y='NEXT')

    def images(self, paths, height=45):
        """Galería de fotos en filas."""
        x, y = self.l_margin, self.get_y()
        max_w = self.w - self.r_margin
        for path in paths:
            if not os.path.exists(path):
                continue
            width = height * 1.33
            if x + width > max_w:
                x, y = self.l_margin, y + height + 3
            if y + height > self.h - 20:
                self.add_page()
                x, y = self.l_margin, self.get_y()
            try:
                self.image(path, x=x, y=y, h=height)
                x += width + 3
            except Exception:
                continue
        self.set_y(y + height + 4)

    def to_bytes(self):
        out = io.BytesIO(bytes(self.output()))
        out.seek(0)
        return out


def incident_pdf(incident):
    from app.services.common import is_image
    from app.storage import static_path
    from app.utils import format_datetime
    pdf = SamiPDF(f'Reporte de incidencia {incident.number}', code=incident.number, template_key='incident_report')
    pdf.add_page()
    pdf.heading(incident.title, 12)
    pdf.kv('Estado', incident.status_label)
    pdf.kv('Prioridad', incident.priority_label)
    pdf.kv('Categoría', incident.category)
    pdf.kv('Equipo', f'{incident.equipment.code} - {incident.equipment.name}' if incident.equipment else None)
    pdf.kv('Ubicación', incident.location)
    pdf.kv('Reportó', f"{incident.reported_by.username if incident.reported_by else '-'} · {format_datetime(incident.created_at)}")
    flags = ', '.join(x for x, on in (('Afecta producción', incident.affects_production),
                                       ('Riesgo de seguridad', incident.safety_risk)) if on)
    pdf.kv('Banderas', flags or 'Ninguna')
    if incident.work_order:
        pdf.kv('Orden de trabajo', incident.work_order.number)
    if incident.resolution:
        pdf.kv('Resolución', incident.resolution)
    if incident.description:
        pdf.ln(2)
        pdf.heading('Descripción')
        pdf.paragraph(incident.description)
    photos = [static_path(a.file_path) for a in incident.attachments if is_image(a.file_path)]
    if photos:
        pdf.heading('Evidencias')
        pdf.images(photos)
    pdf.heading('Historial')
    for h in reversed(incident.history):
        pdf.paragraph(f"{format_datetime(h.created_at)} · {h.user.username if h.user else 'Sistema'} · "
                      f"{h.action_label}{(' — ' + h.notes) if h.notes else ''}", 8)
    _relations(pdf, 'incident', incident, ['Reportó', 'Atendió (mantenimiento)', 'Validó'])
    return pdf.to_bytes()


def lockout_pdf(lockout):
    from app.storage import static_path
    from app.utils import format_datetime
    pdf = SamiPDF(f'Registro de bloqueo LOTO #{lockout.id}', code=f'LOTO-{lockout.id:05d}', template_key='lockout_report')
    pdf.add_page()
    pdf.heading('Datos del bloqueo', 12)
    pdf.kv('Equipo', f'{lockout.equipment.code} - {lockout.equipment.name}' if lockout.equipment else None)
    pdf.kv('Técnico', lockout.user.full_name or lockout.user.username if lockout.user else None)
    pdf.kv('Tipo de trabajo', 'Preventivo' if lockout.context_type == 'preventive' else 'Correctivo')
    pdf.kv('Orden de trabajo', lockout.work_order.number if lockout.work_order else None)
    pdf.kv('Bloqueo aplicado', format_datetime(lockout.applied_at))
    pdf.kv('Liberación', format_datetime(lockout.released_at) if lockout.released_at else 'ACTIVO')
    pdf.kv('Duración', f'{lockout.duration_minutes} min')
    pdf.kv('Candados / tarjetas', lockout.lock_numbers)
    pdf.kv('Notas', lockout.notes)
    pdf.kv('Notas de retiro', lockout.release_notes)
    confirmed = lockout.confirmed
    for proc in lockout.procedures:
        pdf.heading(f'{proc.code} · {proc.name}')
        for idx, step in enumerate(proc.step_list):
            mark = '[X]' if confirmed.get(f'{proc.id}:{idx}') else '[ ]'
            pdf.paragraph(f'{mark} {idx + 1}. {step}')
    for phase, label in (('before', 'Evidencia de bloqueo'), ('after', 'Evidencia de retiro'), ('extra', 'Evidencias adicionales')):
        photos = [static_path(e.file_path) for e in lockout.evidences_for(phase)]
        if photos:
            pdf.heading(label)
            pdf.images(photos)
    _relations(pdf, 'lockout', lockout, ['Técnico', 'Supervisor'])
    return pdf.to_bytes()


def failure_analysis_pdf(item):
    """Análisis de fallo (método de gestión integral) con encabezado/pie del tipo 'failure_analysis'."""
    order = item.work_order
    pdf = SamiPDF(f'Análisis de fallo {order.number}', code=f'AF-{order.number}', template_key='failure_analysis')
    pdf.add_page()
    pdf.heading('Datos de la avería')
    eq = item.equipment
    pdf.kv('Orden de trabajo', order.number)
    pdf.kv('Equipo', f'{eq.code} - {eq.name}' if eq else (order.temporary_location or '-'))
    pdf.kv('Estado', 'Cerrado' if item.status == 'closed' else 'Abierto')
    pdf.kv('Motivo del análisis', item.trigger_reason or '-')
    pdf.kv('Síntomas', item.symptoms or '-')
    pdf.kv('Relato', item.narrative or '-')
    pdf.kv('Condiciones externas', item.environment or '-')
    pdf.kv('Condiciones internas', item.internal_conditions or '-')
    pdf.ln(2)
    pdf.heading('Historial')
    pdf.kv('Últimos preventivos', item.last_preventives or '-')
    pdf.kv('Otros fallos (12 meses)', item.failure_history or '-')
    pdf.ln(2)
    pdf.heading('Causas')
    pdf.kv('Origen', ', '.join(item.cause_labels) or '-')
    from app.blueprints.metodo.models import MECHANISMS
    pdf.kv('Mecanismo', MECHANISMS.get(item.failure_mechanism, '-') if item.failure_mechanism else '-')
    pdf.kv('Detalle', item.cause_detail or '-')
    pdf.ln(2)
    pdf.heading('Medidas preventivas')
    measures = item.measures or []
    if not measures:
        pdf.paragraph('Sin medidas registradas.')
    for i, m in enumerate(measures, 1):
        status = 'Hecha' if m.get('done') else 'Pendiente'
        extra = ' · '.join(x for x in (m.get('owner') or '', m.get('due') or '', status) if x)
        pdf.paragraph(f"{i}. {m.get('text', '')}  ({extra})")
    _relations(pdf, 'work_order', order, ['Elaboró el análisis', 'Jefe de mantenimiento'], decisions=False)
    return pdf.to_bytes()


def _relations(pdf, entity, record, signatures, decisions=True):
    """Secciones comunes (v2.23): flujo de documentos ligado, cambios registrados y firmas."""
    from app.services import pdf_sections as ps
    pdf.ln(2)
    try:
        ps.draw_flow(pdf, entity, record)
    except Exception as exc:   # noqa: BLE001 - el flujo nunca detiene el PDF
        print(f'⚠️ Flujo en PDF ({entity}): {exc}')
    if decisions:
        ps.draw_decisions(pdf, ps.approval_entries(entity, record.id) + ps.change_entries(entity, record.id))
    ps.draw_signatures(pdf, signatures)
