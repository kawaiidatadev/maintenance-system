from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField, SelectField, BooleanField
from wtforms.validators import DataRequired, Length, Optional

class LineStopForm(FlaskForm):
    """Formulario para iniciar un paro de línea (solo líder)"""
    area = SelectField('Área/Línea', choices=[], validators=[DataRequired()])
    initial_comment = TextAreaField('Comentario inicial', validators=[Optional(), Length(max=500)])

    def __init__(self, *args, **kwargs):
        super(LineStopForm, self).__init__(*args, **kwargs)
        # Las áreas se cargarán dinámicamente desde la base de datos o desde una lista
        # Por ahora se deja vacío, se llenará en la ruta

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