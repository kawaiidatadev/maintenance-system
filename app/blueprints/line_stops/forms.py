# app/blueprints/line_stops/forms.py

from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, SelectField, BooleanField, IntegerField, SelectMultipleField
from wtforms.validators import DataRequired, Length, Optional, NumberRange, ValidationError


class LineStopForm(FlaskForm):
    """Formulario para iniciar un paro de línea (solo líder)"""
    area = SelectField('Área/Línea', choices=[], validators=[DataRequired()])
    initial_comment = TextAreaField('Comentario inicial', validators=[Optional(), Length(max=500)])

    def __init__(self, *args, **kwargs):
        super(LineStopForm, self).__init__(*args, **kwargs)
        # Las áreas se cargarán dinámicamente desde la base de datos en la ruta


class SupervisorDecisionForm(FlaskForm):
    """Formulario para que el supervisor decida sobre un paro"""
    is_real = BooleanField('Confirmar que es un paro real', validators=[DataRequired()])
    comment = TextAreaField('Comentario', validators=[DataRequired(), Length(max=500)])


class ManagerDecisionForm(FlaskForm):
    """Formulario para que el gerente decida sobre un paro"""
    is_real = BooleanField('Confirmar que es un paro real', validators=[DataRequired()])
    comment = TextAreaField('Comentario', validators=[DataRequired(), Length(max=500)])


class ResolveForm(FlaskForm):
    """Formulario para finalizar un paro"""
    comment = TextAreaField('Comentario de resolución', validators=[Optional(), Length(max=500)])


# ==============================================
# FORMULARIO PARA ALERTAS PERSONALIZADAS
# ==============================================

class CustomAlertForm(FlaskForm):
    """
    Formulario para crear/editar alertas personalizadas de paros de línea.

    Permite a los administradores definir objetivos de desempeño (ej. "no más de 5 paros al mes")
    que serán evaluados periódicamente por el scheduler. Cuando se supera el umbral,
    se envía una notificación por correo a los destinatarios seleccionados.
    """

    # ========== DATOS BÁSICOS ==========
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

    # ========== CONFIGURACIÓN DEL PERÍODO DE DATOS A EVALUAR ==========
    period_type = SelectField(
        'Período de datos a evaluar',
        choices=[
            ('daily', '📅 Diario (hoy)'),
            ('weekly', '📅 Semanal (lunes a domingo)'),
            ('monthly', '📅 Mensual (mes actual)'),
            ('custom', '📅 Personalizado (últimos X días)')
        ],
        validators=[DataRequired()],
        description="Rango de tiempo que el sistema analizará para contar paros"
    )

    period_days = IntegerField(
        'Días (si es personalizado)',
        validators=[Optional(), NumberRange(min=1, max=365)],
        description="Número de días hacia atrás que se evaluarán"
    )

    # ========== FRECUENCIA DE REVISIÓN (NUEVO) ==========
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

    # ========== UMBRAL Y CONDICIÓN ==========
    threshold = IntegerField(
        'Umbral (cantidad de paros)',
        validators=[DataRequired(), NumberRange(min=0)],
        description="Cantidad de paros que activarán la alerta"
    )

    comparison = SelectField(
        'Condición de activación',
        choices=[
            ('>=', 'Mayor o igual que (≥)'),
            ('>', 'Mayor que (>)'),
            ('=', 'Igual a (=)'),
            ('<=', 'Menor o igual que (≤)')
        ],
        validators=[DataRequired()],
        description="Condición que debe cumplirse para activar la alerta"
    )

    # ========== ÁMBITO DE APLICACIÓN ==========
    scope_type = SelectField(
        'Ámbito de aplicación',
        choices=[
            ('global', '🌐 Global (todas las áreas)'),
            ('area', '🏭 Área específica'),
            ('line', '🔧 Línea/Equipo específico')
        ],
        validators=[DataRequired()],
        description="Alcance de la alerta: global, por área o por línea específica"
    )

    # 🔥 CORREGIDO: coerce=str para evitar error con valores vacíos
    scope_id = SelectField(
        'Seleccionar área/línea',
        coerce=str,
        choices=[('', '-- Seleccionar --')],
        validators=[Optional()],
        description="Área o línea específica a la que aplica la alerta"
    )

    # ========== DESTINATARIOS ==========
    # 🔥 CORREGIDO: coerce=str para evitar error con valores vacíos
    recipients = SelectMultipleField(
        'Destinatarios',
        coerce=str,
        validators=[DataRequired()],
        description="Usuarios que recibirán la notificación por correo"
    )

    # ========== ESTADO ==========
    is_active = SelectField(
        'Estado de la alerta',
        choices=[
            ('1', '✅ Activa'),
            ('0', '❌ Inactiva')
        ],
        default='1',
        description="Activa o pausa la evaluación de la alerta"
    )

    # ========== VALIDACIÓN PERSONALIZADA ==========

    def validate_scope_id(self, field):
        """
        Valida que se seleccione un ámbito específico cuando se requiere.

        Si el usuario selecciona 'area' o 'line' como ámbito, debe seleccionar
        un elemento específico (no puede quedar vacío).
        """
        if self.scope_type.data in ['area', 'line']:
            if not field.data or field.data == '':
                raise ValidationError('Debes seleccionar un área o línea específica.')

    def validate_period_days(self, field):
        """
        Valida que se especifiquen los días cuando se selecciona período personalizado.
        """
        if self.period_type.data == 'custom':
            if not field.data or field.data < 1:
                raise ValidationError('Debes especificar el número de días para el período personalizado.')

    def validate_recipients(self, field):
        """
        Valida que se haya seleccionado al menos un destinatario.
        """
        if not field.data or len(field.data) == 0:
            raise ValidationError('Debes seleccionar al menos un destinatario.')

    def validate_review_frequency_value(self, field):
        """
        Valida que la frecuencia de revisión sea razonable.
        """
        if not field.data or field.data < 1:
            raise ValidationError('La frecuencia debe ser al menos 1.')

        # Validación adicional según la unidad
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