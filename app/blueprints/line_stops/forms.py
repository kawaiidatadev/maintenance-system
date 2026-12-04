# app/blueprints/line_stops/forms.py

from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, SelectField, BooleanField, IntegerField, SelectMultipleField, DecimalField
from wtforms.validators import DataRequired, Length, Optional, NumberRange, ValidationError
from app.models.areas import Area
from app.models.user import User


class LineStopForm(FlaskForm):
    """Formulario para iniciar un paro de línea (solo líder)"""
    area = SelectField('Área/Línea', choices=[], validators=[DataRequired()])
    initial_comment = TextAreaField('Comentario inicial', validators=[Optional(), Length(max=500)])

    def __init__(self, *args, **kwargs):
        super(LineStopForm, self).__init__(*args, **kwargs)
        # Las áreas se cargarán dinámicamente desde la base de datos en la ruta


class SupervisorDecisionForm(FlaskForm):
    """Decisión del supervisor: botones «Aceptar paro» / «Descartar» (v2.23; antes una casilla obligatoria que
    impedía descartar). El comentario se pide sólo al descartar."""
    is_real = BooleanField('Confirmar que es un paro real', validators=[Optional()])
    comment = TextAreaField('Comentario', validators=[Optional(), Length(max=500)])


class ManagerDecisionForm(FlaskForm):
    """Decisión del gerente (mismos botones)."""
    is_real = BooleanField('Confirmar que es un paro real', validators=[Optional()])
    comment = TextAreaField('Comentario', validators=[Optional(), Length(max=500)])


class ResolveForm(FlaskForm):
    """Formulario para finalizar un paro"""
    comment = TextAreaField('Comentario de resolución', validators=[Optional(), Length(max=500)])


# ==============================================
# FORMULARIO PARA ALERTAS PERSONALIZADAS
# ==============================================

class CustomAlertForm(FlaskForm):
    """
    Formulario para crear/editar alertas personalizadas de paros de línea.

    Permite a los administradores definir objetivos de desempeño para paros de línea.
    Soporta dos tipos de condiciones (excluyentes):
    - Cantidad de paros: cuando el número de paros supera un umbral.
    - Tiempo acumulado: cuando la suma de duraciones de paros supera un umbral (en horas).
    """

    # ==========================================
    # DATOS BÁSICOS
    # ==========================================
    name = StringField(
        'Nombre de la alerta',
        validators=[DataRequired(), Length(max=100)],
        description="Nombre descriptivo para identificar la alerta"
    )

    description = TextAreaField(
        'Descripción',
        validators=[Optional(), Length(max=500)],
        description="Descripción opcional del propósito de la alerta"
    )

    # ==========================================
    # TIPO DE CONDICIÓN (excluyente)
    # ==========================================
    condition_type = SelectField(
        'Tipo de condición',
        choices=[
            ('count', '🔢 Cantidad de paros'),
            ('time', '⏱️ Tiempo acumulado de paros')
        ],
        validators=[DataRequired()],
        default='count',
        description="Elige la métrica que activará la alerta (solo una puede estar activa)"
    )

    # ==========================================
    # FRECUENCIA DE REVISIÓN
    # ==========================================
    review_frequency_value = IntegerField(
        'Cada cuánto revisar',
        validators=[DataRequired(), NumberRange(min=1, max=100)],
        default=6,
        description="Valor numérico de la frecuencia de revisión"
    )

    review_frequency_unit = SelectField(
        'Unidad de tiempo',
        choices=[
            ('minutes', 'Minutos'),
            ('hours', 'Horas'),
            ('days', 'Días'),
            ('weeks', 'Semanas')
        ],
        validators=[DataRequired()],
        default='hours',
        description="Unidad de tiempo para la frecuencia de revisión"
    )

    # ==========================================
    # CONDICIÓN POR CANTIDAD DE PAROS
    # ==========================================
    period_type = SelectField(
        'Período de datos a evaluar (cantidad)',
        choices=[
            ('daily', '📅 Diario (hoy)'),
            ('weekly', '📅 Semanal (lunes a domingo)'),
            ('monthly', '📅 Mensual (mes actual)'),
            ('custom', '📅 Personalizado (últimos X días)')
        ],
        validators=[Optional()],
        default='monthly',
        description="Rango de tiempo que el sistema analizará para contar paros"
    )

    period_days = IntegerField(
        'Días (si es personalizado)',
        validators=[Optional(), NumberRange(min=1, max=365)],
        description="Número de días hacia atrás que se evaluarán"
    )

    threshold = IntegerField(
        'Umbral (cantidad de paros)',
        validators=[Optional(), NumberRange(min=0)],
        default=1,
        description="Cantidad de paros que activarán la alerta"
    )

    comparison = SelectField(
        'Condición de activación (cantidad)',
        choices=[
            ('>=', 'Mayor o igual que (≥)'),
            ('>', 'Mayor que (>)'),
            ('=', 'Igual a (=)'),
            ('<=', 'Menor o igual que (≤)')
        ],
        validators=[Optional()],
        default='>=',
        description="Condición que debe cumplirse para activar la alerta"
    )

    # ==========================================
    # CONDICIÓN POR TIEMPO ACUMULADO
    # ==========================================
    time_period_type = SelectField(
        'Período de datos a evaluar (tiempo)',
        choices=[
            ('daily', '📅 Diario (hoy)'),
            ('weekly', '📅 Semanal (lunes a domingo)'),
            ('monthly', '📅 Mensual (mes actual)'),
            ('custom', '📅 Personalizado (últimos X días)')
        ],
        validators=[Optional()],
        default='daily',
        description="Rango de tiempo que el sistema analizará para sumar tiempo de paros"
    )

    time_period_days = IntegerField(
        'Días (si es personalizado - tiempo)',
        validators=[Optional(), NumberRange(min=1, max=365)],
        description="Número de días hacia atrás que se evaluarán"
    )

    time_threshold = DecimalField(
        'Umbral (horas)',
        validators=[Optional(), NumberRange(min=0)],
        places=2,
        default=0.0,
        description="Cantidad de horas de paro que activarán la alerta"
    )

    time_comparison = SelectField(
        'Condición de activación (tiempo)',
        choices=[
            ('>=', 'Mayor o igual que (≥)'),
            ('>', 'Mayor que (>)'),
            ('=', 'Igual a (=)'),
            ('<=', 'Menor o igual que (≤)')
        ],
        validators=[Optional()],
        default='>=',
        description="Condición que debe cumplirse para activar la alerta"
    )

    # ==========================================
    # ÁMBITO DE APLICACIÓN (GLOBAL / ÁREA)
    # ==========================================
    scope_type = SelectField(
        'Ámbito de aplicación',
        choices=[
            ('global', '🌐 Global (todas las áreas)'),
            ('area', '🏭 Área específica')
        ],
        validators=[DataRequired()],
        default='global',
        description="Alcance de la alerta: global o por área específica"
    )

    # 🔥 CAMPO area_id (se usa cuando scope_type == 'area')
    area_id = SelectField(
        'Seleccionar área',
        coerce=int,
        choices=[],
        validators=[Optional()],
        description="Área específica a la que aplica la alerta"
    )

    # ==========================================
    # DESTINATARIOS
    # ==========================================
    recipients = SelectMultipleField(
        'Destinatarios (manual)',
        coerce=int,
        choices=[],
        validators=[Optional()],
        description="Usuarios que recibirán la notificación por correo (opcional si es por área)"
    )

    # ==========================================
    # ESTADO
    # ==========================================
    is_active = SelectField(
        'Estado de la alerta',
        choices=[
            ('1', '✅ Activa'),
            ('0', '❌ Inactiva')
        ],
        default='1',
        description="Activa o pausa la evaluación de la alerta"
    )

    def __init__(self, *args, **kwargs):
        super(CustomAlertForm, self).__init__(*args, **kwargs)

        # Cargar áreas activas para el selector de área
        areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()
        self.area_id.choices = [(a.id, a.name) for a in areas]

        # Cargar usuarios activos para el selector de destinatarios
        users = User.query.filter_by(is_active=True).order_by(User.username).all()
        self.recipients.choices = [(u.id, f"{u.username} - {u.full_name or u.email}") for u in users]

    # ==========================================
    # VALIDACIONES PERSONALIZADAS
    # ==========================================

    def validate_area_id(self, field):
        """
        Valida que se seleccione un área específica cuando el ámbito es 'area'.
        """
        if self.scope_type.data == 'area':
            if not field.data or field.data == 0:
                raise ValidationError('Debes seleccionar un área específica.')

            # Verificar que el área exista y esté activa
            area = Area.query.get(field.data)
            if not area or not area.is_active:
                raise ValidationError('El área seleccionada no es válida o está inactiva.')

    def validate_period_days(self, field):
        """
        Valida que se especifiquen los días cuando se selecciona período personalizado.
        """
        if self.period_type.data == 'custom':
            if not field.data or field.data < 1:
                raise ValidationError('Debes especificar el número de días para el período personalizado de cantidad.')

    def validate_time_period_days(self, field):
        """
        Valida que se especifiquen los días cuando se selecciona período personalizado para tiempo.
        """
        if self.time_period_type.data == 'custom':
            if not field.data or field.data < 1:
                raise ValidationError('Debes especificar el número de días para el período personalizado de tiempo.')

    def validate_recipients(self, field):
        """
        Valida que se haya seleccionado al menos un destinatario.
        """
        if self.scope_type.data == 'global' and (not field.data or len(field.data) == 0):
            raise ValidationError('Para alertas globales, debes seleccionar al menos un destinatario.')

        # Para ámbito área, los destinatarios son opcionales (se usan los responsables del área)

    def validate_review_frequency_value(self, field):
        """
        Valida que la frecuencia de revisión sea razonable.
        """
        if not field.data or field.data < 1:
            raise ValidationError('La frecuencia debe ser al menos 1.')

        unit = self.review_frequency_unit.data
        value = field.data

        if unit == 'minutes' and value < 1:
            raise ValidationError('Para minutos, el valor mínimo es 1.')
        elif unit == 'minutes' and value > 60:
            raise ValidationError('Para minutos, el valor máximo es 60 (1 hora).')
        elif unit == 'hours' and value > 168:
            raise ValidationError('Para horas, el valor máximo es 168 (1 semana).')
        elif unit == 'days' and value > 30:
            raise ValidationError('Para días, el valor máximo es 30 (1 mes).')
        elif unit == 'weeks' and value > 4:
            raise ValidationError('Para semanas, el valor máximo es 4 (1 mes).')

    def validate_condition_type(self, field):
        """
        Valida que los campos correspondientes al tipo de condición seleccionado estén completos.
        """
        if field.data == 'count':
            # Validar campos de cantidad
            if self.threshold.data is None:
                raise ValidationError('Debes especificar un umbral de cantidad de paros.')
            if not self.comparison.data:
                raise ValidationError('Debes seleccionar una condición para la cantidad de paros.')
            if not self.period_type.data:
                raise ValidationError('Debes seleccionar un período para la condición de cantidad.')
            if self.period_type.data == 'custom' and (not self.period_days.data or self.period_days.data < 1):
                raise ValidationError('Debes especificar el número de días para el período personalizado de cantidad.')

        elif field.data == 'time':
            # Validar campos de tiempo
            if not self.time_threshold.data or self.time_threshold.data < 0:
                raise ValidationError('Debes especificar un umbral de tiempo válido (>= 0 horas).')
            if not self.time_comparison.data:
                raise ValidationError('Debes seleccionar una condición para el tiempo acumulado.')
            if not self.time_period_type.data:
                raise ValidationError('Debes seleccionar un período para la condición de tiempo.')
            if self.time_period_type.data == 'custom' and (not self.time_period_days.data or self.time_period_days.data < 1):
                raise ValidationError('Debes especificar el número de días para el período personalizado de tiempo.')

    def validate_threshold(self, field):
        """
        Valida que el umbral de cantidad esté presente si la condición es por cantidad.
        """
        if self.condition_type.data == 'count' and (field.data is None or field.data < 0):
            raise ValidationError('El umbral de cantidad es requerido y debe ser >= 0.')

    def validate_time_threshold(self, field):
        """
        Valida que el umbral de tiempo esté presente si la condición es por tiempo.
        """
        if self.condition_type.data == 'time' and (field.data is None or field.data < 0):
            raise ValidationError('El umbral de tiempo es requerido y debe ser >= 0.')