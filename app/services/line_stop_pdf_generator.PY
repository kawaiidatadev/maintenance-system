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
            title = f'Paro de línea {line_stop.number or "#" + str(line_stop.id)}'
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
            # Historial de ejemplo (varios eventos)
            history = [
                type('Entry', (), {
                    'timestamp': datetime(2025, 1, 1, 10, 15, 22),
                    'user': type('User', (), {'username': 'jperez'}),
                    'user_role': 'line_leader',
                    'action': 'start',
                    'comment': 'Falta de material en estación 3'
                })(),
                type('Entry', (), {
                    'timestamp': datetime(2025, 1, 1, 10, 20, 11),
                    'user': type('User', (), {'username': 'mrodriguez'}),
                    'user_role': 'supervisor',
                    'action': 'supervisor_decision',
                    'comment': 'Se valida incidencia en almacén',
                    'decision': True
                })(),
                type('Entry', (), {
                    'timestamp': datetime(2025, 1, 1, 10, 35, 42),
                    'user': type('User', (), {'username': 'jperez'}),
                    'user_role': 'line_leader',
                    'action': 'resolve',
                    'comment': 'Material recibido y línea operando'
                })()
            ]
        else:
            # Datos reales
            table_rows = _stop_rows(self, line_stop)
            decisions = []
            if line_stop.supervisor_decision is not None:
                decisions.extend([
                    ('Supervisor', line_stop.supervisor.username if line_stop.supervisor else ''),
                    ('Decisión', 'Confirmado' if line_stop.supervisor_decision else 'Descartado'),
                    ('Comentario', line_stop.supervisor_comment or ''),
                    ('Fecha',
                     format_datetime(line_stop.supervisor_decided_at) if line_stop.supervisor_decided_at else '')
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
            history = sorted(getattr(line_stop, 'history', None) or [],
                             key=lambda h: h.timestamp or datetime.min)

        # Tabla general
        self.draw_table(table_rows)

        # Decisiones
        if decisions:
            self.section_title('Decisiones')
            decisions = [(k, v) for k, v in decisions if v]
            self.draw_table(decisions)

        # ========== HISTORIAL EN FORMATO BITÁCORA ==========
        if history:
            self.section_title('Historial de acciones')
            self._draw_logbook_history(history)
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

        if not preview_mode and line_stop is not None:
            from app.services import pdf_sections as ps
            ps.draw_flow(self, 'line_stop', line_stop)
            ps.draw_signatures(self, ['Líder que inició', 'Supervisor que confirmó', 'Mantenimiento que atendió'])

        # Marca de fin
        self.set_y(self.get_y() + 10)
        self.set_font('Helvetica', 'I', 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 5, normalize('Reporte generado automáticamente por el sistema de gestión de mantenimiento'), 0, 0,
                  'C')

    # -------------------------------------------------------------------------
    # NUEVA FUNCIÓN PARA DIBUJAR HISTORIAL COMO BITÁCORA
    # -------------------------------------------------------------------------
    def _draw_logbook_history(self, history_entries):
        """Dibuja el historial como una bitácora cronológica con formato legible"""
        if not history_entries:
            return

        # Configurar fuente base
        self.set_font('Helvetica', '', 9)
        line_height = 5
        separator = '─' * 60
        comment_label = 'Comentario:'
        left_margin = self.l_margin
        available_width = self.epw  # ancho total de la página (márgenes incluidos)

        for entry in history_entries:
            # --- Hora ---
            ts = getattr(entry, 'timestamp', None)
            hora_str = format_datetime(ts) if ts else ''
            self.set_font('Helvetica', 'B', 10)
            self.set_x(left_margin)
            self.cell(0, line_height, normalize(hora_str), 0, 1, 'L')

            # --- Usuario y rol ---
            user_name = entry.user.username if entry.user else 'Sistema'
            role_text = self._get_role_name(entry.user_role)
            self.set_font('Helvetica', '', 9)
            self.set_x(left_margin)
            self.cell(0, line_height, normalize(f"{user_name} ({role_text})"), 0, 1, 'L')

            # --- Acción ---
            action_text = self._get_action_description(entry)
            self.set_font('Helvetica', 'I', 9)
            self.set_x(left_margin)
            self.cell(0, line_height, normalize(action_text), 0, 1, 'L')

            # --- Comentario (si existe) ---
            comment = entry.comment
            if comment:
                self.set_font('Helvetica', 'B', 9)
                self.set_x(left_margin)
                self.cell(0, line_height, normalize(comment_label), 0, 1, 'L')

                self.set_font('Helvetica', '', 9)
                # Escribir el comentario con wrapping
                self.set_x(left_margin)
                self.multi_cell(available_width, line_height, normalize(comment), 0, 'L')

            # --- Línea separadora ---
            self.ln(2)
            self.set_draw_color(200, 200, 200)
            self.line(left_margin, self.get_y(), left_margin + available_width, self.get_y())
            self.ln(3)

        self.ln(2)
        self.set_draw_color(0, 0, 0)  # restaurar color

    def _get_role_name(self, role_slug):
        """Convierte el slug del rol a texto legible"""
        roles = {
            'line_leader': 'Líder',
            'supervisor': 'Supervisor',
            'manager': 'Gerente',
            'admin': 'Administrador'
        }
        return roles.get(role_slug, role_slug or 'Usuario')

    def _get_action_description(self, entry):
        """Devuelve una descripción legible de la acción"""
        action = entry.action
        if action == 'start':
            return 'Inició paro de línea'
        elif action == 'supervisor_decision':
            decision = getattr(entry, 'decision', None)
            if decision is True:
                return 'Confirmó paro (Supervisor)'
            elif decision is False:
                return 'Descartó paro (Supervisor)'
            return 'Decisión de supervisor'
        elif action == 'manager_decision':
            decision = getattr(entry, 'decision', None)
            if decision is True:
                return 'Confirmó paro (Gerente)'
            elif decision is False:
                return 'Descartó paro (Gerente)'
            return 'Decisión de gerente'
        elif action == 'escalate':
            return 'Avisó al siguiente nivel de la jerarquía'
        elif action == 'resolve':
            return 'Resolvió paro'
        elif action == 'cancel':
            return 'Canceló paro'
        elif action == 'closed_without_confirmation':
            return 'Cerrado sin confirmación'
        else:
            return action.replace('_', ' ').capitalize()

    # -------------------------------------------------------------------------
    # MÉTODO _wrap_text (compatible con clase padre)
    # -------------------------------------------------------------------------
    def _wrap_text(self, text, max_width, font_style='', font_size=10):
        """Divide el texto en líneas que quepan en el ancho dado (en mm)."""
        if not text:
            return ['']
        current_font = self.font_family
        current_style = self.font_style
        current_size = self.font_size

        if font_style or font_size != current_size:
            self.set_font(current_font, font_style, font_size)

        lines = []
        words = text.split(' ')
        current_line = ''
        for word in words:
            test_line = current_line + (' ' if current_line else '') + word
            if self.get_string_width(test_line) <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = word
        if current_line:
            lines.append(current_line)

        self.set_font(current_font, current_style, current_size)
        return lines if lines else ['']

    # -------------------------------------------------------------------------
    # MÉTODOS AUXILIARES EXISTENTES
    # -------------------------------------------------------------------------
    def _format_duration(self, seconds):
        if not seconds:
            return "00:00:00"
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _get_status_text(self, status):
        status_map = {
            'PENDING': 'Pendiente',
            'CONFIRMED': 'Confirmado',
            'RESOLVED': 'Resuelto',
            'CLOSED': 'Cerrado sin confirmación',
            'DISCARDED': 'Descartado'
        }
        key = status.value if hasattr(status, 'value') else str(status)
        key = key.upper()
        return status_map.get(key, str(status))

def _stop_rows(pdf, stop):
    """Datos del paro (v2.23): folio, causa, detonante, estado de la máquina, OT y aviso ligados y tiempos."""
    from app.blueprints.line_stops.catalog import MACHINE_STATES, TRIGGER_KINDS
    cause = stop.cause
    who = stop.started_by
    trigger = ''
    if stop.trigger_type or stop.trigger_label:
        kind = TRIGGER_KINDS.get(stop.trigger_type, (stop.trigger_type or '', ''))[0]
        trigger = f'{kind}: {stop.trigger_label}' if stop.trigger_label else kind
    hours = stop.downtime_hours or 0
    rows = [
        ('Folio', stop.number or f'#{stop.id}'),
        ('Área / línea', stop.area),
        ('Estado', pdf._get_status_text(stop.status)),
        ('Causa', (cause.name + (' (compete a mantenimiento)' if stop.is_maintenance else ' (no es de mantenimiento)'))
         if cause else ''),
        ('Detonante', trigger),
        ('Máquina', MACHINE_STATES.get(stop.machine_state, stop.machine_state or '')),
        ('Iniciado por', f'{who.username} ({pdf._get_role_name(getattr(who, "role", ""))})' if who else 'N/A'),
        ('Fecha inicio', format_datetime(stop.started_at)),
        ('Duración total', pdf._format_duration(stop.total_duration_seconds or 0)),
        ('Horas de paro', f'{hours:g} h' if hours else ''),
        ('OT de mantenimiento', stop.work_order.number if stop.work_order is not None else ''),
        ('Aviso ligado', (stop.incident.number or f'#{stop.incident.id}') if stop.incident is not None else ''),
        ('Comentario inicial', stop.initial_comment or 'Sin comentario'),
    ]
    return [(k, v) for k, v in rows if v]
