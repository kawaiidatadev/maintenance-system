"""Unidades de medida estandarizadas.

Una sola forma de escribir cada unidad («pza», «L», «°C»…). Lo que el usuario escriba («piezas», «PZA», «pcs»,
«litro») se traduce a la unidad oficial con sus alias. Las unidades de tipo *medición* (temperatura, presión,
corriente, vibración…) se ligan a las actividades preventivas: al ejecutarlas se pide el valor y, si la regla está
activa, una foto de evidencia.
"""
from datetime import datetime

from app import db

MAGNITUDES = (
    ('conteo', 'Conteo'), ('longitud', 'Longitud'), ('masa', 'Masa'), ('volumen', 'Volumen'), ('area', 'Área'),
    ('tiempo', 'Tiempo'), ('temperatura', 'Temperatura'), ('presion', 'Presión'), ('electrica', 'Eléctrica'),
    ('potencia', 'Potencia y energía'), ('velocidad', 'Velocidad y giro'), ('vibracion', 'Vibración'),
    ('flujo', 'Flujo'), ('par', 'Par (torque)'), ('fuerza', 'Fuerza'), ('porcentaje', 'Porcentaje y proporción'), ('otra', 'Otra'),
)
MAGNITUDE_LABELS = dict(MAGNITUDES)


class UnitOfMeasure(db.Model):
    __tablename__ = 'units_of_measure'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)          # escritura oficial: pza, L, °C
    name = db.Column(db.String(80), nullable=False)                       # Pieza, Litro, Grado Celsius
    magnitude = db.Column(db.String(30), nullable=False, default='conteo')
    is_measurement = db.Column(db.Boolean, nullable=False, default=False)  # se mide con instrumento -> foto
    aliases = db.Column(db.Text)                                          # otras escrituras, separadas por coma
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_system = db.Column(db.Boolean, nullable=False, default=False)      # venía con el sistema
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def label(self):
        return f'{self.name} ({self.code})'

    @property
    def magnitude_label(self):
        return MAGNITUDE_LABELS.get(self.magnitude, self.magnitude)

    def alias_list(self):
        return [a.strip() for a in (self.aliases or '').split(',') if a.strip()]
