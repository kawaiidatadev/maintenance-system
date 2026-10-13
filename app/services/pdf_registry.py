# app/services/pdf_registry.py


class PDFRegistry:
    """Registro central de todos los tipos de PDF disponibles"""

    _templates = {}

    @classmethod
    def register(cls, key, name, description='', generator_class=None):
        """Registra un tipo de PDF en memoria y en BD"""
        cls._templates[key] = {
            'name': name,
            'description': description,
            'generator_class': generator_class
        }
        # También asegurar que existe en BD
        template = None
        try:
            from app import db
            # 🔥 Importar aquí para evitar circular
            from app.models.pdf_template import PDFTemplate
            template = PDFTemplate.query.filter_by(key=key).first()
            if not template:
                template = PDFTemplate(key=key, name=name, description=description)
                db.session.add(template)
                db.session.commit()
        except Exception as e:
            # Si la tabla no existe, solo registrar en memoria
            print(f"⚠️ No se pudo registrar PDF '{key}' en la BD (tabla no existe): {e}")
        return template

    @classmethod
    def get_template(cls, key):
        return cls._templates.get(key)

    @classmethod
    def get_all(cls):
        return cls._templates

    @classmethod
    def get_generator(cls, key, config, company_name, company_logo):
        """Instancia el generador adecuado para este tipo de PDF"""
        template_info = cls._templates.get(key)
        if template_info and template_info['generator_class']:
            return template_info['generator_class'](config, company_name, company_logo)
        # Fallback a generator genérico
        from app.services.pdf_generator import BaseReportPDF
        return BaseReportPDF(config, company_name, company_logo)


# ============================================
# FUNCIÓN PARA REGISTRAR TODOS LOS TIPOS DE PDF
# ============================================
def register_pdf_types():
    """Registra todos los tipos de PDF disponibles en el sistema"""
    try:
        from app.services.pdf_generator import WorkOrderPDF
        from app.services.preventive_pdf_generator import PreventiveWorkOrderPDF
        from app.services.minute_pdf_generator import MinutePDF
        from app.services.line_stop_pdf_generator import LineStopPDF
        from app.services.external_service_pdf_generator import ExternalServicePDF

        PDFRegistry.register('work_order', 'Orden de Trabajo (Correctivo)',
                             'Reporte estándar para órdenes correctivas',
                             generator_class=WorkOrderPDF)
        PDFRegistry.register('preventive_work_order', 'Orden de Trabajo Preventivo',
                             'Reporte para mantenimiento preventivo con checklist',
                             generator_class=PreventiveWorkOrderPDF)
        PDFRegistry.register('minute_report', 'Reporte de Minuta',
                             'Reporte detallado de minutas, tareas, historial y comentarios',
                             generator_class=MinutePDF)
        PDFRegistry.register('line_stop_report', 'Reporte de Paro de Línea',
                             'Reporte detallado de paros de línea',
                             generator_class=LineStopPDF)
        PDFRegistry.register('external_service_report', 'Reporte de Servicio Externo',
                             'Reporte para servicios de mantenimiento externo',
                             generator_class=ExternalServicePDF)
        print('✅ Tipos de PDF registrados correctamente')
    except Exception as e:
        print(f"⚠️ Error al registrar tipos de PDF: {e}")