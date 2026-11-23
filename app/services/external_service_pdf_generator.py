import os
import re
from decimal import Decimal
from app.services.pdf_generator import WorkOrderPDF, normalize
from app.utils import format_datetime, format_date
from app.utils.currency_utils import format_amount, format_amount_for_user, get_user_currency
from flask_login import current_user


# ============================================================
# FUNCIONES AUXILIARES DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_str(value, default=''):
    """Convierte a string de forma segura."""
    if value is None:
        return default
    return str(value)


class ExternalServicePDF(WorkOrderPDF):
    def draw_report(self, objeto=None, preview_mode=False, **kwargs):
        """
        Genera el reporte PDF para un servicio externo.
        Maneja de forma segura valores Decimal y None.
        """
        self.add_page()

        # ============================================
        # TÍTULO
        # ============================================
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        if preview_mode:
            title = 'Vista previa - Reporte de Servicio Externo'
        else:
            title = f'Reporte de Servicio Externo #{objeto.code if objeto else "N/A"}'
        self.cell(0, 10, normalize(title), 0, 1, 'C')
        self.ln(6)

        # ============================================
        # DATOS DEL SERVICIO
        # ============================================
        if preview_mode:
            # Modo vista previa
            self._draw_preview_mode()
        else:
            # Modo normal con datos reales
            self._draw_service_data(objeto)

        # ============================================
        # DOCUMENTOS ADJUNTOS
        # ============================================
        if not preview_mode and objeto and hasattr(objeto, 'documents') and objeto.documents:
            self.section_title('Documentos adjuntos')
            self._draw_documents_table(objeto.documents)

        # ============================================
        # ORDEN DE TRABAJO GENERADA
        # ============================================
        if not preview_mode and objeto and hasattr(objeto, 'work_order') and objeto.work_order:
            self.section_title('Orden de Trabajo generada')
            self._draw_work_order_table(objeto.work_order)

        # ============================================
        # RESUMEN FINANCIERO (si aplica)
        # ============================================
        if not preview_mode and objeto and hasattr(objeto, 'cost') and safe_float(objeto.cost) > 0:
            self._draw_financial_summary(objeto)

    # ============================================================
    # MÉTODOS AUXILIARES
    # ============================================================

    def _draw_preview_mode(self):
        """Dibuja datos de ejemplo en modo vista previa."""
        # Obtener moneda del usuario para el ejemplo
        user_currency = None
        if current_user and current_user.is_authenticated:
            pref = getattr(current_user, 'currency_preference', None)
            if pref and hasattr(pref, 'currency') and pref.currency:
                user_currency = pref.currency
        if not user_currency:
            user_currency = get_user_currency()

        costo_formateado = format_amount_for_user(
            15000,
            from_currency_code='MXN',
            user_currency=user_currency
        )

        self.draw_table([
            ('Código', 'SX-2025-XXXX'),
            ('Título', 'Ejemplo de servicio externo'),
            ('Proveedor', 'Proveedor de ejemplo'),
            ('Costo total', costo_formateado),
            ('Fecha inicio', '01/01/2025'),
            ('Fecha fin', '15/01/2025'),
            ('Equipo', 'EQ-001 - Compresor'),
            ('Afecta RAM', 'Sí')
        ])

        self.section_title('Descripción')
        self._draw_wrapped_paragraph('Este es un ejemplo de descripción del servicio.')

    def _draw_service_data(self, objeto):
        """Dibuja los datos del servicio real."""
        # Obtener moneda del usuario para formateo
        user_currency = None
        if current_user and current_user.is_authenticated:
            pref = getattr(current_user, 'currency_preference', None)
            if pref and hasattr(pref, 'currency') and pref.currency:
                user_currency = pref.currency
        if not user_currency:
            user_currency = get_user_currency()

        # Costo en la moneda del servicio + equivalente en moneda base a la fecha de la transacción
        costo_formateado = _service_cost_text(objeto) if safe_float(objeto.cost) > 0 else ''

        # ✅ Obtener nombre del equipo de forma segura
        equipment_text = ''
        if objeto.equipment:
            equipment_text = f"{safe_str(objeto.equipment.code)} - {safe_str(objeto.equipment.name)}"

        # ✅ Obtener nombre del creador de forma segura
        created_by_text = ''
        if objeto.created_by:
            if hasattr(objeto.created_by, 'full_name') and objeto.created_by.full_name:
                created_by_text = safe_str(objeto.created_by.full_name)
            else:
                created_by_text = safe_str(objeto.created_by.username)

        # Construir filas de la tabla
        rows = [
            ('Código', safe_str(objeto.code)),
            ('Título', safe_str(objeto.title)),
            ('Descripción', safe_str(objeto.description)),
            ('Proveedor', safe_str(objeto.provider_name)),
            ('Contacto', safe_str(objeto.provider_contact)),
            ('Costo total', costo_formateado),
            ('Fecha inicio', format_date(objeto.start_date) if objeto.start_date else ''),
            ('Fecha fin', format_date(objeto.end_date) if objeto.end_date else ''),
            ('Equipo asociado', equipment_text),
            ('Afecta RAM', 'Sí' if objeto.affects_ram else 'No'),
            ('Estado', 'Finalizado' if objeto.status == 'finalizado' else 'En proceso'),
            ('Solicitado por', created_by_text),
            ('Fecha creación', format_datetime(objeto.created_at) if objeto.created_at else ''),
        ]

        self.draw_table(rows)

        # Descripción extendida (si hay más texto)
        if objeto.description and len(objeto.description) > 100:
            self.section_title('Descripción detallada')
            self._draw_wrapped_paragraph(safe_str(objeto.description))

    def _draw_documents_table(self, documents):
        """Dibuja la tabla de documentos adjuntos."""
        rows = []
        for doc in documents:
            doc_type = getattr(doc, 'document_type', 'Otros') or 'Otros'
            doc_name = getattr(doc, 'original_filename', 'Sin nombre') or 'Sin nombre'
            doc_desc = getattr(doc, 'description', '') or ''
            rows.append([doc_type, doc_name, doc_desc[:50]])

        if rows:
            self.draw_3_column_table(
                headers=['Tipo', 'Nombre archivo', 'Descripción'],
                rows=rows
            )

    def _draw_work_order_table(self, work_order):
        """Dibuja la tabla de la orden de trabajo generada."""
        # ✅ Convertir downtime a float de forma segura
        downtime = safe_float(getattr(work_order, 'downtime_hours', 0))

        # ✅ Obtener código del equipo de forma segura
        equipment_code = ''
        if work_order.equipment:
            equipment_code = safe_str(work_order.equipment.code)

        rows = [
            ('Número OT', safe_str(getattr(work_order, 'number', 'N/A'))),
            ('Equipo', equipment_code),
            ('Downtime (horas)', f"{downtime:.2f}" if downtime > 0 else '0.00'),
        ]
        self.draw_table(rows)

        # Si la OT tiene descripción
        if hasattr(work_order, 'problem_description') and work_order.problem_description:
            self.ln(4)
            self.set_font('Helvetica', 'B', 10)
            self.cell(0, 6, normalize('Descripción del problema:'), 0, 1)
            self.set_font('Helvetica', '', 9)
            self._draw_wrapped_paragraph(safe_str(work_order.problem_description))

    def _draw_financial_summary(self, objeto):
        """Resumen financiero en la moneda del servicio y su equivalente en moneda base
        (tasa de la fecha del servicio; nunca se suman ni convierten monedas sin tasa)."""
        from decimal import Decimal
        from app.services import money
        cost = money.D(objeto.cost, Decimal(0))
        if cost <= 0:
            return
        code = getattr(objeto, 'currency_code', None) or money.base_code()
        when = objeto.start_date or (objeto.created_at.date() if objeto.created_at else None)
        self.section_title('Resumen financiero')
        iva = (cost * Decimal('0.16')).quantize(Decimal('0.01'))
        for label, value in (('Costo total del servicio', cost), ('IVA (16%)', iva), ('Total con IVA', cost + iva)):
            conv = money.to_base(value, code, when, stored_rate=objeto.exchange_rate_to_base)
            # '≈' no existe en las fuentes base del PDF (latin-1)
            self._draw_wrapped_paragraph(f'{label}: {money.fmt_conversion(conv)}'.replace('≈', '~'))
        conv = money.to_base(cost, code, when, stored_rate=objeto.exchange_rate_to_base)
        if conv.ok and conv.method != 'same':
            self._draw_wrapped_paragraph(f'Tipo de cambio aplicado: {conv.label} {conv.rate:.4f}'
                                         + (f' ({conv.rate_date:%d/%m/%Y})' if conv.rate_date else ''))

    # ============================================================
    # MÉTODO DE TABLA DE 3 COLUMNAS (mejorado)
    # ============================================================

    def draw_3_column_table(self, headers, rows, col_widths=None):
        """
        Método auxiliar para tablas con 3 columnas y cabecera.
        Maneja celdas vacías y texto largo.
        """
        if not rows:
            return

        if not col_widths:
            page_width = self.w - self.l_margin - self.r_margin
            col_widths = [page_width * 0.30, page_width * 0.40, page_width * 0.30]

        # Dibujar cabecera
        self.set_font('Helvetica', 'B', 9)
        self.set_fill_color(200, 200, 200)
        for i, header in enumerate(headers):
            self.cell(col_widths[i], 8, normalize(safe_str(header)), 1, 0, 'C', 1)
        self.ln(8)

        # Dibujar filas
        self.set_font('Helvetica', '', 9)
        self.set_fill_color(255, 255, 255)
        fill = False
        for row in rows:
            # Asegurar que la fila tenga 3 elementos
            while len(row) < 3:
                row = list(row) + ['']

            for i, cell in enumerate(row):
                cell_text = safe_str(cell)
                # Truncar si es muy largo (opcional)
                max_len = 60
                if len(cell_text) > max_len:
                    cell_text = cell_text[:max_len - 3] + '...'
                self.cell(col_widths[i], 8, normalize(cell_text), 1, 0, 'L', fill)
            self.ln(8)
            fill = not fill

    # ============================================================
    # MÉTODO PARA PÁRRAFOS ENVUELTOS
    # ============================================================

    def _draw_wrapped_paragraph(self, text, max_width=None):
        """
        Dibuja un párrafo con ajuste de texto automático.
        """
        if not text:
            return

        if max_width is None:
            max_width = self.w - self.l_margin - self.r_margin

        self.set_font('Helvetica', '', 9)
        self.set_text_color(0, 0, 0)

        # Dividir el texto en palabras y envolver
        words = text.split()
        lines = []
        current_line = []

        for word in words:
            # Probar la línea con la nueva palabra
            test_line = ' '.join(current_line + [word])
            test_width = self.get_string_width(test_line)
            if test_width <= max_width - 4:  # Margen pequeño
                current_line.append(word)
            else:
                if current_line:
                    lines.append(' '.join(current_line))
                current_line = [word]

        if current_line:
            lines.append(' '.join(current_line))

        # Dibujar cada línea
        for line in lines:
            self.cell(max_width, 6, normalize(line), 0, 1)
        self.ln(2)


def _service_cost_text(objeto):
    """'US$1,000.00 (≈ $18,500.00 · tasa 18.5000)' usando la tasa de la fecha del servicio."""
    from app.services import money
    code = getattr(objeto, 'currency_code', None) or money.base_code()
    when = objeto.start_date or (objeto.created_at.date() if objeto.created_at else None)
    conv = money.to_base(objeto.cost, code, when, stored_rate=objeto.exchange_rate_to_base)
    if not conv.ok:
        return f'{money.fmt(objeto.cost, code)} (sin tasa de cambio a {conv.to_code})'
    if conv.method == 'same':
        return money.fmt(objeto.cost, code)
    return f'{money.fmt(objeto.cost, code)} (= {money.fmt(conv.amount, conv.to_code)} · tasa {conv.rate:.4f})'

