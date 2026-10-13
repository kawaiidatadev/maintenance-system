# app/blueprints/preventive/forms.py

from flask_wtf import FlaskForm
from wtforms import DateField, TextAreaField, SelectField, IntegerField, StringField, BooleanField
from wtforms.validators import Optional, DataRequired, NumberRange, Length
from datetime import datetime


class UpdateExecutionDateForm(FlaskForm):
    """Formulario para actualizar la fecha de ejecución de un mantenimiento preventivo"""

    execution_date = DateField(
        'Fecha de ejecución',
        validators=[DataRequired()],
        format='%Y-%m-%d',
        default=datetime.now,
        render_kw={'class': 'form-control'}
    )

    notes = TextAreaField(
        'Notas / Comentario',
        validators=[Optional()],
        render_kw={'rows': 3, 'placeholder': 'Motivo del cambio, observaciones, etc.', 'class': 'form-control'}
    )

    action = SelectField(
        'Acción',
        choices=[
            ('update', '📅 Actualizar fecha de ejecución'),
            ('postpone', '⏰ Reprogramar (sumar días)'),
            ('adjust', '🎯 Ajuste manual de próxima fecha')
        ],
        default='update',
        render_kw={'class': 'form-select'}
    )

    days_to_add = IntegerField(
        'Días a agregar',
        validators=[Optional(), NumberRange(min=1, max=365)],
        default=7,
        render_kw={'placeholder': 'Ej: 7, 14, 30', 'class': 'form-control', 'min': 1, 'max': 365}
    )

    manual_next_date = DateField(
        'Próxima fecha (manual)',
        validators=[Optional()],
        format='%Y-%m-%d',
        render_kw={'class': 'form-control'}
    )


class ScheduleFilterForm(FlaskForm):
    """Formulario para filtrar tareas preventivas"""

    status = SelectField(
        'Estado',
        choices=[
            ('', 'Todos'),
            ('pending', 'Pendientes'),
            ('completed', 'Completados'),
            ('overdue', 'Vencidos'),
            ('postponed', 'Reprogramados')
        ],
        validators=[Optional()],
        render_kw={'class': 'form-select'}
    )

    equipment_search = StringField(
        'Buscar equipo',
        validators=[Optional(), Length(max=100)],
        render_kw={'placeholder': 'Código o nombre del equipo...', 'class': 'form-control'}
    )

    group_id = SelectField(
        'Grupo',
        choices=[],  # Se llena dinámicamente
        validators=[Optional()],
        render_kw={'class': 'form-select'}
    )

    responsible = SelectField(
        'Responsable',
        choices=[
            ('', 'Todos'),
            ('specialized', 'Especializado'),
            ('external', 'Externo')
        ],
        validators=[Optional()],
        render_kw={'class': 'form-select'}
    )

    show_overdue_only = BooleanField(
        'Mostrar solo vencidos',
        default=False,
        render_kw={'class': 'form-check-input'}
    )


class ScheduleBulkUpdateForm(FlaskForm):
    """Formulario para acciones masivas sobre tareas preventivas"""

    action = SelectField(
        'Acción masiva',
        choices=[
            ('postpone', '⏰ Reprogramar (+días)'),
            ('complete', '✅ Marcar como completado'),
            ('delete', '🗑️ Eliminar')
        ],
        default='postpone',
        render_kw={'class': 'form-select'}
    )

    days_to_add = IntegerField(
        'Días a agregar',
        validators=[Optional(), NumberRange(min=1, max=365)],
        default=7,
        render_kw={'placeholder': 'Ej: 7, 14, 30', 'class': 'form-control', 'min': 1, 'max': 365}
    )

    notes = TextAreaField(
        'Notas para todos',
        validators=[Optional(), Length(max=500)],
        render_kw={'rows': 2, 'placeholder': 'Notas para todas las tareas seleccionadas...', 'class': 'form-control'}
    )


class ScheduleSearchForm(FlaskForm):
    """Formulario de búsqueda rápida para tareas"""

    search = StringField(
        'Buscar',
        validators=[Optional(), Length(max=100)],
        render_kw={'placeholder': 'Buscar por equipo o grupo...', 'class': 'form-control'}
    )

    date_range = SelectField(
        'Período',
        choices=[
            ('all', 'Todos'),
            ('today', 'Hoy'),
            ('week', 'Esta semana'),
            ('month', 'Este mes'),
            ('overdue', 'Vencidos')
        ],
        default='all',
        render_kw={'class': 'form-select'}
    )

    sort_by = SelectField(
        'Ordenar por',
        choices=[
            ('next_date_asc', 'Próxima fecha (más cercana)'),
            ('next_date_desc', 'Próxima fecha (más lejana)'),
            ('equipment', 'Equipo'),
            ('group', 'Grupo')
        ],
        default='next_date_asc',
        render_kw={'class': 'form-select'}
    )


class ScheduleHistoryFilterForm(FlaskForm):
    """Formulario para filtrar el histórico de cambios"""

    date_from = DateField(
        'Desde',
        validators=[Optional()],
        format='%Y-%m-%d',
        render_kw={'class': 'form-control'}
    )

    date_to = DateField(
        'Hasta',
        validators=[Optional()],
        format='%Y-%m-%d',
        render_kw={'class': 'form-control'}
    )

    user_id = SelectField(
        'Usuario',
        choices=[],  # Se llena dinámicamente
        validators=[Optional()],
        render_kw={'class': 'form-select'}
    )

    change_type = SelectField(
        'Tipo de cambio',
        choices=[
            ('', 'Todos'),
            ('execution', 'Cambio de fecha de ejecución'),
            ('next_date', 'Cambio de próxima fecha'),
            ('postpone', 'Reprogramación')
        ],
        validators=[Optional()],
        render_kw={'class': 'form-select'}
    )


class ScheduleCommentForm(FlaskForm):
    """Formulario para agregar comentarios a una tarea sin cambiar fechas"""

    comment = TextAreaField(
        'Comentario',
        validators=[DataRequired(), Length(max=500)],
        render_kw={'rows': 2, 'placeholder': 'Escribe un comentario sobre esta tarea...', 'class': 'form-control'}
    )