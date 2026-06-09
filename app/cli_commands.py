# app/cli_commands.py
import click
from app import create_app, db
from app.models.equipment import Equipment
from datetime import date

app = create_app()

@app.cli.command('update-operating-hours')
def update_operating_hours():
    """Actualiza total_operating_hours de todos los equipos según su método y fecha actual."""
    equipments = Equipment.query.all()
    count = 0
    for eq in equipments:
        # Si es manual_fixed, recalcular con fecha actual
        if eq.operating_time_method == 'manual_fixed':
            eq.update_operating_hours()  # usa el método existente
            count += 1
        elif eq.operating_time_method == 'counter_reading':
            eq.update_operating_hours()  # también recalcula por si se añadió lectura
            count += 1
    db.session.commit()
    click.echo(f"✅ Actualizados {count} equipos.")