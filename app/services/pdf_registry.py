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


# Documentos generados con la base SamiPDF (también personalizables por tipo)
SAMI_DOCUMENTS = (
    ('incident_report', 'Reporte de Incidencia', 'Incidencia con fotos, historial y OT relacionada'),
    ('lockout_report', 'Bloqueo y etiquetado (LOTO)', 'Evidencia del procedimiento de bloqueo aplicado'),
    ('maintenance_plan', 'Plan de Mantenimiento', 'Plan por equipo: actividades, frecuencias y refacciones'),
    ('failure_analysis', 'Análisis de Fallo', 'Análisis de avería: causas, historial y medidas preventivas'),
    ('purchase_order', 'Orden de compra', 'Partidas, IVA, total en letra, conversión de moneda, historial y firmas'),
)


BRANDING_FIELDS = tuple(f'{s}_{z}{suffix}' for s in ('header', 'footer') for z in ('left', 'center', 'right')
                        for suffix in ('', '_img', '_img_width')) + ('use_company_logo', 'use_company_name')


def inherit_branding(keys, source_key='work_order'):
    """Los documentos nuevos nacen con el encabezado/pie ya personalizado de la OT correctiva (una sola vez;
    después cada documento se edita por separado)."""
    try:
        from app import db
        from app.models.pdf_template import PDFTemplate
        from app.models.pdf_template_config import PDFTemplateConfig
        from app.services.pdf_branding import has_section
        source_tpl = PDFTemplate.query.filter_by(key=source_key).first()
        source = PDFTemplateConfig.query.filter_by(template_id=source_tpl.id).first() if source_tpl else None
        if source is None or not (has_section(source, 'header') or has_section(source, 'footer')):
            return 0
        created = 0
        for key in keys:
            tpl = PDFTemplate.query.filter_by(key=key).first()
            if tpl is None or PDFTemplateConfig.query.filter_by(template_id=tpl.id).first():
                continue
            config = PDFTemplateConfig(template_id=tpl.id)
            for field in BRANDING_FIELDS:
                setattr(config, field, getattr(source, field))
            db.session.add(config)
            created += 1
        if created:
            db.session.commit()
        return created
    except Exception as exc:
        print(f'⚠️ No se pudo heredar la personalización PDF: {exc}')
        return 0


def _sami_preview(key, title):
    """Generador de vista previa (misma interfaz que las plantillas originales)."""
    class SamiTemplatePreview:
        def __init__(self, config, company_name, company_logo):
            from app.services.sami_pdf import SamiPDF
            self.pdf = SamiPDF(title, code='VISTA-PREVIA', template_key=key, config=config)

        def draw_report(self, work_order=None, preview_mode=False):
            pdf = self.pdf
            pdf.add_page()
            pdf.heading('Vista previa de ' + title)
            pdf.kv('Documento', title)
            pdf.kv('Folio', 'EJEMPLO-0001')
            pdf.kv('Equipo', 'EQ-001 · Equipo de ejemplo')
            pdf.ln(2)
            pdf.heading('Contenido')
            pdf.paragraph('Así se verán el encabezado y el pie configurados para este tipo de documento. '
                          'El cuerpo se llena con los datos reales al generar el PDF desde el sistema.')

        def output_to_bytes(self):
            return self.pdf.to_bytes()
    SamiTemplatePreview.__name__ = f'Preview_{key}'
    return SamiTemplatePreview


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
        for key, name, description in SAMI_DOCUMENTS:
            PDFRegistry.register(key, name, description, generator_class=_sami_preview(key, name))
        inherit_branding([k for k, _, _ in SAMI_DOCUMENTS])
        print('✅ Tipos de PDF registrados correctamente')
    except Exception as e:
        print(f"⚠️ Error al registrar tipos de PDF: {e}")