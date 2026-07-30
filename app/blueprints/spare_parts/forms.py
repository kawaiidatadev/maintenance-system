# app/blueprints/spare_parts/forms.py

from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileAllowed
from wtforms import StringField, TextAreaField, SelectField, DecimalField, IntegerField, URLField, FloatField, \
    HiddenField, BooleanField  # 🔥 IMPORTAR BooleanField
from wtforms.validators import DataRequired, Length, Optional, ValidationError
from app.blueprints.spare_parts.models import SparePart
from app.utils.currency_utils import get_currency_choices  # NUEVA IMPORTACIÓN


class SparePartForm(FlaskForm):
    id = HiddenField('ID')  # Para edición, evitar validación duplicada

    code = StringField('Código', validators=[DataRequired(), Length(max=50)])
    name = StringField('Nombre', validators=[DataRequired(), Length(max=200)])
    description = TextAreaField('Descripción', validators=[Optional()])
    item_type = SelectField('Tipo', choices=[('spare', 'Refacción'), ('consumable', 'Consumible')], default='spare')
    brand = StringField('Marca', validators=[Optional(), Length(max=100)])
    model = StringField('Modelo', validators=[Optional(), Length(max=100)])
    serial_number = StringField('Número de serie', validators=[Optional(), Length(max=100)])
    supplier = StringField('Proveedor', validators=[Optional(), Length(max=200)])
    supplier_part_number = StringField('Número de pieza del proveedor', validators=[Optional(), Length(max=100)])
    category = StringField('Categoría', validators=[Optional(), Length(max=50)])
    technical_data = TextAreaField('Datos técnicos (JSON)', validators=[Optional()])
    unit = StringField('Unidad', default='pieza', validators=[Optional(), Length(max=20)])
    criticality = SelectField('Criticidad',
                              choices=[('low', 'Baja'), ('medium', 'Media'), ('high', 'Alta'), ('critical', 'Crítica')],
                              default='medium')
    purchase_url = URLField('URL de compra', validators=[Optional(), Length(max=500)])

    # 🔥 MODIFICADO: Precios con más precisión (16 decimales)
    unit_price = DecimalField('Precio unitario', places=16, validators=[Optional()])
    shipping_cost = DecimalField('Costo de envío', places=16, default=0, validators=[Optional()])

    # 🔥 NUEVO: Campo de moneda (reemplaza a 'currency')
    currency_code = SelectField('Moneda', coerce=str, validators=[Optional()])

    estimated_life_hours = IntegerField('Vida útil (horas)', validators=[Optional()])
    estimated_life_years = FloatField('Vida útil (años)', validators=[Optional()])

    # Imagen
    image = FileField('Imagen', validators=[
        Optional(),
        FileAllowed(['jpg', 'jpeg', 'png', 'gif'], 'Solo se permiten imágenes (jpg, jpeg, png, gif)')
    ])

    # Código de barras (texto)
    barcode = StringField('Código de barras', validators=[Optional(), Length(max=100)])

    # ============================================================
    # 🔥 NUEVO: REFACCIÓN DE EMERGENCIA
    # ============================================================
    is_emergency = BooleanField('Refacción de emergencia', default=False)

    # Parámetros de inventario (se guardan en InventoryStock)
    minimum_stock = DecimalField('Stock mínimo', places=2, validators=[Optional()], default=0)
    maximum_stock = DecimalField('Stock máximo', places=2, validators=[Optional()], default=0)
    reorder_point = DecimalField('Punto de pedido', places=2, validators=[Optional()], default=0)
    location_shelf = StringField('Ubicación (estante)', validators=[Optional(), Length(max=50)])

    def __init__(self, *args, **kwargs):
        super(SparePartForm, self).__init__(*args, **kwargs)
        # 🔥 Cargar opciones de moneda dinámicamente desde la base de datos
        self.currency_code.choices = get_currency_choices(include_empty=True)

    def validate_code(self, field):
        # Si estamos editando, excluir el registro actual
        if self.id.data:
            existing = SparePart.query.filter(
                SparePart.code == field.data,
                SparePart.id != int(self.id.data)
            ).first()
        else:
            existing = SparePart.query.filter_by(code=field.data).first()
        if existing:
            raise ValidationError('Ya existe una refacción con ese código.')