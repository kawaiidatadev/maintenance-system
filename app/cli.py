# app/cli.py
import click
from flask import current_app
from app import db
from app.models.equipment import Equipment
from app.models.activation_code import ActivationCode
from datetime import date, datetime


def register_commands(app):
    """Registra comandos CLI personalizados"""

    @app.cli.command('update-operating-hours')
    def update_operating_hours():
        """Actualiza total_operating_hours de todos los equipos según su método."""
        click.echo("🔄 Actualizando horas de operación de equipos...")
        equipments = Equipment.query.all()
        updated_count = 0
        for eq in equipments:
            old_hours = eq.total_operating_hours
            if eq.operating_time_method == 'manual_fixed' and eq.commissioning_date:
                eq.total_operating_hours = eq.calculate_operating_hours(reference_date=date.today())
                if old_hours != eq.total_operating_hours:
                    updated_count += 1
            elif eq.operating_time_method == 'counter_reading':
                eq.total_operating_hours = eq.calculate_operating_hours()
                if old_hours != eq.total_operating_hours:
                    updated_count += 1
            db.session.add(eq)
        db.session.commit()
        click.echo(f"✅ Actualizados {updated_count} equipos de {len(equipments)}.")

    @app.cli.command('show-hours')
    def show_hours():
        """Muestra las horas de operación de todos los equipos (para depuración)."""
        click.echo("\n📊 HORAS DE OPERACIÓN DE EQUIPOS")
        click.echo("=" * 80)
        for eq in Equipment.query.all():
            click.echo(f"{eq.code} - {eq.name}")
            click.echo(f"  Método: {eq.operating_time_method or 'No definido'}")
            click.echo(f"  Total horas: {eq.total_operating_hours or 0}")
            if eq.operating_time_method == 'manual_fixed':
                click.echo(f"  Comisionamiento: {eq.commissioning_date}")
                click.echo(f"  Horas/día: {eq.daily_operating_hours}, Días/semana: {eq.operating_days_per_week}")
            elif eq.operating_time_method == 'counter_reading':
                click.echo(f"  Inicial: {eq.initial_counter_value}, Último: {eq.last_counter_value}")
            click.echo("-" * 40)

    # ============================================
    # NUEVO COMANDO: GENERAR CÓDIGOS DE ACTIVACIÓN
    # ============================================
    @app.cli.command('generate-codes')
    @click.option('--count', default=1000, help='Número de códigos a generar')
    @click.option('--expires', default=30, help='Días de validez del código')
    def generate_codes(count, expires):
        """Genera códigos de activación para licencias ilimitadas."""
        num = ActivationCode.generate_bulk(count, expires)
        click.echo(f"✅ Generados {num} códigos de activación (válidos por {expires} días).")