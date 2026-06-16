from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, DecimalField, DateField, BooleanField, SelectField
from wtforms.validators import DataRequired, Optional, Length, ValidationError
from app.models.equipment import Equipment
from app.models.currency import Currency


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

    def __init__(self, *args, **kwargs):
        super(ExternalServiceForm, self).__init__(*args, **kwargs)

        # Cargar equipos activos (con status 'Operativo')
        try:
            equipos = Equipment.query.filter_by(status='Operativo').order_by(Equipment.code).all()
        except:
            # Si no existe el campo status, cargar todos
            equipos = Equipment.query.order_by(Equipment.code).all()
        self.equipment_id.choices = [(0, '-- Ninguno --')] + [(eq.id, f"{eq.code} - {eq.name}") for eq in equipos]

        # Cargar monedas activas para el selector
        self.currency_code.choices = [('', '-- Seleccionar moneda --')] + [
            (c.code, f"{c.code} - {c.name} ({c.symbol})")
            for c in Currency.query.filter_by(is_active=True).order_by(Currency.code).all()
        ]

    def validate_end_date(self, field):
        if field.data and self.start_date.data and field.data < self.start_date.data:
            raise ValidationError('La fecha de fin no puede ser anterior a la fecha de inicio.')

    def validate_affects_ram(self, field):
        if field.data and (not self.equipment_id.data or self.equipment_id.data == 0):
            raise ValidationError('Para afectar RAM debes seleccionar un equipo asociado.')


class DocumentUploadForm(FlaskForm):
    document_type = SelectField('Tipo de documento', choices=[
        ('cotizacion', 'Cotización'),
        ('factura', 'Factura'),
        ('evidencia', 'Evidencia fotográfica/informe'),
        ('otros', 'Otros')
    ], validators=[DataRequired()])
    description = StringField('Descripción', validators=[Optional(), Length(max=500)])