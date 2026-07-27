# app/blueprints/external_services/forms.py

from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, DecimalField, DateField, BooleanField, SelectField
from wtforms.validators import DataRequired, Optional, Length, ValidationError
from app.models.equipment import Equipment
from app.models.currency import Currency
from app.models.work_order import WorkOrder


class ExternalServiceForm(FlaskForm):
    title = StringField('Título', validators=[DataRequired(), Length(max=200)])
    description = TextAreaField('Descripción', validators=[Optional()])
    provider_name = StringField('Proveedor', validators=[Optional(), Length(max=200)])
    provider_contact = StringField('Contacto del proveedor', validators=[Optional(), Length(max=100)])
    cost = DecimalField('Costo total', validators=[Optional()], places=2)
    currency_code = SelectField('Moneda', choices=[], coerce=str, validators=[Optional()])
    start_date = DateField('Fecha de inicio', validators=[Optional()], format='%Y-%m-%d')
    end_date = DateField('Fecha de fin', validators=[Optional()], format='%Y-%m-%d')
    equipment_id = SelectField('Equipo asociado', coerce=int, validators=[Optional()])
    affects_ram = BooleanField('¿Afecta RAM? (solo si hay equipo asociado y fue correctivo)')

    # 🔥 CAMBIADO: existing_order_id usa coerce=str y luego se convierte manualmente
    link_to_existing_order = BooleanField(
        'Vincular a una orden de trabajo existente',
        default=False
    )
    existing_order_id = SelectField(
        'Orden de trabajo existente',
        choices=[],  # Se llena en __init__
        coerce=str,  # 🔥 CAMBIADO: str en lugar de int
        validators=[Optional()]
    )
    generate_new_order_on_completion = BooleanField(
        'Generar nueva OT al finalizar (si no se vincula a una existente)',
        default=True
    )
    force_close_order = BooleanField(
        'Forzar cierre de la OT (aunque esté en estado completado)',
        default=False
    )

    def __init__(self, *args, **kwargs):
        super(ExternalServiceForm, self).__init__(*args, **kwargs)

        try:
            equipos = Equipment.query.filter_by(status='Operativo').order_by(Equipment.code).all()
        except:
            equipos = Equipment.query.order_by(Equipment.code).all()
        self.equipment_id.choices = [(0, '-- Ninguno --')] + [(eq.id, f"{eq.code} - {eq.name}") for eq in equipos]

        self.currency_code.choices = [('', '-- Seleccionar moneda --')] + [
            (c.code, f"{c.code} - {c.name} ({c.symbol})")
            for c in Currency.query.filter_by(is_active=True).order_by(Currency.code).all()
        ]

        active_orders = WorkOrder.query.filter(
            WorkOrder.status.in_(['open', 'assigned', 'in_progress'])
        ).order_by(WorkOrder.created_at.desc()).all()

        completed_orders = WorkOrder.query.filter(
            WorkOrder.status.in_(['completed'])
        ).order_by(WorkOrder.created_at.desc()).limit(10).all()

        all_orders = active_orders + completed_orders

        # 🔥 CAMBIADO: choices usan string para evitar error de coerción
        self.existing_order_id.choices = [('', '-- Seleccionar OT --')] + [
            (str(o.id), f"{o.number} - {o.equipment.name if o.equipment else 'Sin equipo'} ({o.status})")
            for o in all_orders
        ]

    def validate_end_date(self, field):
        if field.data and self.start_date.data and field.data < self.start_date.data:
            raise ValidationError('La fecha de fin no puede ser anterior a la fecha de inicio.')

    def validate_affects_ram(self, field):
        if field.data and (not self.equipment_id.data or self.equipment_id.data == 0):
            raise ValidationError('Para afectar RAM debes seleccionar un equipo asociado.')

    def validate_existing_order_id(self, field):
        # 🔥 CAMBIADO: verificar que el valor no esté vacío
        if self.link_to_existing_order.data and (not field.data or field.data == ''):
            raise ValidationError('Debes seleccionar una OT existente para vincular.')

        if field.data and field.data != '':
            try:
                order_id = int(field.data)
                order = WorkOrder.query.get(order_id)
                if not order:
                    raise ValidationError('La OT seleccionada no existe.')
            except ValueError:
                raise ValidationError('Selección inválida.')

    def validate_link_to_existing_order(self, field):
        if field.data and self.existing_order_id.data and self.existing_order_id.data != '':
            from app.blueprints.external_services.models import ExternalService
            try:
                order_id = int(self.existing_order_id.data)
                existing = ExternalService.query.filter(
                    ExternalService.work_order_id == order_id,
                    ExternalService.is_deleted == False,
                    ExternalService.id != getattr(self, '_service_id', None)
                ).first()
                if existing:
                    raise ValidationError(f'La OT ya está asociada al servicio {existing.code} - {existing.title}.')
            except ValueError:
                pass


# ============================================================
# FORMULARIO PARA SUBIR DOCUMENTOS
# ============================================================

class DocumentUploadForm(FlaskForm):
    """Formulario para subir documentos a un servicio externo"""
    document_type = SelectField('Tipo de documento', choices=[
        ('cotizacion', 'Cotización'),
        ('factura', 'Factura'),
        ('evidencia', 'Evidencia fotográfica/informe'),
        ('otros', 'Otros')
    ], validators=[DataRequired()])
    description = StringField('Descripción', validators=[Optional(), Length(max=500)])
