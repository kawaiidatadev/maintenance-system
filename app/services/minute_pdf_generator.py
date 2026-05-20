import os
from datetime import datetime

from app.services.pdf_generator import WorkOrderPDF, normalize
from app.utils import format_datetime
from app.blueprints.minutes.models import TaskUserProgress


class MinutePDF(WorkOrderPDF):
    """
    Generador de PDF para Minutas y sus tareas.
    Hereda de WorkOrderPDF para reutilizar header/footer, márgenes y estilos.
    """

    def __init__(self, config, company_name, company_logo):
        super().__init__(config, company_name, company_logo)
        self.set_auto_page_break(True, margin=self.bottom_margin)

    # ============================================================
    # MÉTODO PRINCIPAL PARA PREVISUALIZACIÓN
    # ============================================================
    def draw_report(self, work_order=None, preview_mode=False):
        """Método requerido por el registro. Si preview_mode=True, dibuja ejemplo."""
        if preview_mode:
            self.draw_preview()
        else:
            pass

    # ============================================================
    # VISTA PREVIA DE EJEMPLO
    # ============================================================
    def draw_preview(self):
        """Dibuja una minuta de ejemplo con tareas, historial en tabla y comentarios."""
        self.add_page()
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        self.cell(0, 10, normalize("Ejemplo de Minuta - Vista Previa"), 0, 1, 'C')
        self.ln(6)

        self.draw_table([
            ('ID', '#1'),
            ('Tema', 'Revisión de mantenimiento preventivo'),
            ('Fecha reunión', '15/05/2026 10:00'),
            ('Estado', 'Abierta'),
            ('Creador', 'Juan Pérez'),
            ('Creada', format_datetime(datetime.utcnow())),
            ('Actualizada', format_datetime(datetime.utcnow())),
        ])

        self.section_title('Descripción')
        self._draw_wrapped_paragraph(
            'En esta reunión se acordaron las tareas pendientes para la puesta en marcha del nuevo compresor.'
        )

        self.section_title('Participantes')
        self._draw_wrapped_paragraph('Juan Pérez, María Gómez, Carlos Ruiz')

        self.section_title('Tareas (Ejemplo)')
        self._draw_wrapped_paragraph('▶ Revisar manuales del compresor')
        self._draw_wrapped_paragraph('  Progreso: 50% | Estado: En progreso')
        self._draw_wrapped_paragraph('  - Subtarea: Solicitar cotizaciones')
        self._draw_wrapped_paragraph('    Progreso: 0% | Estado: Pendiente')
        self._draw_wrapped_paragraph('  - Subtarea: Agendar instalación')
        self._draw_wrapped_paragraph('    Progreso: 0% | Estado: Pendiente')
        self.ln(2)

        self.section_title('Historial de cambios (Ejemplo)')
        history_rows = [
            ['15/05/2026 10:15', 'Juan Pérez', 'Creación', 'Tarea', '', 'Revisar manuales'],
            ['16/05/2026 09:00', 'María Gómez', 'Actualización', 'Progreso', '0%', '50%'],
            ['17/05/2026 14:30', 'Carlos Ruiz', 'Comentario', 'Comentario', '', 'Se necesita aprobación'],
        ]
        col_widths = [22, 18, 18, 18, 32, 32]
        self._draw_dynamic_table(
            headers=['Fecha', 'Usuario', 'Acción', 'Campo', 'Valor anterior', 'Valor nuevo'],
            rows=history_rows,
            col_widths=col_widths,
            indent=0,
            line_height=5
        )

        self.section_title('Comentarios (Ejemplo)')
        self._draw_wrapped_paragraph('16/05/2026 - Juan Pérez: Se acordó priorizar esta tarea.')
        self._draw_wrapped_paragraph('17/05/2026 - María Gómez: Revisar presupuesto.')

        self.section_title('Archivos adjuntos (Ejemplo)')
        self._draw_wrapped_paragraph('📎 manual_compresor.pdf (2.0 MB)')
        self._draw_wrapped_paragraph('📎 cotización.xlsx (150 KB)')

    # ============================================================
    # DIBUJO REAL DE UNA MINUTA
    # ============================================================
    def draw_minute(self, minute, tasks_tree, include_history=True,
                    include_comments=True, include_attachments=True):
        """Dibuja todo el contenido de la minuta."""
        self.add_page()
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        self.cell(0, 10, normalize(f"Minuta: {minute.title}"), 0, 1, 'C')
        self.ln(6)

        general_rows = [
            ('ID', f"#{minute.id}"),
            ('Tema', minute.topic or ''),
            ('Fecha reunión', format_datetime(minute.meeting_date) if minute.meeting_date else ''),
            ('Estado', 'Abierta' if minute.status == 'open' else 'Cerrada'),
            ('Creador', minute.created_by.username if minute.created_by else ''),
            ('Creada', format_datetime(minute.created_at)),
            ('Actualizada', format_datetime(minute.updated_at) if minute.updated_at else ''),
        ]
        if minute.status == 'closed':
            general_rows.append(('Cerrada', 'Sí'))
        self.draw_table(general_rows)

        if minute.description:
            self.section_title('Descripción')
            self._draw_wrapped_paragraph(minute.description, width=self.epw)

        participants = [p.user.username for p in minute.participants if p.user]
        if participants:
            self.section_title('Participantes')
            self._draw_wrapped_paragraph(', '.join(participants), width=self.epw)

        self.section_title('Tareas')
        if tasks_tree:
            self._draw_tasks_tree(
                tasks_tree,
                level=0,
                include_history=include_history,
                include_comments=include_comments,
                include_attachments=include_attachments
            )
        else:
            self._draw_wrapped_paragraph('No hay tareas registradas.', width=self.epw)

    # ============================================================
    # DIBUJO DE UNA TAREA INDIVIDUAL
    # ============================================================
    def draw_task_only(self, task, minute, include_history=True,
                       include_comments=True, include_attachments=True):
        """Dibuja únicamente una tarea (y sus subtareas) con contexto de la minuta."""
        self.add_page()
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        self.cell(0, 10, normalize(f"Reporte de Tarea: {task.description[:80]}"), 0, 1, 'C')
        self.ln(6)

        self.section_title('Minuta asociada')
        self.draw_table([
            ('Minuta', minute.title),
            ('ID minuta', f"#{minute.id}"),
            ('Fecha reunión', format_datetime(minute.meeting_date) if minute.meeting_date else ''),
        ])

        self.section_title('Detalle de la tarea')
        self._draw_single_task(
            task,
            level=0,
            include_history=include_history,
            include_comments=include_comments,
            include_attachments=include_attachments
        )

        if hasattr(task, 'children') and task.children:
            self.section_title('Subtareas')
            self._draw_tasks_tree(
                task.children,
                level=1,
                include_history=include_history,
                include_comments=include_comments,
                include_attachments=include_attachments
            )

    # ============================================================
    # MÉTODOS AUXILIARES RECURSIVOS
    # ============================================================
    def _draw_tasks_tree(self, tasks, level, include_history, include_comments, include_attachments):
        """Dibuja recursivamente las tareas con sus subtareas."""
        for task in tasks:
            self._draw_single_task(task, level, include_history, include_comments, include_attachments)
            if hasattr(task, 'children') and task.children:
                self._draw_tasks_tree(
                    task.children,
                    level + 1,
                    include_history,
                    include_comments,
                    include_attachments
                )

    def _draw_single_task(self, task, level, include_history, include_comments, include_attachments):
        """Dibuja una tarea individual con sus detalles."""
        indent = level * 5
        self.ln(2)
        self.set_x(self.l_margin + indent)
        self.set_font('Helvetica', 'B', 11)
        self.set_text_color(0, 51, 102)
        self.cell(0, 6, normalize(f"{'  ' * level}▶ {task.description[:60]}"), 0, 1)

        details = [
            ('Descripción completa', task.description or ''),
            ('Fecha límite', format_datetime(task.due_date) if task.due_date else ''),
            ('Progreso global', f"{task.progress}%"),
            ('Estado', task.status_label()),
        ]

        responsible_users = [r.user.username for r in task.responsibles if r.user]
        if responsible_users:
            details.append(('Responsables', ', '.join(responsible_users)))

        if task.responsibles:
            progress_details = []
            for r in task.responsibles:
                prog = TaskUserProgress.query.filter_by(task_id=task.id, user_id=r.user_id).first()
                if prog and prog.progress_percent > 0:
                    progress_details.append(f"{r.user.username}: {prog.progress_percent}%")
            if progress_details:
                details.append(('Progreso individual', ' / '.join(progress_details)))

        x_orig = self.get_x()
        self.set_x(self.l_margin + indent)
        self.draw_table(details)
        self.set_x(x_orig)

        if include_history and hasattr(task, 'history_records') and task.history_records:
            self.section_title('Historial de cambios')
            self.set_x(self.l_margin + indent)
            history_rows = []
            for hist in task.history_records[:20]:
                history_rows.append([
                    format_datetime(hist.created_at),
                    hist.user.username if hist.user else '',
                    hist.action,
                    hist.field_name,
                    hist.old_value or '',
                    hist.new_value or ''
                ])

            if history_rows:
                col_widths = [24, 22, 24, 24, 35, 35]
                self._draw_dynamic_table(
                    headers=['Fecha', 'Usuario', 'Acción', 'Campo', 'Valor anterior', 'Valor nuevo'],
                    rows=history_rows,
                    col_widths=col_widths,
                    indent=indent,
                    line_height=6
                )
            else:
                self._draw_wrapped_paragraph('No hay historial registrado.', width=self.epw - indent)

        if include_comments and hasattr(task, 'comments') and task.comments:
            self.section_title('Comentarios')
            self.set_x(self.l_margin + indent)
            for comment in task.comments:
                self._draw_wrapped_paragraph(
                    f"{format_datetime(comment.created_at)} - {comment.user.username}: {comment.comment}",
                    width=self.epw - indent
                )
                self.ln(2)

        if include_attachments and hasattr(task, 'attachments') and task.attachments:
            self.section_title('Archivos adjuntos')
            self.set_x(self.l_margin + indent)
            for att in task.attachments:
                if not att.is_deleted:
                    file_size_kb = round(att.file_size / 1024, 1) if att.file_size else 0
                    self._draw_wrapped_paragraph(
                        f"📎 {att.filename} ({file_size_kb} KB)",
                        width=self.epw - indent
                    )
            self.ln(2)

    # ============================================================
    # HELPERS PARA TABLA
    # ============================================================
    def _truncate_text(self, text, max_width, font_style='', font_size=8):
        """Trunca texto con puntos suspensivos si excede el ancho permitido."""
        text = '' if text is None else normalize(str(text))
        if not text:
            return ''

        self.set_font('Helvetica', font_style, font_size)
        if self.get_string_width(text) <= max_width:
            return text

        ellipsis = '...'
        if self.get_string_width(ellipsis) > max_width:
            return ''

        left = 0
        right = len(text)
        best = ellipsis

        while left <= right:
            mid = (left + right) // 2
            candidate = text[:mid].rstrip() + ellipsis
            if self.get_string_width(candidate) <= max_width:
                best = candidate
                left = mid + 1
            else:
                right = mid - 1

        return best

    def _draw_table_header(self, headers, col_widths, start_x, y, line_height):
        """Dibuja la cabecera de una tabla."""
        self.set_font('Helvetica', 'B', 9)
        self.set_fill_color(220, 220, 220)
        self.set_text_color(0, 0, 0)

        x = start_x
        for i, header in enumerate(headers):
            self.set_xy(x, y)
            self.cell(col_widths[i], line_height, normalize(header), border=1, align='C', fill=1)
            x += col_widths[i]

        self.set_xy(start_x, y + line_height)

    def _draw_dynamic_table(self, headers, rows, col_widths, indent=0, line_height=6):
        """
        Dibuja una tabla estable: una sola línea por celda, truncamiento inteligente,
        bordes consistentes y salto de página correcto.
        """
        if not headers or not rows:
            return

        if len(headers) != len(col_widths):
            raise ValueError("headers y col_widths deben tener la misma cantidad de elementos")

        start_x = self.l_margin + indent
        table_width = sum(col_widths)
        available_width = self.w - self.r_margin - start_x

        if table_width > available_width:
            raise ValueError("La tabla excede el ancho disponible")

        y = self.get_y()
        self._draw_table_header(headers, col_widths, start_x, y, line_height)
        y = self.get_y()

        self.set_font('Helvetica', '', 8)
        fill = False

        for row in rows:
            if len(row) != len(col_widths):
                row = list(row)[:len(col_widths)]
                while len(row) < len(col_widths):
                    row.append('')

            if y + line_height > self.page_break_trigger:
                self.add_page()
                y = self.get_y()
                self._draw_table_header(headers, col_widths, start_x, y, line_height)
                y = self.get_y()
                self.set_font('Helvetica', '', 8)
                fill = False

            x = start_x
            for i, cell in enumerate(row):
                text = '' if cell is None else normalize(str(cell))
                max_width = max(col_widths[i] - 2, 1)
                cell_text = self._truncate_text(text, max_width, font_style='', font_size=8)

                self.set_xy(x, y)
                self.cell(col_widths[i], line_height, cell_text, border=1, align='L', fill=fill)
                x += col_widths[i]

            y += line_height
            self.set_xy(start_x, y)
            fill = not fill

        self.ln(4)

    def _draw_history_table(self, rows, col_widths, indent):
        """Método legacy por compatibilidad."""
        headers = ['Fecha', 'Usuario', 'Acción', 'Campo', 'Valor anterior', 'Valor nuevo']
        self._draw_dynamic_table(headers, rows, col_widths, indent, line_height=6)


# ============================================================
# FUNCIONES PRINCIPALES PARA GENERAR PDF
# ============================================================
def generate_minute_pdf(minute, tasks_tree, include_history=True,
                        include_comments=True, include_attachments=True):
    """Función principal que genera el PDF de una minuta."""
    from app.models.pdf_template import PDFTemplate
    from app.models.pdf_template_config import PDFTemplateConfig
    from app.models.setting import Setting
    from app.services.pdf_registry import PDFRegistry

    template_key = 'minute_report'
    template = PDFTemplate.get_by_key(template_key)
    if not template:
        template = PDFTemplate(
            key=template_key,
            name='Reporte de Minuta',
            description='Reporte detallado de minutas y tareas'
        )
        from app import db
        db.session.add(template)
        db.session.commit()
        config = PDFTemplateConfig(template_id=template.id)
        db.session.add(config)
        db.session.commit()
    else:
        config = PDFTemplateConfig.get_or_create(template.id)

    company_name = Setting.get('company_name', 'Mi Empresa')
    company_logo = Setting.get('company_logo', '')

    pdf = PDFRegistry.get_generator(template_key, config, company_name, company_logo)
    pdf.draw_minute(minute, tasks_tree, include_history, include_comments, include_attachments)
    return pdf.output_to_bytes()


def generate_task_pdf(task, minute, include_history=True,
                      include_comments=True, include_attachments=True):
    """Genera PDF específico de una tarea."""
    from app.models.pdf_template import PDFTemplate
    from app.models.pdf_template_config import PDFTemplateConfig
    from app.models.setting import Setting
    from app.services.pdf_registry import PDFRegistry

    template_key = 'minute_report'
    template = PDFTemplate.get_by_key(template_key)
    if not template:
        from app import db
        template = PDFTemplate(
            key=template_key,
            name='Reporte de Minuta',
            description='Reporte detallado de minutas y tareas'
        )
        db.session.add(template)
        db.session.commit()
        config = PDFTemplateConfig(template_id=template.id)
        db.session.add(config)
        db.session.commit()
    else:
        config = PDFTemplateConfig.get_or_create(template.id)

    company_name = Setting.get('company_name', 'Mi Empresa')
    company_logo = Setting.get('company_logo', '')

    pdf = PDFRegistry.get_generator(template_key, config, company_name, company_logo)
    pdf.draw_task_only(task, minute, include_history, include_comments, include_attachments)
    return pdf.output_to_bytes()