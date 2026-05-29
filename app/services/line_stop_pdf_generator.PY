# app/services/line_stop_pdf_generator.py
from datetime import datetime
from app.services.pdf_generator import WorkOrderPDF, normalize
from app.utils import format_datetime


# app/services/line_stop_pdf_generator.py
from datetime import datetime
from app.services.pdf_generator import WorkOrderPDF, normalize
from app.utils import format_datetime


class LineStopPDF(WorkOrderPDF):
    """Generador de PDF para reportes de paros de línea"""

    def draw_report(self, line_stop=None, preview_mode=False, **kwargs):
        """
        Dibuja el reporte.
        - Si preview_mode=True: genera un reporte de ejemplo.
        - Si line_stop: usa los datos reales.
        """
        self.add_page()

        # Título
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        if preview_mode:
            title = 'Vista previa de reporte de paro de línea'
        else:
            title = f'Reporte de Paro de Línea #{line_stop.id}'
        self.cell(0, 10, normalize(title), 0, 1, 'C')
        self.ln(6)

        if preview_mode:
            # Datos de ejemplo para la vista previa
            table_rows = [
                ('Número de paro', '123'),
                ('Área', 'Producción'),
                ('Iniciado por', 'jperez (líder)'),
                ('Fecha inicio', format_datetime(datetime.utcnow())),
                ('Duración total', '00:15:30'),
                ('Estado', 'Resuelto'),
                ('Comentario inicial', 'Falta de material')
            ]
            decisions = [
                ('Supervisor', 'mrodriguez'),
                ('Decisión', 'Confirmado'),
                ('Comentario', 'Se confirma paro real'),
                ('Fecha', format_datetime(datetime.utcnow())),
                ('Gerente', 'lmartinez'),
                ('Decisión', 'Confirmado'),
                ('Comentario', 'Se autoriza'),
                ('Fecha', format_datetime(datetime.utcnow()))
            ]
            resolution = True
            resolution_user = 'jperez'
            resolution_date = format_datetime(datetime.utcnow())
            resolution_comment = 'Se reanudó la operación'
            history = []
        else:
            # Datos reales
            table_rows = [
                ('Número de paro', str(line_stop.id)),
                ('Área', line_stop.area),
                ('Iniciado por', f"{line_stop.started_by.username if line_stop.started_by else 'N/A'} ({line_stop.started_by.role if line_stop.started_by else '-'})"),
                ('Fecha inicio', format_datetime(line_stop.started_at)),
                ('Duración total', self._format_duration(line_stop.total_duration_seconds or 0)),
                ('Estado', self._get_status_text(line_stop.status)),
                ('Comentario inicial', line_stop.initial_comment or 'Sin comentario')
            ]
            decisions = []
            if line_stop.supervisor_decision is not None:
                decisions.extend([
                    ('Supervisor', line_stop.supervisor.username if line_stop.supervisor else ''),
                    ('Decisión', 'Confirmado' if line_stop.supervisor_decision else 'Descartado'),
                    ('Comentario', line_stop.supervisor_comment or ''),
                    ('Fecha', format_datetime(line_stop.supervisor_decided_at) if line_stop.supervisor_decided_at else '')
                ])
            if line_stop.manager_decision is not None:
                decisions.extend([
                    ('Gerente', line_stop.manager.username if line_stop.manager else ''),
                    ('Decisión', 'Confirmado' if line_stop.manager_decision else 'Descartado'),
                    ('Comentario', line_stop.manager_comment or ''),
                    ('Fecha', format_datetime(line_stop.manager_decided_at) if line_stop.manager_decided_at else '')
                ])
            resolution = line_stop.resolved_at is not None
            resolution_user = line_stop.resolved_by.username if line_stop.resolved_by else ''
            resolution_date = format_datetime(line_stop.resolved_at) if line_stop.resolved_at else ''
            resolution_comment = line_stop.resolution_comment or ''
            history = line_stop.history if hasattr(line_stop, 'history') else []

        # Tabla general
        self.draw_table(table_rows)

        # Decisiones
        if decisions:
            self.section_title('Decisiones')
            # Filtrar filas vacías
            decisions = [(k, v) for k, v in decisions if v]
            self.draw_table(decisions)

        # Historial de acciones
        if history:
            self.section_title('Historial de acciones')
            self._draw_history_table(history)
        elif preview_mode:
            self.section_title('Historial de acciones')
            self._draw_wrapped_paragraph('No hay acciones registradas en la vista previa.', width=self.epw)

        # Resolución
        if resolution:
            self.section_title('Resolución')
            self._draw_key_value('Resuelto por', resolution_user)
            self._draw_key_value('Fecha', resolution_date)
            self._draw_key_value('Comentario', resolution_comment)
            self.ln(4)
        elif not preview_mode:
            # Si no está resuelto en modo real, se puede omitir o mostrar mensaje
            pass

        # Marca de fin
        self.set_y(self.get_y() + 10)
        self.set_font('Helvetica', 'I', 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 5, normalize('Reporte generado automáticamente por el sistema de gestión de mantenimiento'), 0, 0, 'C')

    def _draw_history_table(self, history_entries):
        """Dibuja una tabla con el historial de acciones"""
        if not history_entries:
            return

        # Anchos de columna (mm)
        col_widths = [30, 30, 40, 30, 50]  # Acción, Usuario, Rol, Tiempo, Comentario
        self.set_font('Helvetica', 'B', 9)
        self.set_fill_color(240, 240, 240)
        self.set_draw_color(150, 150, 150)

        # Cabecera
        x_start = self.l_margin
        y = self.get_y()
        headers = ['Acción', 'Usuario', 'Rol', 'Tiempo', 'Comentario']
        for i, header in enumerate(headers):
            self.set_xy(x_start, y)
            self.cell(col_widths[i], 8, normalize(header), 1, 0, 'C', 1)
            x_start += col_widths[i]
        self.ln(8)

        # Filas
        self.set_font('Helvetica', '', 9)
        fill = False
        for entry in history_entries:
            x_start = self.l_margin
            y = self.get_y()
            if y + 6 > self.page_break_trigger:
                self.add_page()
                self.set_font('Helvetica', 'B', 9)
                x_start = self.l_margin
                for i, header in enumerate(headers):
                    self.set_xy(x_start, self.get_y())
                    self.cell(col_widths[i], 8, normalize(header), 1, 0, 'C', 1)
                    x_start += col_widths[i]
                self.ln(8)
                x_start = self.l_margin
                self.set_font('Helvetica', '', 9)

            self.set_xy(x_start, self.get_y())
            self.cell(col_widths[0], 6, normalize(entry.action), 1, 0, 'L', fill)
            x_start += col_widths[0]
            self.set_xy(x_start, self.get_y())
            self.cell(col_widths[1], 6, normalize(entry.user.username if entry.user else ''), 1, 0, 'L', fill)
            x_start += col_widths[1]
            self.set_xy(x_start, self.get_y())
            self.cell(col_widths[2], 6, normalize(entry.user_role or ''), 1, 0, 'L', fill)
            x_start += col_widths[2]
            self.set_xy(x_start, self.get_y())
            self.cell(col_widths[3], 6, normalize(self._format_duration(entry.elapsed_seconds)), 1, 0, 'L', fill)
            x_start += col_widths[3]
            self.set_xy(x_start, self.get_y())
            self.cell(col_widths[4], 6, normalize(entry.comment or ''), 1, 0, 'L', fill)

            self.ln(6)
            fill = not fill
        self.ln(4)

    def _format_duration(self, seconds):
        """Formatea segundos a HH:MM:SS"""
        if not seconds:
            return "00:00:00"
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _get_status_text(self, status):
        """Devuelve texto legible del estado"""
        status_map = {
            'PENDING': 'Pendiente',
            'CONFIRMED': 'Confirmado',
            'RESOLVED': 'Resuelto',
            'DISCARDED': 'Descartado'
        }
        return status_map.get(status.value if hasattr(status, 'value') else str(status), str(status))