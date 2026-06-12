import re
from app.services.pdf_generator import WorkOrderPDF, normalize
from app.utils import format_datetime, format_date


class ExternalServicePDF(WorkOrderPDF):
    def draw_report(self, objeto=None, preview_mode=False, **kwargs):
        self.add_page()

        # Título
        self.set_font('Helvetica', 'B', 16)
        self.set_text_color(0, 51, 102)
        if preview_mode:
            title = 'Vista previa - Reporte de Servicio Externo'
        else:
            title = f'Reporte de Servicio Externo #{objeto.code}'
        self.cell(0, 10, normalize(title), 0, 1, 'C')
        self.ln(6)

        if preview_mode:
            self.draw_table([
                ('Código', 'SX-2025-XXXX'),
                ('Título', 'Ejemplo de servicio externo'),
                ('Proveedor', 'Proveedor de ejemplo'),
                ('Costo total', '$1,234.56 MXN'),
                ('Fecha inicio', '01/01/2025'),
                ('Fecha fin', '15/01/2025'),
                ('Equipo', 'EQ-001 - Compresor'),
                ('Afecta RAM', 'Sí')
            ])
            self.section_title('Descripción')
            self._draw_wrapped_paragraph('Este es un ejemplo de descripción del servicio.')
        else:
            # Formatear costo correctamente (extraer número aunque tenga USD)
            costo_formateado = ''
            if objeto.cost:
                try:
                    costo_str = str(objeto.cost)
                    # Extraer solo números, puntos y comas
                    numeros = re.findall(r'[\d,\.]+', costo_str)
                    if numeros:
                        numero_limpio = numeros[0].replace(',', '')
                        costo_num = float(numero_limpio)
                        costo_formateado = f"${costo_num:,.2f} MXN"
                    else:
                        costo_formateado = str(objeto.cost)
                except:
                    costo_formateado = str(objeto.cost)

            rows = [
                ('Código', objeto.code),
                ('Título', objeto.title),
                ('Descripción', objeto.description or ''),
                ('Proveedor', objeto.provider_name or ''),
                ('Contacto', objeto.provider_contact or ''),
                ('Costo total', costo_formateado),
                ('Fecha inicio', format_date(objeto.start_date) if objeto.start_date else ''),
                ('Fecha fin', format_date(objeto.end_date) if objeto.end_date else ''),
                ('Equipo asociado', objeto.equipment.code if objeto.equipment else ''),
                ('Afecta RAM', 'Sí' if objeto.affects_ram else 'No'),
                ('Estado', 'Finalizado' if objeto.status == 'finalizado' else 'En proceso'),
                ('Solicitado por', objeto.created_by.full_name or objeto.created_by.username),
                ('Fecha creación', format_datetime(objeto.created_at)),
            ]
            self.draw_table(rows)

            if objeto.documents:
                self.section_title('Documentos adjuntos')
                self.draw_3_column_table(
                    headers=['Tipo', 'Nombre archivo', 'Descripción'],
                    rows=[[
                        doc.document_type,
                        doc.original_filename,
                        doc.description or ''
                    ] for doc in objeto.documents]
                )

            if objeto.work_order:
                self.section_title('Orden de Trabajo generada')
                self.draw_table([
                    ('Número OT', objeto.work_order.number),
                    ('Equipo', objeto.work_order.equipment.code if objeto.work_order.equipment else ''),
                    ('Downtime (horas)', objeto.work_order.downtime_hours or ''),
                ])

    def draw_3_column_table(self, headers, rows, col_widths=None):
        if not col_widths:
            page_width = self.w - self.l_margin - self.r_margin
            col_widths = [page_width * 0.30, page_width * 0.40, page_width * 0.30]

        self.set_font('Helvetica', 'B', 9)
        self.set_fill_color(200, 200, 200)
        for i, header in enumerate(headers):
            self.cell(col_widths[i], 8, normalize(header), 1, 0, 'C', 1)
        self.ln(8)

        self.set_font('Helvetica', '', 9)
        self.set_fill_color(255, 255, 255)
        fill = False
        for row in rows:
            for i, cell in enumerate(row):
                cell_text = str(cell)[:60] if cell else ''
                self.cell(col_widths[i], 8, normalize(cell_text), 1, 0, 'L', fill)
            self.ln(8)
            fill = not fill